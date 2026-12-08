"""Medication schedules and dose administration (given / missed / pending)."""

from flask import (
    Blueprint, flash, jsonify, redirect, render_template, request, url_for,
)

from ..auth import (
    current_role, current_user_id, login_required, roles_required,
)
from ..db import execute, query_all, query_one, today_str
from ..translations import tr
from ..helpers import (
    SLOT_LABELS, SLOT_TIMES, STATUS_COLORS, ensure_dose_logs,
    auto_mark_overdue, mark_dose, residents_for_user,
)

schedules_bp = Blueprint("schedules", __name__, url_prefix="/schedules")


@schedules_bp.route("/")
@login_required
def list_schedules():
    role, uid = current_role(), current_user_id()
    ensure_dose_logs()
    auto_mark_overdue()

    view = request.args.get("view", "upcoming")
    resident_id = request.args.get("resident_id", type=int)
    slot = request.args.get("slot", "")
    q = (request.args.get("q") or "").strip()
    today = today_str()

    allowed = [r["id"] for r in residents_for_user(role, uid)]

    if view == "today":
        date_clause, params = "ml.dose_date = ?", [today]
    else:  # upcoming (next 7 days)
        date_clause = "ml.dose_date BETWEEN date('now') AND date('now','+7 days')"
        params = []

    sql = f"""
        SELECT ml.id AS log_id, ml.dose_date, ml.status, ml.missed_reason,
               ml.notes, ml.logged_at,
               s.id AS schedule_id, s.time_slot, s.scheduled_time, s.is_active,
               s.start_date AS sched_start, s.end_date AS sched_end,
               r.id AS resident_id, r.name AS resident_name, r.room_number,
               m.id AS medicine_id, m.name AS medicine_name, m.dosage,
               m.stock_quantity,
               u.full_name AS caregiver_name
          FROM medication_logs ml
          JOIN schedules s ON s.id = ml.schedule_id
          JOIN residents r ON r.id = ml.resident_id
          JOIN medicines m ON m.id = ml.medicine_id
          LEFT JOIN users u ON u.id = ml.administered_by
         WHERE {date_clause}
    """
    if allowed:
        sql += " AND ml.resident_id IN (%s)" % ",".join("?" * len(allowed))
        params += allowed
    else:
        sql += " AND 1=0"

    if resident_id:
        sql += " AND ml.resident_id = ?"
        params.append(resident_id)
    if slot:
        sql += " AND s.time_slot = ?"
        params.append(slot)
    if q:
        sql += " AND (r.name LIKE ? OR m.name LIKE ? OR r.room_number LIKE ?)"
        like = f"%{q}%"
        params += [like, like, like]

    sql += " ORDER BY ml.dose_date, s.scheduled_time, r.name"
    doses = query_all(sql, tuple(params))

    # Count only doses that are still actionable
    can_mark = role in ("admin", "caregiver", "doctor")
    for d in doses:
        d["can_mark"] = can_mark and d["status"] == "pending" \
            and d["dose_date"] <= today

    residents = residents_for_user(role, uid)

    return render_template(
        "schedules/list.html", doses=doses, residents=residents, view=view,
        slot=slot, q=q, resident_id=resident_id, today=today,
        slot_labels=SLOT_LABELS, status_colors=STATUS_COLORS, role=role,
        slot_times=SLOT_TIMES)


