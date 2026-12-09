# 💊 CareMed — Medication Management for Old Age Homes

A complete, fully functional web application for managing residents'
medicines, prescriptions, medication schedules and medicine inventory —
built with **Python Flask** and **SQLite**.

CareMed is **caretaker-only**: the person looking after the residents signs
in and gets a patient-centric dashboard — each patient with their medicines,
dose times, diseases, prescribing doctor, remaining stock and reminders.

Highlights:

- 🗣️ **Voice assistance** — read-aloud buttons and automatic spoken dose
  reminders, in the language you selected
- 🌐 **6 languages** — English, हिन्दी, ಕನ್ನಡ, తెలుగు, தமிழ், മലയാളം
- 🌙 **Dark mode** (default) with a light/dark toggle
- ⏱️ **12-hour times** everywhere, localised per language
- 📱 Large readable text, works on desktop, tablet and mobile

---

## ✨ Features

| # | Module | What it does |
|---|--------|--------------|
| 1 | **Login & Authentication** | Secure session login; only caretaker accounts are accepted (admin/doctor are retired → HTTP 403) |
| 2 | **Caregiver Dashboard** | Patient-centric home: next-dose hero, today's doses, patient cards with medicine + stock, upcoming reminders, "Add Patient" |
| 3 | **Voice Assistance** | 🔊 read-aloud on every patient card, dose row and reminder row + **automatic spoken alert** when a dose comes due |
| 4 | **Resident (Patient) Management** | Add / edit / delete patients with medical info, allergies, emergency contact and medication history |
| 5 | **Medicine Management** | Add / edit / delete medicines: name, type, dosage, frequency, dates, stock, expiry |
| 6 | **Medication Schedule** | Morning / afternoon / evening / night schedules; mark doses given, missed or pending; records the caregiver |
| 7 | **Reminder System** | Bell notifications, upcoming-dose list, missed-dose alerts, automatic overdue detection **+ spoken call-outs** |
| 8 | **Medicine Inventory** | Stock tracking, low-stock & expired alerts, stock auto-decrements on administration, full audit log |
| 9 | **Prescriptions** | Resident-wise prescription list and form |
| 10 | **Reports** | Daily, weekly, resident-wise, missed-dose and stock reports — each with **CSV export** and print view |
| 11 | **6 Languages** | 🌐 switch the whole UI between English, Hindi, Kannada, Telugu, Tamil and Malayalam |
| 12 | **Dark Mode** | Dark by default, sun/moon toggle in the top bar, remembered in the browser |

---

## 🗣️ Voice assistance

Two things talk, both driven by the language you picked in the 🌐 selector:

1. **Read-aloud** — every patient card, dose row and reminder row has a
   speaker button. Click it and the sentence is read out.
2. **Automatic dose reminder** — while the dashboard is open, a dose that
   has just come due (within the last 45 minutes) is called out loud, once
   per row per day, and only while the tab is visible. The speaker button
   in the top bar turns this on/off.

**How the voice is produced** (`app/static/js/voice.js`):

| Language | Engine | Needs internet |
|----------|--------|----------------|
| English | Browser's built-in `speechSynthesis` | No |
| हिन्दी, ಕನ್ನಡ, తెలుగు, தமிழ், മലയാളം | Streamed MP3 from `/api/tts` | Yes |

- Sentences are built **server-side** in `app/routes/dashboard.py` using
  `tr()`, so the voice speaks the selected language, not English.
- `/api/tts` (`app/routes/tts.py`) fetches the audio once and caches the
  MP3 on disk, then streams it back — **no API key, no cost**.
- If the cloud is unreachable the page silently falls back to the
  built-in engine, so the voice never goes completely silent (the four
  languages without a Windows voice will then be quiet).
- Long sentences are split into short pieces, played back to back, so the
  browser engine can never cut out mid-sentence.
- Times are spoken in 12-hour form: *"सुबह 8:00 बजे"*, *"8:00 AM"*.

> Chrome blocks audio until the first click on the page — one click
> unlocks it, after which the automatic reminders are audible too.

---

## 🚀 Quick Start

### Requirements
- Python **3.9+** (tested on 3.11)
- Flask — the only third-party dependency (`pip install -r requirements.txt`)
- Internet **only** if you want the non-English voices (English works offline)

### Run

```bash
pip install -r requirements.txt
python app.py
```

Then open **http://127.0.0.1:5000** in your browser.

> The database (`medication.db`) is created and filled with sample data
> automatically the first time you run the app.

### Run it on another machine (e.g. a friend's laptop)

```bash
git clone https://github.com/Abhirajp16/Old-age.git
cd Old-age
pip install -r requirements.txt
python app.py
```

Nothing else to install — fonts, icons and Chart.js are all vendored in
`app/static`, so the UI needs no CDN. Only the non-English voice needs
internet.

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
5. `fmt_time()` renders clock times per language — `8:00 AM` in English,
   `सुबह 8:00` in Hindi — and the same strings are used for speech.
6. **Not translated:** resident names, medicine names, credentials and CSV
   file contents (kept Excel-friendly).

---

## 🔑 Demo Logins

| Role | Username | Password | What they can do |
|------|----------|----------|------------------|
| **Caregiver** | `caregiver` | `caregiver123` | Full dashboard: patients, medicines, schedules, inventory, reports |
| **Caregiver 2** | `caregiver2` | `caregiver123` | The other half of the residents (shows assignment isolation) |

