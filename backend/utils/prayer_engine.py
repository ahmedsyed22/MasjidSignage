"""Iqamah rules engine and timetable builder.

Resolution order for a prayer's Iqamah on a given date:
  1. single-day override (iqamah_overrides)
  2. the latest iqamah_rules row whose effective_from <= date (NULL = base rule)
       offset -> Adhan + offset, rounded to nearest `rounding_minutes`, never before Adhan
       fixed  -> fixed_time, or Adhan + 5 min if the fixed time is earlier than Adhan
  3. no rule -> Adhan + 10 minutes
"""
from datetime import date as date_cls, datetime, timedelta

from models import PRAYERS, PRAYER_NAMES, ALL_TIMES

DEFAULT_OFFSET_MINUTES = 10
FIXED_FALLBACK_OFFSET = 5


# ------------------------------------------------------------- time helpers ---

def parse_hhmm(value):
    """'05:14', '5:14', '05:14 (EST)' -> minutes since midnight. Raises ValueError."""
    if value is None:
        raise ValueError("empty time")
    text = str(value).strip().split(" ")[0]
    hh, mm = text.split(":")[:2]
    h, m = int(hh), int(mm)
    if not (0 <= h <= 23 and 0 <= m <= 59):
        raise ValueError(f"invalid time {value!r}")
    return h * 60 + m


def fmt_hhmm(minutes):
    minutes %= 24 * 60
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def normalize_hhmm(value):
    return fmt_hhmm(parse_hhmm(value))


def check_order(times):
    """Raise ValueError unless Fajr < Sunrise < ... < Isha. `times` maps each key to HH:MM.

    Isha after midnight (far-northern summers) is not supported, here or on the TVs.
    """
    for earlier, later in zip(ALL_TIMES, ALL_TIMES[1:]):
        if parse_hhmm(times[earlier]) >= parse_hhmm(times[later]):
            raise ValueError(f"{PRAYER_NAMES[earlier]} ({times[earlier]}) must be before "
                             f"{PRAYER_NAMES[later]} ({times[later]})")


def fmt_12h(hhmm):
    total = parse_hhmm(hhmm)
    h, m = divmod(total, 60)
    suffix = "AM" if h < 12 else "PM"
    h12 = h % 12 or 12
    return f"{h12}:{m:02d} {suffix}"


