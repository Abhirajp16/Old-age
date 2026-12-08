"""Entry point of the Medication Management System.

Run with:  python app.py
Then open: http://127.0.0.1:5000
"""

from app import create_app
from app.seed import seed_if_empty

app = create_app()

# Create sample data the very first time the app starts
seed_if_empty()

if __name__ == "__main__":
    print("=" * 60)
    print("  Medication Management System for Old Age Homes")
    print("  Open http://127.0.0.1:5000 in your browser")
    print("  Demo logins:")
    print("    admin     / admin123")
    print("    doctor    / doctor123")
    print("    caregiver / caregiver123")
    print("=" * 60)
    app.run(debug=True, host="127.0.0.1", port=5000)
