"""Wipe the database and load fresh sample data.

Use this before a project demonstration so everything looks tidy:

    python reset_demo.py

It deletes medication.db (and the generated schema) then re-creates it
with the demo users, residents, medicines, schedules and history.
"""

import os

from app import create_app
from app.db import BASE_DIR, DATABASE_PATH, init_db
from app.seed import seed_if_empty

if __name__ == "__main__":
    if os.path.exists(DATABASE_PATH):
        os.remove(DATABASE_PATH)
        print(f"[reset] Removed {os.path.basename(DATABASE_PATH)}")

    init_db()
    seed_if_empty()
    create_app()  # make sure the app still boots with the fresh data
    print("[reset] Fresh demo data ready.")
    print("Logins: admin/admin123 · doctor/doctor123 · caregiver/caregiver123")
