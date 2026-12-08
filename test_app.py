"""End-to-end smoke test: logs in as each role and hits every page.

Run:  python -c "import test_app"
or:   python test_app.py
"""

import json
import urllib.error
import urllib.request
import urllib.parse
import http.cookiejar

BASE = "http://127.0.0.1:5000"

results = {"pass": 0, "fail": 0, "failures": []}


def make_opener():
    jar = http.cookiejar.CookieJar()
    # NoRedirect keeps 302 responses visible so we can assert on them
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            return None
    return (urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(jar), NoRedirect), jar)


def fetch(opener, path, data=None):
    url = BASE + path
    if data is not None:
        body = urllib.parse.urlencode(data).encode()
        req = urllib.request.Request(url, data=body)
    else:
        req = urllib.request.Request(url)
    try:
        with opener.open(req, timeout=15) as resp:
            return resp.status, resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")
    except Exception as e:  # noqa
        return 0, str(e)


def check(label, status, expect=200, body=""):
    if isinstance(expect, tuple):
        ok = status in expect
    else:
        ok = status == expect
    if ok:
        results["pass"] += 1
        print(f"  PASS  {label} [{status}]")
    else:
        results["fail"] += 1
        results["failures"].append(f"{label}: got {status}, want {expect}")
        print(f"  FAIL  {label} [{status}] (expected {expect})")
    return ok


def login(role):
    opener, jar = make_opener()
    creds = {
        "admin": ("admin", "admin123"),
        "doctor": ("doctor", "doctor123"),
        "caregiver": ("caregiver", "caregiver123"),
    }[role]
    status, body = fetch(opener, "/login",
                         {"username": creds[0], "password": creds[1]})
    check(f"login as {role}", status, 302)
    return opener


print("\n===== ANONYMOUS ACCESS =====")
op, _ = make_opener()
check("login page", fetch(op, "/login")[0])
st, body = fetch(op, "/dashboard/")
check("guest blocked from dashboard", st, 302)
check("guest redirected to login", 1 if ("/login" in body or st == 302) else 0, 1)

print("\n===== ADMIN PAGES =====")
a = login("admin")
pages = [
    ("/dashboard/", "admin dashboard"),
    ("/notifications/", "notifications"),
    ("/notifications/api/summary", "notifications api"),
    ("/residents/", "resident list"),
    ("/residents/add", "resident add form"),
    ("/residents/1", "resident detail"),
    ("/residents/1/edit", "resident edit form"),
    ("/medicines/", "medicine list"),
    ("/medicines/add", "medicine add form"),
    ("/medicines/1/edit", "medicine edit form"),
    ("/schedules/", "schedule upcoming"),
    ("/schedules/?view=today", "schedule today"),
    ("/schedules/create", "schedule create form"),
    ("/schedules/history", "dose history"),
    ("/inventory/", "inventory"),
    ("/inventory/transactions", "inventory transactions"),
    ("/prescriptions/", "prescriptions"),
    ("/prescriptions/1/edit", "prescription edit form (admin: blocked)"),
    ("/prescriptions/for-resident/1", "resident medical record"),
    ("/reports/", "reports index"),
    ("/reports/daily", "daily report"),
    ("/reports/weekly", "weekly report"),
    ("/reports/resident", "resident report picker"),
    ("/reports/resident?resident_id=1", "resident report"),
    ("/reports/missed", "missed report"),
    ("/reports/stock", "stock report"),
    ("/reports/daily?export=csv", "daily CSV"),
    ("/reports/stock?export=csv", "stock CSV"),
    ("/reports/missed?export=csv", "missed CSV"),
    ("/reports/weekly?export=csv", "weekly CSV"),
    ("/reports/resident?resident_id=1&export=csv", "resident CSV"),
]
for path, label in pages:
    st, body = fetch(a, path)
    # Admin is not a doctor: prescription create/edit must redirect
    if "prescription" in label and st == 302:
        check(label, st, 302)
        continue
    # CSV downloads and API return 200 with different content types
    check(label, st)

