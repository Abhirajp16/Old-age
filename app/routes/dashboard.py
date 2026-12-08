"""Dashboards for Admin, Doctor and Caregiver roles."""

from flask import Blueprint, render_template, session

from ..auth import login_required, roles_required
from ..db import query_all, query_one, today_str
from ..helpers import (
    SLOT_LABELS, STATUS_COLORS, ensure_dose_logs, auto_mark_overdue,
    residents_for_user,
)
from ..translations import tr

dashboard_bp = Blueprint("dashboard", __name__, url_prefix="/dashboard")


def _base_context():
    """Shared KPI / chart data used by the admin and doctor dashboards."""
    today = today_str()
    ensure_dose_logs(today)
    auto_mark_overdue()

    kpis = {
        "residents": query_one("SELECT COUNT(*) c FROM residents")["c"],
        "medicines": query_one("SELECT COUNT(*) c FROM medicines")["c"],
        "today_total": query_one(
            "SELECT COUNT(*) c FROM medication_logs WHERE dose_date=?",
            (today,))["c"],
        "pending": query_one(
            "SELECT COUNT(*) c FROM medication_logs "
            "WHERE dose_date=? AND status='pending'", (today,))["c"],
        "given": query_one(
            "SELECT COUNT(*) c FROM medication_logs "
            "WHERE dose_date=? AND status='given'", (today,))["c"],
        "missed": query_one(
            "SELECT COUNT(*) c FROM medication_logs "
            "WHERE dose_date=? AND status='missed'", (today,))["c"],
        "low_stock": query_one(
            "SELECT COUNT(*) c FROM medicines "
            "WHERE stock_quantity <= reorder_level")["c"],
        "expired": query_one(
            "SELECT COUNT(*) c FROM medicines WHERE expiry_date < ?",
            (today,))["c"],
    }

    # Doughnut: today's doses by status
    dose_status_chart = {
        "labels": [tr("Given"), tr("Missed"), tr("Not yet given")],
        "data": [kpis["given"], kpis["missed"], kpis["pending"]],
    }

    # Bar: last 7 days administration trend
    trend = query_all(
        """
        SELECT dose_date,
               SUM(CASE WHEN status='given'  THEN 1 ELSE 0 END) AS given,
               SUM(CASE WHEN status='missed' THEN 1 ELSE 0 END) AS missed,
               SUM(CASE WHEN status='pending' THEN 1 ELSE 0 END) AS pending
          FROM medication_logs
         WHERE dose_date >= date('now', 'localtime', '-6 days')
         GROUP BY dose_date ORDER BY dose_date
        """
    )
    trend_chart = {
        "labels": [r["dose_date"][5:] for r in trend],
        "given": [r["given"] or 0 for r in trend],
        "missed": [r["missed"] or 0 for r in trend],
        "pending": [r["pending"] or 0 for r in trend],
    }

    # Bar: stock status of medicines (top 10 by low stock)
    stock = query_all(
        "SELECT name, stock_quantity, reorder_level FROM medicines "
        "ORDER BY (stock_quantity - reorder_level) ASC LIMIT 10"
    )
    stock_chart = {
        "labels": [r["name"] for r in stock],
        "data": [r["stock_quantity"] for r in stock],
        "reorder": [r["reorder_level"] for r in stock],
    }

    low_stock = query_all(
        "SELECT * FROM medicines WHERE stock_quantity <= reorder_level "
        "ORDER BY stock_quantity ASC"
    )
    expired = query_all(
        "SELECT * FROM medicines WHERE expiry_date < ? "
        "ORDER BY expiry_date ASC", (today,))
    expiring_soon = query_all(
        "SELECT * FROM medicines WHERE expiry_date >= ? "
        "AND date(expiry_date) <= date(?, '+30 days') "
        "ORDER BY expiry_date ASC", (today, today))

    upcoming = query_all(
        """
        SELECT ml.id AS log_id, ml.dose_date, ml.status,
               s.scheduled_time, s.time_slot,
               ml.resident_id,
               r.name AS resident_name, r.room_number,
               m.name AS medicine_name, m.dosage,
               u.full_name AS caregiver_name
          FROM medication_logs ml
          JOIN schedules s ON s.id = ml.schedule_id
          JOIN residents r ON r.id = ml.resident_id
          JOIN medicines m ON m.id = ml.medicine_id
          LEFT JOIN users u ON u.id = ml.administered_by
         WHERE ml.dose_date = ?
         ORDER BY s.scheduled_time, r.name
        """,
        (today,),
    )

    missed_recent = query_all(
        """
        SELECT ml.*, r.name AS resident_name, m.name AS medicine_name,
               u.full_name AS caregiver_name
          FROM medication_logs ml
          JOIN residents r ON r.id = ml.resident_id
          JOIN medicines m ON m.id = ml.medicine_id
          LEFT JOIN users u ON u.id = ml.administered_by
         WHERE ml.status = 'missed'
         ORDER BY ml.dose_date DESC, ml.id DESC LIMIT 8
        """
    )

    return dict(
        kpis=kpis,
        dose_status_chart=dose_status_chart,
        trend_chart=trend_chart,
        stock_chart=stock_chart,
        low_stock=low_stock,
        expired=expired,
        expiring_soon=expiring_soon,
        upcoming=upcoming,
        missed_recent=missed_recent,
        slot_labels=SLOT_LABELS,
        status_colors=STATUS_COLORS,
        today=today,
    )


