# Masjid Signage – Shared API Contract & Database Schema

Schema version: **1**. All times are 24-hour `HH:MM` strings in the **masjid's local
timezone** (`masjid.timezone`, an IANA zone such as `America/New_York`). All dates are
`YYYY-MM-DD`. The TV always interprets times in `masjid.timezone`, never in the box's
own timezone, so a mis-configured Onn box still shows the correct schedule.

---

## 1. Authentication

| Endpoint | Auth |
|---|---|
| `POST /api/v1/tv/pair` | Screen code + 6-digit pairing PIN (shown in Admin → Screens) |
| `GET/POST /api/v1/tv/<screen_code>/sync` | `X-API-Key: <screen api key>` header |

Each screen has its own API key. Regenerating a screen's key in the admin panel
un-pairs that TV only.

---

## 2. `POST /api/v1/tv/pair`

Request:

```json
{ "screen_code": "HALL-01", "pin": "482913" }
```

Response `200`:

```json
{ "screen_code": "HALL-01", "api_key": "6f1c…(43 chars)", "screen_name": "Main Prayer Hall" }
```

Errors: `400` missing fields, `403` wrong PIN, `404` unknown screen, `423` pairing
locked after 10 failed attempts (admin must regenerate the PIN).

---

## 3. `POST /api/v1/tv/<screen_code>/sync`

`GET` is also accepted (telemetry then comes from query parameters).

Headers: `X-API-Key`, `Content-Type: application/json`

Query parameters:

| Param | Default | Notes |
|---|---|---|
| `days_ahead` | `14` | Number of days after today to include (1–45). The TV app requests 35 so it can run offline for a month. |

Request body (heartbeat telemetry, all optional):

```json
{ "app_version": "1.0.0", "ip_address": "192.168.1.42" }
```

