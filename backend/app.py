"""Masjid Digital Signage – Flask backend + Bootstrap 5 admin portal.

PythonAnywhere: the Web tab's WSGI file imports `application` from wsgi.py.
Local development only: `python app.py` (never used in production).
"""
import calendar
import hashlib
import hmac
import io
import os
import secrets
import smtplib
from datetime import date, datetime, timedelta, timezone
from functools import wraps
from zoneinfo import ZoneInfo, available_timezones

import qrcode
from flask import (
    Flask, abort, flash, g, jsonify, redirect, render_template, request, send_file,
    session, url_for,
)
from PIL import Image, UnidentifiedImageError
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.security import check_password_hash, generate_password_hash

import models
from models import (
    ADHAN_AUDIO_MODES, IQAMAH_AUDIO_MODES, ORIENTATIONS, PRAYERS, PRAYER_NAMES, ALL_TIMES,
    get_aladhan_settings, get_connection, get_screen, get_screen_by_code, get_settings,
    list_jumuah, list_rules, list_screens, new_api_key, new_pairing_pin, update_row, utcnow_iso,
)
from utils import aladhan_sync
from utils.branding import remove_files as remove_branding_files, save_logo
from utils import login_guard, offline_alert, ramadan, themes
from utils.payload import build_sync_payload, masjid_today, tv_app_release, upcoming_changes as build_sync_changes
from utils.prayer_engine import IqamahEngine, build_day, check_order, fmt_12h, normalize_hhmm

BASE_DIR = models.BASE_DIR
UPLOAD_DIR = os.path.join(BASE_DIR, "static", "uploads")
FLYER_DIR = os.path.join(UPLOAD_DIR, "flyers")
AUDIO_DIR = os.path.join(UPLOAD_DIR, "audio")
BRANDING_DIR = os.path.join(UPLOAD_DIR, "branding")
SECRET_FILE = os.path.join(BASE_DIR, "secret_key.txt")

ONLINE_WINDOW_MINUTES = 12          # TVs poll every 5 minutes
MAX_PAIR_FAILURES = 10
MAX_FLYER_EDGE = 1920
MAX_CRASH_REPORT = 8000             # characters kept of a TV crash report
AUDIO_KINDS = {
    "adhan_chime": ("custom_adhan_chime", "Adhan chime"),
    "adhan_full": ("custom_adhan_full", "Full Adhan"),
    "iqamah_chime": ("custom_iqamah_chime", "Iqamah chime"),
}
ALLOWED_IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp"}


def load_secret_key():
    env = os.environ.get("MASJID_SECRET_KEY")
    if env:
        return env
    if not os.path.exists(SECRET_FILE):
        with open(SECRET_FILE, "w") as fh:
            fh.write(secrets.token_hex(32))
    with open(SECRET_FILE) as fh:
        return fh.read().strip()


def _version_tuple(text):
    try:
        return tuple(int(x) for x in str(text).split("."))
    except ValueError:
        return ()


def update_note(app_version, release):
    """Dashboard badge: (text, css) when a TV is behind the newest app, else None.

    1.3.0 is the first version that updates itself; older TVs need install-on-tv.bat once.
    """
    if not app_version or not release or not release.get("version_name"):
        return None
    current = _version_tuple(app_version)
    if current >= _version_tuple(release["version_name"]):
        return None
    if current and current < (1, 3, 0):
        return (f"needs manual update to v{release['version_name']}", "text-bg-danger")
    return (f"v{release['version_name']} installs tonight", "text-bg-warning")


def create_app(db_path=None):
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=load_secret_key(),
        DB_PATH=db_path or models.DB_PATH,
        MAX_CONTENT_LENGTH=30 * 1024 * 1024,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.environ.get("MASJID_INSECURE_COOKIES") != "1",
        PERMANENT_SESSION_LIFETIME=timedelta(days=14),
    )
    # PythonAnywhere terminates HTTPS in front of the app; trust its forwarded headers
    # so generated flyer/audio URLs use https://.
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
    os.makedirs(FLYER_DIR, exist_ok=True)
    os.makedirs(AUDIO_DIR, exist_ok=True)
    os.makedirs(BRANDING_DIR, exist_ok=True)
    if os.path.exists(app.config["DB_PATH"]):
        conn = get_connection(app.config["DB_PATH"])
        try:
            models.migrate(conn)  # add columns from newer versions to an existing database
        finally:
            conn.close()

    register_helpers(app)
    register_admin_routes(app)
    register_api_routes(app)
    return app


# ===================================================================== helpers

def db():
    if "db" not in g:
        from flask import current_app
        g.db = get_connection(current_app.config["DB_PATH"])
    return g.db


def base_url():
    # url_root includes the mount prefix (e.g. /masjid) when the app is not at the site root.
    return os.environ.get("PUBLIC_BASE_URL") or request.url_root.rstrip("/")


def parse_time_field(value, required=True):
    value = (value or "").strip()
    if not value:
        if required:
            raise ValueError("time is required")
        return None
    return normalize_hhmm(value)


def parse_int(value, default, lo=None, hi=None):
    try:
        n = int(value)
    except (TypeError, ValueError):
        n = default
    if lo is not None:
        n = max(lo, n)
    if hi is not None:
        n = min(hi, n)
    return n


def parse_date_field(value):
    value = (value or "").strip()
    if not value:
        return None
    return date.fromisoformat(value).isoformat()


def parse_crash_time(value):
    """The TV's crash time as UTC ISO 8601, or now when it is missing or not a valid time."""
    try:
        when = datetime.fromisoformat(str(value or "").strip().replace("Z", "+00:00"))
        if when.tzinfo is None:
            raise ValueError
        return when.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    except ValueError:
        return utcnow_iso()


def is_online(last_seen):
    if not last_seen:
        return False
    seen = datetime.fromisoformat(last_seen.replace("Z", "+00:00"))
    return datetime.now(timezone.utc) - seen < timedelta(minutes=ONLINE_WINDOW_MINUTES)


def login_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        user = db().execute("SELECT session_version FROM admin_users WHERE id = ?",
                            (session.get("admin_id"),)).fetchone()
        # A password change raises session_version, which signs out every other device.
        if user is None or user["session_version"] != session.get("session_version", 0):
            session.clear()
            return redirect(url_for("login", next=request.path))
        return view(*args, **kwargs)
    return wrapper


