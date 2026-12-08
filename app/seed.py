"""Create sample data so the application can be demonstrated right away.

The script is idempotent: it only runs when the users table is empty.
"""

import sqlite3
from datetime import date, datetime, timedelta

from werkzeug.security import generate_password_hash

from .db import get_db, query_one
from .helpers import SLOT_TIMES

TODAY = date.today()


def d(offset=0):
    """Date string offset from today (YYYY-MM-DD)."""
    return (TODAY + timedelta(days=offset)).strftime("%Y-%m-%d")


def seed_if_empty():
    """Fill the database with demo data if it has never been populated."""
    conn = get_db()
    try:
        if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] > 0:
            return False  # already seeded
        try:
            _seed(conn)
            conn.commit()
        except sqlite3.IntegrityError:
            # Another process (e.g. reset_demo.py) seeded the database
            # while we were working on it.  Its data is already committed,
            # so simply discard our partial work and carry on.
            conn.rollback()
            return False
        print("[seed] Sample data created.")
        return True
    finally:
        conn.close()


def _seed(conn):
    c = conn.cursor()
    pw = lambda p: generate_password_hash(p)  # noqa: E731

    # ------------------------------------------------------------ users
    users = [
        ("admin", pw("admin123"), "Alice Morgan", "admin", "9000000001"),
        ("doctor", pw("doctor123"), "Dr. Robert Hayes", "doctor", "9000000002"),
        ("caregiver", pw("caregiver123"), "Mary Caregiver", "caregiver",
         "9000000003"),
        ("caregiver2", pw("caregiver123"), "John Caregiver", "caregiver",
         "9000000004"),
    ]
    c.executemany(
        "INSERT INTO users (username, password_hash, full_name, role, phone) "
        "VALUES (?, ?, ?, ?, ?)",
        users,
    )

    # --------------------------------------------------------- residents
    residents = [
        ("Margaret Thompson", 82, "Female", "A-101",
         "Type 2 diabetes, mild hypertension. Blood sugar checked daily.",
         "Penicillin, sulfa drugs", "David Thompson", "9110001100"),
        ("Harold Wilson", 78, "Male", "A-102",
         "Chronic heart failure, pacemaker fitted 2019. Low sodium diet.",
         "None known", "Susan Wilson", "9110002200"),
        ("Evelyn Carter", 85, "Female", "A-103",
         "Osteoporosis, uses a walking frame. Frequent joint pain.",
         "Aspirin (gastric bleeding)", "Michael Carter", "9110003300"),
        ("George Anderson", 90, "Male", "B-201",
         "Early-stage dementia, needs reminders to eat and drink.",
         "Codeine", "Lucy Anderson", "9110004400"),
        ("Doris Mitchell", 80, "Female", "B-202",
         "Hypothyroidism, arthritis in both knees.",
         "None known", "Paul Mitchell", "9110005500"),
        ("Walter Scott", 87, "Male", "B-203",
         "COPD, uses an inhaler. Occasional chest infections.",
         "Erythromycin", "Anna Scott", "9110006600"),
    ]
    c.executemany(
        "INSERT INTO residents (name, age, gender, room_number, medical_info, "
        "allergies, emergency_contact_name, emergency_contact_phone) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        residents,
    )

    # --------------------------------------------------------- medicines
    medicines = [
        ("Metformin", "Tablet", "500 mg", "Twice daily",
         d(-60), d(60), 240, d(180), 40),
        ("Amlodipine", "Tablet", "5 mg", "Once daily",
         d(-45), d(45), 18, d(120), 20),          # low stock
        ("Atorvastatin", "Tablet", "20 mg", "Once daily",
         d(-30), d(90), 150, d(200), 30),
        ("Paracetamol", "Tablet", "500 mg", "As needed",
         d(-90), d(30), 6, d(-5), 25),            # low stock + expired
        ("Levothyroxine", "Tablet", "50 mcg", "Once daily",
         d(-120), d(60), 300, d(240), 50),
        ("Salbutamol Inhaler", "Inhaler", "100 mcg", "As needed",
         d(-20), d(100), 45, d(90), 10),
        ("Aspirin", "Tablet", "75 mg", "Once daily",
         d(-150), d(30), 90, d(400), 25),
        ("Omeprazole", "Capsule", "20 mg", "Once daily",
         d(-15), d(75), 12, d(150), 20),           # low stock
        ("Calcium + Vitamin D", "Tablet", "600 mg", "Once daily",
         d(-90), d(90), 210, d(300), 40),
        ("Codeine Phosphate", "Tablet", "30 mg", "Twice daily",
         d(-10), d(20), 60, d(60), 15),
    ]
    c.executemany(
        "INSERT INTO medicines (name, type, dosage, frequency, start_date, "
        "end_date, stock_quantity, expiry_date, reorder_level) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        medicines,
    )

    med = {name: mid for mid, name in c.execute(
        "SELECT id, name FROM medicines").fetchall()}
    res = {name: rid for rid, name in c.execute(
        "SELECT id, name FROM residents").fetchall()}
    doc_id = c.execute(
        "SELECT id FROM users WHERE role='doctor'").fetchone()[0]
    cg1 = c.execute(
        "SELECT id FROM users WHERE username='caregiver'").fetchone()[0]
    cg2 = c.execute(
        "SELECT id FROM users WHERE username='caregiver2'").fetchone()[0]

    # ---------------------------------------------------- prescriptions
    prescriptions = [
        (res["Margaret Thompson"], med["Metformin"], doc_id,
         "500 mg twice daily with meals", "Take after food to avoid nausea.",
         d(-60), d(60)),
        (res["Margaret Thompson"], med["Amlodipine"], doc_id,
         "5 mg once daily", "Monitor blood pressure weekly.", d(-45), d(45)),
        (res["Harold Wilson"], med["Atorvastatin"], doc_id,
         "20 mg at bedtime", "Report any muscle pain.", d(-30), d(90)),
        (res["Harold Wilson"], med["Aspirin"], doc_id,
         "75 mg once daily", "Take with food.", d(-150), d(30)),
        (res["Evelyn Carter"], med["Paracetamol"], doc_id,
         "500 mg up to 4 times daily", "Only for pain relief.", d(-90), d(30)),
        (res["Evelyn Carter"], med["Calcium + Vitamin D"], doc_id,
         "600 mg once daily", "Supports bone strength.", d(-90), d(90)),
        (res["George Anderson"], med["Levothyroxine"], doc_id,
         "50 mcg once daily empty stomach", "Take 30 min before breakfast.",
         d(-120), d(60)),
        (res["George Anderson"], med["Omeprazole"], doc_id,
         "20 mg once daily", "Before breakfast.", d(-15), d(75)),
        (res["Doris Mitchell"], med["Levothyroxine"], doc_id,
         "50 mcg once daily", "Consistent timing important.", d(-120), d(60)),
        (res["Doris Mitchell"], med["Paracetamol"], doc_id,
         "500 mg as needed", "Max 4g per day.", d(-90), d(30)),
        (res["Walter Scott"], med["Salbutamol Inhaler"], doc_id,
         "1-2 puffs when breathless", "Carry inhaler at all times.",
         d(-20), d(100)),
        (res["Walter Scott"], med["Omeprazole"], doc_id,
         "20 mg once daily", "Before breakfast.", d(-15), d(75)),
        (res["Margaret Thompson"], med["Codeine Phosphate"], doc_id,
         "30 mg twice daily", "Short course for back pain.", d(-10), d(20)),
        (res["Harold Wilson"], med["Amlodipine"], doc_id,
         "5 mg once daily", "Watch for ankle swelling.", d(-45), d(45)),
        (res["Doris Mitchell"], med["Aspirin"], doc_id,
         "75 mg once daily", "Cardiac protection.", d(-150), d(30)),
    ]
    c.executemany(
        "INSERT INTO prescriptions (resident_id, medicine_id, doctor_id, "
        "dosage, instructions, start_date, end_date) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        prescriptions,
    )

    # --------------------------------------------------------- schedules
    # (resident, medicine, slot)
    schedule_defs = [
        (res["Margaret Thompson"], med["Metformin"], "morning"),
        (res["Margaret Thompson"], med["Metformin"], "evening"),
        (res["Margaret Thompson"], med["Amlodipine"], "morning"),
        (res["Margaret Thompson"], med["Codeine Phosphate"], "night"),
        (res["Harold Wilson"], med["Atorvastatin"], "night"),
        (res["Harold Wilson"], med["Aspirin"], "morning"),
        (res["Harold Wilson"], med["Amlodipine"], "morning"),
        (res["Evelyn Carter"], med["Paracetamol"], "morning"),
        (res["Evelyn Carter"], med["Paracetamol"], "afternoon"),
        (res["Evelyn Carter"], med["Paracetamol"], "evening"),
        (res["Evelyn Carter"], med["Calcium + Vitamin D"], "morning"),
        (res["George Anderson"], med["Levothyroxine"], "morning"),
        (res["George Anderson"], med["Omeprazole"], "morning"),
        (res["Doris Mitchell"], med["Levothyroxine"], "morning"),
        (res["Doris Mitchell"], med["Paracetamol"], "afternoon"),
        (res["Doris Mitchell"], med["Aspirin"], "morning"),
        (res["Walter Scott"], med["Salbutamol Inhaler"], "morning"),
        (res["Walter Scott"], med["Salbutamol Inhaler"], "night"),
        (res["Walter Scott"], med["Omeprazole"], "morning"),
    ]
    for rid, mid, slot in schedule_defs:
        c.execute(
            "INSERT INTO schedules (resident_id, medicine_id, time_slot, "
            "scheduled_time, start_date, end_date) VALUES (?, ?, ?, ?, ?, ?)",
            (rid, mid, slot, SLOT_TIMES[slot], d(-30), d(60)),
        )

    # ------------------------------------- caregiver assignments
    caregivers = [
        (cg1, res["Margaret Thompson"]),
        (cg1, res["Harold Wilson"]),
        (cg1, res["Evelyn Carter"]),
        (cg2, res["George Anderson"]),
        (cg2, res["Doris Mitchell"]),
        (cg2, res["Walter Scott"]),
    ]
    c.executemany(
        "INSERT INTO caregiver_assignments (caregiver_id, resident_id) "
        "VALUES (?, ?)",
        caregivers,
    )

    # ------------------------------------- history: medication logs
    # Create pending rows for the last 14 days then mark most as given.
    schedules = c.execute(
        "SELECT id, resident_id, medicine_id, scheduled_time FROM schedules"
    ).fetchall()

    caregivers_for_resident = {}
    for cid, rid in caregivers:
        caregivers_for_resident.setdefault(rid, cid)

    import random
    random.seed(42)

    for back in range(14, 0, -1):
        day = d(-back)
        for sid, rid, mid, stime in schedules:
            c.execute(
                "INSERT OR IGNORE INTO medication_logs "
                "(schedule_id, resident_id, medicine_id, dose_date, status) "
                "VALUES (?, ?, ?, ?, 'pending')",
                (sid, rid, mid, day),
            )
            # ~80% given, ~15% missed, rest pending (already handled)
            r = random.random()
            if r < 0.82:
                cg = caregivers_for_resident.get(rid, cg1)
                c.execute(
                    "UPDATE medication_logs SET status='given', "
                    "administered_by=?, logged_at=? "
                    "WHERE schedule_id=? AND dose_date=?",
                    (cg, f"{day} {stime}:00", sid, day),
                )
            elif r < 0.95:
                reason = random.choice([
                    "Resident refused medication",
                    "Resident was asleep",
                    "Nausea reported, doctor informed",
                    "Dose overlooked during rounds",
                    "Resident at hospital visit",
                ])
                c.execute(
                    "UPDATE medication_logs SET status='missed', "
                    "missed_reason=?, logged_at=? "
                    "WHERE schedule_id=? AND dose_date=?",
                    (reason, f"{day} {stime}:00", sid, day),
                )

    # Today's doses: mark the ones already past as given / missed
    today = TODAY.strftime("%Y-%m-%d")
    rows = c.execute(
        """SELECT ml.id, ml.schedule_id, ml.resident_id, ml.medicine_id,
                  s.scheduled_time
             FROM medication_logs ml
             JOIN schedules s ON s.id = ml.schedule_id
            WHERE ml.dose_date=?""",
        (today,),
    ).fetchall()
    if not rows:
        for sid, rid, mid, stime in schedules:
            c.execute(
                "INSERT OR IGNORE INTO medication_logs "
                "(schedule_id, resident_id, medicine_id, dose_date, status) "
                "VALUES (?, ?, ?, ?, 'pending')",
                (sid, rid, mid, today),
            )
        rows = c.execute(
            """SELECT ml.id, ml.schedule_id, ml.resident_id,
                      ml.medicine_id, s.scheduled_time
                 FROM medication_logs ml
                 JOIN schedules s ON s.id = ml.schedule_id
                WHERE ml.dose_date=?""",
            (today,),
        ).fetchall()

    current_hour = datetime.now().hour
    for lid, sid, rid, mid, stime in rows:
        hour = int(stime[:2])
        if hour < current_hour - 1:
            # already past -> mostly given, a couple missed
            if random.random() < 0.88:
                cg = caregivers_for_resident.get(rid, cg1)
                c.execute(
                    "UPDATE medication_logs SET status='given', "
                    "administered_by=?, logged_at=? WHERE id=?",
                    (cg, f"{today} {stime}:00", lid),
                )
            else:
                c.execute(
                    "UPDATE medication_logs SET status='missed', "
                    "missed_reason='Resident refused medication', "
                    "logged_at=? WHERE id=?",
                    (f"{today} {stime}:00", lid),
                )
        # future hours stay 'pending' -> shows up in reminders

    # ------------------------------------ inventory transaction history
    txs = [
        (med["Amlodipine"], -30, "Monthly dispensing", cg1),
        (med["Paracetamol"], -40, "Weekly dispensing", cg2),
        (med["Metformin"], -60, "Bi-weekly dispensing", cg1),
        (med["Omeprazole"], -12, "Low stock noticed, reordered", cg2),
        (med["Atorvastatin"], +100, "Supplier delivery received", doc_id),
        (med["Levothyroxine"], +200, "Supplier delivery received", doc_id),
        (med["Salbutamol Inhaler"], -5, "Doses administered", cg2),
    ]
    c.executemany(
        "INSERT INTO inventory_transactions (medicine_id, change, reason, "
        "changed_by) VALUES (?, ?, ?, ?)",
        txs,
    )
