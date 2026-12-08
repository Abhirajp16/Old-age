"""Resident CRUD and medication history."""

from flask import (
    Blueprint, flash, redirect, render_template, request, url_for,
)

from ..auth import current_role, current_user_id, login_required, roles_required
from ..db import execute, query_all, query_one, today_str
from ..helpers import ensure_dose_logs, auto_mark_overdue, residents_for_user
from ..translations import tr

residents_bp = Blueprint("residents", __name__, url_prefix="/residents")

# Fields every form must fill in
REQUIRED = {
    "name": "Resident name",
    "age": "Age",
    "room_number": "Room number",
}


def _validate(form):
    """Return a list of error messages (empty list = valid)."""
    errors = []
    name = (form.get("name") or "").strip()
    room = (form.get("room_number") or "").strip()
    age = (form.get("age") or "").strip()

    if not name:
        errors.append("Name is required.")
    elif len(name) > 80:
        errors.append("Name must be 80 characters or fewer.")

    if not age:
        errors.append("Age is required.")
    else:
        try:
            a = int(age)
            if a < 1 or a > 130:
                errors.append("Age must be between 1 and 130.")
        except ValueError:
            errors.append("Age must be a whole number.")

    if not room:
        errors.append("Room number is required.")
    elif len(room) > 20:
        errors.append("Room number is too long.")

    phone = (form.get("emergency_contact_phone") or "").strip()
    if phone and not phone.replace("+", "").replace(" ", "").isdigit():
        errors.append("Emergency contact phone must contain digits only.")

    return errors


@residents_bp.route("/")
@login_required
def list_residents():
    role, uid = current_role(), current_user_id()
    q = (request.args.get("q") or "").strip()
    residents = residents_for_user(role, uid)

    if q:
        like = f"%{q}%"
        residents = [
            r for r in residents
            if q.lower() in r["name"].lower()
            or q.lower() in r["room_number"].lower()
            or q.lower() in (r["allergies"] or "").lower()
        ]

    # Attach quick stats for the table
    today = today_str()
    for r in residents:
        r["dose_today"] = query_one(
            "SELECT COUNT(*) c FROM medication_logs "
            "WHERE resident_id=? AND dose_date=?",
            (r["id"], today))["c"]
        r["given_today"] = query_one(
            "SELECT COUNT(*) c FROM medication_logs "
            "WHERE resident_id=? AND dose_date=? AND status='given'",
            (r["id"], today))["c"]

    return render_template(
        "residents/list.html", residents=residents, q=q, role=role)


