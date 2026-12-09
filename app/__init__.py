"""Application factory for the Medication Management System."""

import os
import re
import secrets

from flask import Flask, redirect, request, session, url_for

from .db import init_db
from .auth import auth_bp, current_role, current_user_id, roles_required
from .translations import LANGUAGES, current_lang, fmt_time, lang_table, tr


def create_app():
    app = Flask(__name__)

    # ---- configuration -------------------------------------------------
    secret_file = os.path.abspath(os.path.join(
        os.path.dirname(__file__), "..", ".secret_key"))
    if os.path.exists(secret_file):
        with open(secret_file, "r") as fh:
            app.config["SECRET_KEY"] = fh.read().strip()
    else:
        app.config["SECRET_KEY"] = secrets.token_hex(32)
        with open(secret_file, "w") as fh:
            fh.write(app.config["SECRET_KEY"])

    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

    # ---- language support ----------------------------------------------
    # Registered as Jinja *globals* (not context variables) so that they
    # are also visible inside macros such as status_badge().
    app.jinja_env.globals["t"] = tr               # t('Dashboard') -> word
    app.jinja_env.globals["tr"] = tr              # same, for routes
    app.jinja_env.globals["LANGUAGES"] = LANGUAGES
    app.jinja_env.globals["get_lang"] = current_lang
    app.jinja_env.globals["lang_table"] = lang_table
    # 08:00 -> "8:00 AM" / "सुबह 8:00" wherever a time is shown
    app.jinja_env.globals["fmt_time"] = fmt_time

    # ---- database ------------------------------------------------------
    init_db()

    # ---- blueprints ----------------------------------------------------
    from .routes.dashboard import dashboard_bp
    from .routes.residents import residents_bp
    from .routes.medicines import medicines_bp
    from .routes.schedules import schedules_bp
    from .routes.inventory import inventory_bp
    from .routes.prescriptions import prescriptions_bp
    from .routes.reports import reports_bp
    from .routes.notifications import notifications_bp
    from .routes.tts import tts_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(residents_bp)
    app.register_blueprint(medicines_bp)
    app.register_blueprint(schedules_bp)
    app.register_blueprint(inventory_bp)
    app.register_blueprint(prescriptions_bp)
    app.register_blueprint(reports_bp)
    app.register_blueprint(notifications_bp)
    app.register_blueprint(tts_bp)

    # ---- template helpers ---------------------------------------------
    from markupsafe import Markup

    def ico(name, extra=""):
        """<i class="ph-duotone ph-name"></i> - Phosphor icon (see fonts.css).

        Returns Markup so it can be concatenated with translated text
        inside Jinja expressions without being HTML-escaped.
        """
        if not re.fullmatch(r"[a-z0-9-]+", name or ""):
            return ""
        suffix = f" {extra}" if extra else ""
        return Markup(f'<i class="ph-duotone ph-{name}"{suffix}></i>')

    app.jinja_env.globals["ico"] = ico

    @app.context_processor
    def inject_globals():
        """Expose role helpers and unread alert counts to every template."""
        from .db import query_one

        alerts = {"low_stock": 0, "expired": 0, "missed_today": 0,
                  "pending_today": 0}
        if session.get("user_id"):
            today = query_one(
                "SELECT date('now','localtime') AS d")["d"]
            alerts["low_stock"] = query_one(
                "SELECT COUNT(*) AS c FROM medicines "
                "WHERE stock_quantity <= reorder_level")["c"]
            alerts["expired"] = query_one(
                "SELECT COUNT(*) AS c FROM medicines WHERE expiry_date < ?",
                (today,))["c"]
            alerts["missed_today"] = query_one(
                "SELECT COUNT(*) AS c FROM medication_logs "
                "WHERE dose_date = ? AND status = 'missed'", (today,))["c"]
            alerts["pending_today"] = query_one(
                "SELECT COUNT(*) AS c FROM medication_logs "
                "WHERE dose_date = ? AND status = 'pending'", (today,))["c"]

        return {
            "current_role": current_role(),
            "current_user_id": current_user_id(),
            "current_full_name": session.get("full_name", ""),
            "alerts": alerts,
        }

    @app.route("/")
    def index():
        if session.get("user_id"):
            from .auth import home_for
            return redirect(url_for(home_for(session.get("role"))))
        return redirect(url_for("auth.login"))

    @app.route("/set-language/<code>")
    def set_language(code):
        """Remember the visitor's language choice and go back."""
        if code in LANGUAGES:
            session["lang"] = code
        # send the visitor back to the page they were on (never off-site)
        target = request.referrer or "/"
        if not target.startswith(request.host_url):
            target = "/"
        return redirect(target)

    @app.errorhandler(403)
    def forbidden(e):
        return (
            '<h1 style="font-family:sans-serif;padding:40px">403 - Access '
            "denied</h1><p style='font-family:sans-serif;padding:0 40px'>"
            "<a href='/'>Go back</a></p>",
            403,
        )

    @app.errorhandler(404)
    def not_found(e):
        return (
            '<h1 style="font-family:sans-serif;padding:40px">404 - Page not '
            "found</h1><p style='font-family:sans-serif;padding:0 40px'>"
            "<a href='/'>Go back</a></p>",
            404,
        )

    return app
