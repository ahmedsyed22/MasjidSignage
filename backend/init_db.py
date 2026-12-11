"""Create the SQLite database and seed sample data.

Usage (PythonAnywhere Bash console, inside the virtualenv):
    cd ~/masjid-signage/backend
    python init_db.py                      # creates masjid.db, prints admin password
    ADMIN_PASSWORD='choose-a-long-one' python init_db.py
    python init_db.py --reset              # DELETE everything and start over

Safe to run twice: without --reset it only creates what is missing.
"""
import os
import secrets
import sys

from werkzeug.security import generate_password_hash

import models
from models import create_schema, get_connection, utcnow_iso

SAMPLE_LAT, SAMPLE_LNG = 42.6526, -73.7562   # Albany, NY – change in Admin → Location


def seed(conn, admin_password=None, quiet=False):
    now = utcnow_iso()
    out = {}

    if conn.execute("SELECT COUNT(*) FROM admin_users").fetchone()[0] == 0:
        password = admin_password or secrets.token_urlsafe(12)
        conn.execute("INSERT INTO admin_users (username, password_hash, created_at) VALUES (?,?,?)",
                     ("admin", generate_password_hash(password), now))
        out["admin_password"] = password

    if conn.execute("SELECT COUNT(*) FROM settings").fetchone()[0] == 0:
        conn.execute(
            """INSERT INTO settings (id, masjid_name, timezone, ticker_message, takeover_message,
                   welcome_title, welcome_text, donation_url, donation_label,
                   iqamah_alert_lookahead_days, takeover_minutes_fajr, takeover_minutes_isha,
                   takeover_minutes_jumuah, updated_at)
               VALUES (1,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                "Masjid As-Salam",
                "America/New_York",
                "Welcome to Masjid As-Salam • Weekend Islamic School registration is open • "
                "Please park only in marked spaces",
                "Please Silence Your Phones & Straighten the Rows",
                "Welcome to the House of Allah",
                "“Indeed, prayer has been decreed upon the believers a decree of specified times.” "
                "— Qur'an 4:103",
                "https://example.org/donate",
                "Scan to Support Your Masjid",
                7, 15, 15, 20, now,
            ),
        )

    if conn.execute("SELECT COUNT(*) FROM aladhan_settings").fetchone()[0] == 0:
        conn.execute("INSERT INTO aladhan_settings (id, latitude, longitude, method, school, hijri_offset)"
                     " VALUES (1,?,?,2,0,0)", (SAMPLE_LAT, SAMPLE_LNG))

    if conn.execute("SELECT COUNT(*) FROM screens").fetchone()[0] == 0:
        models.create_screen(conn, "Main Prayer Hall", "Ground floor, front wall", "HALL-01",
                             enable_iqamah_takeover=1, takeover_duration_minutes=10,
                             adhan_audio_mode="chime", iqamah_audio_mode="chime", volume_percent=60)
        models.create_screen(conn, "Main Lobby", "Entrance", "LOBBY-01",
                             enable_iqamah_takeover=1, takeover_duration_minutes=10,
                             adhan_audio_mode="full_adhan", iqamah_audio_mode="off", volume_percent=85)

    if conn.execute("SELECT COUNT(*) FROM iqamah_rules").fetchone()[0] == 0:
        rules = [
            ("fajr", "offset", 20, None, 5, "Adhan + 20, rounded to 5 min"),
            ("dhuhr", "fixed", None, "13:30", 0, "Fixed"),
            ("asr", "offset", 15, None, 5, "Adhan + 15, rounded to 5 min"),
            ("maghrib", "offset", 5, None, 0, "Adhan + 5"),
            ("isha", "fixed", None, "19:45", 0, "Fixed winter time"),
        ]
        for prayer, mode, offset, fixed, rounding, note in rules:
            conn.execute(
                """INSERT INTO iqamah_rules (prayer, mode, offset_minutes, fixed_time, rounding_minutes,
                       effective_from, note, created_at) VALUES (?,?,?,?,?,NULL,?,?)""",
                (prayer, mode, offset, fixed, rounding, note, now))

    if conn.execute("SELECT COUNT(*) FROM jumuah_shifts").fetchone()[0] == 0:
        conn.execute("INSERT INTO jumuah_shifts (label, khutbah_time, iqamah_time, sort_order) VALUES (?,?,?,?)",
                     ("Jumu'ah 1", "12:30", "13:00", 1))
        conn.execute("INSERT INTO jumuah_shifts (label, khutbah_time, iqamah_time, sort_order) VALUES (?,?,?,?)",
                     ("Jumu'ah 2", "13:30", "14:00", 2))

    if conn.execute("SELECT COUNT(*) FROM flyers").fetchone()[0] == 0:
        samples = [
            ("Weekly Halaqa", "Every Thursday after Isha in the main hall. All are welcome.", 1),
            ("Youth Night", "Friday nights after Maghrib — games, dinner and a short reminder for ages 12–18.", 2),
            ("Volunteers Needed", "Help with Saturday cleaning and the food pantry. Sign up at the front desk.", 3),
        ]
        for title, text, order in samples:
            conn.execute(
                """INSERT INTO flyers (title, kind, text_body, slide_seconds, target_all, active,
                       sort_order, created_at) VALUES (?, 'text', ?, 10, 1, 1, ?, ?)""",
                (title, text, order, now))

    conn.commit()
    if not quiet:
        print_summary(conn, out)
    return out


def print_summary(conn, out):
    print(f"Database ready: {models.DB_PATH}")
    if "admin_password" in out:
        print("\n  Admin login  →  username: admin")
        print(f"                  password: {out['admin_password']}")
        print("  Write this down now and change it under Admin → Password.\n")
    print("Screens (pair each TV with its code + PIN):")
    for s in conn.execute("SELECT name, screen_code, pairing_pin FROM screens ORDER BY id"):
        print(f"  {s['screen_code']:<10} PIN {s['pairing_pin']}   {s['name']}")
    print("\nNext: open /admin → Location, set your coordinates, then press "
          "“Import Current & Next Month from Aladhan”.")


def main():
    if "--reset" in sys.argv and os.path.exists(models.DB_PATH):
        answer = input(f"Delete {models.DB_PATH} and ALL data? Type YES: ")
        if answer != "YES":
            print("Cancelled.")
            return
        os.remove(models.DB_PATH)
    conn = get_connection()
    create_schema(conn)
    seed(conn, admin_password=os.environ.get("ADMIN_PASSWORD"))
    conn.close()


if __name__ == "__main__":
    main()
