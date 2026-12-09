"""The caregiver dashboard (the only dashboard in the app).

Everything is scoped to the residents assigned to the signed-in
caretaker: their conditions, prescriptions, stock, dose times and
today's reminders.
"""

from flask import Blueprint, redirect, render_template, session, url_for

from ..auth import login_required, roles_required
from ..db import query_all, query_one, today_str
from ..helpers import (
    SLOT_LABELS, STATUS_COLORS, STATUS_LABELS, ensure_dose_logs,
    auto_mark_overdue, residents_for_user,
)
from ..translations import fmt_time, tr

dashboard_bp = Blueprint("dashboard", __name__, url_prefix="/dashboard")


@dashboard_bp.route("/")
@login_required
def index():
    """`/dashboard/` just sends people to the caretaker dashboard."""
    return redirect(url_for("dashboard.caregiver_dashboard"))


def _medicines_for(resident_id, prescriptions, schedules):
    """Merge a resident's prescriptions and schedules into one med list.

    Each entry carries the dose, the times it must be given, and how much
    of it is left in the cupboard - the three things a caretaker needs.
    """
    times_by_med = {}
    for s in schedules:
        times_by_med.setdefault(s["medicine_id"], []).append(s)

    meds, used = [], set()
    for p in prescriptions:
        mid = p["medicine_id"]
        slots = times_by_med.get(mid, [])
        meds.append({
            "id": mid,
            "name": p["med_name"],
            "dosage": p["dosage"],
            "instructions": p["instructions"],
            "stock": p["stock_quantity"],
            "reorder": p["reorder_level"],
            "expiry": p["expiry_date"],
            "doctor": p["doctor_name"],
            "times": [s["scheduled_time"] for s in slots],
            "slots": [s["time_slot"] for s in slots],
            "has_rx": True,
        })
        used.add(mid)

    # schedules with no active prescription still need giving
    for mid, slots in times_by_med.items():
        if mid in used:
            continue
        s0 = slots[0]
        meds.append({
            "id": mid,
            "name": s0["med_name"],
            "dosage": s0["dosage"],
            "instructions": "",
            "stock": s0["stock_quantity"],
            "reorder": s0["reorder_level"],
            "expiry": s0["expiry_date"],
            "doctor": "",
            "times": [s["scheduled_time"] for s in slots],
            "slots": [s["time_slot"] for s in slots],
            "has_rx": False,
        })
    return meds


def _stock_phrase(stock):
    """How much is left, in words."""
    if stock <= 0:
        return tr("OUT OF STOCK")
    return tr("{n} left").format(n=stock)


def _join_times(times):
    """08:00 / 08:00 and 18:00 / 08:00, 13:00 and 18:00 (spoken as 12-hour)"""
    if not times:
        return ""
    shown = [fmt_time(t) for t in times]
    if len(shown) == 1:
        return shown[0]
    if len(shown) == 2:
        return f"{shown[0]} {tr('and')} {shown[1]}"
    return ", ".join(shown[:-1]) + f" {tr('and')} {shown[-1]}"


def _med_sentence(m):
    """One medicine as a single spoken sentence."""
    bits = [f"{m['name']}, {m['dosage']}"]
    if m["times"]:
        # "at 8:00 AM" / "सुबह 8:00 बजे" - the wording differs per language
        bits.append(tr("at {time}").format(time=_join_times(m["times"])))
    bits.append(_stock_phrase(m["stock"]))
    return ", ".join(bits) + "."


def _patient_speech(p):
    """Everything on a patient card as one readable paragraph (voice)."""
    bits = [p["name"] + "."]
    if p["diseases"]:
        bits.append(tr("Conditions:") + " " + ", ".join(p["diseases"]) + ".")
    if p["has_allergy"]:
        bits.append(tr("Allergy:") + " " + p["allergies"] + ".")
    if p["meds"]:
        bits.append(tr("Medicines:") + " "
                    + " ".join(_med_sentence(m) for m in p["meds"]))
    else:
        bits.append(tr("No medicine prescribed yet."))
    if p.get("next_time"):
        bits.append(tr("Next dose at") + " " + fmt_time(p["next_time"]) + ".")
    return " ".join(bits)


