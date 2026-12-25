"""Backend tests. Run from the backend folder:  python -m pytest -q tests"""
import calendar
import io
import os
import re
import sys
from datetime import date, datetime, timedelta, timezone

import pytest
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app as app_module  # noqa: E402
import init_db  # noqa: E402
import models  # noqa: E402
from utils import aladhan_sync  # noqa: E402
from utils.payload import build_sync_payload, masjid_today  # noqa: E402
from utils.prayer_engine import IqamahEngine, detect_upcoming_changes, fmt_12h  # noqa: E402


# ---------------------------------------------------------------- fixtures ---

class FakeResponse:
    def __init__(self, payload, status=200):
        self._payload, self.status_code = payload, status

    def json(self):
        return self._payload


class FakeAladhan:
    """Returns realistic Aladhan /v1/calendar responses without network access."""

    def __init__(self):
        self.calls = []

    def get(self, url, params=None, timeout=None):
        self.calls.append((url, params))
        year, month = (int(x) for x in re.search(r"/calendar/(\d+)/(\d+)", url).groups())
        days = calendar.monthrange(year, month)[1]
        data = []
        for d in range(1, days + 1):
            drift = d // 3  # times drift slowly through the month
            data.append({
                "timings": {
                    "Fajr": f"05:{20 + drift % 30:02d} (EST)", "Sunrise": "07:05 (EST)",
                    "Dhuhr": "11:55 (EST)", "Asr": f"14:{20 + drift % 10:02d} (EST)",
                    "Sunset": "16:25 (EST)", "Maghrib": f"16:{25 + drift % 10:02d} (EST)",
                    "Isha": f"17:{50 + drift % 9:02d} (EST)", "Imsak": "05:10 (EST)",
                    "Midnight": "23:50 (EST)",
                },
                "date": {
                    "readable": f"{d:02d} Dec {year}",
                    "gregorian": {"date": f"{d:02d}-{month:02d}-{year}", "format": "DD-MM-YYYY"},
                    "hijri": {"date": f"{d:02d}-06-1448", "day": str(d), "year": "1448",
                              "month": {"number": 6, "en": "Jumādá al-ākhirah", "ar": "جُمادى الآخرة"}},
                },
                "meta": {"timezone": "America/New_York", "method": {"id": params["method"]}},
            })
        return FakeResponse({"code": 200, "status": "OK", "data": data})


@pytest.fixture()
def tmp_env(tmp_path, monkeypatch):
    db_path = str(tmp_path / "test.db")
    conn = models.get_connection(db_path)
    models.create_schema(conn)
    init_db.seed(conn, admin_password="correct-horse-battery", quiet=True)
    monkeypatch.setattr(app_module, "FLYER_DIR", str(tmp_path / "flyers"))
    monkeypatch.setattr(app_module, "AUDIO_DIR", str(tmp_path / "audio"))
    monkeypatch.setattr(app_module, "BRANDING_DIR", str(tmp_path / "branding"))
    os.makedirs(tmp_path / "flyers")
    os.makedirs(tmp_path / "audio")
    yield conn, db_path, tmp_path
    conn.close()


@pytest.fixture()
def synced(tmp_env):
    conn, db_path, tmp_path = tmp_env
    today = masjid_today(models.get_settings(conn))
    aladhan_sync.sync_months(conn, list(aladhan_sync.months_from(today, 3)), session=FakeAladhan())
    return conn, db_path, tmp_path


@pytest.fixture()
def client(synced):
    conn, db_path, _ = synced
    flask_app = app_module.create_app(db_path=db_path)
    flask_app.config.update(TESTING=True, SESSION_COOKIE_SECURE=False)
    return flask_app.test_client(), conn


def csrf(client, path="/admin"):
    html = client.get(path).get_data(as_text=True)
    return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)


def login(client):
    token = csrf(client, "/admin/login")
    r = client.post("/admin/login", data={"username": "admin", "password": "correct-horse-battery",
                                          "csrf_token": token})
    assert r.status_code == 302
    return csrf(client)


# ------------------------------------------------------------ engine tests ---

def test_clean_aladhan_times_and_hijri():
    item = FakeAladhan().get("https://x/v1/calendar/2026/12", params={"method": 2})._payload["data"][4]
    row = aladhan_sync.parse_aladhan_day(item)
    assert row["date"] == "2026-12-05"
    assert row["fajr"] == "05:21" and row["sunrise"] == "07:05"
    assert row["hijri_day"] == 5 and row["hijri_year"] == 1448


def test_offset_rounding_fixed_fallback_and_override():
    rules = [
        {"id": 1, "prayer": "fajr", "mode": "offset", "offset_minutes": 20, "fixed_time": None,
         "rounding_minutes": 5, "effective_from": None},
        {"id": 2, "prayer": "isha", "mode": "fixed", "offset_minutes": None, "fixed_time": "19:45",
         "rounding_minutes": 0, "effective_from": None},
        {"id": 3, "prayer": "isha", "mode": "fixed", "offset_minutes": None, "fixed_time": "20:00",
         "rounding_minutes": 0, "effective_from": "2026-12-15"},
    ]
    engine = IqamahEngine(rules, {("2026-12-10", "isha"): "20:30"})
    assert engine.resolve("fajr", "2026-12-01", "05:23")[0] == "05:45"      # 05:43 -> 05:45
    assert engine.resolve("fajr", "2026-12-01", "05:21")[0] == "05:40"      # 05:41 -> 05:40
    assert engine.resolve("isha", "2026-12-01", "17:50")[0] == "19:45"
    assert engine.resolve("isha", "2026-12-14", "17:50")[0] == "19:45"
    assert engine.resolve("isha", "2026-12-15", "17:50")[0] == "20:00"      # scheduled change
    assert engine.resolve("isha", "2026-12-10", "17:50")[0] == "20:30"      # single-day override
    assert engine.resolve("isha", "2026-06-20", "22:10")[0] == "22:15"      # fixed earlier than adhan
    assert engine.resolve("maghrib", "2026-12-01", "16:25")[0] == "16:35"   # no rule -> +10
    assert fmt_12h("13:05") == "1:05 PM" and fmt_12h("00:10") == "12:10 AM"


def test_upcoming_changes_only_reports_meaningful_changes():
    start = date(2026, 12, 1)
    rows = {}
    for i in range(10):
        d = (start + timedelta(days=i)).isoformat()
        rows[d] = {"date": d, "fajr": f"05:{20 + i:02d}", "sunrise": "07:00", "dhuhr": "11:55",
                   "asr": "14:20", "maghrib": f"16:{25 + i:02d}", "isha": "17:50"}
    rules = [
        {"id": 1, "prayer": "maghrib", "mode": "offset", "offset_minutes": 5, "fixed_time": None,
         "rounding_minutes": 0, "effective_from": None},
        {"id": 2, "prayer": "isha", "mode": "fixed", "offset_minutes": None, "fixed_time": "19:45",
         "rounding_minutes": 0, "effective_from": None},
        {"id": 3, "prayer": "isha", "mode": "fixed", "offset_minutes": None, "fixed_time": "20:00",
         "rounding_minutes": 0, "effective_from": "2026-12-05"},
    ]
    engine = IqamahEngine(rules, {("2026-12-03", "asr"): "15:00"})
    changes = detect_upcoming_changes(rows, engine, "2026-12-01", 7)
    by_prayer = {c["prayer"]: c for c in changes}
    assert "maghrib" not in by_prayer                       # daily drift is not an alert
    assert by_prayer["isha"]["date"] == "2026-12-05"
    assert by_prayer["isha"]["message"] == "Starting Saturday Dec 5: Isha Iqamah changes to 8:00 PM"
    assert by_prayer["asr"]["single_day"] is True
    assert by_prayer["asr"]["message"].startswith("Thursday Dec 3 only")
    assert len([c for c in changes if c["prayer"] == "asr"]) == 1   # revert is not re-announced


# --------------------------------------------------------------- sync tests ---

def test_sync_preserves_manual_rows(tmp_env):
    conn, _, _ = tmp_env
    fake = FakeAladhan()
    aladhan_sync.sync_months(conn, [(2026, 12)], session=fake)
    assert conn.execute("SELECT COUNT(*) FROM prayer_times").fetchone()[0] == 31
    assert fake.calls[0][1] == {"latitude": 42.6526, "longitude": -73.7562, "method": 2, "school": 0}
    conn.execute("UPDATE prayer_times SET fajr='04:00', manual_override=1 WHERE date='2026-12-02'")
    conn.commit()
    summary = aladhan_sync.sync_months(conn, [(2026, 12)], session=fake)
    assert summary["skipped"] == 1 and summary["updated"] == 30
    assert models.get_prayer_row(conn, "2026-12-02")["fajr"] == "04:00"
    assert models.get_aladhan_settings(conn)["last_sync_status"].startswith("OK")