def register_helpers(app):
    @app.teardown_appcontext
    def close_db(_exc):
        conn = g.pop("db", None)
        if conn is not None:
            conn.close()

    @app.before_request
    def csrf_protect():
        if request.method == "POST" and request.path.startswith("/admin"):
            token = session.get("csrf_token")
            sent = request.form.get("csrf_token", "")
            if not token or not hmac.compare_digest(token, sent):
                abort(400, "Invalid or missing form token. Reload the page and try again.")

    def csrf_token():
        if "csrf_token" not in session:
            session["csrf_token"] = secrets.token_urlsafe(32)
        return session["csrf_token"]

    @app.context_processor
    def inject():
        try:
            s = get_settings(db())
        except Exception:  # database not created yet
            s = None
        return {
            "csrf_token": csrf_token,
            "PRAYER_NAMES": PRAYER_NAMES,
            "PRAYERS": PRAYERS,
            "masjid_name": s["masjid_name"] if s else "Masjid Admin",
            "logo_on_dark": s["logo_on_dark_filename"] if s else None,
            "logo": s["logo_filename"] if s else None,
        }

    @app.template_filter("t12")
    def t12(value):
        if not value:
            return "—"
        try:
            return fmt_12h(value)
        except ValueError:
            return value

    @app.template_filter("ago")
    def ago(value):
        if not value:
            return "never"
        seen = datetime.fromisoformat(value.replace("Z", "+00:00"))
        secs = int((datetime.now(timezone.utc) - seen).total_seconds())
        if secs < 90:
            return f"{secs}s ago"
        if secs < 5400:
            return f"{secs // 60} min ago"
        if secs < 172800:
            return f"{secs // 3600} h ago"
        return f"{secs // 86400} days ago"

    @app.errorhandler(413)
    def too_large(_e):
        flash("That file is too large (max 30 MB).", "danger")
        return redirect(request.referrer or url_for("dashboard"))

    @app.route("/")
    def index():
        return redirect(url_for("dashboard"))

    @app.route("/healthz")
    def healthz():
        db().execute("SELECT 1").fetchone()
        return jsonify({"status": "ok", "time": utcnow_iso()})


# ================================================================ admin portal

