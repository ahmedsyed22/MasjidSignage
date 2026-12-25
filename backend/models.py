"""SQLite data layer for the Masjid Signage backend.

Uses the standard-library sqlite3 module only (no ORM) so it runs on any
PythonAnywhere plan without extra packages.
"""
import os
import secrets
import sqlite3
from datetime import datetime, timezone

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("MASJID_DB_PATH", os.path.join(BASE_DIR, "masjid.db"))

PRAYERS = ["fajr", "dhuhr", "asr", "maghrib", "isha"]
ALL_TIMES = ["fajr", "sunrise", "dhuhr", "asr", "maghrib", "isha"]
PRAYER_NAMES = {
    "fajr": "Fajr",
    "sunrise": "Sunrise",
    "dhuhr": "Dhuhr",
    "asr": "Asr",
    "maghrib": "Maghrib",
    "isha": "Isha",
    "jumuah": "Jumu'ah",
}
ADHAN_AUDIO_MODES = ["off", "chime", "full_adhan"]
IQAMAH_AUDIO_MODES = ["off", "chime"]
ORIENTATIONS = {
    "landscape": "Landscape (normal)",
    "portrait_cw": "Portrait – TV turned clockwise",
    "portrait_ccw": "Portrait – TV turned counter-clockwise",
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS admin_users (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  username TEXT UNIQUE NOT NULL,
  password_hash TEXT NOT NULL,
  session_version INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS login_failures (
  address TEXT NOT NULL,
  failed_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  masjid_name TEXT NOT NULL,
  timezone TEXT NOT NULL DEFAULT 'America/New_York',
  ticker_message TEXT NOT NULL DEFAULT '',
  takeover_message TEXT NOT NULL DEFAULT 'Please Silence Your Phones & Straighten the Rows',
  welcome_title TEXT NOT NULL DEFAULT 'Welcome',
  welcome_text TEXT NOT NULL DEFAULT '',
  donation_url TEXT NOT NULL DEFAULT '',
  donation_label TEXT NOT NULL DEFAULT 'Scan to Support Your Masjid',
  iqamah_alert_lookahead_days INTEGER NOT NULL DEFAULT 7,
  takeover_minutes_fajr INTEGER,
  takeover_minutes_dhuhr INTEGER,
  takeover_minutes_asr INTEGER,
  takeover_minutes_maghrib INTEGER,
  takeover_minutes_isha INTEGER,
  takeover_minutes_jumuah INTEGER,
  custom_adhan_chime TEXT,
  custom_adhan_full TEXT,
  custom_iqamah_chime TEXT,
  logo_filename TEXT,
  logo_on_dark_filename TEXT,
  ramadan_mode TEXT NOT NULL DEFAULT 'auto',
  ramadan_start TEXT,
  ramadan_days INTEGER NOT NULL DEFAULT 30,
  imsak_minutes INTEGER NOT NULL DEFAULT 10,
  taraweeh_time TEXT,
  taraweeh_nights TEXT NOT NULL DEFAULT '',
  eid_times TEXT NOT NULL DEFAULT '',
  iqamah_countdown_minutes INTEGER NOT NULL DEFAULT 5,
  iqamah_countdown_message TEXT NOT NULL DEFAULT 'Please silence your phones and straighten the rows',
  offline_alert_enabled INTEGER NOT NULL DEFAULT 0,
  offline_alert_emails TEXT NOT NULL DEFAULT '',
  offline_alert_minutes INTEGER NOT NULL DEFAULT 30,
  offline_alert_checked_at TEXT,
  offline_alert_status TEXT,
  crash_reports_enabled INTEGER NOT NULL DEFAULT 0,
  display_theme TEXT NOT NULL DEFAULT 'emerald',
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS aladhan_settings (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  latitude REAL NOT NULL,
  longitude REAL NOT NULL,
  method INTEGER NOT NULL DEFAULT 2,
  school INTEGER NOT NULL DEFAULT 0,
  hijri_offset INTEGER NOT NULL DEFAULT 0 CHECK (hijri_offset BETWEEN -2 AND 2),
  last_sync_at TEXT,
  last_sync_status TEXT
);

CREATE TABLE IF NOT EXISTS screens (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL,
  location TEXT NOT NULL DEFAULT '',
  screen_code TEXT UNIQUE NOT NULL,
  api_key TEXT UNIQUE NOT NULL,
  pairing_pin TEXT NOT NULL,
  pair_failures INTEGER NOT NULL DEFAULT 0,
  last_seen TEXT,
  app_version TEXT,
  ip_address TEXT,
  force_refresh INTEGER NOT NULL DEFAULT 0,
  enable_iqamah_takeover INTEGER NOT NULL DEFAULT 1,
  takeover_duration_minutes INTEGER NOT NULL DEFAULT 10,
  adhan_audio_mode TEXT NOT NULL DEFAULT 'off'
      CHECK (adhan_audio_mode IN ('off','chime','full_adhan')),
  iqamah_audio_mode TEXT NOT NULL DEFAULT 'off'
      CHECK (iqamah_audio_mode IN ('off','chime')),
  volume_percent INTEGER NOT NULL DEFAULT 80 CHECK (volume_percent BETWEEN 0 AND 100),
  orientation TEXT NOT NULL DEFAULT 'landscape',
  show_flyers INTEGER NOT NULL DEFAULT 1,
  times_page_seconds INTEGER NOT NULL DEFAULT 30,
  show_donations INTEGER NOT NULL DEFAULT 1,
  show_announcements INTEGER NOT NULL DEFAULT 1,
  offline_alert_sent_at TEXT,
  last_crash_at TEXT,
  last_crash_report TEXT,
  crash_count INTEGER NOT NULL DEFAULT 0,
  display_theme TEXT NOT NULL DEFAULT '',
  large_times INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS prayer_times (
  date TEXT PRIMARY KEY,
  fajr TEXT NOT NULL,
  sunrise TEXT NOT NULL,
  dhuhr TEXT NOT NULL,
  asr TEXT NOT NULL,
  maghrib TEXT NOT NULL,
  isha TEXT NOT NULL,
  hijri_day INTEGER,
  hijri_month TEXT,
  hijri_year INTEGER,
  source TEXT NOT NULL DEFAULT 'aladhan',
  manual_override INTEGER NOT NULL DEFAULT 0,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS iqamah_rules (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  prayer TEXT NOT NULL CHECK (prayer IN ('fajr','dhuhr','asr','maghrib','isha')),
  mode TEXT NOT NULL CHECK (mode IN ('offset','fixed')),
  offset_minutes INTEGER,
  fixed_time TEXT,
  rounding_minutes INTEGER NOT NULL DEFAULT 0,
  effective_from TEXT,
  note TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS iqamah_overrides (
  date TEXT NOT NULL,
  prayer TEXT NOT NULL,
  iqamah_time TEXT NOT NULL,
  PRIMARY KEY (date, prayer)
);

CREATE TABLE IF NOT EXISTS jumuah_shifts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  label TEXT NOT NULL,
  khutbah_time TEXT NOT NULL,
  iqamah_time TEXT NOT NULL,
  sort_order INTEGER NOT NULL DEFAULT 0,
  active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS flyers (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  title TEXT NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('image','text')),
  image_filename TEXT,
  text_body TEXT,
  slide_seconds INTEGER NOT NULL DEFAULT 10,
  start_date TEXT,
  end_date TEXT,
  target_all INTEGER NOT NULL DEFAULT 1,
  active INTEGER NOT NULL DEFAULT 1,
  sort_order INTEGER NOT NULL DEFAULT 0,
  file_hash TEXT,
  show_slide INTEGER NOT NULL DEFAULT 1,
  show_ticker INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS flyer_screens (
  flyer_id INTEGER NOT NULL REFERENCES flyers(id) ON DELETE CASCADE,
  screen_id INTEGER NOT NULL REFERENCES screens(id) ON DELETE CASCADE,
  PRIMARY KEY (flyer_id, screen_id)
);

CREATE TABLE IF NOT EXISTS donation_methods (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  label TEXT NOT NULL,
  url TEXT NOT NULL,
  sort_order INTEGER NOT NULL DEFAULT 0,
  active INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_rules_prayer ON iqamah_rules(prayer, effective_from);
"""


def utcnow_iso():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def get_connection(path=None):
    conn = sqlite3.connect(path or DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


# Columns added after the first release: (table, column, SQL type). Applied by migrate().
ADDED_COLUMNS = [
    ("settings", "logo_filename", "TEXT"),
    ("settings", "logo_on_dark_filename", "TEXT"),
    ("screens", "orientation", "TEXT NOT NULL DEFAULT 'landscape'"),
    ("screens", "show_flyers", "INTEGER NOT NULL DEFAULT 1"),
    ("screens", "times_page_seconds", "INTEGER NOT NULL DEFAULT 30"),
    ("settings", "ramadan_mode", "TEXT NOT NULL DEFAULT 'auto'"),
    ("settings", "ramadan_start", "TEXT"),
    ("settings", "ramadan_days", "INTEGER NOT NULL DEFAULT 30"),
    ("settings", "imsak_minutes", "INTEGER NOT NULL DEFAULT 10"),
    ("settings", "taraweeh_time", "TEXT"),
    ("settings", "taraweeh_nights", "TEXT NOT NULL DEFAULT ''"),
    ("settings", "eid_times", "TEXT NOT NULL DEFAULT ''"),
    ("screens", "show_donations", "INTEGER NOT NULL DEFAULT 1"),
    ("screens", "show_announcements", "INTEGER NOT NULL DEFAULT 1"),
    ("settings", "iqamah_countdown_minutes", "INTEGER NOT NULL DEFAULT 5"),
    ("settings", "iqamah_countdown_message", "TEXT NOT NULL DEFAULT 'Please silence your phones and straighten the rows'"),
    ("flyers", "show_slide", "INTEGER NOT NULL DEFAULT 1"),
    ("flyers", "show_ticker", "INTEGER NOT NULL DEFAULT 0"),
    ("settings", "offline_alert_enabled", "INTEGER NOT NULL DEFAULT 0"),
    ("settings", "offline_alert_emails", "TEXT NOT NULL DEFAULT ''"),
    ("settings", "offline_alert_minutes", "INTEGER NOT NULL DEFAULT 30"),
    ("settings", "offline_alert_checked_at", "TEXT"),
    ("settings", "offline_alert_status", "TEXT"),
    ("screens", "offline_alert_sent_at", "TEXT"),
    ("admin_users", "session_version", "INTEGER NOT NULL DEFAULT 0"),
    ("settings", "crash_reports_enabled", "INTEGER NOT NULL DEFAULT 0"),
    ("screens", "last_crash_at", "TEXT"),
    ("screens", "last_crash_report", "TEXT"),
    ("screens", "crash_count", "INTEGER NOT NULL DEFAULT 0"),
    ("settings", "display_theme", "TEXT NOT NULL DEFAULT 'emerald'"),
    ("screens", "display_theme", "TEXT NOT NULL DEFAULT ''"),
    ("screens", "large_times", "INTEGER NOT NULL DEFAULT 0"),
]


def migrate(conn):
    """Bring an existing database up to date (safe to repeat): new tables, then new columns."""
    conn.executescript(SCHEMA)  # every CREATE is IF NOT EXISTS
    for table, column, sql_type in ADDED_COLUMNS:
        existing = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
        if existing and column not in existing:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {sql_type}")
    conn.commit()


def create_schema(conn):
    conn.executescript(SCHEMA)
    migrate(conn)


def new_api_key():
    return secrets.token_urlsafe(32)


def new_pairing_pin():
    return f"{secrets.randbelow(1_000_000):06d}"


# ---------------------------------------------------------------- settings ---

def get_settings(conn):
    return conn.execute("SELECT * FROM settings WHERE id = 1").fetchone()


def get_aladhan_settings(conn):
    return conn.execute("SELECT * FROM aladhan_settings WHERE id = 1").fetchone()


def update_row(conn, table, row_id, values):
    """UPDATE <table> SET k=v... WHERE id=row_id. Column names come from code, never user input."""
    if not values:
        return
    cols = ", ".join(f"{k} = ?" for k in values)
    conn.execute(f"UPDATE {table} SET {cols} WHERE id = ?", [*values.values(), row_id])
    conn.commit()


# ----------------------------------------------------------------- screens ---

def list_screens(conn):
    return conn.execute("SELECT * FROM screens ORDER BY name").fetchall()


def get_screen(conn, screen_id):
    return conn.execute("SELECT * FROM screens WHERE id = ?", (screen_id,)).fetchone()


def get_screen_by_code(conn, code):
    return conn.execute(
        "SELECT * FROM screens WHERE screen_code = ? COLLATE NOCASE", (code,)
    ).fetchone()


def create_screen(conn, name, location, screen_code, **opts):
    cur = conn.execute(
        """INSERT INTO screens (name, location, screen_code, api_key, pairing_pin,
               enable_iqamah_takeover, takeover_duration_minutes, adhan_audio_mode,
               iqamah_audio_mode, volume_percent, orientation, show_flyers, times_page_seconds,
               show_donations, show_announcements, large_times, created_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            name,
            location,
            screen_code.upper(),
            new_api_key(),
            new_pairing_pin(),
            int(opts.get("enable_iqamah_takeover", 1)),
            int(opts.get("takeover_duration_minutes", 10)),
            opts.get("adhan_audio_mode", "off"),
            opts.get("iqamah_audio_mode", "off"),
            int(opts.get("volume_percent", 80)),
            opts.get("orientation", "landscape"),
            int(opts.get("show_flyers", 1)),
            int(opts.get("times_page_seconds", 30)),
            int(opts.get("show_donations", 1)),
            int(opts.get("show_announcements", 1)),
            int(opts.get("large_times", 0)),
            utcnow_iso(),
        ),
    )
    conn.commit()
    return cur.lastrowid


# ------------------------------------------------------------ prayer times ---

def get_prayer_row(conn, date_str):
    return conn.execute("SELECT * FROM prayer_times WHERE date = ?", (date_str,)).fetchone()


def get_prayer_rows(conn, start_date, end_date):
    rows = conn.execute(
        "SELECT * FROM prayer_times WHERE date BETWEEN ? AND ? ORDER BY date",
        (start_date, end_date),
    ).fetchall()
    return {r["date"]: r for r in rows}


def upsert_prayer_row(conn, row, source, respect_manual=True):
    """Insert or replace a day's Adhan times. Returns 'inserted', 'updated' or 'skipped'."""
    existing = get_prayer_row(conn, row["date"])
    if existing and respect_manual and existing["manual_override"]:
        return "skipped"
    values = (
        row["fajr"], row["sunrise"], row["dhuhr"], row["asr"], row["maghrib"], row["isha"],
        row.get("hijri_day"), row.get("hijri_month"), row.get("hijri_year"),
        source, utcnow_iso(),
    )
    if existing:
        conn.execute(
            """UPDATE prayer_times SET fajr=?, sunrise=?, dhuhr=?, asr=?, maghrib=?, isha=?,
                   hijri_day=COALESCE(?, hijri_day), hijri_month=COALESCE(?, hijri_month),
                   hijri_year=COALESCE(?, hijri_year), source=?, updated_at=?
               WHERE date=?""",
            (*values, row["date"]),
        )
        return "updated"
    conn.execute(
        """INSERT INTO prayer_times (fajr, sunrise, dhuhr, asr, maghrib, isha,
               hijri_day, hijri_month, hijri_year, source, updated_at, date)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
        (*values, row["date"]),
    )
    return "inserted"


# ------------------------------------------------------------ iqamah rules ---

def list_rules(conn):
    return conn.execute(
        """SELECT * FROM iqamah_rules
           ORDER BY CASE prayer WHEN 'fajr' THEN 1 WHEN 'dhuhr' THEN 2 WHEN 'asr' THEN 3
                    WHEN 'maghrib' THEN 4 ELSE 5 END,
                    COALESCE(effective_from, '0000-00-00')"""
    ).fetchall()


def list_overrides(conn, start_date, end_date):
    rows = conn.execute(
        "SELECT * FROM iqamah_overrides WHERE date BETWEEN ? AND ?", (start_date, end_date)
    ).fetchall()
    return {(r["date"], r["prayer"]): r["iqamah_time"] for r in rows}


def list_jumuah(conn, active_only=True):
    sql = "SELECT * FROM jumuah_shifts"
    if active_only:
        sql += " WHERE active = 1"
    return conn.execute(sql + " ORDER BY sort_order, khutbah_time").fetchall()


def list_donation_methods(conn, active_only=True):
    sql = "SELECT * FROM donation_methods"
    if active_only:
        sql += " WHERE active = 1"
    return conn.execute(sql + " ORDER BY sort_order, id").fetchall()