def test_sync_failure_is_recorded(tmp_env):
    conn, _, _ = tmp_env

    class Broken:
        def get(self, *a, **k):
            return FakeResponse({"code": 500, "status": "error"}, status=500)

    with pytest.raises(aladhan_sync.SyncError):
        aladhan_sync.sync_months(conn, [(2026, 12)], session=Broken())
    assert models.get_aladhan_settings(conn)["last_sync_status"].startswith("FAILED")


def test_csv_import(tmp_env):
    conn, _, _ = tmp_env
    text = ("date,fajr,sunrise,dhuhr,asr,maghrib,isha\n"
            "2027-01-01,05:55,07:20,12:05,14:30,16:35,18:00\n"
            "2027-01-02,bad,07:20,12:05,14:30,16:35,18:00\n")
    summary, errors = aladhan_sync.import_csv(conn, text)
    assert summary["inserted"] == 1 and len(errors) == 1
    assert models.get_prayer_row(conn, "2027-01-01")["source"] == "csv"


# ---------------------------------------------------------------- API tests ---

def test_pair_and_sync_flow(client):
    c, conn = client
    screen = models.get_screen_by_code(conn, "HALL-01")
    assert c.post("/api/v1/tv/pair", json={"screen_code": "HALL-01", "pin": "000000x"}).status_code == 403
    r = c.post("/api/v1/tv/pair", json={"screen_code": "hall-01", "pin": screen["pairing_pin"]})
    assert r.status_code == 200
    key = r.get_json()["api_key"]
    assert key == screen["api_key"]

    assert c.post("/api/v1/tv/HALL-01/sync", json={}).status_code == 401
    assert c.post("/api/v1/tv/NOPE/sync", headers={"X-API-Key": key}).status_code == 404

    r = c.post("/api/v1/tv/HALL-01/sync?days_ahead=35", headers={"X-API-Key": key},
               json={"app_version": "1.0.0", "ip_address": "192.168.1.50"})
    assert r.status_code == 200
    p = r.get_json()
    today = masjid_today(models.get_settings(conn)).isoformat()
    assert p["schema_version"] == 1 and p["days"][0]["date"] == today
    assert len(p["days"]) == 36
    assert [x["key"] for x in p["days"][0]["prayers"]] == ["fajr", "sunrise", "dhuhr", "asr", "maghrib", "isha"]
    assert p["days"][0]["prayers"][1]["iqamah"] is None
    assert p["screen"]["adhan_audio_mode"] == "chime"
    assert p["screen"]["takeover_minutes_by_prayer"]["fajr"] == 15
    assert p["screen"]["takeover_minutes_by_prayer"]["dhuhr"] == 10
    assert p["masjid"]["timezone"] == "America/New_York"
    assert len(p["flyers"]) == 3 and p["flyers"][0]["kind"] == "text"
    fridays = [d for d in p["days"] if d["is_friday"]]
    assert fridays and fridays[0]["dhuhr_replaced_by_jumuah"] and len(fridays[0]["jumuah"]) == 2
    assert p["hijri"]["today"].endswith("1448")
    row = models.get_screen_by_code(conn, "HALL-01")
    assert row["app_version"] == "1.0.0" and row["ip_address"] == "192.168.1.50" and row["last_seen"]

    # config_hash is stable when nothing changed
    again = c.post("/api/v1/tv/HALL-01/sync?days_ahead=35", headers={"X-API-Key": key}, json={}).get_json()
    assert again["config_hash"] == p["config_hash"]


def test_pairing_lockout(client):
    c, conn = client
    for _ in range(10):
        c.post("/api/v1/tv/pair", json={"screen_code": "LOBBY-01", "pin": "999999"})
    pin = models.get_screen_by_code(conn, "LOBBY-01")["pairing_pin"]
    assert c.post("/api/v1/tv/pair", json={"screen_code": "LOBBY-01", "pin": pin}).status_code == 423


def test_hijri_offset(client):
    c, conn = client
    key = models.get_screen_by_code(conn, "HALL-01")["api_key"]
    base = c.get("/api/v1/tv/HALL-01/sync", headers={"X-API-Key": key}).get_json()["hijri"]["today"]
    conn.execute("UPDATE aladhan_settings SET hijri_offset = 1 WHERE id = 1")
    conn.commit()
    shifted = c.get("/api/v1/tv/HALL-01/sync", headers={"X-API-Key": key}).get_json()["hijri"]["today"]
    assert int(shifted.split()[0]) == int(base.split()[0]) + 1 or shifted.split()[0] == "1"


# -------------------------------------------------------------- admin tests ---

def test_admin_requires_login_and_csrf(client):
    c, _ = client
    assert c.get("/admin").status_code == 302
    assert c.post("/admin/login", data={"username": "admin", "password": "x"}).status_code == 400
    token = csrf(c, "/admin/login")
    r = c.post("/admin/login", data={"username": "admin", "password": "wrong", "csrf_token": token})
    assert b"Wrong username or password" in r.data


def test_all_admin_pages_render(client):
    c, conn = client
    login(c)
    sid = models.get_screen_by_code(conn, "HALL-01")["id"]
    for path in ["/admin", "/admin/screens/new", f"/admin/screens/{sid}", "/admin/location", "/admin/iqamah",
                 "/admin/timetable", "/admin/timetable?month=2027-02", "/admin/flyers", "/admin/settings",
                 "/admin/password", "/admin/qr.png?data=https://example.org", "/healthz"]:
        r = c.get(path)
        assert r.status_code == 200, (path, r.status_code)


def test_admin_crud_end_to_end(client):
    c, conn = client
    token = login(c)

    # screens
    r = c.post("/admin/screens/new", data={"csrf_token": token, "name": "Sisters Section", "location": "Upstairs",
                                           "screen_code": "sis-01", "enable_iqamah_takeover": "1",
                                           "takeover_duration_minutes": "12", "adhan_audio_mode": "off",
                                           "iqamah_audio_mode": "chime", "volume_percent": "40"})
    assert r.status_code == 302
    sis = models.get_screen_by_code(conn, "SIS-01")
    assert sis["volume_percent"] == 40 and sis["iqamah_audio_mode"] == "chime"
    c.post(f"/admin/screens/{sis['id']}/action", data={"csrf_token": token, "action": "force_refresh"})
    assert models.get_screen(conn, sis["id"])["force_refresh"] == 1

    # image flyer targeted to the sisters screen only
    img = Image.new("RGB", (2400, 1600), (20, 120, 60))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    buf.seek(0)
    r = c.post("/admin/flyers", data={"csrf_token": token, "kind": "image", "title": "Family Night",
                                      "image": (buf, "family.png"), "slide_seconds": "12",
                                      "target": "selected", "screen_ids": str(sis["id"]), "active": "1"},
               content_type="multipart/form-data")
    assert r.status_code == 302
    flyer = conn.execute("SELECT * FROM flyers WHERE title='Family Night'").fetchone()
    with Image.open(os.path.join(app_module.FLYER_DIR, flyer["image_filename"])) as saved:
        assert max(saved.size) == 1920 and flyer["file_hash"]

    # expired flyer is hidden
    c.post("/admin/flyers", data={"csrf_token": token, "kind": "text", "title": "Old", "text_body": "Gone",
                                  "end_date": "2020-01-01", "target": "all", "active": "1"})

    # settings + audio
    r = c.post("/admin/settings", data={"csrf_token": token, "masjid_name": "Test Masjid", "ticker_message": "Hi",
                                        "takeover_message": "Silence phones", "welcome_title": "W",
                                        "welcome_text": "T", "donation_url": "https://donate.example",
                                        "donation_label": "Give", "iqamah_alert_lookahead_days": "7",
                                        "takeover_minutes_isha": "20"})
    assert r.status_code == 302
    mp3 = io.BytesIO(b"ID3\x03\x00\x00\x00" + b"\x00" * 200)
    c.post("/admin/settings/audio", data={"csrf_token": token, "kind": "adhan_full", "action": "upload",
                                          "audio": (mp3, "adhan.mp3")}, content_type="multipart/form-data")
    assert models.get_settings(conn)["custom_adhan_full"].startswith("adhan_full_")

    # iqamah rule scheduled 3 days out + jumuah edit
    today = masjid_today(models.get_settings(conn))
    future = (today + timedelta(days=3)).isoformat()
    c.post("/admin/iqamah/rules", data={"csrf_token": token, "prayer": "isha", "mode": "fixed",
                                        "fixed_time": "20:15", "effective_from": future})
    c.post("/admin/jumuah", data={"csrf_token": token, "label": "Jumu'ah 3", "khutbah_time": "14:30",
                                  "iqamah_time": "15:00", "active": "1"})
    assert len(models.list_jumuah(conn)) == 3

    # timetable single-day edit
    day = (today + timedelta(days=1)).isoformat()
    row = models.get_prayer_row(conn, day)
    form = {"csrf_token": token, **{f"adhan_{k}": row[k] for k in models.ALL_TIMES}, "iqamah_maghrib": "17:00"}
    c.post(f"/admin/timetable/{day}", data=form)
    assert conn.execute("SELECT iqamah_time FROM iqamah_overrides WHERE date=? AND prayer='maghrib'",
                        (day,)).fetchone()[0] == "17:00"
    assert models.get_prayer_row(conn, day)["manual_override"] == 0
    form["adhan_fajr"] = "05:01"
    c.post(f"/admin/timetable/{day}", data=form)
    assert models.get_prayer_row(conn, day)["manual_override"] == 1

    # what the sisters TV receives
    key = sis["api_key"]
    p = c.post("/api/v1/tv/SIS-01/sync", headers={"X-API-Key": key}, json={}).get_json()
    titles = [f["title"] for f in p["flyers"]]
    assert "Family Night" in titles and "Old" not in titles
    image = next(f for f in p["flyers"] if f["title"] == "Family Night")
    assert image["image_url"].startswith("http://localhost/static/uploads/flyers/")
    assert p["screen"]["force_refresh"] is True
    assert p["screen"]["takeover_minutes_by_prayer"]["isha"] == 20
    assert p["audio"]["adhan_full_url"].endswith(".mp3") and p["audio"]["adhan_chime_url"] is None
    assert p["masjid"]["name"] == "Test Masjid"
    assert any(ch["prayer"] == "isha" and ch["new_iqamah"] == "20:15" for ch in p["upcoming_iqamah_changes"])
    assert any(ch["prayer"] == "maghrib" and ch["single_day"] for ch in p["upcoming_iqamah_changes"])
    day1 = next(d for d in p["days"] if d["date"] == day)
    assert next(x for x in day1["prayers"] if x["key"] == "maghrib")["iqamah"] == "17:00"
    # force refresh is delivered once
    p2 = c.post("/api/v1/tv/SIS-01/sync", headers={"X-API-Key": key}, json={}).get_json()
    assert p2["screen"]["force_refresh"] is False

    # the hall TV does not get the sisters-only flyer
    hall_key = models.get_screen_by_code(conn, "HALL-01")["api_key"]
    hall = c.get("/api/v1/tv/HALL-01/sync", headers={"X-API-Key": hall_key}).get_json()
    assert "Family Night" not in [f["title"] for f in hall["flyers"]]

    # location save + csv upload via the UI
    r = c.post("/admin/location", data={"csrf_token": token, "latitude": "40.7128", "longitude": "-74.0060",
                                        "method": "3", "school": "1", "hijri_offset": "-1",
                                        "timezone": "America/New_York"})
    a = models.get_aladhan_settings(conn)
    assert a["method"] == 3 and a["school"] == 1 and a["hijri_offset"] == -1
    csv_bytes = io.BytesIO(b"date,fajr,sunrise,dhuhr,asr,maghrib,isha\n2030-01-01,06:00,07:20,12:05,14:30,16:35,18:00\n")
    c.post("/admin/location/csv", data={"csrf_token": token, "csv_file": (csv_bytes, "t.csv")},
           content_type="multipart/form-data")
    assert models.get_prayer_row(conn, "2030-01-01") is not None

    # delete flyer removes the file
    path = os.path.join(app_module.FLYER_DIR, flyer["image_filename"])
    c.post(f"/admin/flyers/{flyer['id']}/action", data={"csrf_token": token, "action": "delete"})
    assert not os.path.exists(path)


