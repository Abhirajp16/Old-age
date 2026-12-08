"""Shared business logic used by several routes.

Everything that touches medication doses or stock lives here so the rules
are defined exactly once (easy to explain and easy to test).
"""

from .db import execute, query_all, query_one, today_str, now_str
from .translations import tr

# Default times used when a schedule does not specify one
SLOT_TIMES = {
    "morning": "08:00",
    "afternoon": "13:00",
    "evening": "18:00",
    "night": "21:00",
}

SLOT_LABELS = {
    "morning": "Morning",
    "afternoon": "Afternoon",
    "evening": "Evening",
    "night": "Night",
}

STATUS_LABELS = {"given": "Given", "missed": "Missed", "pending": "Not yet given"}

STATUS_COLORS = {
    "given": "success",
    "missed": "danger",
    "pending": "warning",
}


def ensure_dose_logs(date_str=None):
    """Create 'pending' medication_logs for every active schedule on a date.

    A dose row must exist before it can be marked given/missed, so this is
    called automatically whenever a page that shows doses is opened.
    """
    date_str = date_str or today_str()
    schedules = query_all(
        """
        SELECT s.* FROM schedules s
        JOIN medicines m ON m.id = s.medicine_id
        WHERE s.is_active = 1
          AND date(?) >= date(s.start_date)
          AND (s.end_date IS NULL OR date(?) <= date(s.end_date))
          AND date(?) >= date(m.start_date)
          AND date(?) <= date(m.end_date)
        """,
        (date_str, date_str, date_str, date_str),
    )
    created = 0
    for sch in schedules:
        # A UNIQUE(schedule_id, dose_date) constraint stops duplicates.
        # INSERT OR IGNORE keeps the loop idempotent and safe.
        cur = execute(
            """
            INSERT OR IGNORE INTO medication_logs
                (schedule_id, resident_id, medicine_id, dose_date, status)
            VALUES (?, ?, ?, ?, 'pending')
            """,
            (sch["id"], sch["resident_id"], sch["medicine_id"], date_str),
        )
        created += cur.rowcount if cur.rowcount and cur.rowcount > 0 else 0
    return created


def auto_mark_overdue():
    """Flip pending doses whose scheduled time already passed to 'missed'.

    A 30-minute grace period is allowed so a dose is not called 'missed'
    the moment its scheduled time ticks over. This powers the missed-dose
    alerts without any manual work.
    """
    today = today_str()
    now_time = now_str()[11:16]  # HH:MM
    # The scheduled time lives on the schedule, so join to find overdue rows
    execute(
        """
        UPDATE medication_logs
           SET status = 'missed',
               missed_reason = CASE
                   WHEN missed_reason = '' THEN 'Not given on time'
                   ELSE missed_reason END,
               logged_at = ?
         WHERE dose_date = ? AND status = 'pending'
           AND id IN (
               SELECT ml.id FROM medication_logs ml
                JOIN schedules s ON s.id = ml.schedule_id
                WHERE ml.dose_date = ? AND ml.status = 'pending'
                  AND time(s.scheduled_time) < time(?, '-30 minutes')
           )
        """,
        (now_str(), today, today, now_time),
    )


def get_schedule_times():
    """Return (slot -> time) mapping, overridden by real schedule rows."""
    times = dict(SLOT_TIMES)
    rows = query_all(
        "SELECT time_slot, MIN(scheduled_time) AS t FROM schedules "
        "WHERE is_active = 1 GROUP BY time_slot"
    )
    for row in rows:
        if row["t"]:
            times[row["time_slot"]] = row["t"][:5]
    return times


def mark_dose(log_id, status, user_id, reason="", notes=""):
    """Record a dose outcome and update the medicine stock accordingly.

    Returns (ok, message).
    """
    log = query_one("SELECT * FROM medication_logs WHERE id = ?", (log_id,))
    if not log:
        return False, tr("Dose record not found.")
    if log["status"] != "pending":
        return False, tr("This dose has already been recorded.")

    if status == "missed" and not (reason or "").strip():
        return False, tr("Please provide a reason for the missed dose.")

    today = today_str()

    # Dose can only be recorded for today (or a back-dated pending dose)
    if log["dose_date"] > today:
        return False, tr("This dose is scheduled for a future date.")

    if status == "given":
        med = query_one(
            "SELECT * FROM medicines WHERE id = ?", (log["medicine_id"],)
        )
        if med and med["stock_quantity"] <= 0:
            return False, tr(
                "Cannot mark given: {name} is out of stock."
            ).format(name=med["name"])
        if med:
            # Decrease stock and keep an audit trail
            execute(
                "UPDATE medicines SET stock_quantity = stock_quantity - 1 "
                "WHERE id = ?",
                (med["id"],),
            )
            execute(
                "INSERT INTO inventory_transactions "
                "(medicine_id, change, reason, changed_by) "
                "VALUES (?, -1, ?, ?)",
                (med["id"], f"Dose given (log #{log_id})", user_id),
            )

    execute(
        """
        UPDATE medication_logs
           SET status = ?, administered_by = ?, missed_reason = ?,
               notes = ?, logged_at = ?
         WHERE id = ?
        """,
        (status, user_id if status == "given" else None,
         reason.strip() if status == "missed" else "",
         notes.strip(), now_str(), log_id),
    )
    return True, tr("Dose marked as given.") if status == "given" \
        else tr("Dose marked as missed.")


def adjust_stock(medicine_id, change, reason, user_id):
    """Manually add/remove stock units. Returns (ok, message)."""
    med = query_one("SELECT * FROM medicines WHERE id = ?", (medicine_id,))
    if not med:
        return False, tr("Medicine not found.")
    try:
        change = int(change)
    except (TypeError, ValueError):
        return False, tr("Quantity must be a whole number.")
    if change == 0:
        return False, tr("Quantity change cannot be zero.")
    if med["stock_quantity"] + change < 0:
        return False, tr("Stock cannot go below zero.")

    execute(
        "UPDATE medicines SET stock_quantity = stock_quantity + ? WHERE id = ?",
        (change, medicine_id),
    )
    execute(
        "INSERT INTO inventory_transactions "
        "(medicine_id, change, reason, changed_by) VALUES (?, ?, ?, ?)",
        (medicine_id, change, reason, user_id),
    )
    return True, tr("Stock updated by {n}.").format(n=f"{change:+d}")


def residents_for_user(role, user_id):
    """Return the residents the current user is allowed to see.

    - admin / doctor  -> all residents
    - caregiver       -> only assigned residents
    """
    if role in ("admin", "doctor"):
        return query_all("SELECT * FROM residents ORDER BY name")
    return query_all(
        """
        SELECT r.* FROM residents r
        JOIN caregiver_assignments ca ON ca.resident_id = r.id
        WHERE ca.caregiver_id = ? ORDER BY r.name
        """,
        (user_id,),
    )