The server stores `last_seen` (UTC), `app_version`, and `ip_address` (the reported LAN IP,
falling back to the request's remote address).

TV app 1.5.3+ also sends its last crash, once, after it happens (the fields are left out otherwise):

```json
{ "crash_at": "2026-12-15T03:12:45Z", "crash_report": "App 1.5.3 · thread main\njava.lang…" }
```

The server keeps the newest report on the screen (`last_crash_at`, `last_crash_report` cut to
8000 characters, `crash_count`). The Screens page shows it only when Settings → TV crash reports
is on. The TV deletes its copy after a `200`.

Errors: `404 {"error": "unknown screen code"}` and `401 {"error": "invalid API key"}`. TV app 1.5.3+
forgets its pairing **only** on these exact JSON bodies; any other 401/404 (for example an HTML
error page while the web app reloads) is treated as a temporary failure. Keep these messages.

### Response `200`

```json
{
  "schema_version": 1,
  "generated_at": "2026-12-02T20:49:00Z",
  "config_hash": "sha256 of the payload content (stable when nothing changed)",

  "masjid": {
    "name": "Masjid As-Salam",
    "timezone": "America/New_York",
    "ticker_message": "Welcome to Masjid As-Salam …",
    "takeover_message": "Please Silence Your Phones & Straighten the Rows",
    "welcome_title": "Welcome",
    "welcome_text": "Indeed, prayer has been decreed upon the believers a decree of specified times. (4:103)",
    "iqamah_alert_lookahead_days": 7,
    "logo_url": "https://user.pythonanywhere.com/masjid/static/uploads/branding/logo_1a2b3c.png",
    "logo_on_dark_url": "https://user.pythonanywhere.com/masjid/static/uploads/branding/logo_on_dark_1a2b3c.png",
    "iqamah_countdown_minutes": 5,
    "iqamah_countdown_message": "Please silence your phones and straighten the rows"
  },

  "theme": {
    "id": "emerald",
    "name": "Emerald & Gold",
    "dark": true,
    "colors": {
      "bg_top": "#0B4A36", "bg_middle": "#062E22", "bg_bottom": "#041F17", "bg_deepest": "#020F0B",
      "chip": "#146C50", "on_chip": "#FFFFFF", "accent": "#E6C36A", "accent_deep": "#C9A14A",
      "accent_soft": "#40E6C36A", "on_accent": "#041F17", "text": "#F6F1E3", "text_strong": "#FFFFFF",
      "text_dim": "#B9D3C8", "warning": "#FFB74D", "warning_soft": "#33FFB74D", "danger": "#EF7B7B",
      "panel": "#26000000", "qr_label": "#041F17"
    }
  },

  "screen": {
    "screen_code": "HALL-01",
    "name": "Main Prayer Hall",
    "location": "Ground floor",
    "enable_iqamah_takeover": true,
    "takeover_duration_minutes": 10,
    "takeover_minutes_by_prayer": { "fajr": 15, "dhuhr": 10, "asr": 10, "maghrib": 10, "isha": 15, "jumuah": 20 },
    "adhan_audio_mode": "full_adhan",
    "iqamah_audio_mode": "chime",
    "volume_percent": 80,
    "force_refresh": false,
    "orientation": "landscape",
    "show_flyers": true,
    "times_page_seconds": 30,
    "show_donations": true,
    "show_announcements": true,
    "large_times": false
  },

  "audio": {
    "adhan_chime_url": null,
    "adhan_full_url": "https://user.pythonanywhere.com/static/uploads/audio/adhan_full_ab12cd.mp3",
    "iqamah_chime_url": null
  },

  "hijri": { "offset": 0, "today": "11 Jumada al-Akhirah 1448" },

  "days": [
    {
      "date": "2026-12-04",
      "weekday": "Friday",
      "is_friday": true,
      "hijri": "13 Jumada al-Akhirah 1448",
      "prayers": [
        { "key": "fajr",    "name": "Fajr",    "adhan": "05:52", "iqamah": "06:15" },
        { "key": "sunrise", "name": "Sunrise", "adhan": "07:13", "iqamah": null },
        { "key": "dhuhr",   "name": "Dhuhr",   "adhan": "11:53", "iqamah": "13:30" },
        { "key": "asr",     "name": "Asr",     "adhan": "14:22", "iqamah": "14:45" },
        { "key": "maghrib", "name": "Maghrib", "adhan": "16:24", "iqamah": "16:30" },
        { "key": "isha",    "name": "Isha",    "adhan": "17:51", "iqamah": "19:45" }
      ],
      "jumuah": [
        { "label": "Jumu'ah 1", "khutbah": "12:30", "iqamah": "13:00" },
        { "label": "Jumu'ah 2", "khutbah": "13:30", "iqamah": "14:00" }
      ],
      "dhuhr_replaced_by_jumuah": true
    }
  ],

  "jumuah": [
    { "label": "Jumu'ah 1", "khutbah": "12:30", "iqamah": "13:00" },
    { "label": "Jumu'ah 2", "khutbah": "13:30", "iqamah": "14:00" }
  ],

  "upcoming_iqamah_changes": [
    {
      "date": "2026-12-05",
      "prayer": "isha",
      "prayer_name": "Isha",
      "old_iqamah": "19:45",
      "new_iqamah": "20:00",
      "single_day": false,
      "message": "Starting Saturday Dec 5: Isha Iqamah changes to 8:00 PM"
    }
  ],

  "flyers": [
    {
      "id": 3,
      "kind": "image",
      "title": "Family Night",
      "image_url": "https://user.pythonanywhere.com/static/uploads/flyers/3_9f86d0.jpg",
      "text": null,
      "slide_seconds": 10,
      "hash": "9f86d081884c7d65…",
      "start_date": "2026-12-01",
      "end_date": "2026-12-20"
    },
    {
      "id": 4, "kind": "text", "title": "Weekly Halaqa",
      "image_url": null, "text": "Every Thursday after Isha in the main hall.",
      "slide_seconds": 10, "hash": "…", "start_date": null, "end_date": null
    }
  ],

  "donation_url": "https://example.org/donate",
  "donation_label": "Scan to Support Your Masjid"
}
```

Rules the TV relies on:

* `days[0]` is **today** in `masjid.timezone`.
* `prayers` always has 6 rows in the order Fajr, Sunrise, Dhuhr, Asr, Maghrib, Isha.
  `sunrise.iqamah` is always `null` (no takeover, no Iqamah audio).
* On Fridays with at least one Jumu'ah shift, `dhuhr_replaced_by_jumuah` is `true`:
  the TV shows the Jumu'ah bar, runs the takeover at each Jumu'ah `iqamah`, and
  skips the Dhuhr Iqamah takeover/audio. The Dhuhr Adhan audio still plays.
* `flyers` contains only flyers that are active, inside their start/end dates, and
  targeted to this screen (or to all screens). `hash` changes when the image changes.
* `force_refresh` is `true` exactly once after an admin presses **Force refresh**; the
  server clears it after delivering it. The TV then clears its image cache and reloads.
* `screen.orientation` is `landscape`, `portrait_cw` (TV physically turned 90° clockwise) or
  `portrait_ccw`. Onn boxes always output landscape, so the TV app rotates its own drawing and
  switches to a stacked portrait layout. The hidden settings menu is never rotated.
* `screen.show_donations` (default `true`): `false` hides the donation QR row on that TV.
  `screen.show_announcements` (default `true`): `false` hides the ticker entirely (the regular
  ticker message included), announcement slides and the announcement box. With both off the
  prayer table fills the screen. The server still sends the donation and flyer data.
* `screen.large_times` (v1.7.0, default `false`): portrait only. `true` = extra-large prayer times: Iqamah is
  the biggest time in each row, the table has no AM/PM, and on a Friday with exactly one Jumu'ah shift the Dhuhr
  row becomes "Jumu'ah" with the khutbah time and the Jumu'ah bar is hidden. Older TV apps ignore it.
* `masjid.iqamah_countdown_minutes` (default `5`, `0` = off) and `masjid.iqamah_countdown_message`
  (up to 120 chars, may be empty): in the last N minutes before each Iqamah the TV shows a large
  countdown with the message. TV apps older than 1.5.0 ignore all four fields.
* `theme` (v1.6.0): the screen's colour theme, picked per screen on the Screens page (`screens.display_theme`);
  an empty value falls back to the older masjid-wide `settings.display_theme`, then `emerald` (the original look). `colors` maps each role in
  `backend/utils/themes.py` to `#RRGGBB` or `#AARRGGBB` (alpha first). The TV keeps the Emerald value
  for any role that is missing or unreadable, so new themes need no new TV app. `dark: false` (Daylight)
  makes the TV use `logo_url` instead of `logo_on_dark_url`. QR cards stay black on white in every theme.
  TV apps older than 1.6.0 ignore it.
* Audio URLs are `null` unless an admin uploaded a custom MP3. When `null` the TV uses its
  bundled `res/raw` sounds.

Error responses: `401` missing/invalid API key, `404` unknown screen code.

---

## 4. SQLite schema

```sql
CREATE TABLE admin_users (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  username TEXT UNIQUE NOT NULL,
  password_hash TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE settings (                       -- single row, id = 1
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
  takeover_minutes_fajr INTEGER, takeover_minutes_dhuhr INTEGER,
  takeover_minutes_asr INTEGER,  takeover_minutes_maghrib INTEGER,
  takeover_minutes_isha INTEGER, takeover_minutes_jumuah INTEGER,
  custom_adhan_chime TEXT, custom_adhan_full TEXT, custom_iqamah_chime TEXT,
  logo_filename TEXT, logo_on_dark_filename TEXT,   -- added in v1.1 (models.migrate adds them)
  iqamah_countdown_minutes INTEGER NOT NULL DEFAULT 5,   -- v1.5: 0 = off
  iqamah_countdown_message TEXT NOT NULL DEFAULT 'Please silence your phones and straighten the rows',
  offline_alert_enabled INTEGER NOT NULL DEFAULT 0, offline_alert_emails TEXT NOT NULL DEFAULT '',   -- server only, not in the payload
  offline_alert_minutes INTEGER NOT NULL DEFAULT 30, offline_alert_checked_at TEXT, offline_alert_status TEXT,
  display_theme TEXT NOT NULL DEFAULT 'emerald',   -- v1.6: key in utils/themes.py
  updated_at TEXT NOT NULL
);

CREATE TABLE aladhan_settings (               -- single row, id = 1
  id INTEGER PRIMARY KEY CHECK (id = 1),
  latitude REAL NOT NULL, longitude REAL NOT NULL,
  method INTEGER NOT NULL DEFAULT 2,          -- 2 = ISNA
  school INTEGER NOT NULL DEFAULT 0,          -- 0 = Shafi/Standard, 1 = Hanafi
  hijri_offset INTEGER NOT NULL DEFAULT 0 CHECK (hijri_offset BETWEEN -2 AND 2),
  last_sync_at TEXT, last_sync_status TEXT
);

CREATE TABLE screens (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL, location TEXT NOT NULL DEFAULT '',
  screen_code TEXT UNIQUE NOT NULL,
  api_key TEXT UNIQUE NOT NULL,
  pairing_pin TEXT NOT NULL, pair_failures INTEGER NOT NULL DEFAULT 0,
  last_seen TEXT, app_version TEXT, ip_address TEXT,
  force_refresh INTEGER NOT NULL DEFAULT 0,
  enable_iqamah_takeover INTEGER NOT NULL DEFAULT 1,
  takeover_duration_minutes INTEGER NOT NULL DEFAULT 10,
  adhan_audio_mode TEXT NOT NULL DEFAULT 'off'  CHECK (adhan_audio_mode IN ('off','chime','full_adhan')),
  iqamah_audio_mode TEXT NOT NULL DEFAULT 'off' CHECK (iqamah_audio_mode IN ('off','chime')),
  volume_percent INTEGER NOT NULL DEFAULT 80 CHECK (volume_percent BETWEEN 0 AND 100),
  orientation TEXT NOT NULL DEFAULT 'landscape',   -- v1.2: landscape | portrait_cw | portrait_ccw
  show_flyers INTEGER NOT NULL DEFAULT 1, times_page_seconds INTEGER NOT NULL DEFAULT 30,
  show_donations INTEGER NOT NULL DEFAULT 1, show_announcements INTEGER NOT NULL DEFAULT 1,   -- v1.5
  offline_alert_sent_at TEXT,                 -- set while an outage has been emailed; not in the payload
  display_theme TEXT NOT NULL DEFAULT '',     -- v1.6: '' = use the masjid theme
  large_times INTEGER NOT NULL DEFAULT 0,     -- v1.7: extra-large portrait prayer times
  created_at TEXT NOT NULL
);

CREATE TABLE prayer_times (                   -- one row per date (Adhan times)
  date TEXT PRIMARY KEY,
  fajr TEXT NOT NULL, sunrise TEXT NOT NULL, dhuhr TEXT NOT NULL,
  asr TEXT NOT NULL, maghrib TEXT NOT NULL, isha TEXT NOT NULL,
  hijri_day INTEGER, hijri_month TEXT, hijri_year INTEGER,
  source TEXT NOT NULL DEFAULT 'aladhan',     -- aladhan | csv | manual
  manual_override INTEGER NOT NULL DEFAULT 0, -- 1 = never overwritten by imports
  updated_at TEXT NOT NULL
);

CREATE TABLE iqamah_rules (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  prayer TEXT NOT NULL CHECK (prayer IN ('fajr','dhuhr','asr','maghrib','isha')),
  mode TEXT NOT NULL CHECK (mode IN ('offset','fixed')),
  offset_minutes INTEGER,                     -- offset mode
  fixed_time TEXT,                            -- fixed mode, HH:MM
  rounding_minutes INTEGER NOT NULL DEFAULT 0,-- 0, 5, 10 or 15 (offset mode)
  effective_from TEXT,                        -- NULL = base rule; date = scheduled change
  note TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL
);

CREATE TABLE iqamah_overrides (               -- single-day overrides
  date TEXT NOT NULL, prayer TEXT NOT NULL, iqamah_time TEXT NOT NULL,
  PRIMARY KEY (date, prayer)
);

CREATE TABLE jumuah_shifts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  label TEXT NOT NULL, khutbah_time TEXT NOT NULL, iqamah_time TEXT NOT NULL,
  sort_order INTEGER NOT NULL DEFAULT 0, active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE flyers (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  title TEXT NOT NULL, kind TEXT NOT NULL CHECK (kind IN ('image','text')),
  image_filename TEXT, text_body TEXT,
  slide_seconds INTEGER NOT NULL DEFAULT 10,
  start_date TEXT, end_date TEXT,
  target_all INTEGER NOT NULL DEFAULT 1,
  active INTEGER NOT NULL DEFAULT 1,
  sort_order INTEGER NOT NULL DEFAULT 0,
  file_hash TEXT, created_at TEXT NOT NULL
);

CREATE TABLE flyer_screens (
  flyer_id INTEGER NOT NULL REFERENCES flyers(id) ON DELETE CASCADE,
  screen_id INTEGER NOT NULL REFERENCES screens(id) ON DELETE CASCADE,
  PRIMARY KEY (flyer_id, screen_id)
);
```

### Iqamah resolution order (per date, per prayer)

1. A single-day row in `iqamah_overrides`.
2. The `iqamah_rules` row for that prayer with the latest `effective_from` that is
   on or before the date (`NULL` counts as the earliest).
   * **offset**: Adhan + `offset_minutes`, then rounded to the nearest
     `rounding_minutes` (never earlier than the Adhan).
   * **fixed**: `fixed_time`. If the fixed time is earlier than that day's Adhan
     (e.g. a fixed summer Isha), Iqamah = Adhan + 5 minutes.
3. No rule at all: Adhan + 10 minutes.

### Upcoming Iqamah change detection

For each day from tomorrow up to `iqamah_alert_lookahead_days`, a change is reported
when the Iqamah time differs from the previous day **and** the reason differs (a new
scheduled rule takes effect, a single-day override starts or ends, or a fixed time
changes). Ordinary 1–2 minute daily drift from offset rules is not reported.
