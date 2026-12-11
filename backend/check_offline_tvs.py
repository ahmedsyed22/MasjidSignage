"""Scheduled check that emails the admins when a TV goes offline.

Switch it on in the admin portal: Settings -> TV offline alerts.

PythonAnywhere's Tasks tab: add two HOURLY tasks with the command below, one at minute 10
and one at minute 40, so a TV is checked every 30 minutes:
    /home/<username>/.virtualenvs/<env>/bin/python /home/<username>/masjid-signage/backend/check_offline_tvs.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import models  # noqa: E402
from utils import offline_alert  # noqa: E402


def main():
    conn = models.get_connection()
    try:
        status = offline_alert.run(conn, models.DB_PATH)
    finally:
        conn.close()
    print(status)
    return 1 if status.startswith("FAILED") else 0


if __name__ == "__main__":
    sys.exit(main())