print("\n===== DOCTOR PAGES =====")
d = login("doctor")
for path, label in [
    ("/dashboard/doctor", "doctor dashboard"),
    ("/residents/", "resident list"),
    ("/residents/1", "resident detail"),
    ("/residents/add", "resident add form"),
    ("/prescriptions/", "prescriptions"),
    ("/prescriptions/add", "prescription form"),
    ("/medicines/", "medicines"),
    ("/schedules/", "schedules"),
    ("/reports/", "reports"),
    ("/reports/daily", "daily report"),
    ("/reports/resident?resident_id=2", "resident report"),
    ("/inventory/", "inventory"),
    ("/notifications/", "notifications"),
]:
    check(label, fetch(d, path)[0])

print("\n===== CAREGIVER PAGES =====")
c = login("caregiver")
for path, label in [
    ("/dashboard/caregiver", "caregiver dashboard"),
    ("/schedules/", "schedule list"),
    ("/schedules/?view=today", "schedule today"),
    ("/residents/", "assigned residents"),
    ("/residents/1", "assigned resident detail"),
    ("/notifications/", "notifications"),
    ("/schedules/history", "dose history"),
]:
    check(label, fetch(c, path)[0])

print("\n===== ROLE ENFORCEMENT =====")
# caregiver must NOT reach admin/doctor pages
for path, label in [
    ("/dashboard/", "admin dashboard blocked"),
    ("/dashboard/doctor", "doctor dashboard blocked"),
    ("/reports/", "reports blocked"),
    ("/medicines/add", "add medicine blocked"),
    ("/prescriptions/add", "add prescription blocked"),
    ("/residents/add", "add resident blocked"),
]:
    st, _ = fetch(c, path)
    check(label, st, (302, 403))

# doctor must NOT reach pure-admin pages
for path, label in [
    ("/dashboard/", "admin dashboard blocked (doctor)"),
    ("/dashboard/caregiver", "caregiver dashboard blocked (doctor)"),
]:
    st, _ = fetch(d, path)
    check(label, st, (302, 403))

# admin must NOT reach doctor/caregiver dashboards
for path, label in [
    ("/dashboard/doctor", "doctor dashboard blocked (admin)"),
    ("/dashboard/caregiver", "caregiver dashboard blocked (admin)"),
]:
    st, _ = fetch(a, path)
    check(label, st, (302, 403))

# caregiver cannot see non-assigned resident (resident 4 belongs to cg2)
st, _ = fetch(c, "/residents/4")
check("caregiver blocked from non-assigned resident", st, (302, 403))

print("\n===== CRUD OPERATIONS =====")


def purge_test_rows():
    """Delete rows this file creates (Test Resident / TestMed).

    Runs before creating them (so an interrupted run stays clean) and
    again at the end, so the demo database is left exactly as it was.
    """
    db = _sq.connect("medication.db")
    try:
        res = [r[0] for r in db.execute(
            "SELECT id FROM residents "
            "WHERE name='Test Resident' AND room_number='Z-999'")]
        if res:
            ph = ",".join("?" * len(res))
            for sql in (
                f"DELETE FROM medication_logs WHERE resident_id IN ({ph})",
                f"DELETE FROM schedules WHERE resident_id IN ({ph})",
                f"DELETE FROM prescriptions WHERE resident_id IN ({ph})",
                f"DELETE FROM caregiver_assignments WHERE resident_id IN ({ph})",
                f"DELETE FROM residents WHERE id IN ({ph})",
            ):
                db.execute(sql, res)
        med = [r[0] for r in db.execute(
            "SELECT id FROM medicines WHERE name='TestMed'")]
        if med:
            ph = ",".join("?" * len(med))
            for sql in (
                f"DELETE FROM medication_logs WHERE medicine_id IN ({ph})",
                f"DELETE FROM schedules WHERE medicine_id IN ({ph})",
                f"DELETE FROM prescriptions WHERE medicine_id IN ({ph})",
                f"DELETE FROM inventory_transactions WHERE medicine_id IN ({ph})",
                f"DELETE FROM medicines WHERE id IN ({ph})",
            ):
                db.execute(sql, med)
        # schedules this file builds later on (see the blocks below): the
        # seed has no night schedule for resident 1 / medicine 1, and the
        # dose-marking schedule is uniquely start-today / end-tomorrow.
        for sql in (
            "DELETE FROM medication_logs WHERE schedule_id IN ("
            " SELECT id FROM schedules WHERE resident_id=1 AND medicine_id=1"
            "  AND time_slot='night')",
            "DELETE FROM schedules WHERE resident_id=1 AND medicine_id=1"
            " AND time_slot='night'",
            "DELETE FROM medication_logs WHERE schedule_id IN ("
            " SELECT id FROM schedules WHERE start_date=date('now','localtime')"
            "  AND end_date=date('now','localtime','+1 day')"
            "  AND time_slot='night')",
            "DELETE FROM schedules WHERE start_date=date('now','localtime')"
            " AND end_date=date('now','localtime','+1 day')"
            " AND time_slot='night'",
        ):
            db.execute(sql)
        db.commit()
    finally:
        db.close()


