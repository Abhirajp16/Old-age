"""Prescriptions: who prescribed what, for which resident."""

from flask import (
    Blueprint, flash, redirect, render_template, request, url_for,
)

from ..auth import (
    current_role, current_user_id, login_required, roles_required,
)
from ..db import execute, query_all, query_one, today_str
from ..helpers import residents_for_user

prescriptions_bp = Blueprint(
    "prescriptions", __name__, url_prefix="/prescriptions")


def _form_ctx(**extra):
    """Shared lookups for the prescription form.

    Residents are scoped to whoever is signed in, and the doctor list
    comes from the (retired) doctor accounts so prescriptions can still
    name the clinician who wrote them.
    """
    return dict(
        residents=residents_for_user(current_role(), current_user_id()),
        medicines=query_all("SELECT * FROM medicines ORDER BY name"),
        doctors=query_all(
            "SELECT id, full_name FROM users "
            "WHERE role = 'doctor' AND is_active = 1 ORDER BY full_name"),
        **extra,
    )


def _doctor_id(value):
    """Use the chosen doctor, else fall back to the signed-in user."""
    try:
        wanted = int(value)
    except (TypeError, ValueError):
        return current_user_id()
    found = query_one(
        "SELECT id FROM users WHERE id = ? AND role = 'doctor'", (wanted,))
    return found["id"] if found else current_user_id()


def _validate(form):
    errors = []
    if not form.get("resident_id"):
        errors.append("Please select a resident.")
    if not form.get("medicine_id"):
        errors.append("Please select a medicine.")
    if not (form.get("dosage") or "").strip():
        errors.append("Dosage is required (e.g. 500 mg twice daily).")
    start = form.get("start_date") or ""
    end = form.get("end_date") or ""
    if not start:
        errors.append("Start date is required.")
    if not end:
        errors.append("End date is required.")
    if start and end and end < start:
        errors.append("End date must be on or after the start date.")
    return errors


@prescriptions_bp.route("/")
@login_required
@roles_required("caregiver")
def list_prescriptions():
    q = (request.args.get("q") or "").strip()
    active_only = request.args.get("active", "1") == "1"
    today = today_str()

    sql = """
        SELECT p.*, r.name AS resident_name, r.room_number,
               m.name AS medicine_name, m.dosage AS med_dosage, m.type,
               u.full_name AS doctor_name
          FROM prescriptions p
          JOIN residents r ON r.id = p.resident_id
          JOIN medicines m ON m.id = p.medicine_id
          JOIN users u ON u.id = p.doctor_id
    """
    where, params = [], []
    if active_only:
        where.append("date(?) BETWEEN date(p.start_date) AND date(p.end_date)")
        params.append(today)
    if q:
        where.append("(r.name LIKE ? OR m.name LIKE ? OR p.dosage LIKE ?)")
        like = f"%{q}%"
        params += [like, like, like]
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY r.name, p.start_date DESC"

    rows = query_all(sql, tuple(params))
    return render_template(
        "prescriptions/list.html", rows=rows, q=q, active_only=active_only,
        today=today)


@prescriptions_bp.route("/add", methods=["GET", "POST"])
@login_required
@roles_required("caregiver")
def add_prescription():
    if request.method == "POST":
        errors = _validate(request.form)
        if errors:
            for e in errors:
                flash(e, "error")
            return render_template(
                "prescriptions/form.html", prescription=request.form,
                mode="add", **_form_ctx()), 400

        execute(
            """
            INSERT INTO prescriptions (resident_id, medicine_id, doctor_id,
                dosage, instructions, start_date, end_date)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                request.form["resident_id"],
                request.form["medicine_id"],
                _doctor_id(request.form.get("doctor_id")),
                request.form["dosage"].strip(),
                (request.form.get("instructions") or "").strip(),
                request.form["start_date"],
                request.form["end_date"],
            ),
        )
        flash("Prescription added successfully.", "success")
        return redirect(url_for("prescriptions.list_prescriptions"))

    # ?resident_id=... pre-selects the patient the caretaker came from
    prefill = request.args if request.args.get("resident_id") else None
    return render_template(
        "prescriptions/form.html", prescription=prefill, mode="add",
        **_form_ctx())


@prescriptions_bp.route("/<int:pid>/edit", methods=["GET", "POST"])
@login_required
@roles_required("caregiver")
def edit_prescription(pid):
    prescription = query_one(
        "SELECT * FROM prescriptions WHERE id=?", (pid,))
    if not prescription:
        flash("Prescription not found.", "error")
        return redirect(url_for("prescriptions.list_prescriptions"))

    if request.method == "POST":
        errors = _validate(request.form)
        if errors:
            for e in errors:
                flash(e, "error")
            return render_template(
                "prescriptions/form.html", prescription=request.form,
                mode="edit", prescription_id=pid, **_form_ctx()), 400

        execute(
            """
            UPDATE prescriptions SET resident_id=?, medicine_id=?, dosage=?,
                instructions=?, start_date=?, end_date=?, doctor_id=?
                WHERE id=?
            """,
            (
                request.form["resident_id"],
                request.form["medicine_id"],
                request.form["dosage"].strip(),
                (request.form.get("instructions") or "").strip(),
                request.form["start_date"],
                request.form["end_date"],
                _doctor_id(request.form.get("doctor_id")),
                pid,
            ),
        )
        flash("Prescription updated successfully.", "success")
        return redirect(url_for("prescriptions.list_prescriptions"))

    return render_template(
        "prescriptions/form.html", prescription=prescription, mode="edit",
        prescription_id=pid, **_form_ctx())


@prescriptions_bp.route("/<int:pid>/delete", methods=["POST"])
@login_required
@roles_required("caregiver")
def delete_prescription(pid):
    prescription = query_one(
        "SELECT * FROM prescriptions WHERE id=?", (pid,))
    if not prescription:
        flash("Prescription not found.", "error")
        return redirect(url_for("prescriptions.list_prescriptions"))
    execute("DELETE FROM prescriptions WHERE id=?", (pid,))
    flash("Prescription deleted.", "success")
    return redirect(url_for("prescriptions.list_prescriptions"))


@prescriptions_bp.route("/for-resident/<int:rid>")
@login_required
def for_resident(rid):
    """Prescription + medical record view used by the doctor module."""
    resident = query_one("SELECT * FROM residents WHERE id=?", (rid,))
    if not resident:
        flash("Resident not found.", "error")
        return redirect(url_for("residents.list_residents"))

    rows = query_all(
        """
        SELECT p.*, m.name AS medicine_name, m.type, m.dosage AS med_dosage,
               m.stock_quantity, m.expiry_date, u.full_name AS doctor_name
          FROM prescriptions p
          JOIN medicines m ON m.id = p.medicine_id
          JOIN users u ON u.id = p.doctor_id
         WHERE p.resident_id = ? ORDER BY p.start_date DESC
        """,
        (rid,),
    )
    history = query_all(
        """
        SELECT ml.*, m.name AS medicine_name, u.full_name AS caregiver_name
          FROM medication_logs ml
          JOIN medicines m ON m.id = ml.medicine_id
          LEFT JOIN users u ON u.id = ml.administered_by
         WHERE ml.resident_id = ?
         ORDER BY ml.dose_date DESC LIMIT 50
        """,
        (rid,),
    )
    return render_template(
        "prescriptions/resident.html", resident=resident, rows=rows,
        history=history)