def test_cron_needs_sync(tmp_env):
    import cron_sync
    conn, _, _ = tmp_env
    today = date(2026, 12, 10)
    due, loaded = cron_sync.needs_sync(conn, today)
    assert due and loaded == 0
    aladhan_sync.sync_months(conn, list(aladhan_sync.months_from(today, 3)), session=FakeAladhan())
    due, loaded = cron_sync.needs_sync(conn, today)
    assert not due and loaded == 35


def test_works_under_masjid_prefix(synced):
    """PythonAnywhere setup: mounted at /masjid next to another app via DispatcherMiddleware."""
    from werkzeug.middleware.dispatcher import DispatcherMiddleware
    from werkzeug.test import Client
    from werkzeug.wrappers import Response

    conn, db_path, _ = synced
    masjid = app_module.create_app(db_path=db_path)
    masjid.config.update(TESTING=True, SESSION_COOKIE_SECURE=False)
    root = Response("other app")
    c = Client(DispatcherMiddleware(root, {"/masjid": masjid.wsgi_app}))

    assert c.get("/").get_data(as_text=True) == "other app"
    r = c.get("/masjid/admin/screens/1")
    assert r.status_code == 302 and "/masjid/admin/login?next=/admin/screens/1" in r.headers["Location"]
    html = c.get("/masjid/admin/login").get_data(as_text=True)
    assert "/masjid/static/vendor/bootstrap/bootstrap.min.css" in html
    token = re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)
    r = c.post("/masjid/admin/login?next=/admin/screens/1",
               data={"username": "admin", "password": "correct-horse-battery", "csrf_token": token})
    assert r.headers["Location"].endswith("/masjid/admin/screens/1")
    assert "localhost/masjid" in c.get("/masjid/admin/screens/1").get_data(as_text=True)

    key = models.get_screen_by_code(conn, "HALL-01")["api_key"]
    conn.execute("INSERT INTO flyers (title, kind, image_filename, slide_seconds, target_all, active, sort_order, created_at)"
                 " VALUES ('X','image','1_abc.jpg',10,1,1,0,'x')")
    conn.commit()
    p = c.get("/masjid/api/v1/tv/HALL-01/sync", headers={"X-API-Key": key}).get_json()
    img = next(f for f in p["flyers"] if f["kind"] == "image")
    assert img["image_url"] == "http://localhost/masjid/static/uploads/flyers/1_abc.jpg"