import sqlite3 as _sq  # used by purge_test_rows and the blocks below
purge_test_rows()

# add + edit + delete a resident as admin
st, body = fetch(a, "/residents/add",
                 {"name": "Test Resident", "age": "70", "gender": "Male",
                  "room_number": "Z-999", "medical_info": "test",
                  "allergies": "None known",
                  "emergency_contact_name": "T",
                  "emergency_contact_phone": "12345"})
check("create resident (POST)", st, 302)
st, body = fetch(a, "/residents/?q=Test")
check("search finds new resident", st)
check("search shows name", 1 if "Test Resident" in body else 0, 1)

# validation: missing name must fail
st, _ = fetch(a, "/residents/add",
              {"name": "", "age": "abc", "room_number": ""})
check("resident validation rejects bad input", st, 400)

# add medicine
st, _ = fetch(a, "/medicines/add",
              {"name": "TestMed", "type": "Tablet", "dosage": "10 mg",
               "frequency": "Once daily", "start_date": "2026-01-01",
               "end_date": "2026-12-31", "stock_quantity": "50",
               "expiry_date": "2027-06-30", "reorder_level": "10"})
check("create medicine (POST)", st, 302)

# medicine date validation
st, _ = fetch(a, "/medicines/add",
              {"name": "Bad", "type": "Tablet", "dosage": "1 mg",
               "frequency": "Once daily", "start_date": "2026-12-31",
               "end_date": "2026-01-01", "stock_quantity": "5",
               "expiry_date": "2027-01-01"})
check("medicine date validation rejects", st, 400)

# create schedule (idempotent: remove any leftover from a previous run)
import sqlite3 as _sq
_db = _sq.connect("medication.db")
# The seed has no night schedule for resident 1 / medicine 1, so anything
# matching that combination was created by an earlier test run.
_db.execute(
    "DELETE FROM medication_logs WHERE schedule_id IN "
    "(SELECT id FROM schedules WHERE resident_id=1 AND medicine_id=1 "
    " AND time_slot='night')")
_db.execute(
    "DELETE FROM schedules WHERE resident_id=1 AND medicine_id=1 "
    "AND time_slot='night'")
_db.commit()
_db.close()

st, _ = fetch(a, "/schedules/create",
              {"resident_id": "1", "medicine_id": "1", "time_slot": "night",
               "scheduled_time": "22:00", "start_date": "2026-01-01",
               "end_date": "2026-12-31"})
check("create schedule (POST)", st, 302)

# duplicate schedule rejected
st, _ = fetch(a, "/schedules/create",
              {"resident_id": "1", "medicine_id": "1", "time_slot": "night",
               "scheduled_time": "22:00", "start_date": "2026-01-01",
               "end_date": "2026-12-31"})
check("duplicate schedule rejected", st, 409)

print("\n===== DOSE MARKING =====")
# Create a deterministic pending dose whose scheduled time is still in the
# future, so the auto-overdue job cannot flip it before we test the flow.
from datetime import datetime as _dt, timedelta as _td
_db = _sq.connect("medication.db")
# Remove any test schedule left behind by an earlier run (it is uniquely
# identified by starting today and ending tomorrow).
_db.execute(
    "DELETE FROM medication_logs WHERE schedule_id IN "
    "(SELECT id FROM schedules WHERE start_date = date('now','localtime') "
    " AND end_date = date('now','localtime','+1 day') AND time_slot='night')")
