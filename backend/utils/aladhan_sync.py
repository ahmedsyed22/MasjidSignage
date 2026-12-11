"""Aladhan API import (free tier, no key required) plus CSV fallback import."""
import calendar
import csv
import io
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import requests

from models import (
    ALL_TIMES, PRAYER_NAMES, get_aladhan_settings, get_prayer_rows, get_settings, upsert_prayer_row, utcnow_iso,
)
from utils.prayer_engine import check_order, normalize_hhmm

ALADHAN_URL = "https://api.aladhan.com/v1/calendar/{year}/{month}"
TIMEOUT_SECONDS = 25
MAX_DAILY_CHANGE = 15  # minutes; real times move by about 3 a day at most in Albany

CALCULATION_METHODS = {
    2: "Islamic Society of North America (ISNA)",
    3: "Muslim World League (MWL)",
    4: "Umm al-Qura, Makkah",
    5: "Egyptian General Authority of Survey",
    1: "University of Islamic Sciences, Karachi",
    7: "Institute of Geophysics, University of Tehran",
    8: "Gulf Region",
    9: "Kuwait",
    10: "Qatar",
    11: "Majlis Ugama Islam Singapura",
    12: "Union Organization Islamic de France",
    13: "Diyanet İşleri Başkanlığı, Turkey",
    15: "Moonsighting Committee Worldwide",
}
SCHOOLS = {0: "Shafi'i / Standard (Maliki, Hanbali)", 1: "Hanafi"}

CSV_COLUMNS = ["date", "fajr", "sunrise", "dhuhr", "asr", "maghrib", "isha"]


class SyncError(Exception):
    pass


def _clean(value):
    """'05:14 (EST)' -> '05:14'"""
    return normalize_hhmm(str(value).split("(")[0].strip())


def parse_aladhan_day(item):
    """Convert one element of Aladhan's `data` array into a prayer_times row dict."""
    timings = item["timings"]
    greg = item["date"]["gregorian"]
    hijri = item["date"].get("hijri") or {}
    day, month, year = greg["date"].split("-")  # DD-MM-YYYY
    month_info = hijri.get("month") or {}
    return {
        "date": f"{year}-{month}-{day}",
        "fajr": _clean(timings["Fajr"]),
        "sunrise": _clean(timings["Sunrise"]),
        "dhuhr": _clean(timings["Dhuhr"]),
        "asr": _clean(timings["Asr"]),
        "maghrib": _clean(timings["Maghrib"]),
        "isha": _clean(timings["Isha"]),
        "hijri_day": int(hijri["day"]) if hijri.get("day") else None,
        "hijri_month": month_info.get("en"),
        "hijri_year": int(hijri["year"]) if hijri.get("year") else None,
        "timezone": (item.get("meta") or {}).get("timezone"),
    }


def fetch_month(year, month, latitude, longitude, method, school, session=None):
    http = session or requests
    params = {"latitude": latitude, "longitude": longitude, "method": method, "school": school}
    try:
        resp = http.get(ALADHAN_URL.format(year=year, month=month), params=params,
                        timeout=TIMEOUT_SECONDS)
    except requests.RequestException as exc:
        raise SyncError(f"Could not reach Aladhan API: {exc}") from exc
    if resp.status_code != 200:
        raise SyncError(f"Aladhan API returned HTTP {resp.status_code}")
    payload = resp.json()
    if payload.get("code") != 200 or not isinstance(payload.get("data"), list):
        raise SyncError(f"Unexpected Aladhan response: {payload.get('status')}")
    return [parse_aladhan_day(item) for item in payload["data"]]


def months_from(start, count):
    y, m = start.year, start.month
    for _ in range(count):
        yield y, m
        m += 1
        if m == 13:
            y, m = y + 1, 1


def check_month(year, month, days):
    """Refuse a month with missing days or times in an impossible order."""
    count = calendar.monthrange(year, month)[1]
    expected = {date(year, month, d).isoformat() for d in range(1, count + 1)}
    if {row["date"] for row in days} != expected:
        raise SyncError(f"Aladhan did not return every day of {year}-{month:02d}")
    for row in days:
        try:
            check_order(row)
        except ValueError as exc:
            raise SyncError(f"Aladhan returned impossible times for {row['date']}: {exc}") from exc