def test_logo_upload_and_payload(client):
    c, conn = client
    token = login(c)
    img = Image.new("RGBA", (1600, 1200), (0, 0, 0, 0))   # blue mark on a transparent background
    img.paste((6, 71, 138, 255), (300, 200, 1300, 1000))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    data = buf.getvalue()
    r = c.post("/admin/settings/logo", data={"csrf_token": token, "action": "upload", "logo": (io.BytesIO(data), "logo.png")},
               content_type="multipart/form-data")
    assert r.status_code == 302
    s = models.get_settings(conn)
    assert s["logo_filename"].startswith("logo_") and s["logo_on_dark_filename"].startswith("logo_on_dark_")
    dark = Image.open(os.path.join(app_module.BRANDING_DIR, s["logo_on_dark_filename"]))
    assert dark.mode == "RGBA" and max(dark.size) <= 1024
    assert dark.getpixel((dark.width // 2, dark.height // 2)) == (255, 255, 255, 255)  # white on the TVs
    assert dark.getpixel((0, 0))[3] == 0                                           # transparent edges
    key = models.get_screen_by_code(conn, "HALL-01")["api_key"]
    p = c.get("/api/v1/tv/HALL-01/sync", headers={"X-API-Key": key}).get_json()
    assert p["masjid"]["logo_on_dark_url"].endswith(s["logo_on_dark_filename"])
    assert "/static/uploads/branding/" in p["masjid"]["logo_url"]
    assert b"navbar-logo" in c.get("/admin").data
    c.post("/admin/settings/logo", data={"csrf_token": token, "action": "remove"})
    assert models.get_settings(conn)["logo_filename"] is None


def test_migrate_adds_logo_columns_to_old_database(tmp_path):
    import sqlite3
    path = str(tmp_path / "old.db")
    old = sqlite3.connect(path)
    old.executescript(models.SCHEMA.replace("  logo_filename TEXT,\n  logo_on_dark_filename TEXT,\n", ""))
    old.close()
    conn = models.get_connection(path)
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(settings)")}
    assert "logo_filename" not in cols
    models.migrate(conn)
    models.migrate(conn)  # idempotent
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(settings)")}
    assert {"logo_filename", "logo_on_dark_filename"} <= cols


def test_screen_orientation(client):
    c, conn = client
    token = login(c)
    sid = models.get_screen_by_code(conn, "LOBBY-01")["id"]
    html = c.get(f"/admin/screens/{sid}").get_data(as_text=True)
    assert 'name="orientation"' in html and "Portrait – TV turned clockwise" in html
    form = {"csrf_token": token, "name": "Main Lobby", "location": "Entrance", "screen_code": "LOBBY-01",
            "enable_iqamah_takeover": "1", "takeover_duration_minutes": "5", "adhan_audio_mode": "full_adhan",
            "iqamah_audio_mode": "off", "volume_percent": "85", "orientation": "portrait_cw"}
    assert c.post(f"/admin/screens/{sid}", data=form).status_code == 302
    key = models.get_screen_by_code(conn, "LOBBY-01")["api_key"]
    p = c.get("/api/v1/tv/LOBBY-01/sync", headers={"X-API-Key": key}).get_json()
    assert p["screen"]["orientation"] == "portrait_cw"
    assert "Portrait" in c.get("/admin").get_data(as_text=True)
    hall_key = models.get_screen_by_code(conn, "HALL-01")["api_key"]
    assert c.get("/api/v1/tv/HALL-01/sync", headers={"X-API-Key": hall_key}).get_json()["screen"]["orientation"] == "landscape"
    form["orientation"] = "sideways"
    c.post(f"/admin/screens/{sid}", data=form)
    assert models.get_screen_by_code(conn, "LOBBY-01")["orientation"] == "portrait_cw"


def test_migrate_adds_orientation_to_old_screens_table(tmp_path):
    import sqlite3
    path = str(tmp_path / "old2.db")
    old = sqlite3.connect(path)
    old.executescript(models.SCHEMA.replace("  orientation TEXT NOT NULL DEFAULT 'landscape',\n", ""))
    old.execute("INSERT INTO screens (name, screen_code, api_key, pairing_pin, created_at) VALUES ('A','A1','k','123456','x')")
    old.commit()
    old.close()
    conn = models.get_connection(path)
    models.migrate(conn)
    assert conn.execute("SELECT orientation FROM screens").fetchone()[0] == "landscape"


def test_refresh_all_screens(client):
    c, conn = client
    token = login(c)
    assert b"Refresh all screens" in c.get("/admin").data
    r = c.post("/admin/screens/refresh-all", data={"csrf_token": token})
    assert r.status_code == 302
    assert all(s["force_refresh"] == 1 for s in models.list_screens(conn))


def test_jumuah_single_time(client):
    c, conn = client
    token = login(c)
    c.post("/admin/jumuah", data={"csrf_token": token, "label": "Jumu'ah", "khutbah_time": "13:15", "active": "1"})
    shift = conn.execute("SELECT * FROM jumuah_shifts WHERE khutbah_time='13:15'").fetchone()
    assert shift["iqamah_time"] == "13:15" and shift["active"] == 1
    key = models.get_screen_by_code(conn, "HALL-01")["api_key"]
    p = c.get("/api/v1/tv/HALL-01/sync?days_ahead=10", headers={"X-API-Key": key}).get_json()
    j = next(x for x in p["jumuah"] if x["khutbah"] == "13:15")
    assert j["iqamah"] == "13:15"
    friday = next(d for d in p["days"] if d["is_friday"])
    assert all(x["iqamah"] == x["khutbah"] for x in friday["jumuah"])
    assert 'name="iqamah_time"' not in c.get("/admin/iqamah").get_data(as_text=True)


def test_public_prayer_times_feed(client):
    c, conn = client
    r = c.get("/api/v1/public/prayer-times?days=10")
    assert r.status_code == 200
    assert r.headers["Access-Control-Allow-Origin"] == "*"
    p = r.get_json()
    assert p["today"] == masjid_today(models.get_settings(conn)).isoformat()
    assert len(p["days"]) == 10 and p["days"][0]["date"] == p["today"]
    assert [x["key"] for x in p["days"][0]["prayers"]][0] == "fajr"
    assert p["jumuah"] and "time" in p["jumuah"][0]
    assert "api_key" not in r.get_data(as_text=True) and "pairing_pin" not in r.get_data(as_text=True)
    assert c.get("/api/v1/public/prayer-times?days=999").get_json()["days"].__len__() <= 31
    assert c.get("/static/widget.js").status_code == 200


def test_donation_methods(client):
    c, conn = client
    token = login(c)
    for label, url in [("Apple Pay / Google Pay", "https://pay.example/a"), ("Venmo", "https://venmo.com/u/x"),
                       ("Cash App", "https://cash.app/$x"), ("PayPal", "https://paypal.me/x")]:
        r = c.post("/admin/settings/donations", data={"csrf_token": token, "action": "add", "label": label,
                                                      "url": url, "active": "1", "sort_order": "0"})
        assert r.status_code == 302
    assert c.post("/admin/settings/donations", data={"csrf_token": token, "action": "add", "label": "Bad",
                                                     "url": "javascript:alert(1)", "active": "1"}).status_code == 302
    rows = models.list_donation_methods(conn, active_only=False)
    assert [r["label"] for r in rows] == ["Apple Pay / Google Pay", "Venmo", "Cash App", "PayPal"]
    html = c.get("/admin/settings").get_data(as_text=True)
    assert "Donation QR codes" in html and "venmo.com/u/x" in html
    key = models.get_screen_by_code(conn, "HALL-01")["api_key"]
    p = c.get("/api/v1/tv/HALL-01/sync", headers={"X-API-Key": key}).get_json()
    assert [m["label"] for m in p["donation_methods"]] == ["Apple Pay / Google Pay", "Venmo", "Cash App", "PayPal"]
    assert p["donation_url"] == "https://pay.example/a"
    venmo = rows[1]["id"]
    c.post("/admin/settings/donations", data={"csrf_token": token, "action": "save", "method_id": venmo,
                                              "label": "Venmo", "url": "https://venmo.com/u/x", "sort_order": "0"})
    p = c.get("/api/v1/tv/HALL-01/sync", headers={"X-API-Key": key}).get_json()
    assert "Venmo" not in [m["label"] for m in p["donation_methods"]]   # switched off
    c.post("/admin/settings/donations", data={"csrf_token": token, "action": "delete", "method_id": venmo})
    assert len(models.list_donation_methods(conn, active_only=False)) == 3


def test_clock_change_alert():
    start = date(2027, 3, 10)
    rows = {}
    for i in range(6):
        d = (start + timedelta(days=i)).isoformat()
        shift = 60 if i >= 4 else 0       # clocks go forward on day 4
        def t(h, m):
            return f"{(h * 60 + m + shift) // 60:02d}:{(h * 60 + m + shift) % 60:02d}"
        rows[d] = {"date": d, "fajr": t(5, 20 - i), "sunrise": t(6, 40), "dhuhr": t(12, 5), "asr": t(15, 20 + i),
                   "maghrib": t(17, 55 + i), "isha": t(19, 10 + i)}
    engine = IqamahEngine([], {})
    changes = detect_upcoming_changes(rows, engine, start.isoformat(), 5)
    adhan = [c for c in changes if c["kind"] == "adhan"]
    assert len(adhan) == 1 and adhan[0]["date"] == "2027-03-14"
    assert "1 hour later" in adhan[0]["message"]
    assert all(c["kind"] == "iqamah" for c in changes if c is not adhan[0])


def test_app_update_in_payload(tmp_path, monkeypatch):
    import json as _json
    from utils import payload as P
    rel = tmp_path / "tv-version.json"
    monkeypatch.setattr(P, "TV_RELEASE_FILE", str(rel))
    assert P.tv_app_release("https://x/masjid/") is None
    rel.write_text(_json.dumps({"version_code": 4, "version_name": "1.3.0", "sha256": "AB" * 32}))
    r = P.tv_app_release("https://x/masjid/")
    assert r == {"version_code": 4, "version_name": "1.3.0", "sha256": "ab" * 32,
                 "url": "https://x/masjid/static/tv.apk"}
    rel.write_text("{broken")
    assert P.tv_app_release() is None


def test_toggle_flyers(client):
    c, conn = client
    token = login(c)
    s = models.get_screen_by_code(conn, "HALL-01")
    key = s["api_key"]
    sync = lambda: c.get("/api/v1/tv/HALL-01/sync", headers={"X-API-Key": key}).get_json()
    assert sync()["screen"]["show_flyers"] is True
    assert b"Flyers on" in c.get("/admin").data
    assert c.post(f"/admin/screens/{s['id']}/flyers", data={"csrf_token": token}).status_code == 302
    assert sync()["screen"]["show_flyers"] is False
    assert b"Times only" in c.get("/admin").data
    assert 'name="show_flyers"' in c.get(f"/admin/screens/{s['id']}").get_data(as_text=True)
    c.post(f"/admin/screens/{s['id']}/flyers", data={"csrf_token": token})
    assert sync()["screen"]["show_flyers"] is True


def test_update_note():
    from app import update_note
    rel = {"version_name": "1.3.0"}
    assert update_note("1.2.0", rel)[0] == "needs manual update to v1.3.0"
    assert update_note("1.3.0", rel) is None
    assert update_note("1.3.0", {"version_name": "1.3.1"})[0] == "v1.3.1 installs tonight"
    assert update_note(None, rel) is None


def test_times_page_seconds(client):
    c, conn = client
    token = login(c)
    s = models.get_screen_by_code(conn, "HALL-01")
    key = s["api_key"]
    sync = lambda: c.get("/api/v1/tv/HALL-01/sync", headers={"X-API-Key": key}).get_json()
    assert sync()["screen"]["times_page_seconds"] == 30
    form = {k: s[k] for k in ("name", "location", "screen_code", "adhan_audio_mode", "iqamah_audio_mode",
                              "volume_percent", "orientation", "takeover_duration_minutes")}
    form.update({"csrf_token": token, "show_flyers": "1", "times_page_seconds": "45"})
    assert c.post(f"/admin/screens/{s['id']}", data=form).status_code == 302
    assert sync()["screen"]["times_page_seconds"] == 45
    form["times_page_seconds"] = "2"
    c.post(f"/admin/screens/{s['id']}", data=form)
    assert sync()["screen"]["times_page_seconds"] == 10
    assert 'name="times_page_seconds"' in c.get(f"/admin/screens/{s['id']}").get_data(as_text=True)


def test_ramadan_module_unit():
    from utils import ramadan as R
    assert R.parse_eid_times("8:00 AM, 9:30 am") == ["08:00", "09:30"]
    assert R.parse_taraweeh_nights("2027-03-05 9:00 PM\n\n2027-03-06 21:15") == {
        "2027-03-05": "21:00", "2027-03-06": "21:15"}
    with pytest.raises(ValueError):
        R.parse_taraweeh_nights("March 5 9pm")
    settings = {"ramadan_mode": "auto", "ramadan_start": "2027-02-08", "ramadan_days": 29, "imsak_minutes": 10,
                "taraweeh_time": "20:30", "taraweeh_nights": "2027-02-10 21:00", "eid_times": "08:00, 09:30"}
    cfg = R.config(settings)
    assert R.day_info(cfg, "2027-02-07", "05:40") is None
    assert R.day_info(cfg, "2027-02-08", "05:40") == {"day": 1, "of": 29, "imsak": "05:30", "taraweeh": "20:30"}
    assert R.day_info(cfg, "2027-02-10", "05:38")["taraweeh"] == "21:00"
    assert R.day_info(cfg, "2027-03-08", "05:00")["day"] == 29
    assert R.day_info(cfg, "2027-03-09", "05:00") is None and R.is_eid(cfg, "2027-03-09")
    assert R.config(dict(settings, ramadan_mode="off")) is None
    assert R.config(dict(settings, ramadan_start=None)) is None
    on = R.config(dict(settings, ramadan_mode="on"))
    assert R.day_info(on, "2026-12-20", "05:50")["day"] is None  # preview before the start date


def test_ramadan_settings_payload_and_feed(client):
    c, conn = client
    token = login(c)
    today = masjid_today(models.get_settings(conn))
    start = (today - timedelta(days=4)).isoformat()
    r = c.post("/admin/settings/ramadan", data={"csrf_token": token, "ramadan_mode": "auto", "ramadan_start": start,
                                                 "ramadan_days": "30", "imsak_minutes": "10",
                                                 "taraweeh_time": "8:30 PM", "eid_times": "8:00 AM",
                                                 "taraweeh_nights": ""})
    assert r.status_code == 302
    s = models.get_settings(conn)
    assert s["taraweeh_time"] == "20:30" and s["eid_times"] == "08:00"
    key = models.get_screen_by_code(conn, "HALL-01")["api_key"]
    p = c.get("/api/v1/tv/HALL-01/sync", headers={"X-API-Key": key}).get_json()
    d0 = p["days"][0]
    assert d0["ramadan"]["day"] == 5 and d0["ramadan"]["taraweeh"] == "20:30"
    fajr = next(x["adhan"] for x in d0["prayers"] if x["key"] == "fajr")
    h, m = map(int, fajr.split(":"))
    assert d0["ramadan"]["imsak"] == f"{(h * 60 + m - 10) // 60:02d}:{(h * 60 + m - 10) % 60:02d}"
    assert p["ramadan"]["eid_times"] == ["08:00"] and p["ramadan"]["days"] == 30
    feed = c.get("/api/v1/public/prayer-times?days=3").get_json()
    assert feed["days"][0]["ramadan"]["day"] == 5 and feed["ramadan"]["start"] == start
    assert "Ramadan" in c.get("/admin/settings").get_data(as_text=True)
    # bad input is refused, mode off clears everything
    c.post("/admin/settings/ramadan", data={"csrf_token": token, "ramadan_mode": "auto", "ramadan_start": "",
                                            "taraweeh_time": "", "eid_times": "", "taraweeh_nights": ""})
    assert models.get_settings(conn)["ramadan_start"] == start
    c.post("/admin/settings/ramadan", data={"csrf_token": token, "ramadan_mode": "off", "ramadan_start": start,
                                            "taraweeh_time": "", "eid_times": "", "taraweeh_nights": ""})
    p = c.get("/api/v1/tv/HALL-01/sync", headers={"X-API-Key": key}).get_json()
    assert p["ramadan"] is None and p["days"][0]["ramadan"] is None


def test_announcement_ticker_and_slide_flags(client):
    c, conn = client
    token = login(c)
    r = c.post("/admin/flyers", data={"csrf_token": token, "kind": "text", "title": "Parking",
                                      "text_body": "Use the back lot this Friday", "slide_seconds": "12",
                                      "show_ticker": "1", "where_shown": "1", "active": "1", "target": "all"})
    assert r.status_code == 302
    c.post("/admin/flyers", data={"csrf_token": token, "kind": "text", "title": "Nowhere", "text_body": "x",
                                  "where_shown": "1", "active": "1", "target": "all"})
    assert conn.execute("SELECT COUNT(*) FROM flyers WHERE title='Nowhere'").fetchone()[0] == 0
    key = models.get_screen_by_code(conn, "HALL-01")["api_key"]
    p = c.get("/api/v1/tv/HALL-01/sync", headers={"X-API-Key": key}).get_json()
    f = next(x for x in p["flyers"] if x["title"] == "Parking")
    assert f["slide"] is False and f["ticker"] is True
    assert p["masjid"]["ticker_message"].endswith("Parking: Use the back lot this Friday")


def test_screen_show_donations_and_announcements(client, tmp_path):
    c, conn = client
    token = login(c)
    s = models.get_screen_by_code(conn, "HALL-01")
    key = s["api_key"]
    sync = lambda: c.get("/api/v1/tv/HALL-01/sync", headers={"X-API-Key": key}).get_json()
    # both default on, so nothing changes until the admin flips them
    assert sync()["screen"]["show_donations"] is True and sync()["screen"]["show_announcements"] is True
    html = c.get(f"/admin/screens/{s['id']}").get_data(as_text=True)
    assert 'name="show_donations"' in html and 'name="show_announcements"' in html
    assert "What this TV shows" in html
    dash = c.get("/admin").get_data(as_text=True)
    assert "No QR codes" not in dash and "No ticker" not in dash
    form = {k: s[k] for k in ("name", "location", "screen_code", "adhan_audio_mode", "iqamah_audio_mode",
                              "volume_percent", "orientation", "takeover_duration_minutes", "times_page_seconds")}
    form.update({"csrf_token": token, "show_flyers": "1", "show_announcements": "1"})
    assert c.post(f"/admin/screens/{s['id']}", data=form).status_code == 302
    p = sync()
    assert p["screen"]["show_donations"] is False and p["screen"]["show_announcements"] is True
    assert p["donation_methods"] is not None  # data still sent; the TV hides the row
    del form["show_announcements"]
    form["show_donations"] = "1"
    c.post(f"/admin/screens/{s['id']}", data=form)
    p = sync()
    assert p["screen"]["show_donations"] is True and p["screen"]["show_announcements"] is False
    dash = c.get("/admin").get_data(as_text=True)
    assert "No ticker" in dash and "No QR codes" not in dash
    # the other TV is untouched
    lobby_key = models.get_screen_by_code(conn, "LOBBY-01")["api_key"]
    lp = c.get("/api/v1/tv/LOBBY-01/sync", headers={"X-API-Key": lobby_key}).get_json()
    assert lp["screen"]["show_donations"] is True and lp["screen"]["show_announcements"] is True
    # a new screen starts with both on
    new = {"csrf_token": token, "name": "Sisters", "location": "", "screen_code": "SIS-01",
           "adhan_audio_mode": "off", "iqamah_audio_mode": "off", "orientation": "landscape"}
    assert 'name="show_donations" value="1" checked' in c.get("/admin/screens/new").get_data(as_text=True)
    new.update({"show_donations": "1", "show_announcements": "1"})
    c.post("/admin/screens/new", data=new)
    row = models.get_screen_by_code(conn, "SIS-01")
    assert row["show_donations"] == 1 and row["show_announcements"] == 1
    # an old database gets both columns switched on
    import sqlite3
    path = str(tmp_path / "old15.db")
    old = sqlite3.connect(path)
    old.executescript(models.SCHEMA.replace("  show_donations INTEGER NOT NULL DEFAULT 1,\n", "")
                      .replace("  show_announcements INTEGER NOT NULL DEFAULT 1,\n", ""))
    old.execute("INSERT INTO screens (name, screen_code, api_key, pairing_pin, created_at) VALUES ('A','A1','k','123456','x')")
    old.commit()
    old.close()
    mconn = models.get_connection(path)
    models.migrate(mconn)
    assert tuple(mconn.execute("SELECT show_donations, show_announcements FROM screens").fetchone()) == (1, 1)


def test_iqamah_countdown_settings(client, tmp_path):
    c, conn = client
    token = login(c)
    key = models.get_screen_by_code(conn, "HALL-01")["api_key"]
    sync = lambda: c.get("/api/v1/tv/HALL-01/sync", headers={"X-API-Key": key}).get_json()
    m = sync()["masjid"]
    assert m["iqamah_countdown_minutes"] == 5
    assert m["iqamah_countdown_message"] == "Please silence your phones and straighten the rows"
    html = c.get("/admin/settings").get_data(as_text=True)
    assert "Iqamah countdown" in html and 'name="iqamah_countdown_minutes"' in html
    url = "/admin/settings/iqamah-countdown"
    assert c.post(url, data={"csrf_token": token, "iqamah_countdown_minutes": "8",
                             "iqamah_countdown_message": "  Rows straight  " + "x" * 200}).status_code == 302
    m = sync()["masjid"]
    assert m["iqamah_countdown_minutes"] == 8
    assert m["iqamah_countdown_message"].startswith("Rows straight  x")
    assert len(m["iqamah_countdown_message"]) == 120
    c.post(url, data={"csrf_token": token, "iqamah_countdown_minutes": "0", "iqamah_countdown_message": ""})
    m = sync()["masjid"]
    assert m["iqamah_countdown_minutes"] == 0 and m["iqamah_countdown_message"] == ""
    c.post(url, data={"csrf_token": token, "iqamah_countdown_minutes": "999", "iqamah_countdown_message": "Hi"})
    assert sync()["masjid"]["iqamah_countdown_minutes"] == 30
    # saving the main settings form leaves the countdown alone
    s = models.get_settings(conn)
    c.post("/admin/settings", data={"csrf_token": token, "masjid_name": s["masjid_name"],
                                    "ticker_message": s["ticker_message"], "takeover_message": s["takeover_message"],
                                    "donation_label": s["donation_label"]})
    assert sync()["masjid"]["iqamah_countdown_minutes"] == 30
    # an old database gets the defaults
    import sqlite3
    path = str(tmp_path / "old15s.db")
    old = sqlite3.connect(path)
    old.executescript(models.SCHEMA
                      .replace("  iqamah_countdown_minutes INTEGER NOT NULL DEFAULT 5,\n", "")
                      .replace("  iqamah_countdown_message TEXT NOT NULL DEFAULT "
                               "'Please silence your phones and straighten the rows',\n", ""))
    old.execute("INSERT INTO settings (id, masjid_name, updated_at) VALUES (1, 'M', 'x')")
    old.commit()
    old.close()
    mconn = models.get_connection(path)
    models.migrate(mconn)
    row = models.get_settings(mconn)
    assert row["iqamah_countdown_minutes"] == 5
    assert row["iqamah_countdown_message"] == "Please silence your phones and straighten the rows"


# ---------------------------------------------------------- TV offline alerts ---

def test_offline_alert_emails_once_then_back_online(tmp_env):
    from utils import offline_alert
    conn, db_path, _ = tmp_env
    now = datetime(2026, 12, 11, 20, 0, tzinfo=timezone.utc)
    sent = []

    def send(cfg, to, subject, body):
        sent.append((to, subject, body))

    def seen(code, minutes_ago):
        stamp = (now - timedelta(minutes=minutes_ago)).isoformat().replace("+00:00", "Z")
        conn.execute("UPDATE screens SET last_seen = ? WHERE screen_code = ?", (stamp, code))
        conn.commit()

    def check():
        sent.clear()
        return offline_alert.run(conn, db_path, now=now, send=send)

    conn.execute("DELETE FROM screens")
    for code in ("HALL", "LOBBY", "SPARE"):  # SPARE is never paired, so never reported
        models.create_screen(conn, code.title(), "", code)
    seen("HALL", 45)
    seen("LOBBY", 2)

    check()
    assert sent == []  # off by default
    models.update_row(conn, "settings", 1, {"offline_alert_enabled": 1, "offline_alert_emails": "a@x.org\nb@x.org"})

    assert check().startswith("FAILED") and sent == []  # no mailbox yet; nothing marked as reported
    offline_alert.save_smtp(db_path, "gmail", "tv@x.org", "secret")

    def broken(*_a):
        raise OSError("network down")
    assert offline_alert.run(conn, db_path, now=now, send=broken).startswith("FAILED")

    check()  # retried after the failure
    assert len(sent) == 1
    to, subject, body = sent[0]
    assert to == ["a@x.org", "b@x.org"] and subject.endswith("Hall TV is offline")
    assert "45 minutes ago" in body and "2:15 PM" in body and "Lobby" not in body and "Spare" not in body
    check()
    assert sent == []  # one email per outage

    seen("LOBBY", 31)
    check()
    assert "all 2 TVs are offline" in sent[0][1]

    seen("HALL", 1)
    seen("LOBBY", 1)
    check()
    assert "2 TVs are back online" in sent[0][1]
    check()
    assert sent == []
    seen("HALL", 29)
    check()
    assert sent == []  # under the 30 minute limit


def test_offline_alert_settings_form(client, monkeypatch):
    from utils import offline_alert
    c, conn = client
    db_path = conn.execute("PRAGMA database_list").fetchone()["file"]
    token = login(c)
    sent = []
    monkeypatch.setattr(offline_alert, "send_email", lambda cfg, to, *_a: sent.append((cfg["password"], to)))

    def post(**data):
        return c.post("/admin/settings/offline-alerts", data={
            "csrf_token": token, "offline_alert_enabled": "1", "offline_alert_emails": "a@x.org; b@x.org",
            "offline_alert_minutes": "5", "mail_provider": "gmail", "mail_user": "tv@x.org",
            "mail_app_password": "", "action": "save", **data}, follow_redirects=True).get_data(as_text=True)

    assert "Enter the app password" in post()
    assert "is not an email address" in post(offline_alert_emails="nonsense", mail_app_password="p")
    assert "Choose Gmail or Yahoo" in post(mail_provider="evil.example", mail_app_password="p")
    assert models.get_settings(conn)["offline_alert_enabled"] == 0

    html = post(mail_app_password="abcd efgh", action="test")
    assert "Test email sent" in html and "has not run yet" in html
    assert sent == [("abcdefgh", ["a@x.org", "b@x.org"])]
    assert "abcdefgh" not in html and "abcd efgh" not in html  # never shown again
    s = models.get_settings(conn)
    assert s["offline_alert_enabled"] == 1 and s["offline_alert_minutes"] == 15  # clamped

    post()  # blank keeps the saved password
    assert offline_alert.load_smtp(db_path)["password"] == "abcdefgh"
    assert "Enter the app password" in post(mail_user="other@x.org")  # a new mailbox needs its own

    conn.execute("UPDATE screens SET offline_alert_sent_at = 'x'")
    conn.commit()
    post(offline_alert_enabled="")
    assert conn.execute("SELECT COUNT(*) FROM screens WHERE offline_alert_sent_at IS NOT NULL").fetchone()[0] == 0


def test_offline_alert_migrates_old_database(tmp_path):
    import sqlite3
    path = str(tmp_path / "old-alerts.db")
    old = sqlite3.connect(path)
    old.executescript("\n".join(line for line in models.SCHEMA.splitlines() if "offline_alert" not in line))
    old.execute("INSERT INTO settings (id, masjid_name, updated_at) VALUES (1, 'M', 'x')")
    old.commit()
    old.close()
    conn = models.get_connection(path)
    models.migrate(conn)
    models.migrate(conn)
    s = models.get_settings(conn)
    assert s["offline_alert_enabled"] == 0 and s["offline_alert_minutes"] == 30 and s["offline_alert_emails"] == ""
    models.create_screen(conn, "Hall", "", "HALL")
    assert models.list_screens(conn)[0]["offline_alert_sent_at"] is None
    conn.close()


def test_offline_alert_message_headers(monkeypatch):
    from utils import offline_alert
    sent = []

    class FakeSMTP:
        def __init__(self, host, port, timeout):
            assert (host, port) == ("smtp.mail.yahoo.com", 465)

        def __enter__(self):
            return self

        def __exit__(self, *_a):
            pass

        def login(self, user, password):
            assert (user, password) == ("tv@x.org", "p")

        def send_message(self, msg):
            sent.append(msg)

    monkeypatch.setattr(offline_alert.smtplib, "SMTP_SSL", FakeSMTP)
    offline_alert.send_email({"provider": "yahoo", "user": "tv@x.org", "password": "p"},
                             ["a@x.org", "b@x.org"], "Hall\nis offline", "Body")
    msg = sent[0]
    assert msg["To"] == "a@x.org, b@x.org" and msg["Subject"] == "Hall is offline"
    assert msg["Date"] and msg["Message-ID"].endswith("@x.org>")


# ------------------------------------------------- sign-in, time checks, backups ---

def test_login_slows_down_after_repeated_failures(client):
    from utils import login_guard
    c, conn = client
    token = csrf(c, "/admin/login")

    def attempt(password, ip="203.0.113.5"):
        return c.post("/admin/login", data={"username": "admin", "password": password, "csrf_token": token},
                      environ_base={"REMOTE_ADDR": ip}).status_code

    assert [attempt("wrong") for _ in range(login_guard.MAX_FAILURES)] == [200] * login_guard.MAX_FAILURES
    assert attempt("correct-horse-battery") == 429  # even the right password has to wait
    old = (datetime.now(timezone.utc) - login_guard.WINDOW).isoformat(timespec="seconds")
    conn.execute("UPDATE login_failures SET failed_at = ?", (old,))
    conn.commit()
    assert attempt("correct-horse-battery") == 302


def test_login_block_is_per_address(client):
    from utils import login_guard
    _, conn = client
    for _ in range(login_guard.MAX_FAILURES):
        login_guard.record_failure(conn, "2001:db8:1:2::1")
    assert login_guard.is_blocked(conn, "2001:db8:1:2:ffff::9")  # same home network
    assert not login_guard.is_blocked(conn, "2001:db8:1:3::1")
    assert not login_guard.is_blocked(conn, "203.0.113.5")
    login_guard.clear(conn, "2001:db8:1:2::7")
    assert not login_guard.is_blocked(conn, "2001:db8:1:2::1")


def test_password_change_signs_out_other_devices(client):
    c, _ = client
    phone = c.application.test_client()
    login(phone)
    token = login(c)
    r = c.post("/admin/password", data={"csrf_token": token, "current_password": "correct-horse-battery",
                                        "new_password": "another-long-one", "confirm_password": "another-long-one"})
    assert r.status_code == 302
    assert c.get("/admin").status_code == 200
    r = phone.get("/admin")
    assert r.status_code == 302 and "/admin/login" in r.headers["Location"]


def test_sessions_from_before_the_update_stay_signed_in(client):
    c, _ = client
    login(c)
    with c.session_transaction() as s:
        del s["session_version"]
    assert c.get("/admin").status_code == 200


class ChangedAladhan(FakeAladhan):
    """FakeAladhan with one day altered by `change(days)`."""

    def __init__(self, change):
        super().__init__()
        self.change = change

    def get(self, *a, **k):
        r = super().get(*a, **k)
        self.change(r._payload["data"])
        return r


def test_import_refuses_impossible_or_missing_times(tmp_env):
    conn, _, _ = tmp_env
    aladhan_sync.sync_months(conn, [(2026, 12)], session=FakeAladhan())
    before = models.get_prayer_row(conn, "2026-12-10")["fajr"]

    def swapped(days):
        days[9]["timings"]["Fajr"] = "20:00 (EST)"

    with pytest.raises(aladhan_sync.SyncError, match="2026-12-10.*Fajr"):
        aladhan_sync.sync_months(conn, [(2026, 12)], session=ChangedAladhan(swapped))
    with pytest.raises(aladhan_sync.SyncError, match="every day"):
        aladhan_sync.sync_months(conn, [(2026, 12)], session=ChangedAladhan(lambda days: days.pop()))
    assert models.get_prayer_row(conn, "2026-12-10")["fajr"] == before  # good times are kept


def test_import_warns_about_jumps_but_not_clock_changes(tmp_env):
    conn, _, _ = tmp_env

    def jump(days):
        days[9]["timings"]["Asr"] = "15:10 (EST)"

    summary = aladhan_sync.sync_months(conn, [(2026, 12)], session=ChangedAladhan(jump))
    assert len(summary["warnings"]) == 2 and "Asr jumps" in summary["warnings"][0]  # there and back
    assert "PLEASE CHECK" in models.get_aladhan_settings(conn)["last_sync_status"]

    header = "date,fajr,sunrise,dhuhr,asr,maghrib,isha\n"
    spring = ("2027-03-13,04:55,06:12,12:05,15:20,17:58,19:15\n"
              "2027-03-14,05:53,07:10,13:05,16:21,18:59,20:16\n")  # clocks go forward
    summary, errors = aladhan_sync.import_csv(conn, header + spring)
    assert summary["inserted"] == 2 and not errors and not summary["warnings"]

    summary, errors = aladhan_sync.import_csv(conn, header + "2027-05-01,20:00,07:00,03:00,14:00,05:00,01:00\n")
    assert summary["inserted"] == 0 and "must be before" in errors[0]


def test_timetable_edit_refuses_wrong_order(client):
    c, conn = client
    token = login(c)
    day = masjid_today(models.get_settings(conn)).isoformat()
    row = models.get_prayer_row(conn, day)
    form = {f"adhan_{k}": row[k] for k in models.ALL_TIMES}
    r = c.post(f"/admin/timetable/{day}", data={**form, "adhan_asr": "04:00", "csrf_token": token}, follow_redirects=True)
    assert b"must be before" in r.data
    assert models.get_prayer_row(conn, day)["asr"] == row["asr"]


def test_backup_is_complete_and_keeps_two_weeks(synced):
    from utils import backup
    conn, _, tmp_path = synced
    folder = tmp_path / "daily"
    for i in range(backup.KEEP + 3):
        path = backup.run(conn, date(2026, 12, 1) + timedelta(days=i), folder=str(folder))
    (folder / "my-own-copy.db").write_text("keep")
    backup.run(conn, date(2026, 12, 17), folder=str(folder))  # same day again replaces it
    names = sorted(os.listdir(folder))
    assert names[0] == "masjid-2026-12-04.db" and len(names) == backup.KEEP + 1 and "my-own-copy.db" in names
    copy = models.get_connection(path)
    count = "SELECT COUNT(*) FROM prayer_times"
    assert copy.execute(count).fetchone()[0] == conn.execute(count).fetchone()[0] > 0
    copy.close()


def test_nightly_task_backs_up_and_emails_problems(tmp_env, monkeypatch):
    import cron_sync
    from utils import backup, offline_alert
    conn, db_path, tmp_path = tmp_env
    sent = []
    monkeypatch.setattr(models, "DB_PATH", db_path)
    monkeypatch.setenv("MASJID_BACKUPS", str(tmp_path / "backups"))
    monkeypatch.setattr(offline_alert, "send_email", lambda cfg, to, subject, body: sent.append((to, subject, body)))

    class Down:
        def get(self, *a, **k):
            return FakeResponse({}, status=503)

    real = aladhan_sync.sync_months
    source = {"session": Down()}
    monkeypatch.setattr(aladhan_sync, "sync_months", lambda c, months: real(c, months, **source))

    assert cron_sync.main([]) == 1 and sent == []  # alerts are off by default
    assert len(os.listdir(tmp_path / "backups" / "daily")) == 1  # backed up although the import failed
    models.update_row(conn, "settings", 1, {"offline_alert_enabled": 1, "offline_alert_emails": "a@x.org"})
    offline_alert.save_smtp(db_path, "gmail", "tv@x.org", "p")
    assert cron_sync.main([]) == 1
    to, subject, body = sent.pop()
    assert to == ["a@x.org"] and "needs attention" in subject and "import failed" in body and "503" in body

    source["session"] = FakeAladhan()

    def no_space(*_a):
        raise OSError("disk full")
    monkeypatch.setattr(backup, "run", no_space)
    assert cron_sync.main(["--force"]) == 1
    assert "disk full" in sent[0][2] and "import failed" not in sent[0][2]
    assert conn.execute("SELECT COUNT(*) FROM prayer_times").fetchone()[0] > 35  # import still ran


def test_unpair_error_messages_stay_the_same(client):
    # TV app 1.5.3+ only forgets its pairing on exactly these JSON errors (PairingCheck.kt).
    c, conn = client
    screen = models.get_screen_by_code(conn, "HALL-01")
    r = c.post("/api/v1/tv/NOPE/sync", headers={"X-API-Key": screen["api_key"]}, json={})
    assert r.status_code == 404 and r.get_json() == {"error": "unknown screen code"}
    r = c.post("/api/v1/tv/HALL-01/sync", headers={"X-API-Key": "wrong"}, json={})
    assert r.status_code == 401 and r.get_json() == {"error": "invalid API key"}


def test_crash_reports(client):
    c, conn = client
    token = login(c)
    key = models.get_screen_by_code(conn, "HALL-01")["api_key"]

    def sync(body):
        r = c.post("/api/v1/tv/HALL-01/sync", headers={"X-API-Key": key}, json=body)
        assert r.status_code == 200
        return models.get_screen_by_code(conn, "HALL-01")

    # an ordinary check-in records nothing
    row = sync({"app_version": "1.5.3"})
    assert row["last_crash_at"] is None and row["crash_count"] == 0

    row = sync({"app_version": "1.5.3", "crash_at": "2026-12-15T03:12:45Z",
                "crash_report": "App 1.5.3 · thread main\njava.lang.IllegalStateException: boom\n" + "x" * 20000})
    assert row["last_crash_at"] == "2026-12-15T03:12:45Z" and row["crash_count"] == 1
    assert row["last_crash_report"].startswith("App 1.5.3") and len(row["last_crash_report"]) == 8000

    # later check-ins without a report keep it; a bad time falls back to now
    assert sync({})["crash_count"] == 1
    row = sync({"crash_at": "yesterday", "crash_report": "second"})
    assert row["crash_count"] == 2 and row["last_crash_report"] == "second"
    assert row["last_crash_at"].endswith("Z") and row["last_crash_at"] > "2026-12-15T03:12:45Z"

    # hidden on the Screens page until switched on (default off, so a deploy changes nothing)
    assert models.get_settings(conn)["crash_reports_enabled"] == 0
    assert b"App crashed" not in c.get("/admin").data
    assert b"TV crash reports" in c.get("/admin/settings").data
    r = c.post("/admin/settings/crash-reports", data={"csrf_token": token, "crash_reports_enabled": "1"})
    assert r.status_code == 302 and models.get_settings(conn)["crash_reports_enabled"] == 1
    html = c.get("/admin").get_data(as_text=True)
    assert "App crashed" in html and "2 times since cleared" in html and "second" in html

    # the setting does not change what the TVs get
    before = c.post("/api/v1/tv/HALL-01/sync", headers={"X-API-Key": key}, json={}).get_json()["config_hash"]
    c.post("/admin/settings/crash-reports", data={"csrf_token": token})
    after = c.post("/api/v1/tv/HALL-01/sync", headers={"X-API-Key": key}, json={}).get_json()["config_hash"]
    assert before == after

    screen_id = models.get_screen_by_code(conn, "HALL-01")["id"]
    assert c.post(f"/admin/screens/{screen_id}/clear-crash", data={"csrf_token": token}).status_code == 302
    row = models.get_screen_by_code(conn, "HALL-01")
    assert row["last_crash_at"] is None and row["last_crash_report"] is None and row["crash_count"] == 0
    # CSRF is required
    assert c.post(f"/admin/screens/{screen_id}/clear-crash").status_code == 400


def test_migrate_adds_crash_columns(tmp_path):
    conn = models.get_connection(str(tmp_path / "old.db"))
    conn.executescript("CREATE TABLE screens (id INTEGER PRIMARY KEY, name TEXT);"
                       "CREATE TABLE settings (id INTEGER PRIMARY KEY, masjid_name TEXT);")
    models.migrate(conn)
    screen_cols = {r["name"] for r in conn.execute("PRAGMA table_info(screens)")}
    settings_cols = {r["name"] for r in conn.execute("PRAGMA table_info(settings)")}
    assert {"last_crash_at", "last_crash_report", "crash_count"} <= screen_cols
    assert "crash_reports_enabled" in settings_cols


def test_display_theme(client):
    from utils import themes
    c, conn = client
    token = login(c)
    key = models.get_screen_by_code(conn, "HALL-01")["api_key"]
    screen = models.get_screen_by_code(conn, "HALL-01")

    def tv_theme():
        r = c.post("/api/v1/tv/HALL-01/sync", headers={"X-API-Key": key}, json={})
        assert r.status_code == 200
        return r.get_json()

    # default is today's Emerald look, with every colour role filled in
    p = tv_theme()
    assert p["theme"]["id"] == "emerald" and p["theme"]["dark"] is True
    assert set(p["theme"]["colors"]) == set(themes.ROLES)
    assert p["theme"]["colors"]["accent"] == "#E6C36A"
    for t in themes.THEMES.values():
        assert set(t["colors"]) == set(themes.ROLES)
        assert all(len(v) in (7, 9) and v.startswith("#") for v in t["colors"].values())
    hash_before = p["config_hash"]

    # picked per screen on the Screens page; the Settings page no longer has it
    assert b"TV colour theme" not in c.get("/admin/settings").data
    page = c.get("/admin").get_data(as_text=True)
    assert f'action="/admin/screens/{screen["id"]}/theme"' in page and "Midnight Navy &amp; Gold" in page
    r = c.post(f"/admin/screens/{screen['id']}/theme", data={"csrf_token": token, "display_theme": "navy"})
    assert r.status_code == 302 and models.get_screen_by_code(conn, "HALL-01")["display_theme"] == "navy"
    p = tv_theme()
    assert p["theme"]["id"] == "navy" and p["config_hash"] != hash_before
    assert '<option value="navy" selected>' in c.get("/admin").get_data(as_text=True)
    # unknown theme refused; CSRF required
    c.post(f"/admin/screens/{screen['id']}/theme", data={"csrf_token": token, "display_theme": "neon"})
    assert models.get_screen_by_code(conn, "HALL-01")["display_theme"] == "navy"
    assert c.post(f"/admin/screens/{screen['id']}/theme", data={"display_theme": "teal"}).status_code == 400

    # Screens → Manage shows and saves the same choice
    form = {k: screen[k] for k in ("name", "location", "screen_code", "takeover_duration_minutes",
                                   "adhan_audio_mode", "iqamah_audio_mode", "volume_percent", "orientation",
                                   "times_page_seconds")}
    form.update(csrf_token=token, show_flyers="1")
    assert '<option value="navy" selected>' in c.get(f"/admin/screens/{screen['id']}").get_data(as_text=True)
    form["display_theme"] = "light"
    assert c.post(f"/admin/screens/{screen['id']}", data=form).status_code == 302
    p = tv_theme()
    assert p["theme"]["id"] == "light" and p["theme"]["dark"] is False
    form["display_theme"] = "neon"
    c.post(f"/admin/screens/{screen['id']}", data=form)
    assert models.get_screen_by_code(conn, "HALL-01")["display_theme"] == "light"
    # a form without the field keeps the theme
    del form["display_theme"]
    c.post(f"/admin/screens/{screen['id']}", data=form)
    assert models.get_screen_by_code(conn, "HALL-01")["display_theme"] == "light"

    # an empty screen value still falls back to the old masjid-wide setting, then Emerald
    assert themes.resolve("gone", "also-gone") == "emerald"
    assert themes.resolve("navy", "") == "navy" and themes.resolve("navy", "teal") == "teal"


def test_migrate_adds_theme_columns(tmp_path):
    conn = models.get_connection(str(tmp_path / "old.db"))
    conn.executescript("CREATE TABLE screens (id INTEGER PRIMARY KEY, name TEXT);"
                       "CREATE TABLE settings (id INTEGER PRIMARY KEY, masjid_name TEXT);")
    models.migrate(conn)
    assert "display_theme" in {r["name"] for r in conn.execute("PRAGMA table_info(screens)")}
    assert "display_theme" in {r["name"] for r in conn.execute("PRAGMA table_info(settings)")}


def test_large_times_switch(client):
    c, conn = client
    token = login(c)
    screen = models.get_screen_by_code(conn, "HALL-01")

    def sync():
        r = c.post("/api/v1/tv/HALL-01/sync", headers={"X-API-Key": screen["api_key"]}, json={})
        return r.get_json()

    # off by default, so a deploy changes nothing
    before = sync()
    assert before["screen"]["large_times"] is False
    url = f"/admin/screens/{screen['id']}"
    assert 'name="large_times"' in c.get(url).get_data(as_text=True)

    form = {k: screen[k] for k in ("name", "location", "screen_code", "takeover_duration_minutes",
                                   "adhan_audio_mode", "iqamah_audio_mode", "volume_percent", "times_page_seconds")}
    form.update(csrf_token=token, show_flyers="1", orientation="portrait_cw", large_times="1")
    assert c.post(url, data=form).status_code == 302
    after = sync()
    assert after["screen"]["large_times"] is True and after["config_hash"] != before["config_hash"]
    assert "Extra-large times" in c.get("/admin").get_data(as_text=True)

    # the note is only for portrait TVs, where the switch has an effect
    form["orientation"] = "landscape"
    c.post(url, data=form)
    assert "Extra-large times" not in c.get("/admin").get_data(as_text=True)

    del form["large_times"]
    c.post(url, data=form)
    assert sync()["screen"]["large_times"] is False

    # a new screen keeps the choice too
    new = dict(form, name="Lobby", screen_code="NEW-01", large_times="1")
    assert c.post("/admin/screens/new", data=new).status_code == 302
    assert models.get_screen_by_code(conn, "NEW-01")["large_times"] == 1


def test_migrate_adds_large_times(tmp_path):
    conn = models.get_connection(str(tmp_path / "old.db"))
    conn.executescript("CREATE TABLE screens (id INTEGER PRIMARY KEY, name TEXT);"
                       "INSERT INTO screens (name) VALUES ('Hall');"
                       "CREATE TABLE settings (id INTEGER PRIMARY KEY, masjid_name TEXT);")
    models.migrate(conn)
    assert conn.execute("SELECT large_times FROM screens").fetchone()[0] == 0
