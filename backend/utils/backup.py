"""Nightly copy of the database (settings, screens, rules, times; not uploaded images).

cron_sync.py calls run() every day. Copies go to ~/masjid-backups/daily, outside the web
folder because they contain password hashes and TV keys. deploy/fetch-backup.ps1 downloads
the newest one to the PC.
"""
import os
import re
import sqlite3

KEEP = 14
NAME_RE = re.compile(r"masjid-\d{4}-\d{2}-\d{2}\.db")


def backup_dir():
    root = os.environ.get("MASJID_BACKUPS") or os.path.join(os.path.expanduser("~"), "masjid-backups")
    return os.path.join(root, "daily")


def run(conn, day, folder=None):
    """Save masjid-<day>.db, check it, and keep only the newest KEEP copies. Returns its path."""
    folder = folder or backup_dir()
    os.makedirs(folder, mode=0o700, exist_ok=True)
    target = os.path.join(folder, f"masjid-{day.isoformat()}.db")
    part = target + ".part"
    if os.path.exists(part):
        os.remove(part)
    os.close(os.open(part, os.O_WRONLY | os.O_CREAT, 0o600))  # private from the start
    copy = sqlite3.connect(part)
    try:
        conn.backup(copy)  # consistent even while the site is in use
        if copy.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise sqlite3.DatabaseError("the copy failed its integrity check")
    finally:
        copy.close()
    os.replace(part, target)
    for name in sorted(n for n in os.listdir(folder) if NAME_RE.fullmatch(n))[:-KEEP]:
        os.remove(os.path.join(folder, name))
    return target
