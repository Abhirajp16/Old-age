# 💊 Medication Management System for Old Age Homes

A complete, fully functional web application for managing residents'
medicines, prescriptions, medication schedules, caregivers and medicine
inventory — built with **Python Flask** and **SQLite**.

Designed for elderly-care staff: large readable text, a clean blue & white
dashboard, and simple navigation that works on desktop, tablet and mobile.

---

## ✨ Features

| # | Module | What it does |
|---|--------|--------------|
| 1 | **Login & Authentication** | Secure session login for Admin, Doctor and Caregiver with role-based access and logout |
| 2 | **Admin Dashboard** | KPI cards (residents, medicines, today's doses, pending, low-stock, expired) + charts |
| 3 | **Resident Management** | Add / edit / delete residents with medical info, allergies, emergency contact and medication history |
| 4 | **Medicine Management** | Add / edit / delete medicines: name, type, dosage, frequency, dates, stock, expiry |
| 5 | **Medication Schedule** | Morning / afternoon / evening / night schedules; mark doses given, missed or pending; records the caregiver |
| 6 | **Reminder System** | Bell notifications, upcoming-dose list, missed-dose alerts, automatic overdue detection |
| 7 | **Medicine Inventory** | Stock tracking, low-stock & expired alerts, stock auto-decrements on administration, full audit log |
| 8 | **Doctor Module** | View medical records, add & update prescriptions, view medication history |
| 9 | **Caregiver Module** | Assigned residents, today's schedule, one-tap "Given" / "Missed" with required reason |
| 10 | **Reports** | Daily, weekly, resident-wise, missed-dose and stock reports — each with **CSV export** and print view |
| 11 | **6 Languages** | 🌐 switch the whole UI between English, Hindi, Kannada, Telugu, Tamil and Malayalam |

---

## 🚀 Quick Start

### Requirements
- Python **3.9+** (tested on 3.11)
- Flask (`pip install -r requirements.txt`)

### Run

```bash
pip install -r requirements.txt
python app.py
```

Then open **http://127.0.0.1:5000** in your browser.

> The database (`medication.db`) is created and filled with sample data
> automatically the first time you run the app.

### Reset the demo data

```bash
python reset_demo.py
```

Deletes and recreates the database with fresh sample data — handy before a
project demonstration.

---

## 🌐 Languages (multi-language UI)

The whole interface can be switched between **6 languages** with the 🌐
dropdown on the login page and in the top bar after login:

| Code | Language | Script |
|------|----------|--------|
| `en` | English | Latin |
| `hi` | हिन्दी | Devanagari |
| `kn` | ಕನ್ನಡ | Kannada |
| `te` | తెలుగు | Telugu |
| `ta` | தமிழ் | Tamil |
| `ml` | മലയാളം | Malayalam |

**How it works (easy to explain):**

1. The **English text itself is the translation key** — every visible word is
   written as `t('Dashboard')` in the template.
2. `app/translations.py` holds one dictionary per language
   (`app/_lang_hi.py`, `_lang_kn.py`, …) mapping that English key to the
   translated word. If a translation is missing, the English text is shown —
   the UI can never break.
3. The choice is stored in the session (`/set-language/<code>`) and the user
   is sent back to the page they were on.
4. `window.I18N` gives the same dictionary to JavaScript, so toast messages,
   form-validation errors, dose badges (Given / Missed / Not yet given) and
   chart legends are translated too.
5. **Not translated:** resident names, medicine names, credentials and CSV
   file contents (kept Excel-friendly).

---

## 🔑 Demo Logins

| Role | Username | Password | What they can do |
|------|----------|----------|------------------|
| **Admin** | `admin` | `admin123` | Everything: residents, medicines, schedules, inventory, reports |
| **Doctor** | `doctor` | `doctor123` | Medical records, prescriptions, schedules, reports |
| **Caregiver** | `caregiver` | `caregiver123` | Only assigned residents, today's schedule, mark doses |
| **Caregiver 2** | `caregiver2` | `caregiver123` | The other half of the residents (shows assignment isolation) |

---

## 📁 Project Structure

```
D:\Old age\
├── app.py                  # Entry point  →  python app.py
├── reset_demo.py           # Wipe & reload sample data
├── test_app.py             # 83 automated end-to-end tests
├── requirements.txt
├── medication.db           # SQLite database (auto-created)
├── .secret_key             # Flask session key (auto-generated)
└── app/
    ├── __init__.py         # App factory, error handlers, template globals
    ├── db.py               # Connection helper + full database schema
    ├── auth.py             # Login/logout, @login_required, @roles_required
    ├── helpers.py          # Dose generation, overdue logic, stock updates
    ├── seed.py             # Sample data for demonstration
    ├── translations.py     # Language switcher + t() lookup (6 languages)
    ├── _lang_hi.py         # Hindi dictionary (hi, kn, te, ta, ml likewise)
    ├── routes/
    │   ├── dashboard.py    # Admin / Doctor / Caregiver dashboards
    │   ├── residents.py    # Resident CRUD + medication history
    │   ├── medicines.py    # Medicine CRUD
    │   ├── schedules.py    # Schedules + mark dose (JSON API)
    │   ├── inventory.py    # Stock overview, adjustments, audit log
    │   ├── prescriptions.py# Doctor module
    │   ├── reports.py      # 5 reports + CSV export
    │   └── notifications.py# Reminder panel + badge API
    ├── templates/          # Jinja2 pages (base, login, 5 modules)
    └── static/
        ├── css/style.css   # Blue/white responsive theme
        ├── js/main.js      # Sidebar, validation, modals, dose marking
        ├── js/charts.js    # Chart.js wrappers
        └── vendor/chart.umd.js  # Chart.js (vendored — works offline)
```

---

## 🗄️ Database Schema (SQLite)

| Table | Purpose |
|-------|---------|
| `users` | Login accounts with **hashed passwords** and a role |
| `residents` | Resident details, medical info, allergies, emergency contact |
| `medicines` | Medicine list, stock quantity, expiry, buy-more level |
| `prescriptions` | Doctor-issued prescriptions (resident ↔ medicine) |
| `schedules` | Recurring dose definitions (time slot + exact time) |
| `medication_logs` | One row per dose per day — status `pending / given / missed` |
| `inventory_transactions` | Audit trail of every stock change |
| `caregiver_assignments` | Which caregiver looks after which resident |

### How a dose flows through the system

1. A **schedule** is created (resident + medicine + time slot).
2. `ensure_dose_logs()` automatically creates a **pending** `medication_logs`
   row for every active day.
3. The caregiver marks it **given** → stock is decremented and an
   `inventory_transactions` row is written, or **missed** → a reason is
   required.
4. Doses still pending **30 minutes** after their scheduled time are
   automatically flagged **missed** (this powers the alerts).
5. Reports and dashboard charts read straight from `medication_logs`.

---

## 🔐 Security

- **Password hashing** with Werkzeug (PBKDF2) — never stored in plain text
- **Session-based** authentication with `HttpOnly` cookies
- **Role checks enforced on every route** (not just hidden in the UI)
- Caregivers can only see **their assigned residents**
- **Parameterised SQL** everywhere (no SQL injection)
- CSRF-protected same-site cookies
- Resident medical data is only reachable after login

---

## 🧪 Testing

```bash
python test_app.py
```

Runs **83 end-to-end checks** against the running app:

- ✅ Every page for all three roles
- ✅ Guests are redirected to login
- ✅ Role enforcement (caregiver can't open admin/doctor pages, etc.)
- ✅ CRUD create + form validation (bad input → HTTP 400)
- ✅ Duplicate schedule detection (HTTP 409)
- ✅ Dose marking via JSON API, double-marking blocked
- ✅ Missed dose rejected without a reason
- ✅ CSV exports return 200
- ✅ Logout invalidates the session

---

## 🎓 Notes for the Project Guide

- **All buttons work** and write to the database — there is no static UI.
- **Charts** use Chart.js, vendored locally so the demo works without
  internet.
- **Sample data** includes 6 residents, 10 medicines (1 low-stock,
  1 expired), 15 prescriptions, 19 schedules and 14 days of dose history so
  every chart and report looks alive immediately.
- **Responsive**: sidebar collapses to a hamburger menu below 960 px.
- **Print friendly**: reports have a print stylesheet (Ctrl+P).
