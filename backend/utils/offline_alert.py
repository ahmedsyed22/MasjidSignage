"""Email the admins when a TV stops checking in, and again when it is back.

TVs sync every 5 minutes, which updates screens.last_seen. check_offline_tvs.py calls run()
on a schedule; screens.offline_alert_sent_at remembers which TVs were already reported, so
each outage sends one email, not one per check.

The mailbox password lives in smtp.json next to the database (git-ignored, server only).
It is written by Settings -> TV offline alerts and is never shown again.
"""
import json
import os
import re
import smtplib
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from zoneinfo import ZoneInfo

import models

# Fixed servers on purpose: a free-text host would let the saved password be sent anywhere.
PROVIDERS = {
    "gmail": ("Gmail", "smtp.gmail.com"),
    "yahoo": ("Yahoo Mail", "smtp.mail.yahoo.com"),
}
SMTP_PORT = 465
MAX_RECIPIENTS = 10
EMAIL_RE = re.compile(r"[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+")


def parse_emails(text):
    """'a@x.org, b@y.org' (commas, semicolons, spaces or lines) -> list. ValueError if one is wrong."""
    emails = list(dict.fromkeys(e for e in re.split(r"[\s,;]+", text or "") if e))
    for e in emails:
        if not EMAIL_RE.fullmatch(e):
            raise ValueError(f"“{e[:80]}” is not an email address.")
    if len(emails) > MAX_RECIPIENTS:
        raise ValueError(f"Use at most {MAX_RECIPIENTS} email addresses.")
    return emails


# ------------------------------------------------------------ mailbox login ---

def smtp_path(db_path):
    return os.path.join(os.path.dirname(os.path.abspath(db_path)), "smtp.json")


def load_smtp(db_path):
    try:
        with open(smtp_path(db_path), encoding="utf-8") as fh:
            cfg = json.load(fh)
    except (OSError, ValueError):
        return None
    ok = isinstance(cfg, dict) and cfg.get("provider") in PROVIDERS and cfg.get("user") and cfg.get("password")
    return cfg if ok else None