def _dose_speech(d):
    """One reminder row as a spoken line."""
    when = fmt_time(d["scheduled_time"])
    if d["status"] == "pending":
        return tr("Reminder: give {med} {dose} to {name} at {time}. {stock} left.").format(
            med=d["medicine_name"], dose=d["dosage"],
            name=d["resident_name"], time=when,
            stock=_stock_phrase(d["stock_quantity"]))
    return tr("{name} - {med} at {time}: {status}.").format(
        name=d["resident_name"], med=d["medicine_name"],
        time=when,
        status=tr(STATUS_LABELS.get(d["status"], d["status"])))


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

    kpis = dict(assigned=len(assigned), today_total=0, pending=0,
                given=0, missed=0, low_stock=0, out_of_stock=0)
    patients, doses, missed = [], [], []
    next_dose = None
    reminder_speech = ""

    if resident_ids:
        ph = ",".join("?" * len(resident_ids))

        kpis.update(
            today_total=query_one(
                f"SELECT COUNT(*) c FROM medication_logs "
                f"WHERE dose_date=? AND resident_id IN ({ph})",
                (today, *resident_ids))["c"],
            pending=query_one(
                f"SELECT COUNT(*) c FROM medication_logs "
                f"WHERE dose_date=? AND status='pending' "
                f"AND resident_id IN ({ph})",
                (today, *resident_ids))["c"],
            given=query_one(
                f"SELECT COUNT(*) c FROM medication_logs "
                f"WHERE dose_date=? AND status='given' "
                f"AND resident_id IN ({ph})",
                (today, *resident_ids))["c"],
            missed=query_one(
                f"SELECT COUNT(*) c FROM medication_logs "
                f"WHERE dose_date=? AND status='missed' "
                f"AND resident_id IN ({ph})",
                (today, *resident_ids))["c"],
        )

        # ---- prescriptions (who prescribed what) -----------------------
        prescriptions = query_all(
            f"""
            SELECT p.resident_id, p.medicine_id, p.dosage, p.instructions,
                   p.start_date, p.end_date,
                   m.name AS med_name, m.stock_quantity, m.reorder_level,
                   m.expiry_date,
                   u.full_name AS doctor_name
              FROM prescriptions p
              JOIN medicines m ON m.id = p.medicine_id
              JOIN users u ON u.id = p.doctor_id
             WHERE p.resident_id IN ({ph})
               AND date('now') BETWEEN date(p.start_date)
                                    AND date(p.end_date)
             ORDER BY m.name
            """,
            resident_ids,
        )

        # ---- active schedules (what time each dose is due) ------------
        schedules = query_all(
            f"""
            SELECT s.resident_id, s.medicine_id, s.time_slot,
                   s.scheduled_time,
                   m.name AS med_name, m.dosage, m.stock_quantity,
                   m.reorder_level, m.expiry_date
              FROM schedules s
              JOIN medicines m ON m.id = s.medicine_id
             WHERE s.resident_id IN ({ph}) AND s.is_active = 1
             ORDER BY s.scheduled_time
            """,
            resident_ids,
        )

        # ---- today's doses (the reminder list) ------------------------
        doses = query_all(
            f"""
            SELECT ml.id AS log_id, ml.status, ml.missed_reason,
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
            SELECT ml.dose_date, ml.missed_reason,
                   r.name AS resident_name, m.name AS medicine_name
              FROM medication_logs ml
              JOIN residents r ON r.id = ml.resident_id
              JOIN medicines m ON m.id = ml.medicine_id
             WHERE ml.status='missed' AND ml.resident_id IN ({ph})
             ORDER BY ml.dose_date DESC, ml.id DESC LIMIT 6
            """,
            resident_ids,
        )

        # ---- group everything per resident ----------------------------
        # every reminder row knows how it should read out loud
        for d in doses:
            d["speak"] = _dose_speech(d)
        reminder_speech = " ".join(d["speak"] for d in doses)

        rx_by, sch_by, dose_by = {}, {}, {}
        for r in prescriptions:
            rx_by.setdefault(r["resident_id"], []).append(r)
        for s in schedules:
            sch_by.setdefault(s["resident_id"], []).append(s)
        for d in doses:
            dose_by.setdefault(d["resident_id"], []).append(d)

        for p in assigned:
            rid = p["id"]
            todays = dose_by.get(rid, [])
            p["meds"] = _medicines_for(
                rid, rx_by.get(rid, []), sch_by.get(rid, []))
            p["doctors"] = sorted(
                {m["doctor"] for m in p["meds"] if m["doctor"]})
            parts = [
                part.strip()
                for part in (p["medical_info"] or "").replace(";", ",").split(",")
                if part.strip()
            ]
            # The first clause is the condition itself; anything after it is
            # background notes ("pacemaker fitted 2019. Low sodium diet.").
            p["diseases"] = parts[:1]
            p["notes"] = " ".join(parts[1:])
            p["todays"] = todays
            p["pending_today"] = sum(
                1 for d in todays if d["status"] == "pending")
            p["given_today"] = sum(
                1 for d in todays if d["status"] == "given")
            p["next_time"] = next(
                (d["scheduled_time"] for d in todays
                 if d["status"] == "pending"), None)
            p["has_allergy"] = bool(
                p["allergies"]) and p["allergies"] != "None known"
            p["speak"] = _patient_speech(p)
            patients.append(p)

        next_dose = next(
            (d for d in doses if d["status"] == "pending"), None)

        # ---- stock running low among their patients -------------------
        med_ids = sorted({m["id"] for p in patients for m in p["meds"]})
        if med_ids:
            mph = ",".join("?" * len(med_ids))
            low = query_all(
                f"SELECT id, name, stock_quantity, reorder_level "
                f"FROM medicines WHERE stock_quantity <= reorder_level "
                f"AND id IN ({mph}) ORDER BY stock_quantity",
                med_ids,
            )
            kpis["low_stock"] = len(low)
            kpis["out_of_stock"] = sum(
                1 for m in low if m["stock_quantity"] <= 0)

    dose_status_chart = {
        "labels": [tr("Given"), tr("Missed"), tr("Not yet given")],
        "data": [kpis["given"], kpis["missed"], kpis["pending"]],
    }

    return render_template(
        "dashboard/caregiver.html",
        kpis=kpis, patients=patients, doses=doses, missed=missed,
        next_dose=next_dose, dose_status_chart=dose_status_chart,
        reminder_speech=reminder_speech,
        today=today, slot_labels=SLOT_LABELS, status_colors=STATUS_COLORS,
    )
