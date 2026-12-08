"""Login / logout handling and role based access control."""

from functools import wraps

from flask import (
    Blueprint, flash, redirect, render_template, request, session, url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

from .db import execute, query_one
from .translations import tr

auth_bp = Blueprint("auth", __name__)

# This is a caretaker-only system: every signed-in user lands on the
# caregiver dashboard. The dict is kept so callers can use ROLE_HOME[...].
ROLE_HOME = {
    "caregiver": "dashboard.caregiver_dashboard",
}


def home_for(role):
    """Where a signed-in user of this role should land.

    Unknown / retired roles (admin, doctor) fall back to the caregiver
    dashboard so a stale session can never raise a KeyError.
    """
    return ROLE_HOME.get(role, "dashboard.caregiver_dashboard")


# --------------------------------------------------------------------- routes
@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    """Render the login page and verify credentials."""
    if request.method == "POST":
        username = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""

        if not username or not password:
            flash("Please enter both username and password.", "error")
            return render_template("login.html"), 400

        user = query_one(
            "SELECT * FROM users WHERE username = ? AND is_active = 1",
            (username,),
        )

        if user and check_password_hash(user["password_hash"], password):
            # Caretaker-only system: admin and doctor accounts are retired.
            if user["role"] != "caregiver":
                flash(tr("This system is for caretakers only. "
                         "Please sign in with a caretaker account."), "error")
                return render_template("login.html"), 403

            # Prevent session fixation: clear old session data first,
            # but keep the language the visitor picked on the login page.
            wanted_lang = session.get("lang")
            session.clear()
            if wanted_lang:
                session["lang"] = wanted_lang
            session["user_id"] = user["id"]
            session["username"] = user["username"]
            session["full_name"] = user["full_name"]
            session["role"] = user["role"]
            flash(tr("Welcome back, {name}!").format(
                name=user["full_name"]), "success")
            return redirect(url_for(home_for(user["role"])))

        flash("Invalid username or password.", "error")
        return render_template("login.html"), 401

    # Already logged in? Go straight to the dashboard
    if session.get("user_id"):
        return redirect(url_for(home_for(session.get("role"))))
    return render_template("login.html")


@auth_bp.route("/logout")
def logout():
    """Destroy the session and return to the login page."""
    wanted_lang = session.get("lang")   # keep the language they picked
    session.clear()
    if wanted_lang:
        session["lang"] = wanted_lang
    flash("You have been logged out.", "success")
    return redirect(url_for("auth.login"))


# ------------------------------------------------------------- access guards
def login_required(view):
    """Block anonymous users from any page."""

    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("user_id"):
            flash("Please log in to continue.", "error")
            return redirect(url_for("auth.login"))
        return view(*args, **kwargs)

    return wrapped


def roles_required(*roles):
    """Allow only the listed roles (e.g. @roles_required('admin'))."""

    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if not session.get("user_id"):
                flash("Please log in to continue.", "error")
                return redirect(url_for("auth.login"))
            if session.get("role") not in roles:
                flash("You do not have permission to access that page.", "error")
                return redirect(url_for(home_for(session.get("role"))))
            return view(*args, **kwargs)

        return wrapped

    return decorator


# -------------------------------------------------------------- helper utils
def current_user_id():
    return session.get("user_id")


def current_role():
    return session.get("role")


def hash_password(password):
    """Hash a password for storage (Werkzeug PBKDF2)."""
    return generate_password_hash(password)