def save_smtp(db_path, provider, user, password):
    fd = os.open(smtp_path(db_path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump({"provider": provider, "user": user, "password": password}, fh)


def send_email(cfg, recipients, subject, body):
    msg = EmailMessage()
    msg["Subject"] = " ".join(subject.split())
    msg["From"] = cfg["user"]
    msg["To"] = ", ".join(recipients)
    # Mail services may reject or hide messages without these two.
    msg["Date"] = formatdate()
    msg["Message-ID"] = make_msgid(domain=cfg["user"].split("@")[1])
    msg.set_content(body)
    with smtplib.SMTP_SSL(PROVIDERS[cfg["provider"]][1], SMTP_PORT, timeout=20) as smtp:
        smtp.login(cfg["user"], cfg["password"])
        smtp.send_message(msg)


def explain(exc):
    """A mail error in plain words."""
    if isinstance(exc, smtplib.SMTPAuthenticationError):
        return "the email address or app password was not accepted"
    if isinstance(exc, smtplib.SMTPRecipientsRefused):
        return "the mail server refused the recipient address"
    return f"could not send through the mail server ({type(exc).__name__})"


def notify(conn, db_path, subject, body):
    """Email the alert recipients about another problem. Returns a line for the task log."""
    settings = models.get_settings(conn)
    cfg, recipients = load_smtp(db_path), settings["offline_alert_emails"].split()
    if not (settings["offline_alert_enabled"] and cfg and recipients):
        return "No email sent: alerts are off or not set up."
    try:
        send_email(cfg, recipients, f"{settings['masjid_name']}: {subject}", body)
    except (OSError, smtplib.SMTPException) as exc:
        return f"FAILED to send email: {explain(exc)}."
    return f"Emailed: {subject}"


# ------------------------------------------------------------------- check ---

def _parse(iso):
    return datetime.fromisoformat(iso.replace("Z", "+00:00"))


def _local(moment, tz):
    t = moment.astimezone(tz)
    return f"{t.strftime('%A, %B')} {t.day} at {t.hour % 12 or 12}:{t.minute:02d} {'AM' if t.hour < 12 else 'PM'}"


def _duration(delta):
    minutes = int(delta.total_seconds() // 60)
    if minutes < 120:
        return f"{minutes} minutes"
    if minutes < 2880:
        return f"{minutes // 60} hours"
    return f"{minutes // 1440} days"


def _label(s):
    return f"{s['name']} ({s['screen_code']})" + (f", {s['location']}" if s["location"] else "")


def compose(masjid, down, back, paired_count, all_down, now, tz):
    """(subject, body) for TVs newly offline (down) and TVs that returned (back)."""
    lines = []
    if down:
        if all_down and paired_count > 1:
            subject = f"{masjid}: all {paired_count} TVs are offline"
            lines += ["None of the TVs are checking in. The masjid's internet or power is probably out.", ""]
        elif len(down) == 1:
            subject = f"{masjid}: {down[0]['name']} TV is offline"
        else:
            subject = f"{masjid}: {len(down)} TVs are offline"
        lines.append("Offline:")
        for s in down:
            seen = _parse(s["last_seen"])
            lines.append(f"  - {_label(s)}")
            lines.append(f"    Last checked in {_local(seen, tz)} ({_duration(now - seen)} ago)")
        lines += ["", "What to check:",
                  "  1. Is the TV box plugged in, with its light on?",
                  "  2. Is the masjid's Wi-Fi working?",
                  "  3. Unplug the box for 10 seconds and plug it back in. The app starts by itself.",
                  "", "If the TV is only missing internet, it keeps showing the correct prayer times",
                  "from its saved timetable for about a month.",
                  "", "You will get one more email when it is back online."]
    else:
        subject = (f"{masjid}: {back[0]['name']} TV is back online" if len(back) == 1
                   else f"{masjid}: {len(back)} TVs are back online")
    if back:
        lines += ["", "Back online:"] if lines else ["Back online:"]
        lines += [f"  - {_label(s)}" for s in back]
    return subject, "\n".join(lines) + "\n"


def run(conn, db_path, now=None, send=send_email):
    """One check. Returns a status line, also saved for the Settings page."""
    settings = models.get_settings(conn)
    if not settings["offline_alert_enabled"]:
        return "TV offline alerts are switched off."
    now = now or datetime.now(timezone.utc)
    limit = timedelta(minutes=settings["offline_alert_minutes"])
    paired = [s for s in models.list_screens(conn) if s["last_seen"]]  # never-paired TVs are not "offline"
    offline = [s for s in paired if now - _parse(s["last_seen"]) >= limit]
    offline_ids = {s["id"] for s in offline}
    down = [s for s in offline if not s["offline_alert_sent_at"]]
    back = [s for s in paired if s["offline_alert_sent_at"] and s["id"] not in offline_ids]

    status = f"{len(paired) - len(offline)} of {len(paired)} TVs checking in."
    if down or back:
        cfg, recipients = load_smtp(db_path), settings["offline_alert_emails"].split()
        try:
            if not cfg or not recipients:
                raise ValueError("no mailbox or recipient is set up")
            subject, body = compose(settings["masjid_name"], down, back, len(paired),
                                    len(offline) == len(paired), now, ZoneInfo(settings["timezone"]))
            send(cfg, recipients, subject, body)
        except (OSError, smtplib.SMTPException, ValueError) as exc:
            # Nothing is marked as reported, so the next check tries again.
            reason = str(exc) if isinstance(exc, ValueError) else explain(exc)
            status = f"FAILED to send email: {reason}."
        else:
            stamp = now.replace(microsecond=0).isoformat().replace("+00:00", "Z")
            conn.executemany("UPDATE screens SET offline_alert_sent_at = ? WHERE id = ?",
                             [(stamp, s["id"]) for s in down] + [(None, s["id"]) for s in back])
            status += f" Emailed: {subject}"
    conn.execute("UPDATE settings SET offline_alert_checked_at = ?, offline_alert_status = ? WHERE id = 1",
                 (now.replace(microsecond=0).isoformat().replace("+00:00", "Z"), status))
    conn.commit()
    return status