def register_admin_routes(app):

    # ------------------------------------------------------------------ auth --
    @app.route("/admin/login", methods=["GET", "POST"])
    def login():
        if request.method == "POST":
            if login_guard.is_blocked(db(), request.remote_addr):
                flash("Too many wrong sign-ins. Wait 15 minutes and try again.", "danger")
                return render_template("admin/login.html"), 429
            user = db().execute("SELECT * FROM admin_users WHERE username = ?",
                                (request.form.get("username", "").strip(),)).fetchone()
            if user and check_password_hash(user["password_hash"], request.form.get("password", "")):
                login_guard.clear(db(), request.remote_addr)
                session.clear()
                session.permanent = True
                session["admin_id"] = user["id"]
                session["session_version"] = user["session_version"]
                session["admin_user"] = user["username"]
                nxt = request.args.get("next", "")
                return redirect(request.script_root + nxt if nxt.startswith("/admin") else url_for("dashboard"))
            login_guard.record_failure(db(), request.remote_addr)
            flash("Wrong username or password.", "danger")
        return render_template("admin/login.html")

    @app.route("/admin/logout", methods=["POST"])
    def logout():
        session.clear()
        return redirect(url_for("login"))

    @app.route("/admin/password", methods=["GET", "POST"])
    @login_required
    def change_password():
        if request.method == "POST":
            user = db().execute("SELECT * FROM admin_users WHERE id = ?", (session["admin_id"],)).fetchone()
            new = request.form.get("new_password", "")
            if not check_password_hash(user["password_hash"], request.form.get("current_password", "")):
                flash("Current password is wrong.", "danger")
            elif len(new) < 10:
                flash("New password must be at least 10 characters.", "danger")
            elif new != request.form.get("confirm_password", ""):
                flash("New passwords do not match.", "danger")
            else:
                version = user["session_version"] + 1
                update_row(db(), "admin_users", user["id"],
                           {"password_hash": generate_password_hash(new), "session_version": version})
                session["session_version"] = version  # this device stays signed in
                flash("Password changed. Other devices were signed out.", "success")
                return redirect(url_for("dashboard"))
        return render_template("admin/password.html")

    # ------------------------------------------------------------- dashboard --
    @app.route("/admin")
    @login_required
    def dashboard():
        conn = db()
        settings = get_settings(conn)
        today = masjid_today(settings)
        row = models.get_prayer_row(conn, today.isoformat())
        today_day = None
        if row:
            engine = IqamahEngine(list_rules(conn), models.list_overrides(conn, today.isoformat(), today.isoformat()))
            today_day = build_day(today.isoformat(), row, engine, list_jumuah(conn))
        days_loaded = conn.execute("SELECT COUNT(*) FROM prayer_times WHERE date >= ?",
                                   (today.isoformat(),)).fetchone()[0]
        release = tv_app_release()
        screens = [dict(s, online=is_online(s["last_seen"]), update_note=update_note(s["app_version"], release),
                        theme=themes.resolve(settings["display_theme"], s["display_theme"]))
                   for s in list_screens(conn)]
        return render_template("admin/dashboard.html", screens=screens, today=today,
                               today_day=today_day, days_loaded=days_loaded,
                               aladhan=get_aladhan_settings(conn), settings=settings,
                               tv_release=release, themes=themes.THEMES)

    # --------------------------------------------------------------- screens --
    def screen_form_values(form):
        code = form.get("screen_code", "").strip().upper()
        if not code or not all(c.isalnum() or c in "-_" for c in code):
            raise ValueError("Screen code must use letters, numbers, - or _ only.")
        adhan_mode = form.get("adhan_audio_mode", "off")
        iqamah_mode = form.get("iqamah_audio_mode", "off")
        if adhan_mode not in ADHAN_AUDIO_MODES or iqamah_mode not in IQAMAH_AUDIO_MODES:
            raise ValueError("Unknown audio mode.")
        orientation = form.get("orientation", "landscape")
        if orientation not in ORIENTATIONS:
            raise ValueError("Unknown screen orientation.")
        name = form.get("name", "").strip()
        if not name:
            raise ValueError("Name is required.")
        theme = form.get("display_theme")
        if theme is not None and theme not in themes.THEMES:
            raise ValueError("Unknown colour theme.")
        return {
            "name": name,
            "location": form.get("location", "").strip(),
            "screen_code": code,
            "enable_iqamah_takeover": 1 if form.get("enable_iqamah_takeover") else 0,
            "takeover_duration_minutes": parse_int(form.get("takeover_duration_minutes"), 10, 1, 60),
            "adhan_audio_mode": adhan_mode,
            "iqamah_audio_mode": iqamah_mode,
            "volume_percent": parse_int(form.get("volume_percent"), 80, 0, 100),
            "orientation": orientation,
            "show_flyers": 1 if form.get("show_flyers") else 0,
            "times_page_seconds": parse_int(form.get("times_page_seconds"), 30, 10, 600),
            "show_donations": 1 if form.get("show_donations") else 0,
            "show_announcements": 1 if form.get("show_announcements") else 0,
            "large_times": 1 if form.get("large_times") else 0,
        } | ({"display_theme": theme} if theme is not None else {})

    @app.route("/admin/screens/new", methods=["GET", "POST"])
    @login_required
    def screen_new():
        if request.method == "POST":
            try:
                v = screen_form_values(request.form)
                if get_screen_by_code(db(), v["screen_code"]):
                    raise ValueError("That screen code is already used.")
                models.create_screen(db(), **v)
                flash(f"Screen {v['screen_code']} added. Pair the TV with the PIN shown below.", "success")
                return redirect(url_for("dashboard"))
            except ValueError as exc:
                flash(str(exc), "danger")
        defaults = {"enable_iqamah_takeover": 1, "takeover_duration_minutes": 10,
                    "adhan_audio_mode": "off", "iqamah_audio_mode": "off", "volume_percent": 80,
                    "orientation": "landscape", "show_flyers": 1,
                    "times_page_seconds": 30, "show_donations": 1, "show_announcements": 1,
                    "display_theme": themes.DEFAULT_THEME}
        form = request.form if request.method == "POST" else defaults
        current_theme = themes.resolve(get_settings(db())["display_theme"], form.get("display_theme"))
        return render_template("admin/screen_form.html", screen=None, form=form,
                               adhan_modes=ADHAN_AUDIO_MODES, iqamah_modes=IQAMAH_AUDIO_MODES,
                               orientations=ORIENTATIONS, themes=themes.THEMES,
                               theme_key=current_theme)

    @app.route("/admin/screens/<int:screen_id>", methods=["GET", "POST"])
    @login_required
    def screen_edit(screen_id):
        screen = get_screen(db(), screen_id) or abort(404)
        if request.method == "POST":
            try:
                v = screen_form_values(request.form)
                other = get_screen_by_code(db(), v["screen_code"])
                if other and other["id"] != screen_id:
                    raise ValueError("That screen code is already used.")
                update_row(db(), "screens", screen_id, v)
                flash("Screen saved. The TV picks up changes within 5 minutes.", "success")
                return redirect(url_for("screen_edit", screen_id=screen_id))
            except ValueError as exc:
                flash(str(exc), "danger")
        current_theme = themes.resolve(get_settings(db())["display_theme"], screen["display_theme"])
        return render_template("admin/screen_form.html", screen=dict(screen, online=is_online(screen["last_seen"])),
                               form=screen, adhan_modes=ADHAN_AUDIO_MODES, iqamah_modes=IQAMAH_AUDIO_MODES,
                               orientations=ORIENTATIONS, themes=themes.THEMES,
                               theme_key=current_theme)

    @app.route("/admin/screens/<int:screen_id>/flyers", methods=["POST"])
    @login_required
    def screen_toggle_flyers(screen_id):
        screen = get_screen(db(), screen_id) or abort(404)
        show = 0 if screen["show_flyers"] else 1
        db().execute("UPDATE screens SET show_flyers = ? WHERE id = ?", (show, screen_id))
        db().commit()
        flash(f"{screen['name']}: " + ("flyers back on." if show else "flyers off, prayer times fill the screen.")
              + " The TV changes within 5 minutes.", "success")
        return redirect(url_for("dashboard"))

    @app.route("/admin/screens/<int:screen_id>/theme", methods=["POST"])
    @login_required
    def screen_theme(screen_id):
        screen = get_screen(db(), screen_id) or abort(404)
        key = request.form.get("display_theme", "")
        if key not in themes.THEMES:
            flash("Not saved: unknown colour theme.", "danger")
        else:
            update_row(db(), "screens", screen_id, {"display_theme": key})
            flash(f"{screen['name']}: colour theme set to {themes.THEMES[key]['label']}. "
                  "The TV changes within 5 minutes (TV app 1.6.0 and newer).", "success")
        return redirect(url_for("dashboard"))

    @app.route("/admin/screens/<int:screen_id>/clear-crash", methods=["POST"])
    @login_required
    def screen_clear_crash(screen_id):
        screen = get_screen(db(), screen_id) or abort(404)
        update_row(db(), "screens", screen_id, {"last_crash_at": None, "last_crash_report": None, "crash_count": 0})
        flash(f"{screen['name']}: crash report cleared.", "success")
        return redirect(url_for("dashboard"))

    @app.route("/admin/screens/refresh-all", methods=["POST"])
    @login_required
    def screens_refresh_all():
        n = db().execute("UPDATE screens SET force_refresh = 1").rowcount
        db().commit()
        flash(f"Refresh sent to all {n} screen(s). Each TV reloads on its next check, within 5 minutes.", "success")
        return redirect(url_for("dashboard"))

    @app.route("/admin/screens/<int:screen_id>/action", methods=["POST"])
    @login_required
    def screen_action(screen_id):
        get_screen(db(), screen_id) or abort(404)
        action = request.form.get("action")
        if action == "force_refresh":
            update_row(db(), "screens", screen_id, {"force_refresh": 1})
            flash("Force refresh queued. The TV reloads on its next sync (within 5 minutes).", "success")
        elif action == "regenerate_pin":
            update_row(db(), "screens", screen_id, {"pairing_pin": new_pairing_pin(), "pair_failures": 0})
            flash("New pairing PIN generated.", "success")
        elif action == "regenerate_key":
            update_row(db(), "screens", screen_id, {"api_key": new_api_key()})
            flash("API key regenerated. This TV must be paired again.", "warning")
        elif action == "delete":
            db().execute("DELETE FROM screens WHERE id = ?", (screen_id,))
            db().commit()
            flash("Screen deleted.", "success")
            return redirect(url_for("dashboard"))
        return redirect(url_for("screen_edit", screen_id=screen_id))

    # ------------------------------------------------- location & aladhan ----
    @app.route("/admin/location", methods=["GET", "POST"])
    @login_required
    def location():
        conn = db()
        if request.method == "POST":
            try:
                lat = float(request.form["latitude"])
                lng = float(request.form["longitude"])
                if not (-90 <= lat <= 90 and -180 <= lng <= 180):
                    raise ValueError("Latitude/longitude out of range.")
                method = parse_int(request.form.get("method"), 2)
                if method not in aladhan_sync.CALCULATION_METHODS:
                    raise ValueError("Unknown calculation method.")
                update_row(conn, "aladhan_settings", 1, {
                    "latitude": lat,
                    "longitude": lng,
                    "method": method,
                    "school": 1 if request.form.get("school") == "1" else 0,
                    "hijri_offset": parse_int(request.form.get("hijri_offset"), 0, -2, 2),
                })
                tz = request.form.get("timezone", "").strip()
                if tz not in available_timezones():
                    raise ValueError(f"Unknown timezone {tz!r}.")
                update_row(conn, "settings", 1, {"timezone": tz, "updated_at": utcnow_iso()})
                flash("Location settings saved. Run an import so the times match the new settings.", "success")
            except (ValueError, KeyError) as exc:
                flash(f"Not saved: {exc}", "danger")
            return redirect(url_for("location"))
        settings = get_settings(conn)
        today = masjid_today(settings)
        coverage = conn.execute(
            "SELECT MIN(date), MAX(date), COUNT(*), SUM(manual_override) FROM prayer_times").fetchone()
        return render_template("admin/location.html", aladhan=get_aladhan_settings(conn), settings=settings,
                               methods=aladhan_sync.CALCULATION_METHODS, schools=aladhan_sync.SCHOOLS,
                               timezones=sorted(available_timezones()), coverage=coverage, today=today)

    @app.route("/admin/location/sync", methods=["POST"])
    @login_required
    def location_sync():
        conn = db()
        today = masjid_today(get_settings(conn))
        scope = request.form.get("scope", "current_next")
        try:
            if scope == "month":
                y, m = request.form.get("month", "").split("-")
                months = [(int(y), int(m))]
            elif scope == "year":
                year = parse_int(request.form.get("year"), today.year, 2000, 2100)
                months = [(year, m) for m in range(1, 13)]
            else:
                months = list(aladhan_sync.months_from(today, 2))
            summary = aladhan_sync.sync_months(conn, months)
            flash(summary["status"], "warning" if summary["warnings"] else "success")
        except (aladhan_sync.SyncError, ValueError) as exc:
            flash(f"Import failed: {exc}", "danger")
        return redirect(url_for("location"))

    @app.route("/admin/location/csv", methods=["POST"])
    @login_required
    def location_csv():
        upload = request.files.get("csv_file")
        if not upload or not upload.filename:
            flash("Choose a CSV file first.", "danger")
            return redirect(url_for("location"))
        try:
            text = upload.read().decode("utf-8-sig")
        except UnicodeDecodeError:
            flash("The CSV must be UTF-8 text.", "danger")
            return redirect(url_for("location"))
        summary, errors = aladhan_sync.import_csv(db(), text)
        flash(f"CSV import: {summary['inserted']} new, {summary['updated']} updated, "
              f"{summary['skipped']} manual rows kept.", "success" if not errors else "warning")
        for err in errors[:10]:
            flash(err, "danger")
        for warning in summary["warnings"][:10]:
            flash(f"Please check: {warning}", "warning")
        return redirect(url_for("location"))

    # -------------------------------------------------- iqamah rules & jumuah --
    @app.route("/admin/iqamah")
    @login_required
    def iqamah():
        conn = db()
        settings = get_settings(conn)
        today = masjid_today(settings)
        end = today + timedelta(days=13)
        rows = models.get_prayer_rows(conn, today.isoformat(), end.isoformat())
        engine = IqamahEngine(list_rules(conn), models.list_overrides(conn, today.isoformat(), end.isoformat()))
        jumuah = list_jumuah(conn, active_only=False)
        active_jumuah = [j for j in jumuah if j["active"]]
        preview = [build_day(d, r, engine, active_jumuah) for d, r in sorted(rows.items())]
        rules = list_rules(conn)
        base_rules = {r["prayer"]: r for r in rules if not r["effective_from"]}
        scheduled = [r for r in rules if r["effective_from"]]
        return render_template("admin/iqamah.html", base_rules=base_rules, scheduled=scheduled,
                               jumuah=jumuah, preview=preview, today=today)

    def rule_values(form):
        prayer = form.get("prayer")
        if prayer not in PRAYERS:
            raise ValueError("Choose a prayer.")
        mode = form.get("mode")
        if mode == "fixed":
            return prayer, {"mode": "fixed", "fixed_time": parse_time_field(form.get("fixed_time")),
                            "offset_minutes": None, "rounding_minutes": 0}
        if mode == "offset":
            rounding = parse_int(form.get("rounding_minutes"), 0)
            if rounding not in (0, 5, 10, 15):
                raise ValueError("Rounding must be 0, 5, 10 or 15.")
            return prayer, {"mode": "offset", "fixed_time": None, "rounding_minutes": rounding,
                            "offset_minutes": parse_int(form.get("offset_minutes"), 10, 0, 180)}
        raise ValueError("Choose Offset or Fixed mode.")

    @app.route("/admin/iqamah/rules", methods=["POST"])
    @login_required
    def iqamah_rule_save():
        conn = db()
        try:
            prayer, values = rule_values(request.form)
            effective = parse_date_field(request.form.get("effective_from"))
            note = request.form.get("note", "").strip()[:200]
            if effective is None:
                existing = conn.execute(
                    "SELECT id FROM iqamah_rules WHERE prayer = ? AND effective_from IS NULL", (prayer,)).fetchone()
                if existing:
                    update_row(conn, "iqamah_rules", existing["id"], {**values, "note": note})
                    flash(f"{PRAYER_NAMES[prayer]} standing rule saved.", "success")
                    return redirect(url_for("iqamah"))
            conn.execute(
                """INSERT INTO iqamah_rules (prayer, mode, offset_minutes, fixed_time, rounding_minutes,
                       effective_from, note, created_at) VALUES (?,?,?,?,?,?,?,?)""",
                (prayer, values["mode"], values["offset_minutes"], values["fixed_time"],
                 values["rounding_minutes"], effective, note, utcnow_iso()))
            conn.commit()
            flash(f"{PRAYER_NAMES[prayer]} rule saved"
                  + (f", effective {effective}." if effective else "."), "success")
        except ValueError as exc:
            flash(f"Rule not saved: {exc}", "danger")
        return redirect(url_for("iqamah"))

    @app.route("/admin/iqamah/rules/<int:rule_id>/delete", methods=["POST"])
    @login_required
    def iqamah_rule_delete(rule_id):
        db().execute("DELETE FROM iqamah_rules WHERE id = ?", (rule_id,))
        db().commit()
        flash("Rule removed.", "success")
        return redirect(url_for("iqamah"))

    @app.route("/admin/jumuah", methods=["POST"])
    @login_required
    def jumuah_save():
        conn = db()
        try:
            label = request.form.get("label", "").strip() or "Jumu'ah"
            khutbah = parse_time_field(request.form.get("khutbah_time"))
            # Jumu'ah has one time on the TVs: the khutbah start. iqamah_time is kept equal to it.
            iqamah_t = khutbah
            order = parse_int(request.form.get("sort_order"), 0)
            active = 1 if request.form.get("active") else 0
            shift_id = request.form.get("shift_id")
            if shift_id:
                update_row(conn, "jumuah_shifts", int(shift_id), {
                    "label": label, "khutbah_time": khutbah, "iqamah_time": iqamah_t,
                    "sort_order": order, "active": active})
            else:
                conn.execute("INSERT INTO jumuah_shifts (label, khutbah_time, iqamah_time, sort_order, active)"
                             " VALUES (?,?,?,?,?)", (label, khutbah, iqamah_t, order, active))
                conn.commit()
            flash(f"{label} saved." + ("" if active else " It is switched off, so the TVs won't show it."),
                  "success" if active else "warning")
        except ValueError as exc:
            flash(f"Jumu'ah not saved: {exc}", "danger")
        return redirect(url_for("iqamah"))

    @app.route("/admin/jumuah/<int:shift_id>/delete", methods=["POST"])
    @login_required
    def jumuah_delete(shift_id):
        db().execute("DELETE FROM jumuah_shifts WHERE id = ?", (shift_id,))
        db().commit()
        flash("Jumu'ah shift removed.", "success")
        return redirect(url_for("iqamah"))

    # ----------------------------------------------------------- timetable ---
    @app.route("/admin/timetable")
    @login_required
    def timetable():
        conn = db()
        today = masjid_today(get_settings(conn))
        try:
            y, m = (int(x) for x in request.args.get("month", today.strftime("%Y-%m")).split("-"))
            first = date(y, m, 1)
        except ValueError:
            first = today.replace(day=1)
        last = first.replace(day=calendar.monthrange(first.year, first.month)[1])
        rows = models.get_prayer_rows(conn, first.isoformat(), last.isoformat())
        overrides = models.list_overrides(conn, first.isoformat(), last.isoformat())
        engine = IqamahEngine(list_rules(conn), overrides)
        jumuah = list_jumuah(conn)
        days = []
        for d_str, row in sorted(rows.items()):
            day = build_day(d_str, row, engine, jumuah)
            day["manual_override"] = bool(row["manual_override"])
            day["source"] = row["source"]
            day["overridden"] = {p for p in PRAYERS if (d_str, p) in overrides}
            days.append(day)
        prev_month = (first - timedelta(days=1)).strftime("%Y-%m")
        next_month = (last + timedelta(days=1)).strftime("%Y-%m")
        return render_template("admin/timetable.html", days=days, first=first, today=today,
                               prev_month=prev_month, next_month=next_month)

    @app.route("/admin/timetable/<day>", methods=["POST"])
    @login_required
    def timetable_save(day):
        conn = db()
        try:
            day = date.fromisoformat(day).isoformat()
        except ValueError:
            abort(404)
        row = models.get_prayer_row(conn, day) or abort(404)
        month = day[:7]
        try:
            if request.form.get("action") == "reset":
                conn.execute("DELETE FROM iqamah_overrides WHERE date = ?", (day,))
                conn.execute("UPDATE prayer_times SET manual_override = 0 WHERE date = ?", (day,))
                conn.commit()
                flash(f"{day}: overrides cleared. The next import refreshes its Adhan times.", "success")
                return redirect(url_for("timetable", month=month) + f"#d{day}")
            adhan_changed = False
            new_adhan = {}
            for key in ALL_TIMES:
                value = parse_time_field(request.form.get(f"adhan_{key}"))
                new_adhan[key] = value
                if value != normalize_hhmm(row[key]):
                    adhan_changed = True
            if adhan_changed:
                check_order(new_adhan)
                conn.execute(
                    """UPDATE prayer_times SET fajr=?, sunrise=?, dhuhr=?, asr=?, maghrib=?, isha=?,
                           source='manual', manual_override=1, updated_at=? WHERE date=?""",
                    (*[new_adhan[k] for k in ALL_TIMES], utcnow_iso(), day))
            for p in PRAYERS:
                value = parse_time_field(request.form.get(f"iqamah_{p}"), required=False)
                if value:
                    conn.execute("INSERT OR REPLACE INTO iqamah_overrides (date, prayer, iqamah_time) VALUES (?,?,?)",
                                 (day, p, value))
                else:
                    conn.execute("DELETE FROM iqamah_overrides WHERE date = ? AND prayer = ?", (day, p))
            conn.commit()
            flash(f"{day} saved." + (" Adhan times locked against future imports." if adhan_changed else ""),
                  "success")
        except ValueError as exc:
            conn.rollback()
            flash(f"{day} not saved: {exc}", "danger")
        return redirect(url_for("timetable", month=month) + f"#d{day}")

    # --------------------------------------------------------------- flyers --
    def save_flyer_image(upload, flyer_id):
        ext = os.path.splitext(upload.filename or "")[1].lower()
        if ext not in ALLOWED_IMAGE_EXT:
            raise ValueError("Flyers must be JPG, PNG or WebP images.")
        try:
            img = Image.open(upload.stream)
            img.load()
        except (UnidentifiedImageError, OSError) as exc:
            raise ValueError("That file is not a readable image.") from exc
        img.thumbnail((MAX_FLYER_EDGE, MAX_FLYER_EDGE), Image.LANCZOS)
        buf = io.BytesIO()
        has_alpha = img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info)
        if has_alpha:
            img.convert("RGBA").save(buf, "PNG", optimize=True)
            out_ext = ".png"
        else:
            img.convert("RGB").save(buf, "JPEG", quality=88, optimize=True, progressive=True)
            out_ext = ".jpg"
        data = buf.getvalue()
        digest = hashlib.sha256(data).hexdigest()
        filename = f"{flyer_id}_{digest[:12]}{out_ext}"
        with open(os.path.join(FLYER_DIR, filename), "wb") as fh:
            fh.write(data)
        return filename, digest

    def delete_flyer_file(filename):
        if filename:
            path = os.path.join(FLYER_DIR, os.path.basename(filename))
            if os.path.exists(path):
                os.remove(path)

    def flyer_values(form):
        title = form.get("title", "").strip()
        if not title:
            raise ValueError("Title is required.")
        start = parse_date_field(form.get("start_date"))
        end = parse_date_field(form.get("end_date"))
        if start and end and end < start:
            raise ValueError("End date is before start date.")
        return {
            "title": title[:200],
            "text_body": form.get("text_body", "").strip()[:1000] or None,
            "slide_seconds": parse_int(form.get("slide_seconds"), 10, 3, 120),
            "start_date": start,
            "end_date": end,
            "target_all": 0 if form.get("target") == "selected" else 1,
            "active": 1 if form.get("active") else 0,
            "sort_order": parse_int(form.get("sort_order"), 0),
            # Forms with the "Where it shows" boxes send where_shown=1; anything else keeps the old default (slide).
            "show_slide": 1 if form.get("show_slide") or not form.get("where_shown") else 0,
            "show_ticker": 1 if form.get("show_ticker") else 0,
        }

    def save_flyer_targets(conn, flyer_id, form, target_all):
        conn.execute("DELETE FROM flyer_screens WHERE flyer_id = ?", (flyer_id,))
        if not target_all:
            for sid in form.getlist("screen_ids"):
                conn.execute("INSERT OR IGNORE INTO flyer_screens (flyer_id, screen_id) VALUES (?,?)",
                             (flyer_id, int(sid)))

    @app.route("/admin/flyers", methods=["GET", "POST"])
    @login_required
    def flyers():
        conn = db()
        if request.method == "POST":
            try:
                kind = request.form.get("kind", "image")
                if kind not in ("image", "text"):
                    raise ValueError("Unknown flyer type.")
                v = flyer_values(request.form)
                upload = request.files.get("image")
                if kind == "image" and (not upload or not upload.filename):
                    raise ValueError("Choose an image to upload.")
                if kind == "text" and not v["text_body"]:
                    raise ValueError("Enter the announcement text.")
                if not v["show_slide"] and not v["show_ticker"]:
                    raise ValueError("Choose where it shows: as a slide, in the ticker, or both.")
                cur = conn.execute(
                    """INSERT INTO flyers (title, kind, text_body, slide_seconds, start_date, end_date,
                           target_all, active, sort_order, show_slide, show_ticker, created_at)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (v["title"], kind, v["text_body"] if kind == "text" else None, v["slide_seconds"],
                     v["start_date"], v["end_date"], v["target_all"], v["active"], v["sort_order"],
                     v["show_slide"], v["show_ticker"], utcnow_iso()))
                flyer_id = cur.lastrowid
                if kind == "image":
                    filename, digest = save_flyer_image(upload, flyer_id)
                    conn.execute("UPDATE flyers SET image_filename=?, file_hash=? WHERE id=?",
                                 (filename, digest, flyer_id))
                save_flyer_targets(conn, flyer_id, request.form, v["target_all"])
                conn.commit()
                flash(f"“{v['title']}” added.", "success")
            except ValueError as exc:
                conn.rollback()
                flash(f"Not added: {exc}", "danger")
            return redirect(url_for("flyers"))
        today = masjid_today(get_settings(conn)).isoformat()
        rows = conn.execute("SELECT * FROM flyers ORDER BY active DESC, sort_order, id DESC").fetchall()
        targets = {}
        for t in conn.execute("SELECT fs.flyer_id, s.name FROM flyer_screens fs JOIN screens s ON s.id = fs.screen_id"):
            targets.setdefault(t["flyer_id"], []).append(t["name"])
        items = []
        for f in rows:
            expired = bool(f["end_date"] and f["end_date"] < today)
            upcoming = bool(f["start_date"] and f["start_date"] > today)
            items.append(dict(f, expired=expired, upcoming=upcoming, targets=targets.get(f["id"], [])))
        return render_template("admin/flyers.html", flyers=items, screens=list_screens(conn), today=today)

    @app.route("/admin/flyers/<int:flyer_id>", methods=["GET", "POST"])
    @login_required
    def flyer_edit(flyer_id):
        conn = db()
        flyer = conn.execute("SELECT * FROM flyers WHERE id = ?", (flyer_id,)).fetchone() or abort(404)
        if request.method == "POST":
            try:
                v = flyer_values(request.form)
                if flyer["kind"] == "image":
                    v.pop("text_body")
                    upload = request.files.get("image")
                    if upload and upload.filename:
                        filename, digest = save_flyer_image(upload, flyer_id)
                        if filename != flyer["image_filename"]:
                            delete_flyer_file(flyer["image_filename"])
                        v.update(image_filename=filename, file_hash=digest)
                elif not v["text_body"]:
                    raise ValueError("Enter the announcement text.")
                else:
                    v["file_hash"] = None
                if not v["show_slide"] and not v["show_ticker"]:
                    raise ValueError("Choose where it shows: as a slide, in the ticker, or both.")
                update_row(conn, "flyers", flyer_id, v)
                save_flyer_targets(conn, flyer_id, request.form, v["target_all"])
                conn.commit()
                flash("Saved.", "success")
                return redirect(url_for("flyers"))
            except ValueError as exc:
                conn.rollback()
                flash(f"Not saved: {exc}", "danger")
        selected = {r["screen_id"] for r in conn.execute(
            "SELECT screen_id FROM flyer_screens WHERE flyer_id = ?", (flyer_id,))}
        return render_template("admin/flyer_form.html", flyer=flyer, screens=list_screens(conn), selected=selected)

    @app.route("/admin/flyers/<int:flyer_id>/action", methods=["POST"])
    @login_required
    def flyer_action(flyer_id):
        conn = db()
        flyer = conn.execute("SELECT * FROM flyers WHERE id = ?", (flyer_id,)).fetchone() or abort(404)
        action = request.form.get("action")
        if action == "toggle":
            update_row(conn, "flyers", flyer_id, {"active": 0 if flyer["active"] else 1})
        elif action == "delete":
            delete_flyer_file(flyer["image_filename"])
            conn.execute("DELETE FROM flyers WHERE id = ?", (flyer_id,))
            conn.commit()
            flash("Flyer deleted.", "success")
        return redirect(url_for("flyers"))

    # ------------------------------------------------- masjid settings & QR --
    @app.route("/admin/settings", methods=["GET", "POST"])
    @login_required
    def masjid_settings():
        conn = db()
        if request.method == "POST":
            try:
                name = request.form.get("masjid_name", "").strip()
                if not name:
                    raise ValueError("Masjid name is required.")
                values = {
                    "masjid_name": name[:120],
                    "ticker_message": request.form.get("ticker_message", "").strip()[:500],
                    "takeover_message": request.form.get("takeover_message", "").strip()[:200]
                    or "Please Silence Your Phones & Straighten the Rows",
                    "welcome_title": request.form.get("welcome_title", "").strip()[:80],
                    "welcome_text": request.form.get("welcome_text", "").strip()[:600],
                    "donation_label": request.form.get("donation_label", "").strip()[:80],
                    "iqamah_alert_lookahead_days": parse_int(request.form.get("iqamah_alert_lookahead_days"), 7, 0, 30),
                    "updated_at": utcnow_iso(),
                }
                for key in PRAYERS + ["jumuah"]:
                    raw = request.form.get(f"takeover_minutes_{key}", "").strip()
                    values[f"takeover_minutes_{key}"] = parse_int(raw, 10, 1, 60) if raw else None
                update_row(conn, "settings", 1, values)
                flash("Settings saved. TVs update within 5 minutes.", "success")
            except ValueError as exc:
                flash(f"Not saved: {exc}", "danger")
            return redirect(url_for("masjid_settings"))
        settings = get_settings(conn)
        audio = {k: {"label": label, "filename": settings[col]} for k, (col, label) in AUDIO_KINDS.items()}
        donation_methods = models.list_donation_methods(conn, active_only=False)
        return render_template("admin/settings.html", settings=settings, audio=audio,
                               donation_methods=donation_methods, ramadan_modes=ramadan.MODES,
                               mail_providers=offline_alert.PROVIDERS, mailbox=mailbox_summary(),
                               alert_check_stale=alert_check_stale(settings))

    def mailbox_summary():
        # never pass the password to a template
        cfg = offline_alert.load_smtp(app.config["DB_PATH"])
        return {"provider": cfg["provider"], "user": cfg["user"]} if cfg else None

    def alert_check_stale(settings):
        checked = settings["offline_alert_checked_at"]
        return not checked or (datetime.now(timezone.utc) - datetime.fromisoformat(checked.replace("Z", "+00:00"))
                               > timedelta(hours=2))

    @app.route("/admin/settings/offline-alerts", methods=["POST"])
    @login_required
    def offline_alerts_save():
        conn, f, db_path = db(), request.form, app.config["DB_PATH"]
        back = redirect(url_for("masjid_settings") + "#offline-alerts")
        enabled = 1 if f.get("offline_alert_enabled") else 0
        try:
            recipients = offline_alert.parse_emails(f.get("offline_alert_emails"))
            provider = f.get("mail_provider", "")
            if provider not in offline_alert.PROVIDERS:
                raise ValueError("Choose Gmail or Yahoo Mail.")
            users = offline_alert.parse_emails(f.get("mail_user"))
            if len(users) > 1:
                raise ValueError("Send from one email address only.")
            user = users[0] if users else ""
            password = "".join(f.get("mail_app_password", "").split())  # Gmail shows it in groups of four
            saved = offline_alert.load_smtp(db_path)
            if password and not user:
                raise ValueError("Enter the email address the app password belongs to.")
            if user and not password and (not saved or (saved["provider"], saved["user"]) != (provider, user)):
                raise ValueError("Enter the app password for that email address.")
            testing = f.get("action") == "test"
            if (enabled or testing) and not recipients:
                raise ValueError("Enter at least one address to send alerts to.")
            if (enabled or testing) and not user:
                raise ValueError("Enter the email address to send from, and its app password.")
        except ValueError as exc:
            flash(f"TV offline alerts not saved: {exc}", "danger")
            return back
        if password:
            offline_alert.save_smtp(db_path, provider, user, password)
        update_row(conn, "settings", 1, {
            "offline_alert_enabled": enabled,
            "offline_alert_emails": "\n".join(recipients),
            "offline_alert_minutes": parse_int(f.get("offline_alert_minutes"), 30, 15, 1440),
        })
        if not enabled:  # start clean next time instead of reporting old outages as "back online"
            conn.execute("UPDATE screens SET offline_alert_sent_at = NULL")
            conn.commit()
        flash("TV offline alerts saved. They are " + ("on." if enabled else "off."), "success")
        if testing:
            try:
                offline_alert.send_email(
                    offline_alert.load_smtp(db_path), recipients,
                    f"{get_settings(conn)['masjid_name']}: test of TV offline alerts",
                    "This is a test. Emails like this one arrive when a TV stops checking in.\n")
                flash(f"Test email sent to {', '.join(recipients)}.", "success")
            except (OSError, smtplib.SMTPException) as exc:
                flash(f"Test email failed: {offline_alert.explain(exc)}.", "danger")
        return back

    @app.route("/admin/settings/crash-reports", methods=["POST"])
    @login_required
    def crash_reports_save():
        enabled = 1 if request.form.get("crash_reports_enabled") else 0
        update_row(db(), "settings", 1, {"crash_reports_enabled": enabled})
        flash("TV crash reports are " + ("shown on the Screens page." if enabled else "hidden."), "success")
        return redirect(url_for("masjid_settings") + "#crash-reports")

    @app.route("/admin/settings/iqamah-countdown", methods=["POST"])
    @login_required
    def iqamah_countdown_save():
        message = request.form.get("iqamah_countdown_message", "").strip()[:120]
        update_row(db(), "settings", 1, {
            "iqamah_countdown_minutes": parse_int(request.form.get("iqamah_countdown_minutes"), 5, 0, 30),
            "iqamah_countdown_message": message,
            "updated_at": utcnow_iso(),
        })
        flash("Iqamah countdown saved. TVs update within 5 minutes.", "success")
        return redirect(url_for("masjid_settings") + "#iqamah-countdown")

    @app.route("/admin/settings/ramadan", methods=["POST"])
    @login_required
    def ramadan_save():
        conn = db()
        f = request.form
        try:
            mode = f.get("ramadan_mode", "auto")
            if mode not in ramadan.MODES:
                raise ValueError("Unknown Ramadan mode.")
            start = parse_date_field(f.get("ramadan_start"))
            if mode == "auto" and not start:
                raise ValueError("Enter the first day of Ramadan (or choose Off).")
            taraweeh = f.get("taraweeh_time", "").strip()
            values = {
                "ramadan_mode": mode,
                "ramadan_start": start,
                "ramadan_days": 29 if f.get("ramadan_days") == "29" else 30,
                "imsak_minutes": parse_int(f.get("imsak_minutes"), 10, 0, 60),
                "taraweeh_time": ramadan._hhmm(taraweeh) if taraweeh else None,
                "taraweeh_nights": "\n".join(f"{d} {t}" for d, t in sorted(
                    ramadan.parse_taraweeh_nights(f.get("taraweeh_nights", "")).items())),
                "eid_times": ", ".join(ramadan.parse_eid_times(f.get("eid_times", ""))),
                "updated_at": utcnow_iso(),
            }
            update_row(conn, "settings", 1, values)
            flash("Ramadan settings saved. TVs update within 5 minutes.", "success")
        except ValueError as exc:
            flash(f"Ramadan settings not saved: {exc}", "danger")
        return redirect(url_for("masjid_settings") + "#ramadan")

    @app.route("/admin/settings/audio", methods=["POST"])
    @login_required
    def audio_upload():
        kind = request.form.get("kind")
        if kind not in AUDIO_KINDS:
            abort(400)
        column, label = AUDIO_KINDS[kind]
        settings = get_settings(db())
        if request.form.get("action") == "remove":
            remove_audio_file(settings[column])
            update_row(db(), "settings", 1, {column: None})
            flash(f"{label}: using the sound built into the TV app.", "success")
            return redirect(url_for("masjid_settings"))
        upload = request.files.get("audio")
        if not upload or not upload.filename.lower().endswith(".mp3"):
            flash("Upload an .mp3 file.", "danger")
            return redirect(url_for("masjid_settings"))
        data = upload.read()
        if not (data[:3] == b"ID3" or (len(data) > 1 and data[0] == 0xFF and (data[1] & 0xE0) == 0xE0)):
            flash("That file does not look like an MP3.", "danger")
            return redirect(url_for("masjid_settings"))
        digest = hashlib.sha256(data).hexdigest()
        filename = f"{kind}_{digest[:12]}.mp3"
        with open(os.path.join(AUDIO_DIR, filename), "wb") as fh:
            fh.write(data)
        if settings[column] and settings[column] != filename:
            remove_audio_file(settings[column])
        update_row(db(), "settings", 1, {column: filename})
        flash(f"{label} uploaded. TVs download it on their next sync.", "success")
        return redirect(url_for("masjid_settings"))

    def remove_audio_file(filename):
        if filename:
            path = os.path.join(AUDIO_DIR, os.path.basename(filename))
            if os.path.exists(path):
                os.remove(path)

    @app.route("/admin/settings/donations", methods=["POST"])
    @login_required
    def donation_methods_save():
        conn = db()
        action = request.form.get("action")
        method_id = request.form.get("method_id")
        if action == "delete" and method_id:
            conn.execute("DELETE FROM donation_methods WHERE id = ?", (int(method_id),))
            conn.commit()
            flash("Donation QR code removed.", "success")
            return redirect(url_for("masjid_settings") + "#donations")
        label = request.form.get("label", "").strip()[:40]
        url = request.form.get("url", "").strip()[:500]
        if not label or not url.lower().startswith(("https://", "http://")):
            flash("Each donation QR code needs a name and a link starting with https://", "danger")
            return redirect(url_for("masjid_settings") + "#donations")
        values = {"label": label, "url": url, "sort_order": parse_int(request.form.get("sort_order"), 0),
                  "active": 1 if request.form.get("active") else 0}
        if method_id:
            update_row(conn, "donation_methods", int(method_id), values)
        else:
            conn.execute("INSERT INTO donation_methods (label, url, sort_order, active, created_at) VALUES (?,?,?,?,?)",
                         (label, url, values["sort_order"], values["active"], utcnow_iso()))
            conn.commit()
        flash(f"{label} saved. TVs update within 5 minutes.", "success")
        return redirect(url_for("masjid_settings") + "#donations")

    @app.route("/admin/settings/logo", methods=["POST"])
    @login_required
    def logo_upload():
        settings = get_settings(db())
        old = (settings["logo_filename"], settings["logo_on_dark_filename"])
        if request.form.get("action") == "remove":
            update_row(db(), "settings", 1, {"logo_filename": None, "logo_on_dark_filename": None})
            remove_branding_files(BRANDING_DIR, *old)
            flash("Logo removed.", "success")
            return redirect(url_for("masjid_settings"))
        upload = request.files.get("logo")
        if not upload or not upload.filename:
            flash("Choose a logo image (PNG with a transparent background works best).", "danger")
            return redirect(url_for("masjid_settings"))
        if os.path.splitext(upload.filename)[1].lower() not in ALLOWED_IMAGE_EXT:
            flash("The logo must be a PNG, JPG or WebP image.", "danger")
            return redirect(url_for("masjid_settings"))
        try:
            logo, on_dark = save_logo(upload.read(), BRANDING_DIR)
        except ValueError as exc:
            flash(str(exc), "danger")
            return redirect(url_for("masjid_settings"))
        update_row(db(), "settings", 1, {"logo_filename": logo, "logo_on_dark_filename": on_dark,
                                         "updated_at": utcnow_iso()})
        if old[0] != logo:
            remove_branding_files(BRANDING_DIR, *old)
        flash("Logo updated. TVs show it after their next sync.", "success")
        return redirect(url_for("masjid_settings"))

    @app.route("/admin/qr.png")
    @login_required
    def qr_preview():
        data = request.args.get("data", "")[:500] or " "
        img = qrcode.make(data, box_size=8, border=2)
        buf = io.BytesIO()
        img.save(buf, "PNG")
        buf.seek(0)
        return send_file(buf, mimetype="image/png", max_age=0)


# ===================================================================== TV API

def register_api_routes(app):

    @app.route("/api/v1/public/prayer-times")
    def api_public_times():
        """Read-only feed for the masjid website widget (static/widget.js). No key needed:
        it contains only what the TVs show publicly."""
        conn = db()
        settings = get_settings(conn)
        aladhan = get_aladhan_settings(conn)
        today = masjid_today(settings)
        days_n = parse_int(request.args.get("days"), 7, 1, 31)
        end = today + timedelta(days=days_n - 1)
        rows = models.get_prayer_rows(conn, today.isoformat(), end.isoformat())
        engine = IqamahEngine(list_rules(conn), models.list_overrides(conn, today.isoformat(), end.isoformat()))
        jumuah = list_jumuah(conn)
        days = [build_day(d, r, engine, jumuah) for d, r in sorted(rows.items())]
        ramadan_summary = ramadan.annotate(days, settings)
        offset = int(aladhan["hijri_offset"] or 0)
        if offset:
            for d in days:  # same -2..+2 day adjustment the TVs use
                parts = d["hijri"].split(" ")
                if parts and parts[0].isdigit() and 1 <= int(parts[0]) + offset <= 29:
                    parts[0] = str(int(parts[0]) + offset)
                    d["hijri"] = " ".join(parts)
        body = {
            "masjid": settings["masjid_name"],
            "timezone": settings["timezone"],
            "today": today.isoformat(),
            "days": days,
            "jumuah": [{"label": j["label"], "time": normalize_hhmm(j["khutbah_time"])} for j in jumuah],
            "upcoming_iqamah_changes": build_sync_changes(conn, settings, today),
            "ramadan": ramadan_summary,
        }
        resp = jsonify(body)
        resp.headers["Access-Control-Allow-Origin"] = "*"
        resp.headers["Cache-Control"] = "public, max-age=300"
        return resp

    @app.route("/api/v1/tv/pair", methods=["POST"])
    def api_pair():
        body = request.get_json(silent=True) or {}
        code = str(body.get("screen_code", "")).strip()
        pin = str(body.get("pin", "")).strip()
        if not code or not pin:
            return jsonify({"error": "screen_code and pin are required"}), 400
        conn = db()
        screen = get_screen_by_code(conn, code)
        if screen is None:
            return jsonify({"error": "unknown screen code"}), 404
        if screen["pair_failures"] >= MAX_PAIR_FAILURES:
            return jsonify({"error": "pairing locked; regenerate the PIN in the admin panel"}), 423
        if not hmac.compare_digest(screen["pairing_pin"], pin):
            update_row(conn, "screens", screen["id"], {"pair_failures": screen["pair_failures"] + 1})
            return jsonify({"error": "wrong PIN"}), 403
        update_row(conn, "screens", screen["id"], {"pair_failures": 0})
        return jsonify({"screen_code": screen["screen_code"], "api_key": screen["api_key"],
                        "screen_name": screen["name"]})

    @app.route("/api/v1/tv/<screen_code>/sync", methods=["GET", "POST"])
    def api_sync(screen_code):
        conn = db()
        screen = get_screen_by_code(conn, screen_code)
        if screen is None:
            return jsonify({"error": "unknown screen code"}), 404
        key = request.headers.get("X-API-Key", "")
        if not key or not hmac.compare_digest(screen["api_key"], key):
            return jsonify({"error": "invalid API key"}), 401

        body = request.get_json(silent=True) or {}
        telemetry = {**request.args.to_dict(), **body}
        app_version = str(telemetry.get("app_version", ""))[:40] or screen["app_version"]
        ip_address = str(telemetry.get("ip_address", ""))[:64] or request.remote_addr
        days_ahead = parse_int(request.args.get("days_ahead"), 14, 1, 45)

        payload = build_sync_payload(conn, screen, base_url(), days_ahead=days_ahead)
        seen = {"last_seen": utcnow_iso(), "app_version": app_version, "ip_address": ip_address,
                "force_refresh": 0}
        crash_report = str(body.get("crash_report") or "").strip()
        if crash_report:  # TV app 1.5.3+: the last crash, sent once after it happens
            seen.update({
                "last_crash_at": parse_crash_time(body.get("crash_at")),
                "last_crash_report": crash_report[:MAX_CRASH_REPORT],
                "crash_count": (screen["crash_count"] or 0) + 1,
            })
        update_row(conn, "screens", screen["id"], seen)
        response = jsonify(payload)
        response.headers["Cache-Control"] = "no-store"
        return response


application = create_app()

if __name__ == "__main__":
    # Local development only. PythonAnywhere uses wsgi.py.
    application.config["SESSION_COOKIE_SECURE"] = False
    application.run(debug=True, port=5000)