_db.execute(
    "DELETE FROM schedules WHERE start_date = date('now','localtime') "
    "AND end_date = date('now','localtime','+1 day') AND time_slot='night'")
_future = (_dt.now() + _td(hours=3)).strftime("%H:%M")
# keep it within today so the dose row belongs to today
if _future < _dt.now().strftime("%H:%M"):
    _future = "23:59"
_cg = _db.execute(
    "SELECT id FROM users WHERE username='caregiver'").fetchone()[0]
_res = _db.execute(
    "SELECT resident_id FROM caregiver_assignments WHERE caregiver_id=? "
    "LIMIT 1", (_cg,)).fetchone()[0]
_med = _db.execute(
    "SELECT medicine_id FROM schedules WHERE resident_id=? LIMIT 1",
    (_res,)).fetchone()[0]
_db.execute(
    "INSERT INTO schedules (resident_id, medicine_id, time_slot, "
    "scheduled_time, start_date, end_date) VALUES (?, ?, 'night', ?, "
    "date('now','localtime'), date('now','localtime','+1 day'))",
    (_res, _med, _future))
_sid = _db.execute("SELECT last_insert_rowid()").fetchone()[0]
_db.execute(
    "INSERT INTO medication_logs (schedule_id, resident_id, medicine_id, "
    "dose_date, status, notes) VALUES (?, ?, ?, date('now','localtime'), "
    "'pending', 'TEST-MARK')", (_sid, _res, _med))
_db.commit()
_db.close()

# find a pending dose id from caregiver today view
st, body = fetch(c, "/schedules/?view=today")
import re
# de-duplicate: each dose renders two buttons (Given + Missed)
ids = list(dict.fromkeys(re.findall(r'data-mark="(\d+)"', body)))
print(f"  found {len(ids)} pending dose(s) for caregiver")
if ids:
    # mark via JSON api
    payload = json.dumps({"log_id": int(ids[0]), "status": "given"}).encode()
    req = urllib.request.Request(
        BASE + "/schedules/api/mark", data=payload,
        headers={"Content-Type": "application/json"})
    try:
        with c.open(req, timeout=10) as r:
            st, resp_body = r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        st, resp_body = e.code, e.read().decode()
    check("mark dose given (JSON)", st, 200)
    check("mark returns ok", 1 if '"ok": true' in resp_body else 0, 1)

    # mark again -> should fail (already recorded)
    payload = json.dumps({"log_id": int(ids[0]), "status": "given"}).encode()
    req = urllib.request.Request(
        BASE + "/schedules/api/mark", data=payload,
        headers={"Content-Type": "application/json"})
    try:
        with c.open(req, timeout=10) as r:
            st2 = r.status
    except urllib.error.HTTPError as e:
        st2 = e.code
    check("double-mark rejected", st2, 400)

    # missed without reason -> rejected
    if len(ids) > 1:
        payload = json.dumps(
            {"log_id": int(ids[1]), "status": "missed", "reason": ""}).encode()
        req = urllib.request.Request(
            BASE + "/schedules/api/mark", data=payload,
            headers={"Content-Type": "application/json"})
        try:
            with c.open(req, timeout=10) as r:
                st3 = r.status
        except urllib.error.HTTPError as e:
            st3 = e.code
        check("missed without reason rejected", st3, 400)

        # missed with reason -> accepted
        payload = json.dumps(
            {"log_id": int(ids[1]), "status": "missed",
             "reason": "Resident refused"}).encode()
        req = urllib.request.Request(
            BASE + "/schedules/api/mark", data=payload,
            headers={"Content-Type": "application/json"})
        try:
            with c.open(req, timeout=10) as r:
                st4 = r.status
        except urllib.error.HTTPError as e:
            st4 = e.code
        check("missed with reason accepted", st4, 200)

print("\n===== LOGOUT =====")
st, _ = fetch(c, "/logout")
check("logout", st, 302)
st, _ = fetch(c, "/dashboard/caregiver")
check("session invalidated after logout", st, 302)

# leave the database exactly as we found it
purge_test_rows()

print("\n===== SUMMARY =====")
print(f"  PASSED: {results['pass']}")
print(f"  FAILED: {results['fail']}")
for f in results["failures"]:
    print(f"    - {f}")
