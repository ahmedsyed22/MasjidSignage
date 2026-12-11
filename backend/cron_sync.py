"""Daily database backup and scheduled Aladhan import for PythonAnywhere's Scheduled Tasks tab.

PythonAnywhere schedules tasks daily or hourly, not monthly, so schedule this
DAILY. The script decides whether an import is needed:

  * always on the 1st of the month (in the masjid's timezone), or
  * whenever fewer than 35 future days are loaded, or
  * when run with --force.

It imports the current month and the next two months, so TVs always have
at least a month of times cached. Days the admin edited by hand
(manual_override) are never overwritten.

Every run first saves a copy of the database (utils/backup.py). If the backup or import
fails, or the new times look wrong, the TV offline alert recipients get an email.

Scheduled task command (one line):
    /home/<username>/.virtualenvs/masjid/bin/python /home/<username>/masjid-signage/backend/cron_sync.py
"""
import os
import sys
from datetime import timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import models  # noqa: E402
from models import get_connection, get_settings  # noqa: E402
from utils import aladhan_sync, backup, offline_alert  # noqa: E402
from utils.payload import masjid_today  # noqa: E402

MIN_FUTURE_DAYS = 35


def needs_sync(conn, today):
    loaded = conn.execute(
        "SELECT COUNT(*) FROM prayer_times WHERE date BETWEEN ? AND ?",
        (today.isoformat(), (today + timedelta(days=MIN_FUTURE_DAYS - 1)).isoformat()),
    ).fetchone()[0]
    return today.day == 1 or loaded < MIN_FUTURE_DAYS, loaded


def main(argv):
    conn = get_connection()
    problems = []
    try:
        today = masjid_today(get_settings(conn))
        try:
            print(f"Backup saved: {backup.run(conn, today)}")
        except Exception as exc:  # a failed backup must not stop the import
            problems.append(f"The nightly database backup failed: {exc}")

        due, loaded = needs_sync(conn, today)
        if not due and "--force" not in argv:
            print(f"{today}: {loaded} future days already loaded; nothing to do.")
        else:
            try:
                summary = aladhan_sync.sync_months(conn, list(aladhan_sync.months_from(today, 3)))
                print(summary["status"])
                problems += [f"Please check the prayer times: {w}" for w in summary["warnings"]]
            except Exception as exc:
                problems.append(f"The prayer times import failed: {exc}\n"
                                f"{loaded} of the next {MIN_FUTURE_DAYS} days are loaded. It tries again tomorrow.")

        if problems:
            text = "\n\n".join(problems[:10])
            print(text, file=sys.stderr)
            print(offline_alert.notify(conn, models.DB_PATH, "the nightly update needs attention", text + "\n"))
            return 1
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