> **Admin and doctor accounts are retired.** `admin/admin123` and
> `doctor/doctor123` still exist in the sample data but are rejected at
> login with **HTTP 403**, and every admin/doctor route returns 404/403 —
> this is a caretaker-only system by design.

---

## 📁 Project Structure

```
D:\Old age\
├── app.py                  # Entry point  →  python app.py
├── reset_demo.py           # Wipe & reload sample data
├── test_app.py             # 65 automated end-to-end tests
├── requirements.txt        # Flask (the only dependency)
├── medication.db           # SQLite database (auto-created)
├── .secret_key             # Flask session key (auto-generated)
└── app/
    ├── __init__.py         # App factory, error handlers, template globals
    ├── db.py               # Connection helper + full database schema
    ├── auth.py             # Login/logout, @login_required, caretaker-only gate
    ├── helpers.py          # Dose generation, overdue logic, stock updates
    ├── seed.py             # Sample data for demonstration
    ├── translations.py     # t() / tr() lookup, fmt_time(), 6 languages
    ├── _lang_hi.py         # Hindi dictionary (hi, kn, te, ta, ml likewise)
    ├── routes/
    │   ├── dashboard.py    # Caregiver dashboard + spoken-sentence builders
    │   ├── tts.py          # /api/tts — streamed voice audio (cached MP3)
    │   ├── residents.py    # Patient CRUD + medication history
    │   ├── medicines.py    # Medicine CRUD
    │   ├── schedules.py    # Schedules + mark dose (JSON API)
    │   ├── inventory.py    # Stock overview, adjustments, audit log
    │   ├── prescriptions.py# Prescriptions
    │   ├── reports.py      # 5 reports + CSV export
    │   └── notifications.py# Reminder panel + badge API
    ├── templates/          # Jinja2 pages (base, login, dashboard, 5 modules)
    └── static/
        ├── css/style.css   # Dark/light responsive theme (Nunito)
        ├── css/fonts.css   # @font-face for the vendored Nunito files
        ├── js/main.js      # Sidebar, validation, modals, dose marking, theme
        ├── js/voice.js     # Read-aloud + automatic dose reminders
        ├── js/charts.js    # Chart.js wrappers
        ├── fonts/          # Nunito + Phosphor Duotone (vendored, no CDN)
        └── vendor/chart.umd.js  # Chart.js (vendored — works offline)
```

---

## 🗄️ Database Schema (SQLite)

| Table | Purpose |
|-------|---------|
| `users` | Login accounts with **hashed passwords** and a role |
| `residents` | Resident details, medical info, allergies, emergency contact |
| `medicines` | Medicine list, stock quantity, expiry, buy-more level |
| `prescriptions` | Prescriptions (resident ↔ medicine) |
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
5. The dashboard's voice engine reads out any dose that came due in the
   last **45 minutes** — once per row per day.
6. Reports and dashboard charts read straight from `medication_logs`.

---

## 🔐 Security

- **Password hashing** with Werkzeug (PBKDF2) — never stored in plain text
- **Session-based** authentication with `HttpOnly` cookies
- **Caretaker-only**: non-caregiver logins rejected with 403, and
  admin/doctor routes are removed (404)
- **Role checks enforced on every route** (not just hidden in the UI)
- Caregivers can only see **their assigned residents**
- **Parameterised SQL** everywhere (no SQL injection)
- CSRF-protected same-site cookies
- Resident medical data is only reachable after login
- `/api/tts` requires a session and validates its language parameter

---

## 🧪 Testing

```bash
python test_app.py
```

Runs **65 end-to-end checks** against the running app:

- ✅ Every page for the caretaker role
- ✅ Guests are redirected to login
- ✅ Admin and doctor dashboards are gone (404) and their logins are blocked
- ✅ CRUD create + form validation (bad input → HTTP 400)
- ✅ Duplicate schedule detection (HTTP 409)
- ✅ Dose marking via JSON API, double-marking blocked
- ✅ Missed dose rejected without a reason
- ✅ CSV exports return 200
- ✅ Voice: toggle present, read-aloud buttons present, due doses carry a
  spoken reminder, `/api/tts` requires a session and rejects bad input
- ✅ Logout invalidates the session

> The tests use the live server, so keep `python app.py` running first.
> They also mark some sample doses, which is why the dashboard may show
> "Nothing left to give" afterwards — run `python reset_demo.py` to
> refresh the demo data.

---

## 🎓 Notes for the Project Guide

- **All buttons work** and write to the database — there is no static UI.
- **Charts** use Chart.js, **fonts and icons are Nunito / Phosphor
  Duotone** — all vendored locally, so the demo works without internet.
- **Voice** uses the browser's built-in speech engine plus a cached
  server-side TTS fallback; no API keys, no paid services.
- **Dark mode** is the default; the toggle is remembered per browser.
- **Sample data** includes 6 residents, 10 medicines (1 low-stock,
  1 expired), 15 prescriptions, 19 schedules and 14 days of dose history so
  every chart and report looks alive immediately.
- **Responsive**: sidebar collapses to a hamburger menu below 960 px.
- **Print friendly**: reports have a print stylesheet (Ctrl+P).
