"""Ramadan mode: works out, for any date, whether it is a Ramadan day (and which one),
its Imsak and Taraweeh times, and whether it is Eid day.

Admin sets the first day of Ramadan (after moon sighting), the number of days (29/30),
Imsak minutes before Fajr, a default Taraweeh time with optional special nights, and the
Eid prayer times. Mode "auto" follows those dates, "on" forces Ramadan display (to preview
early), "off" hides everything.
"""
from datetime import date, datetime, timedelta

MODES = {"auto": "Automatic (on the dates below)", "on": "On now (preview)", "off": "Off"}


def _hhmm(value):
    value = (value or "").strip()
    if not value:
        return None
    for fmt in ("%H:%M", "%I:%M %p", "%I:%M%p", "%H%M"):
        try:
            return datetime.strptime(value.upper(), fmt).strftime("%H:%M")
        except ValueError:
            continue
    raise ValueError(f"'{value}' is not a time (use e.g. 20:30 or 8:30 PM)")


def parse_eid_times(text):
    """'8:00 AM, 9:30 AM' -> ['08:00', '09:30']"""
    return [_hhmm(part) for part in (text or "").replace(";", ",").split(",") if part.strip()]


def parse_taraweeh_nights(text):
    """Lines like '2027-03-01 21:00' -> {'2027-03-01': '21:00'}."""
    nights = {}
    for n, line in enumerate((text or "").splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        parts = line.split(None, 1)
        if len(parts) != 2:
            raise ValueError(f"Special night line {n}: use 'YYYY-MM-DD 9:00 PM'")
        try:
            day = date.fromisoformat(parts[0]).isoformat()
        except ValueError as exc:
            raise ValueError(f"Special night line {n}: '{parts[0]}' is not a date (YYYY-MM-DD)") from exc
        nights[day] = _hhmm(parts[1])
    return nights


def config(settings):
    """Ramadan settings as a dict, or None when Ramadan mode is off / not set up."""
    keys = settings.keys()
    mode = settings["ramadan_mode"] if "ramadan_mode" in keys else "off"
    start = settings["ramadan_start"] if "ramadan_start" in keys else None
    if mode == "off" or (mode == "auto" and not start):
        return None
    days = int(settings["ramadan_days"] or 30)
    try:
        nights = parse_taraweeh_nights(settings["taraweeh_nights"])
    except ValueError:
        nights = {}
    try:
        eid_times = parse_eid_times(settings["eid_times"])
    except ValueError:
        eid_times = []
    start_d = date.fromisoformat(start) if start else None
    return {
        "mode": mode,
        "start": start_d,
        "days": days,
        "imsak_minutes": int(settings["imsak_minutes"] if settings["imsak_minutes"] is not None else 10),
        "taraweeh": settings["taraweeh_time"] or None,
        "nights": nights,
        "eid_date": start_d + timedelta(days=days) if start_d else None,
        "eid_times": eid_times,
    }


def _minus(hhmm, minutes):
    t = datetime.strptime(hhmm, "%H:%M") - timedelta(minutes=minutes)
    return t.strftime("%H:%M")


def day_info(cfg, date_str, fajr_adhan):
    """{'day': 12, 'of': 30, 'imsak': '05:36', 'taraweeh': '20:30'} for a Ramadan date, else None."""
    if not cfg:
        return None
    d = date.fromisoformat(date_str)
    number = None
    if cfg["start"]:
        number = (d - cfg["start"]).days + 1
        if not 1 <= number <= cfg["days"]:
            if cfg["mode"] != "on":
                return None
            number = None
    imsak = _minus(fajr_adhan, cfg["imsak_minutes"]) if fajr_adhan and cfg["imsak_minutes"] else fajr_adhan
    return {
        "day": number,
        "of": cfg["days"],
        "imsak": imsak,
        "taraweeh": cfg["nights"].get(date_str, cfg["taraweeh"]),
    }


def is_eid(cfg, date_str):
    return bool(cfg and cfg["eid_date"] and cfg["eid_date"].isoformat() == date_str)


def annotate(days, settings):
    """Add 'ramadan' and 'eid' to each day object built by build_day. Returns the summary block."""
    cfg = config(settings)
    for day in days:
        fajr = next((p["adhan"] for p in day["prayers"] if p["key"] == "fajr"), None)
        day["ramadan"] = day_info(cfg, day["date"], fajr)
        day["eid"] = {"times": cfg["eid_times"]} if is_eid(cfg, day["date"]) else None
    if not cfg:
        return None
    return {
        "mode": cfg["mode"],
        "start": cfg["start"].isoformat() if cfg["start"] else None,
        "days": cfg["days"],
        "eid_date": cfg["eid_date"].isoformat() if cfg["eid_date"] else None,
        "eid_times": cfg["eid_times"],
    }
