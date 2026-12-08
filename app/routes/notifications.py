"""Reminder / notification endpoints.

The bell icon in the top bar polls /notifications/api/summary for counts,
and the notifications page lists every upcoming dose, missed dose and
inventory alert.
"""

from flask import Blueprint, jsonify, render_template, session

from ..auth import login_required
from ..db import query_all, query_one, today_str
from ..helpers import (
    SLOT_LABELS, ensure_dose_logs, auto_mark_overdue, residents_for_user,
)
from ..translations import tr

notifications_bp = Blueprint(
    "notifications", __name__, url_prefix="/notifications")


def _build():
    """Collect reminders, missed-dose alerts and stock alerts."""
    today = today_str()
    ensure_dose_logs(today)
    auto_mark_overdue()
    role = session.get("role")
    uid = session.get("user_id")
    allowed = [r["id"] for r in residents_for_user(role, uid)]

    upcoming, missed = [], []
    if allowed:
        ph = ",".join("?" * len(allowed))

        upcoming = query_all(
            f"""
            SELECT ml.id AS log_id, ml.dose_date, s.scheduled_time,
                   s.time_slot, r.name AS resident_name, r.room_number,
                   m.name AS medicine_name, m.dosage
              FROM medication_logs ml
              JOIN schedules s ON s.id = ml.schedule_id
              JOIN residents r ON r.id = ml.resident_id
              JOIN medicines m ON m.id = ml.medicine_id
             WHERE ml.status = 'pending'
               AND ml.resident_id IN ({ph})
               AND ml.dose_date >= date('now', 'localtime')
             ORDER BY ml.dose_date, s.scheduled_time
             LIMIT 15
            """,
            allowed,
        )

        missed = query_all(
            f"""
            SELECT ml.id AS log_id, ml.dose_date, ml.missed_reason,
                   s.scheduled_time, s.time_slot,
                   r.name AS resident_name, r.room_number,
                   m.name AS medicine_name
              FROM medication_logs ml
              JOIN schedules s ON s.id = ml.schedule_id
              JOIN residents r ON r.id = ml.resident_id
              JOIN medicines m ON m.id = ml.medicine_id
             WHERE ml.status = 'missed'
               AND ml.resident_id IN ({ph})
               AND ml.dose_date >= date('now', 'localtime', '-7 days')
             ORDER BY ml.dose_date DESC, s.scheduled_time DESC
             LIMIT 15
            """,
            allowed,
        )

    low_stock = query_all(
        "SELECT id, name, stock_quantity, reorder_level FROM medicines "
        "WHERE stock_quantity <= reorder_level ORDER BY stock_quantity"
    )
    expired = query_all(
        "SELECT id, name, expiry_date FROM medicines "
        "WHERE expiry_date < ? ORDER BY expiry_date", (today,))
    expiring_soon = query_all(
        "SELECT id, name, expiry_date, stock_quantity FROM medicines "
        "WHERE expiry_date >= ? AND date(expiry_date) <= date(?, '+30 days') "
        "ORDER BY expiry_date", (today, today))

    for item in upcoming + missed:
        item["slot_label"] = SLOT_LABELS.get(item["time_slot"],
                                             item["time_slot"])

    return dict(
        upcoming=upcoming, missed=missed, low_stock=low_stock,
        expired=expired, expiring_soon=expiring_soon, today=today,
        slot_labels=SLOT_LABELS,
    )


@notifications_bp.route("/")
@login_required
def page():
    return render_template("notifications/list.html", **_build())


@notifications_bp.route("/api/summary")
@login_required
def summary():
    """Small JSON payload for the top-bar bell badge."""
    data = _build()
    counts = {
        "upcoming": len(data["upcoming"]),
        "missed": len(data["missed"]),
        "low_stock": len(data["low_stock"]),
        "expired": len(data["expired"]),
        "expiring_soon": len(data["expiring_soon"]),
    }
    counts["total"] = (
        counts["missed"] + counts["low_stock"] + counts["expired"])
    items = []
    for m in data["missed"][:5]:
        items.append({
            "type": "missed",
            "text": tr("Missed: {med} for {res} ({date})").format(
                med=m["medicine_name"], res=m["resident_name"],
                date=m["dose_date"]),
        })
    for m in data["low_stock"][:5]:
        items.append({
            "type": "low_stock",
            "text": tr("Low stock: {name} ({n} left)").format(
                name=m["name"], n=m["stock_quantity"]),
        })
    for m in data["expired"][:5]:
        items.append({
            "type": "expired",
            "text": tr("Expired: {name} on {date}").format(
                name=m["name"], date=m["expiry_date"]),
        })
    return jsonify(counts=counts, items=items)
