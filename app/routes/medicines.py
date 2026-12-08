"""Medicine CRUD and stock overview."""

from datetime import date

from flask import Blueprint, flash, redirect, render_template, request, url_for

from ..auth import current_role, login_required, roles_required
from ..db import execute, query_all, query_one, today_str
from ..translations import tr

medicines_bp = Blueprint("medicines", __name__, url_prefix="/medicines")

MED_TYPES = [
    "Tablet", "Capsule", "Syrup", "Injection", "Inhaler", "Ointment",
    "Drops", "Sachet", "Patch", "Other",
]


def _validate(form):
    errors = []
    name = (form.get("name") or "").strip()
    dosage = (form.get("dosage") or "").strip()
    if not name:
        errors.append("Medicine name is required.")
    if not dosage:
        errors.append("Dosage is required (e.g. 500 mg).")

    start = form.get("start_date") or ""
    end = form.get("end_date") or ""
    expiry = form.get("expiry_date") or ""
    if not start:
        errors.append("Start date is required.")
    if not end:
        errors.append("End date is required.")
    if start and end and end < start:
        errors.append("End date must be on or after the start date.")
    if not expiry:
        errors.append("Expiry date is required.")

    stock = (form.get("stock_quantity") or "").strip()
    if not stock:
        errors.append("Stock quantity is required.")
    else:
        try:
            if int(stock) < 0:
                errors.append("Stock quantity cannot be negative.")
        except ValueError:
            errors.append("Stock quantity must be a whole number.")

    reorder = (form.get("reorder_level") or "").strip()
    if reorder:
        try:
            if int(reorder) < 0:
                errors.append("Re-order level cannot be negative.")
        except ValueError:
            errors.append("Re-order level must be a whole number.")

    return errors


@medicines_bp.route("/")
@login_required
def list_medicines():
    q = (request.args.get("q") or "").strip()
    status = (request.args.get("status") or "").strip()
    today = today_str()

    sql = "SELECT * FROM medicines"
    where, params = [], []
    if q:
        where.append("(name LIKE ? OR type LIKE ? OR dosage LIKE ?)")
        like = f"%{q}%"
        params += [like, like, like]
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY name"
    medicines = query_all(sql, tuple(params))

    for m in medicines:
        m["is_low"] = m["stock_quantity"] <= m["reorder_level"]
        m["is_expired"] = m["expiry_date"] < today
        m["days_to_expiry"] = (
            date.fromisoformat(m["expiry_date"]) - date.fromisoformat(today)
        ).days

    if status == "low":
        medicines = [m for m in medicines if m["is_low"]]
    elif status == "expired":
        medicines = [m for m in medicines if m["is_expired"]]
    elif status == "ok":
        medicines = [m for m in medicines
                     if not m["is_low"] and not m["is_expired"]]

    return render_template(
        "medicines/list.html", medicines=medicines, q=q, status=status,
        med_types=MED_TYPES, role=current_role())


@medicines_bp.route("/add", methods=["GET", "POST"])
@login_required
@roles_required("admin", "doctor")
def add_medicine():
    if request.method == "POST":
        errors = _validate(request.form)
        if errors:
            for e in errors:
                flash(e, "error")
            return render_template(
                "medicines/form.html", medicine=request.form, mode="add",
                med_types=MED_TYPES), 400

        execute(
            """
            INSERT INTO medicines (name, type, dosage, frequency, start_date,
                end_date, stock_quantity, expiry_date, reorder_level)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                request.form["name"].strip(),
                request.form.get("type", "Tablet"),
                request.form["dosage"].strip(),
                request.form.get("frequency", "Once daily"),
                request.form["start_date"],
                request.form["end_date"],
                int(request.form["stock_quantity"]),
                request.form["expiry_date"],
                int(request.form.get("reorder_level") or 10),
            ),
        )
        flash("Medicine added successfully.", "success")
        return redirect(url_for("medicines.list_medicines"))

    return render_template(
        "medicines/form.html", medicine=None, mode="add", med_types=MED_TYPES)


@medicines_bp.route("/<int:mid>/edit", methods=["GET", "POST"])
@login_required
@roles_required("admin", "doctor")
def edit_medicine(mid):
    medicine = query_one("SELECT * FROM medicines WHERE id=?", (mid,))
    if not medicine:
        flash("Medicine not found.", "error")
        return redirect(url_for("medicines.list_medicines"))

    if request.method == "POST":
        errors = _validate(request.form)
        if errors:
            for e in errors:
                flash(e, "error")
            return render_template(
                "medicines/form.html", medicine=request.form, mode="edit",
                medicine_id=mid, med_types=MED_TYPES), 400

        execute(
            """
            UPDATE medicines SET name=?, type=?, dosage=?, frequency=?,
                start_date=?, end_date=?, stock_quantity=?, expiry_date=?,
                reorder_level=? WHERE id=?
            """,
            (
                request.form["name"].strip(),
                request.form.get("type", "Tablet"),
                request.form["dosage"].strip(),
                request.form.get("frequency", "Once daily"),
                request.form["start_date"],
                request.form["end_date"],
                int(request.form["stock_quantity"]),
                request.form["expiry_date"],
                int(request.form.get("reorder_level") or 10),
                mid,
            ),
        )
        flash("Medicine updated successfully.", "success")
        return redirect(url_for("medicines.list_medicines"))

    return render_template(
        "medicines/form.html", medicine=medicine, mode="edit",
        medicine_id=mid, med_types=MED_TYPES)


@medicines_bp.route("/<int:mid>/delete", methods=["POST"])
@login_required
@roles_required("admin")
def delete_medicine(mid):
    medicine = query_one("SELECT * FROM medicines WHERE id=?", (mid,))
    if not medicine:
        flash("Medicine not found.", "error")
        return redirect(url_for("medicines.list_medicines"))

    active = query_one(
        "SELECT COUNT(*) c FROM schedules "
        "WHERE medicine_id=? AND is_active=1", (mid,))["c"]
    if active:
        flash(
            tr("Cannot delete {name}: it is used by {n} active schedule(s). "
               "Deactivate those first.").format(
                name=medicine["name"], n=active), "error")
        return redirect(url_for("medicines.list_medicines"))

    execute("DELETE FROM medicines WHERE id=?", (mid,))
    flash(tr("Medicine {name} deleted.").format(name=medicine["name"]),
          "success")
    return redirect(url_for("medicines.list_medicines"))