@schedules_bp.route("/create", methods=["GET", "POST"])
@login_required
@roles_required("caregiver")
def create_schedule():
    if request.method == "POST":
        resident_id = request.form.get("resident_id", type=int)
        medicine_id = request.form.get("medicine_id", type=int)
        time_slot = request.form.get("time_slot") or ""
        scheduled_time = request.form.get("scheduled_time") or ""
        start_date = request.form.get("start_date") or ""
        end_date = request.form.get("end_date") or ""

        errors = []
        if not resident_id:
            errors.append("Please select a resident.")
        if not medicine_id:
            errors.append("Please select a medicine.")
        if time_slot not in SLOT_TIMES:
            errors.append("Please select a valid time slot.")
        if not scheduled_time:
            errors.append("Scheduled time is required.")
        if not start_date:
            errors.append("Start date is required.")
        if end_date and start_date and end_date < start_date:
            errors.append("End date must be on or after the start date.")

        if errors:
            for e in errors:
                flash(e, "error")
            return render_template(
                "schedules/form.html",
                residents=residents_for_user(current_role(), current_user_id()),
                medicines=query_all(
                    "SELECT * FROM medicines ORDER BY name"),
                schedule=request.form, mode="create",
                slot_labels=SLOT_LABELS, slot_times=SLOT_TIMES), 400

        # Avoid duplicate active schedule for same resident/medicine/slot
        dup = query_one(
            "SELECT id FROM schedules WHERE resident_id=? AND medicine_id=? "
            "AND time_slot=? AND is_active=1",
            (resident_id, medicine_id, time_slot))
        if dup:
            flash("An active schedule with that resident, medicine and time "
                  "slot already exists.", "error")
            return render_template(
                "schedules/form.html",
                residents=residents_for_user(current_role(), current_user_id()),
                medicines=query_all(
                    "SELECT * FROM medicines ORDER BY name"),
                schedule=request.form, mode="create",
                slot_labels=SLOT_LABELS, slot_times=SLOT_TIMES), 409

        execute(
            """
            INSERT INTO schedules (resident_id, medicine_id, time_slot,
                scheduled_time, start_date, end_date)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (resident_id, medicine_id, time_slot, scheduled_time,
             start_date, end_date or None),
        )
        ensure_dose_logs()
        flash("Schedule created successfully.", "success")
        return redirect(url_for("schedules.list_schedules"))

    return render_template(
        "schedules/form.html",
        residents=residents_for_user(current_role(), current_user_id()),
        medicines=query_all("SELECT * FROM medicines ORDER BY name"),
        schedule=request.args if request.args.get("resident_id") else None,
        mode="create",
        slot_labels=SLOT_LABELS, slot_times=SLOT_TIMES)


@schedules_bp.route("/<int:sid>/delete", methods=["POST"])
@login_required
@roles_required("caregiver")
def delete_schedule(sid):
    sched = query_one(
        "SELECT s.*, r.name AS resident_name, m.name AS medicine_name "
        "FROM schedules s JOIN residents r ON r.id=s.resident_id "
        "JOIN medicines m ON m.id=s.medicine_id WHERE s.id=?", (sid,))
    if not sched:
        flash("Schedule not found.", "error")
        return redirect(url_for("schedules.list_schedules"))

    execute("UPDATE schedules SET is_active=0 WHERE id=?", (sid,))
    flash(tr("Schedule for {res} - {med} deactivated.").format(
        res=sched["resident_name"], med=sched["medicine_name"]), "success")
    return redirect(url_for("schedules.list_schedules"))


@schedules_bp.route("/<int:sid>/toggle", methods=["POST"])
@login_required
@roles_required("caregiver")
def toggle_schedule(sid):
    sched = query_one("SELECT * FROM schedules WHERE id=?", (sid,))
    if not sched:
        flash("Schedule not found.", "error")
        return redirect(url_for("schedules.list_schedules"))
    execute("UPDATE schedules SET is_active = 1 - is_active WHERE id=?",
            (sid,))
    state = ("activated" if not sched["is_active"] else "deactivated")
    flash(tr("Schedule {state}.").format(
        state=tr("activated") if state == "activated" else tr("deactivated")),
        "success")
    return redirect(url_for("schedules.list_schedules"))


# --------------------------------------------------------- mark dose (AJAX)
@schedules_bp.route("/api/mark", methods=["POST"])
@login_required
def mark_dose_api():
    """JSON endpoint used by the 'Mark as given / missed' buttons."""
    data = request.get_json(silent=True) or request.form

    def _int(key):
        raw = data.get(key)
        try:
            return int(raw)
        except (TypeError, ValueError):
            return None

    log_id = _int("log_id")
    status = (data.get("status") or "").strip()

    if not log_id or status not in ("given", "missed", "pending"):
        return jsonify(ok=False, message="Invalid request."), 400

    role = current_role()
    if role not in ("admin", "caregiver", "doctor"):
        return jsonify(ok=False, message="Not permitted."), 403

    # Caregivers can only touch doses of their assigned residents
    if role == "caregiver":
        log = query_one(
            "SELECT resident_id FROM medication_logs WHERE id=?", (log_id,))
        if not log:
            return jsonify(ok=False, message="Dose not found."), 404
        allowed = [r["id"] for r in residents_for_user(role, current_user_id())]
        if log["resident_id"] not in allowed:
            return jsonify(ok=False,
                           message="Not your assigned resident."), 403

    ok, message = mark_dose(
        log_id, status, current_user_id(),
        reason=data.get("reason", ""), notes=data.get("notes", ""))
    return jsonify(ok=ok, message=message), (200 if ok else 400)


@schedules_bp.route("/mark/<int:log_id>", methods=["POST"])
@login_required
def mark_dose_form(log_id):
    """Non-JS fallback so the buttons always work."""
    status = request.form.get("status", "")
    reason = request.form.get("reason", "")
    ok, message = mark_dose(log_id, status, current_user_id(), reason=reason)
    flash(message, "success" if ok else "error")
    return redirect(request.referrer or url_for("schedules.list_schedules"))


@schedules_bp.route("/history")
@login_required
def history():
    """Full medication history with filters (used by doctor/admin)."""
    role, uid = current_role(), current_user_id()
    resident_id = request.args.get("resident_id", type=int)
    status = request.args.get("status", "")
    date_from = request.args.get("date_from", "")
    date_to = request.args.get("date_to", "")

    allowed = [r["id"] for r in residents_for_user(role, uid)]
    sql = """
        SELECT ml.*, s.time_slot, s.scheduled_time,
               r.name AS resident_name, r.room_number,
               m.name AS medicine_name, m.dosage,
               u.full_name AS caregiver_name
          FROM medication_logs ml
          JOIN schedules s ON s.id = ml.schedule_id
          JOIN residents r ON r.id = ml.resident_id
          JOIN medicines m ON m.id = ml.medicine_id
          LEFT JOIN users u ON u.id = ml.administered_by
         WHERE 1=1
    """
    params = []
    if allowed:
        sql += " AND ml.resident_id IN (%s)" % ",".join("?" * len(allowed))
        params += allowed
    else:
        sql += " AND 1=0"
    if resident_id:
        sql += " AND ml.resident_id=?"
        params.append(resident_id)
    if status in ("given", "missed", "pending"):
        sql += " AND ml.status=?"
        params.append(status)
    if date_from:
        sql += " AND ml.dose_date >= ?"
        params.append(date_from)
    if date_to:
        sql += " AND ml.dose_date <= ?"
        params.append(date_to)
    sql += " ORDER BY ml.dose_date DESC, s.scheduled_time DESC LIMIT 300"

    rows = query_all(sql, tuple(params))
    return render_template(
        "schedules/history.html", rows=rows,
        residents=residents_for_user(role, uid),
        status=status, date_from=date_from, date_to=date_to,
        resident_id=resident_id, status_colors=STATUS_COLORS,
        slot_labels=SLOT_LABELS, role=role)