def round_to_nearest(minutes, step):
    if not step or step <= 1:
        return minutes
    return int((minutes + step / 2) // step * step)


def to_date(value):
    if isinstance(value, date_cls):
        return value
    return datetime.strptime(value, "%Y-%m-%d").date()


# --------------------------------------------------------------- the engine ---

class IqamahEngine:
    """Pre-loads rules/overrides once so resolving many days is cheap."""

    def __init__(self, rules, overrides):
        # rules: iterable of sqlite rows / dicts; overrides: {(date, prayer): 'HH:MM'}
        self.rules = {p: [] for p in PRAYERS}
        for r in rules:
            r = dict(r)
            if r["prayer"] in self.rules:
                self.rules[r["prayer"]].append(r)
        for p in self.rules:
            # Sort so the base rule (NULL) comes first, then by date, then by id.
            self.rules[p].sort(key=lambda r: (r["effective_from"] or "0000-00-00", r["id"] or 0))
        self.overrides = overrides

    def rule_for(self, prayer, date_str):
        chosen = None
        for r in self.rules.get(prayer, []):
            if (r["effective_from"] or "0000-00-00") <= date_str:
                chosen = r
        return chosen

    def resolve(self, prayer, date_str, adhan_hhmm):
        """Return (iqamah 'HH:MM', reason_key)."""
        override = self.overrides.get((date_str, prayer))
        if override:
            return normalize_hhmm(override), f"override:{override}"

        adhan = parse_hhmm(adhan_hhmm)
        rule = self.rule_for(prayer, date_str)
        if rule is None:
            return fmt_hhmm(adhan + DEFAULT_OFFSET_MINUTES), "default"

        if rule["mode"] == "fixed" and rule.get("fixed_time"):
            fixed = parse_hhmm(rule["fixed_time"])
            if fixed < adhan:
                return fmt_hhmm(adhan + FIXED_FALLBACK_OFFSET), f"rule:{rule['id']}:fallback"
            return fmt_hhmm(fixed), f"rule:{rule['id']}"

        offset = int(rule.get("offset_minutes") or 0)
        step = int(rule.get("rounding_minutes") or 0)
        value = round_to_nearest(adhan + offset, step)
        while value < adhan:
            value += step or 1
        return fmt_hhmm(value), f"rule:{rule['id']}"


# ------------------------------------------------------- timetable building ---

def hijri_text(row):
    if row is None or not row["hijri_day"]:
        return ""
    return f"{row['hijri_day']} {row['hijri_month']} {row['hijri_year']}"


def build_day(date_str, row, engine, jumuah_shifts, hijri_row=None):
    """Turn one prayer_times row into the API's day object."""
    d = to_date(date_str)
    prayers = []
    for key in ALL_TIMES:
        adhan = normalize_hhmm(row[key])
        iqamah = None
        if key != "sunrise":
            iqamah, _ = engine.resolve(key, date_str, adhan)
        prayers.append({"key": key, "name": PRAYER_NAMES[key], "adhan": adhan, "iqamah": iqamah})

    is_friday = d.weekday() == 4
    jumuah = []
    if is_friday:
        jumuah = [
            {
                "label": j["label"],
                "khutbah": normalize_hhmm(j["khutbah_time"]),
                # One time per shift (khutbah start); older TV apps read "iqamah", so mirror it.
                "iqamah": normalize_hhmm(j["khutbah_time"]),
            }
            for j in jumuah_shifts
        ]
    return {
        "date": date_str,
        "weekday": d.strftime("%A"),
        "is_friday": is_friday,
        "hijri": hijri_text(hijri_row if hijri_row is not None else row),
        "prayers": prayers,
        "jumuah": jumuah,
        "dhuhr_replaced_by_jumuah": bool(is_friday and jumuah),
    }


def detect_upcoming_changes(rows_by_date, engine, start_date, lookahead_days):
    """Compare each day with the previous one; report meaningful Iqamah changes.

    rows_by_date must contain start_date .. start_date + lookahead_days.
    """
    start = to_date(start_date)
    changes = []
    for offset in range(1, lookahead_days + 1):
        d = start + timedelta(days=offset)
        prev = d - timedelta(days=1)
        d_s, prev_s = d.isoformat(), prev.isoformat()
        row, prev_row = rows_by_date.get(d_s), rows_by_date.get(prev_s)
        if row is None or prev_row is None:
            continue
        next_s = (d + timedelta(days=1)).isoformat()
        for prayer in PRAYERS:
            new_t, new_reason = engine.resolve(prayer, d_s, row[prayer])
            old_t, old_reason = engine.resolve(prayer, prev_s, prev_row[prayer])
            if new_t == old_t or new_reason == old_reason:
                continue
            if old_reason.startswith("override:") and not new_reason.startswith("override:"):
                # Returning to the normal time after a one-off override; the override's
                # own "<day> only" alert already told people about it.
                continue
            single_day = new_reason.startswith("override:") and (d_s, prayer) in engine.overrides \
                and (next_s, prayer) not in engine.overrides
            label = d.strftime("%A %b ") + str(d.day)
            name = PRAYER_NAMES[prayer]
            if single_day:
                message = f"{label} only: {name} Iqamah at {fmt_12h(new_t)}"
            else:
                message = f"Starting {label}: {name} Iqamah changes to {fmt_12h(new_t)}"
            changes.append({
                "date": d_s,
                "kind": "iqamah",
                "prayer": prayer,
                "prayer_name": name,
                "old_iqamah": old_t,
                "new_iqamah": new_t,
                "single_day": bool(single_day),
                "message": message,
            })
        # Adhan times normally drift 1-2 minutes a day. A jump of 30+ minutes in at least
        # three prayers on the same day means the clocks change (daylight saving time).
        shifts = []
        for prayer in PRAYERS:
            try:
                shifts.append(parse_hhmm(row[prayer]) - parse_hhmm(prev_row[prayer]))
            except ValueError:
                continue
        later = [s for s in shifts if s >= 30]
        earlier = [s for s in shifts if s <= -30]
        if len(later) >= 3 or len(earlier) >= 3:
            direction = "later" if len(later) >= 3 else "earlier"
            label = d.strftime("%A %b ") + str(d.day)
            changes.append({
                "date": d_s,
                "kind": "adhan",
                "prayer": "all",
                "prayer_name": "All prayers",
                "old_iqamah": "",
                "new_iqamah": "",
                "single_day": False,
                "message": f"Starting {label}: clocks change, Adhan times move about 1 hour {direction}",
            })
    return changes