@residents_bp.route("/add", methods=["GET", "POST"])
@login_required
@roles_required("caregiver")
def add_resident():
    if request.method == "POST":
        errors = _validate(request.form)
        if errors:
            for e in errors:
                flash(e, "error")
            return render_template(
                "residents/form.html", resident=request.form, mode="add"), 400

        cur = execute(
            """
            INSERT INTO residents (name, age, gender, room_number,
                medical_info, allergies, emergency_contact_name,
                emergency_contact_phone)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                request.form["name"].strip(),
                int(request.form["age"]),
                request.form.get("gender", "Not specified").strip(),
                request.form["room_number"].strip(),
                (request.form.get("medical_info") or "").strip(),
                (request.form.get("allergies") or "").strip(),
                (request.form.get("emergency_contact_name") or "").strip(),
                (request.form.get("emergency_contact_phone") or "").strip(),
            ),
        )

        # The caretaker who adds a patient becomes responsible for them,
        # otherwise the new resident would never show up on their dashboard.
        if current_role() == "caregiver" and current_user_id():
            execute(
                "INSERT OR IGNORE INTO caregiver_assignments "
                "(caregiver_id, resident_id) VALUES (?, ?)",
                (current_user_id(), cur.lastrowid),
            )

        flash("Resident added successfully.", "success")
        return redirect(url_for("residents.view_resident", rid=cur.lastrowid))

    return render_template("residents/form.html", resident=None, mode="add")


@residents_bp.route("/<int:rid>/edit", methods=["GET", "POST"])
@login_required
@roles_required("caregiver")
def edit_resident(rid):
    resident = query_one("SELECT * FROM residents WHERE id=?", (rid,))
    if not resident:
        flash("Resident not found.", "error")
        return redirect(url_for("residents.list_residents"))

    if request.method == "POST":
        errors = _validate(request.form)
        if errors:
            for e in errors:
                flash(e, "error")
            return render_template(
                "residents/form.html", resident=request.form,
                mode="edit", resident_id=rid), 400

        execute(
            """
            UPDATE residents SET name=?, age=?, gender=?, room_number=?,
                medical_info=?, allergies=?, emergency_contact_name=?,
                emergency_contact_phone=? WHERE id=?
            """,
            (
                request.form["name"].strip(),
                int(request.form["age"]),
                request.form.get("gender", "Not specified").strip(),
                request.form["room_number"].strip(),
                (request.form.get("medical_info") or "").strip(),
                (request.form.get("allergies") or "").strip(),
                (request.form.get("emergency_contact_name") or "").strip(),
                (request.form.get("emergency_contact_phone") or "").strip(),
                rid,
            ),
        )
        flash("Resident updated successfully.", "success")
        return redirect(url_for("residents.view_resident", rid=rid))

    return render_template(
        "residents/form.html", resident=resident, mode="edit",
        resident_id=rid)


@residents_bp.route("/<int:rid>/delete", methods=["POST"])
@login_required
@roles_required("caregiver")
def delete_resident(rid):
    resident = query_one("SELECT name FROM residents WHERE id=?", (rid,))
    if not resident:
        flash("Resident not found.", "error")
        return redirect(url_for("residents.list_residents"))

    # Block deletion when future doses are still scheduled
    future = query_one(
        "SELECT COUNT(*) c FROM medication_logs "
        "WHERE resident_id=? AND dose_date >= date('now') "
        "AND status='pending'", (rid,))["c"]
    if future:
        flash(
            tr("Cannot delete {name}: {n} pending dose(s) still scheduled. "
               "Cancel those schedules first.").format(
                name=resident["name"], n=future), "error")
        return redirect(url_for("residents.list_residents"))

    execute("DELETE FROM residents WHERE id=?", (rid,))
    flash(tr("Resident {name} deleted.").format(name=resident["name"]),
          "success")
    return redirect(url_for("residents.list_residents"))


@residents_bp.route("/<int:rid>")
@login_required
def view_resident(rid):
    role = current_role()
    resident = query_one("SELECT * FROM residents WHERE id=?", (rid,))
    if not resident:
        flash("Resident not found.", "error")
        return redirect(url_for("residents.list_residents"))

    # Caregivers may only view their assigned residents
    if role == "caregiver":
        allowed = [r["id"] for r in residents_for_user(role, current_user_id())]
        if rid not in allowed:
            flash("You are not assigned to this resident.", "error")
            return redirect(url_for("residents.list_residents"))

    ensure_dose_logs()
    auto_mark_overdue()

    history = query_all(
        """
        SELECT ml.*, m.name AS medicine_name, m.dosage,
               u.full_name AS caregiver_name
          FROM medication_logs ml
          JOIN medicines m ON m.id = ml.medicine_id
          LEFT JOIN users u ON u.id = ml.administered_by
         WHERE ml.resident_id = ?
         ORDER BY ml.dose_date DESC, ml.id DESC LIMIT 60
        """,
        (rid,),
    )
    prescriptions = query_all(
        """
        SELECT p.*, m.name AS medicine_name, m.type, m.stock_quantity,
               m.expiry_date, u.full_name AS doctor_name
          FROM prescriptions p
          JOIN medicines m ON m.id = p.medicine_id
          JOIN users u ON u.id = p.doctor_id
         WHERE p.resident_id = ? ORDER BY p.start_date DESC
        """,
        (rid,),
    )
    schedules = query_all(
        """
        SELECT s.*, m.name AS medicine_name, m.dosage, m.stock_quantity
          FROM schedules s JOIN medicines m ON m.id = s.medicine_id
         WHERE s.resident_id = ? ORDER BY s.time_slot
        """,
        (rid,),
    )
    assignments = query_all(
        """
        SELECT u.full_name FROM caregiver_assignments ca
        JOIN users u ON u.id = ca.caregiver_id WHERE ca.resident_id=?
        """,
        (rid,),
    )

    # Summary numbers
    stats = {
        "total": query_one(
            "SELECT COUNT(*) c FROM medication_logs WHERE resident_id=?",
            (rid,))["c"],
        "given": query_one(
            "SELECT COUNT(*) c FROM medication_logs "
            "WHERE resident_id=? AND status='given'", (rid,))["c"],
        "missed": query_one(
            "SELECT COUNT(*) c FROM medication_logs "
            "WHERE resident_id=? AND status='missed'", (rid,))["c"],
        "pending": query_one(
            "SELECT COUNT(*) c FROM medication_logs "
            "WHERE resident_id=? AND status='pending'", (rid,))["c"],
    }

    return render_template(
        "residents/detail.html", resident=resident, history=history,
        prescriptions=prescriptions, schedules=schedules, stats=stats,
        assignments=assignments, role=role)