# ------------------------------------------------------------------- admin
@dashboard_bp.route("/")
@login_required
@roles_required("admin")
def admin_dashboard():
    ctx = _base_context()
    ctx["recent_logs"] = query_all(
        """
        SELECT ml.*, r.name AS resident_name, m.name AS medicine_name,
               u.full_name AS caregiver_name
          FROM medication_logs ml
          JOIN residents r ON r.id = ml.resident_id
          JOIN medicines m ON m.id = ml.medicine_id
          LEFT JOIN users u ON u.id = ml.administered_by
         ORDER BY ml.id DESC LIMIT 10
        """
    )
    return render_template("dashboard/admin.html", **ctx)


# ------------------------------------------------------------------ doctor
@dashboard_bp.route("/doctor")
@login_required
@roles_required("doctor")
def doctor_dashboard():
    ctx = _base_context()
    # Doctor sees everything clinically relevant
    ctx["recent_logs"] = query_all(
        """
        SELECT ml.*, r.name AS resident_name, m.name AS medicine_name,
               u.full_name AS caregiver_name
          FROM medication_logs ml
          JOIN residents r ON r.id = ml.resident_id
          JOIN medicines m ON m.id = ml.medicine_id
          LEFT JOIN users u ON u.id = ml.administered_by
         WHERE ml.dose_date >= date('now', 'localtime', '-7 days')
         ORDER BY ml.dose_date DESC, ml.id DESC LIMIT 15
        """
    )
    ctx["active_prescriptions"] = query_all(
        """
        SELECT p.*, r.name AS resident_name, r.room_number,
               m.name AS medicine_name, m.dosage AS med_dosage
          FROM prescriptions p
          JOIN residents r ON r.id = p.resident_id
          JOIN medicines m ON m.id = p.medicine_id
         WHERE date('now') BETWEEN date(p.start_date) AND date(p.end_date)
         ORDER BY r.name
        """
    )
    return render_template("dashboard/doctor.html", **ctx)


# -------------------------------------------------------------- caregiver
@dashboard_bp.route("/caregiver")
@login_required
@roles_required("caregiver")
def caregiver_dashboard():
    today = today_str()
    ensure_dose_logs(today)
    auto_mark_overdue()
    uid = session["user_id"]

    assigned = residents_for_user("caregiver", uid)
    resident_ids = [r["id"] for r in assigned]

    if resident_ids:
        ph = ",".join("?" * len(resident_ids))
        kpis = {
            "assigned": len(assigned),
            "today_total": query_one(
                f"SELECT COUNT(*) c FROM medication_logs "
                f"WHERE dose_date=? AND resident_id IN ({ph})",
                (today, *resident_ids))["c"],
            "pending": query_one(
                f"SELECT COUNT(*) c FROM medication_logs "
                f"WHERE dose_date=? AND status='pending' "
                f"AND resident_id IN ({ph})",
                (today, *resident_ids))["c"],
            "given": query_one(
                f"SELECT COUNT(*) c FROM medication_logs "
                f"WHERE dose_date=? AND status='given' "
                f"AND resident_id IN ({ph})",
                (today, *resident_ids))["c"],
            "missed": query_one(
                f"SELECT COUNT(*) c FROM medication_logs "
                f"WHERE dose_date=? AND status='missed' "
                f"AND resident_id IN ({ph})",
                (today, *resident_ids))["c"],
        }
        doses = query_all(
            f"""
            SELECT ml.id AS log_id, ml.dose_date, ml.status, ml.missed_reason,
                   s.scheduled_time, s.time_slot,
                   r.id AS resident_id, r.name AS resident_name,
                   r.room_number, r.allergies,
                   m.name AS medicine_name, m.dosage, m.stock_quantity
              FROM medication_logs ml
              JOIN schedules s ON s.id = ml.schedule_id
              JOIN residents r ON r.id = ml.resident_id
              JOIN medicines m ON m.id = ml.medicine_id
             WHERE ml.dose_date = ? AND ml.resident_id IN ({ph})
             ORDER BY s.scheduled_time, r.name
            """,
            (today, *resident_ids),
        )
        missed = query_all(
            f"""
            SELECT ml.*, r.name AS resident_name, m.name AS medicine_name
              FROM medication_logs ml
              JOIN residents r ON r.id = ml.resident_id
              JOIN medicines m ON m.id = ml.medicine_id
             WHERE ml.status='missed' AND ml.resident_id IN ({ph})
             ORDER BY ml.dose_date DESC LIMIT 6
            """,
            resident_ids,
        )
    else:
        kpis = dict(assigned=0, today_total=0, pending=0, given=0, missed=0)
        doses, missed = [], []

    dose_status_chart = {
        "labels": [tr("Given"), tr("Missed"), tr("Not yet given")],
        "data": [kpis["given"], kpis["missed"], kpis["pending"]],
    }

    return render_template(
        "dashboard/caregiver.html",
        kpis=kpis, doses=doses, missed=missed, assigned=assigned,
        dose_status_chart=dose_status_chart, today=today,
        slot_labels=SLOT_LABELS, status_colors=STATUS_COLORS,
    )
