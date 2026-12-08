"""Reports: daily, weekly, resident-wise, missed doses and stock."""

import csv
import io
from datetime import date, timedelta

from flask import (
    Blueprint, Response, flash, redirect, render_template, request, url_for,
)

from ..auth import current_role, current_user_id, login_required, roles_required
from ..db import query_all, query_one, today_str
from ..helpers import residents_for_user

reports_bp = Blueprint("reports", __name__, url_prefix="/reports")


def _allowed_resident_ids():
    return [r["id"] for r in residents_for_user(current_role(),
                                                current_user_id())]


def _csv_response(filename, header, rows):
    """Build a CSV download response."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(header)
    writer.writerows(rows)
    data = buf.getvalue().encode("utf-8-sig")  # BOM helps Excel
    return Response(
        data,
        mimetype="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@reports_bp.route("/")
@login_required
@roles_required("admin", "doctor")
def index():
    today = today_str()
    week_start = (date.today() - timedelta(days=6)).isoformat()

    summary = {
        "today_total": query_one(
            "SELECT COUNT(*) c FROM medication_logs WHERE dose_date=?",
            (today,))["c"],
        "today_given": query_one(
            "SELECT COUNT(*) c FROM medication_logs "
            "WHERE dose_date=? AND status='given'", (today,))["c"],
        "today_missed": query_one(
            "SELECT COUNT(*) c FROM medication_logs "
            "WHERE dose_date=? AND status='missed'", (today,))["c"],
        "week_missed": query_one(
            "SELECT COUNT(*) c FROM medication_logs "
            "WHERE dose_date >= ? AND status='missed'", (week_start,))["c"],
        "week_given": query_one(
            "SELECT COUNT(*) c FROM medication_logs "
            "WHERE dose_date >= ? AND status='given'", (week_start,))["c"],
        "low_stock": query_one(
            "SELECT COUNT(*) c FROM medicines "
            "WHERE stock_quantity <= reorder_level")["c"],
        "expired": query_one(
            "SELECT COUNT(*) c FROM medicines WHERE expiry_date < ?",
            (today,))["c"],
    }
    return render_template("reports/index.html", summary=summary,
                           today=today, week_start=week_start)


def _dose_rows(date_from, date_to, resident_id=None, status=None,
               only_allowed=True):
    allowed = _allowed_resident_ids()
    # Column aliases matter: sqlite would otherwise produce two columns
    # both called "name" and one would overwrite the other.
    sql = """
        SELECT ml.dose_date, s.scheduled_time, s.time_slot,
               r.name AS resident_name, r.room_number,
               m.name AS medicine_name, m.dosage, ml.status,
               ml.missed_reason, u.full_name AS caregiver_name,
               ml.logged_at
          FROM medication_logs ml
          JOIN schedules s ON s.id = ml.schedule_id
          JOIN residents r ON r.id = ml.resident_id
          JOIN medicines m ON m.id = ml.medicine_id
          LEFT JOIN users u ON u.id = ml.administered_by
         WHERE ml.dose_date BETWEEN ? AND ?
    """
    params = [date_from, date_to]
    if only_allowed:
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
    sql += " ORDER BY ml.dose_date DESC, s.scheduled_time, r.name"
    return query_all(sql, tuple(params))


DOSE_HEADER = ["Date", "Time", "Slot", "Resident", "Room", "Medicine",
               "Dosage", "Status", "Reason", "Caregiver", "Recorded at"]


def _dose_values(rows):
    return [
        [r["dose_date"], r["scheduled_time"], r["time_slot"],
         r["resident_name"], r["room_number"], r["medicine_name"],
         r["dosage"], r["status"], r["missed_reason"] or "",
         r["caregiver_name"] or "", r["logged_at"] or ""]
        for r in rows
    ]


# ------------------------------------------------------------ daily report
@reports_bp.route("/daily")
@login_required
@roles_required("admin", "doctor")
def daily():
    day = request.args.get("date") or today_str()
    resident_id = request.args.get("resident_id", type=int)
    rows = _dose_rows(day, day, resident_id)

    if request.args.get("export") == "csv":
        return _csv_response(
            f"daily-report-{day}.csv", DOSE_HEADER, _dose_values(rows))

    stats = {
        "total": len(rows),
        "given": sum(1 for r in rows if r["status"] == "given"),
        "missed": sum(1 for r in rows if r["status"] == "missed"),
        "pending": sum(1 for r in rows if r["status"] == "pending"),
    }
    return render_template(
        "reports/daily.html", rows=rows, day=day, stats=stats,
        residents=query_all("SELECT id, name FROM residents ORDER BY name"),
        resident_id=resident_id)


# ----------------------------------------------------------- weekly report
@reports_bp.route("/weekly")
@login_required
@roles_required("admin", "doctor")
def weekly():
    end = request.args.get("end") or today_str()
    end_d = date.fromisoformat(end)
    start_d = end_d - timedelta(days=6)
    start = start_d.isoformat()
    resident_id = request.args.get("resident_id", type=int)
    rows = _dose_rows(start, end, resident_id)

    if request.args.get("export") == "csv":
        return _csv_response(
            f"weekly-report-{start}-to-{end}.csv", DOSE_HEADER,
            _dose_values(rows))

    # per-day breakdown for the chart
    by_day = {}
    for r in rows:
        d = r["dose_date"]
        by_day.setdefault(d, {"given": 0, "missed": 0, "pending": 0})
        by_day[d][r["status"]] += 1
    ordered = [(d, by_day[d]) for d in sorted(by_day)]
    chart = {
        "labels": [d[5:] for d, _ in ordered],
        "given": [v["given"] for _, v in ordered],
        "missed": [v["missed"] for _, v in ordered],
        "pending": [v["pending"] for _, v in ordered],
    }
    stats = {
        "total": len(rows),
        "given": sum(1 for r in rows if r["status"] == "given"),
        "missed": sum(1 for r in rows if r["status"] == "missed"),
        "pending": sum(1 for r in rows if r["status"] == "pending"),
    }
    return render_template(
        "reports/weekly.html", rows=rows[:200], start=start, end=end,
        stats=stats, chart=chart,
        residents=query_all("SELECT id, name FROM residents ORDER BY name"),
        resident_id=resident_id)


# -------------------------------------------------------- resident report
@reports_bp.route("/resident")
@login_required
@roles_required("admin", "doctor")
def resident():
    resident_id = request.args.get("resident_id", type=int)
    date_from = request.args.get("date_from", "")
    date_to = request.args.get("date_to", "")

    if not resident_id:
        return render_template(
            "reports/resident.html", resident=None, rows=[],
            residents=query_all(
                "SELECT id, name FROM residents ORDER BY name"),
            date_from=date_from, date_to=date_to)

    res = query_one("SELECT * FROM residents WHERE id=?", (resident_id,))
    if not res:
        flash("Resident not found.", "error")
        return redirect(url_for("reports.resident"))

    if not date_to:
        date_to = today_str()
    if not date_from:
        date_from = (date.today() - timedelta(days=30)).isoformat()

    rows = _dose_rows(date_from, date_to, resident_id)

    if request.args.get("export") == "csv":
        return _csv_response(
            f"resident-{res['name'].replace(' ', '-')}-report.csv",
            DOSE_HEADER, _dose_values(rows))

    prescriptions = query_all(
        """
        SELECT p.*, m.name AS medicine_name, m.type,
               u.full_name AS doctor_name
          FROM prescriptions p
          JOIN medicines m ON m.id = p.medicine_id
          JOIN users u ON u.id = p.doctor_id
         WHERE p.resident_id=? ORDER BY p.start_date DESC
        """,
        (resident_id,),
    )
    stats = {
        "total": len(rows),
        "given": sum(1 for r in rows if r["status"] == "given"),
        "missed": sum(1 for r in rows if r["status"] == "missed"),
        "pending": sum(1 for r in rows if r["status"] == "pending"),
        "adherence": round(
            100 * sum(1 for r in rows if r["status"] == "given")
            / len(rows), 1) if rows else 0,
    }
    return render_template(
        "reports/resident.html", resident=res, rows=rows, stats=stats,
        prescriptions=prescriptions,
        residents=query_all("SELECT id, name FROM residents ORDER BY name"),
        date_from=date_from, date_to=date_to, resident_id=resident_id)


# ------------------------------------------------------- missed-dose report
@reports_bp.route("/missed")
@login_required
@roles_required("admin", "doctor")
def missed():
    date_from = request.args.get("date_from") or (
        date.today() - timedelta(days=30)).isoformat()
    date_to = request.args.get("date_to") or today_str()
    resident_id = request.args.get("resident_id", type=int)

    rows = _dose_rows(date_from, date_to, resident_id, status="missed")

    if request.args.get("export") == "csv":
        return _csv_response(
            f"missed-dose-report-{date_from}-to-{date_to}.csv",
            DOSE_HEADER, _dose_values(rows))

    # group by reason for a small chart
    reasons = {}
    for r in rows:
        key = r["missed_reason"] or "No reason recorded"
        reasons[key] = reasons.get(key, 0) + 1
    chart = {
        "labels": sorted(reasons, key=reasons.get, reverse=True)[:8],
        "data": sorted(reasons.values(), reverse=True)[:8],
    }
    return render_template(
        "reports/missed.html", rows=rows, date_from=date_from,
        date_to=date_to, chart=chart,
        residents=query_all("SELECT id, name FROM residents ORDER BY name"),
        resident_id=resident_id)


# ----------------------------------------------------------- stock report
@reports_bp.route("/stock")
@login_required
@roles_required("admin", "doctor")
def stock():
    today = today_str()
    filter_ = request.args.get("filter", "all")
    rows = query_all("SELECT * FROM medicines ORDER BY name")

    out = []
    for m in rows:
        m["is_low"] = m["stock_quantity"] <= m["reorder_level"]
        m["is_expired"] = m["expiry_date"] < today
        if filter_ == "low" and not m["is_low"]:
            continue
        if filter_ == "expired" and not m["is_expired"]:
            continue
        if filter_ == "ok" and (m["is_low"] or m["is_expired"]):
            continue
        out.append(m)

    if request.args.get("export") == "csv":
        data = [[m["name"], m["type"], m["dosage"], m["stock_quantity"],
                 m["reorder_level"], m["expiry_date"],
                 "LOW" if m["is_low"] else "",
                 "EXPIRED" if m["is_expired"] else ""]
                for m in out]
        return _csv_response(
            "stock-report.csv",
            ["Medicine", "Type", "Dosage", "Stock", "Re-order level",
             "Expiry", "Low stock", "Expired"], data)

    stats = {
        "total": len(out),
        "units": sum(m["stock_quantity"] for m in out),
        "low": sum(1 for m in out if m["is_low"]),
        "expired": sum(1 for m in out if m["is_expired"]),
    }
    return render_template(
        "reports/stock.html", rows=out, stats=stats, filter=filter_,
        today=today)