def find_jumps(conn, dates, timezone_name):
    """Times that move more than MAX_DAILY_CHANGE from one day to the next, around `dates`.

    Compared in UTC so the clock change is not a jump. Days edited by hand are skipped.
    """
    if not dates:
        return []
    tz = ZoneInfo(timezone_name)
    first = date.fromisoformat(min(dates)) - timedelta(days=1)
    last = date.fromisoformat(max(dates)) + timedelta(days=1)
    rows = get_prayer_rows(conn, first.isoformat(), last.isoformat())

    def minute(row, key):
        local = datetime.fromisoformat(f"{row['date']}T{normalize_hhmm(row[key])}").replace(tzinfo=tz)
        return local.timestamp() / 60

    jumps = []
    for day, row in rows.items():
        before = rows.get((date.fromisoformat(day) - timedelta(days=1)).isoformat())
        if before is None or row["manual_override"] or before["manual_override"]:
            continue
        for key in ALL_TIMES:
            if abs(minute(row, key) - minute(before, key) - 24 * 60) > MAX_DAILY_CHANGE:
                jumps.append(f"{PRAYER_NAMES[key]} jumps from {before[key]} to {row[key]} on {day}")
    return jumps


def sync_months(conn, months, session=None):
    """Import the given [(year, month), ...]. Returns a summary dict.

    Rows marked manual_override are preserved. The masjid timezone is taken from
    Aladhan's metadata the first time it is seen (admins can still change it).
    """
    cfg = get_aladhan_settings(conn)
    if cfg is None:
        raise SyncError("Location settings are missing. Run init_db.py first.")
    summary = {"inserted": 0, "updated": 0, "skipped": 0, "months": [], "warnings": []}
    detected_tz = None
    dates = []
    try:
        for year, month in months:
            days = fetch_month(year, month, cfg["latitude"], cfg["longitude"],
                               cfg["method"], cfg["school"], session=session)
            check_month(year, month, days)
            dates += [row["date"] for row in days]
            for row in days:
                detected_tz = detected_tz or row.get("timezone")
                result = upsert_prayer_row(conn, row, source="aladhan")
                summary[result] += 1
            summary["months"].append(f"{year}-{month:02d}")
        conn.commit()
    except Exception as exc:
        conn.rollback()
        status = f"FAILED: {exc}"
        conn.execute("UPDATE aladhan_settings SET last_sync_at=?, last_sync_status=? WHERE id=1",
                     (utcnow_iso(), status[:500]))
        conn.commit()
        raise

    settings = get_settings(conn)
    summary["timezone"] = detected_tz
    status = (f"OK: {', '.join(summary['months'])} — {summary['inserted']} new, "
              f"{summary['updated']} updated, {summary['skipped']} manual rows kept")
    if detected_tz and settings and detected_tz != settings["timezone"]:
        status += (f". WARNING: Aladhan reports timezone {detected_tz} but Masjid Settings "
                   f"use {settings['timezone']}")
    summary["warnings"] = find_jumps(conn, dates, settings["timezone"])
    if summary["warnings"]:
        status += f". PLEASE CHECK: {'; '.join(summary['warnings'][:3])}"
    conn.execute("UPDATE aladhan_settings SET last_sync_at=?, last_sync_status=? WHERE id=1",
                 (utcnow_iso(), status))
    conn.commit()
    summary["status"] = status
    return summary


def sync_current_and_next(conn, today=None, session=None):
    today = today or date.today()
    return sync_months(conn, list(months_from(today, 2)), session=session)


def import_csv(conn, file_text):
    """CSV fallback. Header: date,fajr,sunrise,dhuhr,asr,maghrib,isha (date = YYYY-MM-DD).

    Returns (summary, errors). Valid rows are imported even if some rows fail.
    """
    reader = csv.DictReader(io.StringIO(file_text))
    headers = [h.strip().lower() for h in (reader.fieldnames or [])]
    missing = [c for c in CSV_COLUMNS if c not in headers]
    if missing:
        return {"inserted": 0, "updated": 0, "skipped": 0, "warnings": []}, [f"Missing columns: {', '.join(missing)}"]
    summary = {"inserted": 0, "updated": 0, "skipped": 0, "warnings": []}
    errors = []
    dates = []
    for line_no, raw in enumerate(reader, start=2):
        rec = {k.strip().lower(): (v or "").strip() for k, v in raw.items() if k}
        try:
            date.fromisoformat(rec["date"])
            row = {"date": rec["date"]}
            for col in CSV_COLUMNS[1:]:
                row[col] = normalize_hhmm(rec[col])
            check_order(row)
        except (ValueError, KeyError) as exc:
            errors.append(f"Line {line_no}: {exc}")
            continue
        summary[upsert_prayer_row(conn, row, source="csv")] += 1
        dates.append(row["date"])
    conn.commit()
    summary["warnings"] = find_jumps(conn, dates, get_settings(conn)["timezone"])
    return summary, errors
