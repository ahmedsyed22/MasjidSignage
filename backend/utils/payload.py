"""Builds the atomic JSON payload returned by /api/v1/tv/<screen_code>/sync."""
import os
import hashlib
import json
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from models import (
    PRAYERS, get_aladhan_settings, list_donation_methods, get_prayer_rows, get_settings, list_jumuah,
    list_overrides, list_rules,
)
from utils import ramadan, themes
from utils.prayer_engine import IqamahEngine, build_day, detect_upcoming_changes

SCHEMA_VERSION = 1


def masjid_today(settings, now_utc=None):
    now_utc = now_utc or datetime.now(timezone.utc)
    return now_utc.astimezone(ZoneInfo(settings["timezone"])).date()


def _hijri_for(date_obj, offset, rows):
    """Hijri date shown for a Gregorian date, applying the admin's -2..+2 day offset."""
    if offset == 0:
        return rows.get(date_obj.isoformat())
    shifted = rows.get((date_obj + timedelta(days=offset)).isoformat())
    if shifted is not None:
        return shifted
    base = rows.get(date_obj.isoformat())
    if base is None or not base["hijri_day"]:
        return base
    day = base["hijri_day"] + offset
    if 1 <= day <= 29:
        fake = dict(base)
        fake["hijri_day"] = day
        return fake
    return base


def static_url(base_url, folder, filename):
    if not filename:
        return None
    return f"{base_url.rstrip('/')}/static/uploads/{folder}/{filename}"


TV_RELEASE_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                               "static", "tv-version.json")


def tv_app_release(base_url=None):
    """Latest TV app build, from static/tv-version.json (written whenever a new tv.apk is uploaded).

    TVs compare version_code with their own and install the newer APK overnight.
    """
    try:
        with open(TV_RELEASE_FILE, encoding="utf-8") as fh:
            info = json.load(fh)
        code = int(info["version_code"])
        sha = str(info["sha256"]).lower()
    except (OSError, ValueError, KeyError, TypeError):
        return None
    release = {"version_code": code, "version_name": str(info.get("version_name", "")), "sha256": sha}
    if base_url is not None:
        release["url"] = f"{base_url.rstrip('/')}/static/{info.get('file', 'tv.apk')}"
    return release


def ticker_text(base, flyers):
    """The ticker message plus any announcements marked "also in the ticker" (title: text)."""
    parts = [base.strip()] if base and base.strip() else []
    for f in flyers:
        if f.get("ticker"):
            body = (f.get("text") or "").strip().replace("\n", " ")
            parts.append(f"{f['title']}: {body}" if body else f["title"])
    return "  •  ".join(parts)


def active_flyers(conn, screen_id, today_str):
    rows = conn.execute(
        """SELECT f.* FROM flyers f
           WHERE f.active = 1
             AND (f.start_date IS NULL OR f.start_date = '' OR f.start_date <= ?)
             AND (f.end_date IS NULL OR f.end_date = '' OR f.end_date >= ?)
             AND (f.target_all = 1 OR EXISTS (
                   SELECT 1 FROM flyer_screens fs WHERE fs.flyer_id = f.id AND fs.screen_id = ?))
           ORDER BY f.sort_order, f.id""",
        (today_str, today_str, screen_id),
    ).fetchall()
    return rows


