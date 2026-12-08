"""Medicine inventory: stock levels, adjustments and alerts."""

from flask import (
    Blueprint, flash, redirect, render_template, request, session, url_for,
)

from ..auth import current_user_id, login_required, roles_required
from ..db import execute, query_all, query_one, today_str
from ..helpers import adjust_stock

inventory_bp = Blueprint("inventory", __name__, url_prefix="/inventory")


@inventory_bp.route("/")
@login_required
def overview():
    today = today_str()
    q = (request.args.get("q") or "").strip()
    filter_ = request.args.get("filter", "all")

    sql = "SELECT * FROM medicines"
    params = []
    if q:
        sql += " WHERE name LIKE ?"
        params.append(f"%{q}%")
    sql += " ORDER BY name"
    medicines = query_all(sql, tuple(params))

    for m in medicines:
        m["is_low"] = m["stock_quantity"] <= m["reorder_level"]
        m["is_expired"] = m["expiry_date"] < today

    if filter_ == "low":
        medicines = [m for m in medicines if m["is_low"]]
    elif filter_ == "expired":
        medicines = [m for m in medicines if m["is_expired"]]
    elif filter_ == "ok":
        medicines = [m for m in medicines
                     if not m["is_low"] and not m["is_expired"]]

    stats = {
        "total_medicines": query_one("SELECT COUNT(*) c FROM medicines")["c"],
        "total_units": query_one(
            "SELECT COALESCE(SUM(stock_quantity),0) c FROM medicines")["c"],
        "low": query_one(
            "SELECT COUNT(*) c FROM medicines "
            "WHERE stock_quantity <= reorder_level")["c"],
        "expired": query_one(
            "SELECT COUNT(*) c FROM medicines WHERE expiry_date < ?",
            (today,))["c"],
    }

    recent = query_all(
        """
        SELECT t.*, m.name AS medicine_name, u.full_name AS changed_by_name
          FROM inventory_transactions t
          JOIN medicines m ON m.id = t.medicine_id
          LEFT JOIN users u ON u.id = t.changed_by
         ORDER BY t.id DESC LIMIT 15
        """
    )

    return render_template(
        "inventory/overview.html", medicines=medicines, stats=stats,
        recent=recent, q=q, filter=filter_, today=today,
        role=session.get("role"))


@inventory_bp.route("/adjust", methods=["POST"])
@login_required
@roles_required("admin", "doctor")
def adjust():
    medicine_id = request.form.get("medicine_id", type=int)
    change = request.form.get("change")
    reason = (request.form.get("reason") or "").strip()

    if not medicine_id:
        flash("Please select a medicine.", "error")
        return redirect(url_for("inventory.overview"))
    if not reason:
        flash("Please provide a reason for the stock change.", "error")
        return redirect(url_for("inventory.overview"))

    ok, message = adjust_stock(
        medicine_id, change, reason, current_user_id())
    flash(message, "success" if ok else "error")
    return redirect(url_for("inventory.overview"))


@inventory_bp.route("/receive", methods=["POST"])
@login_required
@roles_required("admin")
def receive():
    """Quick 'receive delivery' form on the inventory page."""
    medicine_id = request.form.get("medicine_id", type=int)
    qty = request.form.get("quantity", type=int)
    if not medicine_id or not qty or qty <= 0:
        flash("Select a medicine and a positive quantity.", "error")
        return redirect(url_for("inventory.overview"))
    ok, message = adjust_stock(
        medicine_id, qty, "Supplier delivery received", current_user_id())
    flash(message, "success" if ok else "error")
    return redirect(url_for("inventory.overview"))


@inventory_bp.route("/transactions")
@login_required
@roles_required("admin", "doctor")
def transactions():
    rows = query_all(
        """
        SELECT t.*, m.name AS medicine_name, u.full_name AS changed_by_name
          FROM inventory_transactions t
          JOIN medicines m ON m.id = t.medicine_id
          LEFT JOIN users u ON u.id = t.changed_by
         ORDER BY t.id DESC LIMIT 200
        """
    )
    return render_template("inventory/transactions.html", rows=rows)