def build_sync_payload(conn, screen, base_url, days_ahead=14, now_utc=None):
    settings = get_settings(conn)
    aladhan = get_aladhan_settings(conn)
    today = masjid_today(settings, now_utc)
    hijri_offset = int(aladhan["hijri_offset"] or 0)
    lookahead = max(0, int(settings["iqamah_alert_lookahead_days"] or 0))

    span = max(days_ahead, lookahead)
    range_start = today + timedelta(days=min(0, hijri_offset))
    range_end = today + timedelta(days=span + max(0, hijri_offset) + 1)
    rows = get_prayer_rows(conn, range_start.isoformat(), range_end.isoformat())
    overrides = list_overrides(conn, range_start.isoformat(), range_end.isoformat())
    engine = IqamahEngine(list_rules(conn), overrides)
    jumuah = list_jumuah(conn)

    days = []
    for i in range(days_ahead + 1):
        d = today + timedelta(days=i)
        row = rows.get(d.isoformat())
        if row is None:
            continue
        days.append(build_day(d.isoformat(), row, engine, jumuah,
                              hijri_row=_hijri_for(d, hijri_offset, rows)))

    changes = detect_upcoming_changes(rows, engine, today.isoformat(), lookahead)

    per_prayer = {}
    for key in PRAYERS + ["jumuah"]:
        value = settings[f"takeover_minutes_{key}"]
        per_prayer[key] = int(value) if value else int(screen["takeover_duration_minutes"])

    flyers = []
    for f in active_flyers(conn, screen["id"], today.isoformat()):
        flyers.append({
            "id": f["id"],
            "kind": f["kind"],
            "title": f["title"],
            "image_url": static_url(base_url, "flyers", f["image_filename"]) if f["kind"] == "image" else None,
            "text": f["text_body"] if f["kind"] == "text" else None,
            "slide_seconds": int(f["slide_seconds"]),
            "hash": f["file_hash"] or hashlib.sha256(
                f"{f['id']}:{f['title']}:{f['text_body']}".encode()).hexdigest(),
            "start_date": f["start_date"] or None,
            "end_date": f["end_date"] or None,
            # Announcements: a flyer can be a slide, a ticker line, or both.
            "slide": bool(f["show_slide"]) if "show_slide" in f.keys() else True,
            "ticker": bool(f["show_ticker"]) if "show_ticker" in f.keys() else False,
        })
    ramadan_summary = ramadan.annotate(days, settings)

    jumuah_list = [{"label": j["label"], "khutbah": j["khutbah_time"], "iqamah": j["khutbah_time"]}
                   for j in jumuah]

    payload = {
        "schema_version": SCHEMA_VERSION,
        "masjid": {
            "name": settings["masjid_name"],
            "timezone": settings["timezone"],
            "ticker_message": ticker_text(settings["ticker_message"], flyers),
            # Big gold countdown this many minutes before each Iqamah (0 = off), with this message.
            "iqamah_countdown_minutes": settings["iqamah_countdown_minutes"] if "iqamah_countdown_minutes" in settings.keys() else 5,
            "iqamah_countdown_message": settings["iqamah_countdown_message"] if "iqamah_countdown_message" in settings.keys() else "",
            "takeover_message": settings["takeover_message"],
            "welcome_title": settings["welcome_title"],
            "welcome_text": settings["welcome_text"],
            "iqamah_alert_lookahead_days": lookahead,
            "logo_url": static_url(base_url, "branding", settings["logo_filename"]),
            "logo_on_dark_url": static_url(base_url, "branding", settings["logo_on_dark_filename"]),
        },
        # Colours for this screen (its own theme, else the masjid's). Older TV apps ignore it.
        "theme": themes.payload_theme(
            settings["display_theme"] if "display_theme" in settings.keys() else None,
            screen["display_theme"] if "display_theme" in screen.keys() else None),
        "screen": {
            "screen_code": screen["screen_code"],
            "name": screen["name"],
            "location": screen["location"],
            "enable_iqamah_takeover": bool(screen["enable_iqamah_takeover"]),
            "takeover_duration_minutes": int(screen["takeover_duration_minutes"]),
            "takeover_minutes_by_prayer": per_prayer,
            "adhan_audio_mode": screen["adhan_audio_mode"],
            "iqamah_audio_mode": screen["iqamah_audio_mode"],
            "volume_percent": int(screen["volume_percent"]),
            "force_refresh": bool(screen["force_refresh"]),
            "orientation": screen["orientation"] if "orientation" in screen.keys() else "landscape",
            "show_flyers": bool(screen["show_flyers"]) if "show_flyers" in screen.keys() else True,
            "times_page_seconds": screen["times_page_seconds"] if "times_page_seconds" in screen.keys() else 30,
            "show_donations": bool(screen["show_donations"]) if "show_donations" in screen.keys() else True,
            "show_announcements": bool(screen["show_announcements"]) if "show_announcements" in screen.keys() else True,
            "large_times": bool(screen["large_times"]) if "large_times" in screen.keys() else False,
        },
        "audio": {
            "adhan_chime_url": static_url(base_url, "audio", settings["custom_adhan_chime"]),
            "adhan_full_url": static_url(base_url, "audio", settings["custom_adhan_full"]),
            "iqamah_chime_url": static_url(base_url, "audio", settings["custom_iqamah_chime"]),
        },
        "hijri": {"offset": hijri_offset,
                  "today": next((d["hijri"] for d in days if d["date"] == today.isoformat()), "")},
        "days": days,
        "jumuah": jumuah_list,
        "upcoming_iqamah_changes": changes,
        "flyers": flyers,
        "ramadan": ramadan_summary,
        # Several QR codes (card / Apple Pay / Google Pay, Venmo, Cash App, PayPal...).
        "donation_methods": [{"id": m["id"], "label": m["label"], "url": m["url"]}
                             for m in list_donation_methods(conn)],
        # Older TV apps show one QR: the first method, or the single donation URL.
        "donation_url": next((m["url"] for m in list_donation_methods(conn)), settings["donation_url"]),
        "donation_label": settings["donation_label"],
        # Newer TV app available? The TV downloads it and installs it itself between 1 and 3 AM.
        "app_update": tv_app_release(base_url),
    }
    digest_source = json.dumps(payload, sort_keys=True, default=str).encode()
    payload["config_hash"] = hashlib.sha256(digest_source).hexdigest()
    payload["generated_at"] = (now_utc or datetime.now(timezone.utc)).replace(
        microsecond=0).isoformat().replace("+00:00", "Z")
    return payload


def upcoming_changes(conn, settings, today):
    """Upcoming Iqamah change alerts (same as the TVs show), for the public website feed."""
    lookahead = max(0, int(settings["iqamah_alert_lookahead_days"] or 0))
    end = today + timedelta(days=lookahead + 1)
    rows = get_prayer_rows(conn, today.isoformat(), end.isoformat())
    engine = IqamahEngine(list_rules(conn), list_overrides(conn, today.isoformat(), end.isoformat()))
    return detect_upcoming_changes(rows, engine, today.isoformat(), lookahead)
