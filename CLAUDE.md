# Masjid As-Salam signage — notes for Claude Code

Owner: Ahmed (works on Windows). Masjid As-Salam, 276 Central Ave, Albany, NY 12206.
Repo: https://github.com/ahmedsyed22/MasjidSignage (public — never commit secrets, the database, uploads, APKs or keys).

## What this is

| Folder | What it is |
|---|---|
| `backend/` | Flask + SQLite: admin portal (Bootstrap 5, vendored), Aladhan import, Iqamah rules, TV sync API, public prayer-times feed, `static/widget.js` website widget, Ramadan mode, announcements, donation QR codes. |
| `android-tv/` | Kotlin / Jetpack Compose TV app (`com.masjid.signage`) for Walmart Onn boxes. 35-day offline cache, syncs every 5 min, kiosk behaviour, self-updates overnight. |
| `admin-android/` | Phone app (`com.masjid.admin`): a WebView around the admin portal. Only needs rebuilding if the portal URL changes. |
| `docs/API_CONTRACT.md` | JSON contract between backend and TV + Iqamah rules. Read before touching the payload. |

`README.md` is the original setup guide; its URLs assume the site root, but the live app is mounted under `/masjid`.

## Status (2026-12-11)

- **Live backend** on PythonAnywhere is commit `ae46a85`, deployed from git on 2026-12-11 and checked after the reload. `deploy\reload.ps1 -CheckOnly` shows the current one.
- **TV app 1.5.1** (versionCode 7) is published; both TVs (`HALL-01` landscape, `LOBBY-01` portrait) self-update overnight. 1.4.0 → TVs updated themselves successfully (self-update confirmed working).
- 1.5.x features: countdown bar counts to the next **Iqamah** (Jumu'ah khutbah on Fridays); big gold countdown N minutes before Iqamah (Settings → Iqamah countdown, default 5, 0 = off, editable message); per-TV switches "Donation QR codes" and "Announcements & ticker" (off also hides the regular ticker message); with both off the portrait table fills the screen (1.8× text, small AM/PM).
- Earlier features: Ramadan mode (Settings → Ramadan: start date, 29/30 days, Imsak minutes, Taraweeh time + special nights, Eid times; Iftar/Taraweeh/Imsak countdowns, 7-day timetable slide, Eid slide), announcements = text flyers with "Where it shows" (slide / ticker), Flyers on / Times only per TV, portrait full-screen rotation with editable prayer-times page seconds, donation QR codes (Apple Pay/G Pay, Venmo, Cash App, PayPal), website widget.
- TV offline email alerts are live but **not set up or confirmed yet** (Settings → TV offline alerts; `check_offline_tvs.py` + `utils/offline_alert.py`). Still to do: Ahmed enters the mailbox app password and sends a test email. The TV boxes stay on overnight, so no quiet hours.
- Also live since 2026-12-11: sign-in limit (8 wrong tries per network address, then 15 minutes' wait), password change signs out other devices, prayer time checks (wrong order or missing days refused, jumps over 15 minutes flagged), nightly database backup, and an email to the alert recipients when the nightly task has a problem.
- TV app 1.5.2 (versionCode 8): text flyers shrink to fit their slide; Announcement box shrinks before cutting off.
- TV app 1.5.3 (versionCode 9, PR #2, merged): pairing kept through non-signage 401/404s, crash reports (Settings switch, default off), TV unit tests on GitHub Actions ("TV app" workflow).
- TV app 1.6.0 (versionCode 10, PR #3): deployed (backend 50989ef) and published 2026-12-18; 1.5.3 kept as static/tv-1.5.3-backup.apk. Colour themes, picked per TV in a Theme column on the Screens page (also Screens → Manage; the Settings card was removed — `settings.display_theme` is only a hidden fallback for screens with no theme; payload `theme` carries the colours, palettes in `backend/utils/themes.py`, default Emerald = old look); portrait: bigger countdown bar, table header labels, "TOMORROW" caption on its own line, next-prayer row ×1.05; portrait text flyers grow up to 2.4× to fill 88% of the slide. Previews: project files `previews/v1.6-*`.
- TV app 1.7.0 (versionCode 11): per-TV switch "Portrait: extra-large prayer times" (Screens → Manage, `screens.large_times`, default off): `LargePrayerTable` etc. in `MasjidSignageScreen.kt`, Iqamah 58sp / names + Adhan 46sp, no AM/PM in the table, single Jumu'ah shift shown in the Dhuhr row on Fridays, text shrinks by row height (`largeTableScale`). Not deployed or published yet. Previews: project files `previews/v1.7-portrait-large/`.
- Ideas discussed but not built: admin roles (Owner / Editor / Flyers-only), Hijri ±1 day adjustment, congregation phone web app.

## Working agreement with Ahmed

- **Preview before building.** For any visual change, render an HTML mock-up at real TV size (landscape 960×540 dp, portrait 540×960 dp, 2× scale, Playwright) with real data and show it. Cover every layout touched (landscape/portrait, with/without flyer, day/after-Isha, flyers off, QR/ticker off). Check for clipped text and overflowing QR codes; scan QR codes in renders. Wait for "go ahead" before deploying or publishing.
- New features default to the old behaviour, so a deploy changes nothing until he flips a switch.
- Never type, store or repeat passwords. He signs in himself.
- Use a task list for build/deploy runs. Finish by telling him the one manual thing left, in plain words.
- Save files under `C:\Software\Claude Playground\files` unless he says otherwise.

## Backend conventions (`backend/`)

- `models.py`: `SCHEMA` (all `CREATE TABLE IF NOT EXISTS`) and idempotent `migrate(conn)`. Every new column goes in **both** `SCHEMA` and `ADDED_COLUMNS`.
- CSRF token on every POST form. Bump `?v=` on `admin.css` when it changes. Build URLs from `request.url_root` (mount prefix).
- TV API: `POST /api/v1/tv/pair`, `GET|POST /api/v1/tv/<code>/sync` with `X-API-Key`; one JSON payload with `config_hash`. **New payload fields need defaults**; keep legacy fields (e.g. `donation_url`).
- Per-screen settings live on the `screens` row; common toggles also get a dashboard button.
- Admin sessions carry `session_version` (from `admin_users`); raise it to sign everyone out. Use `login_required` on every admin route.
- Anything that writes Adhan times must call `prayer_engine.check_order`.
- Tests: `cd backend && pip install -r requirements.txt pytest && python -m pytest -q tests`. Add a test per feature; run before every deploy.

## TV app conventions (`android-tv/`)

- Kotlin 2.0.21, AGP 8.7.3, Gradle 8.11.1, Compose BOM 2024.12.01, tv-material 1.0.0, Coil, ZXing, OkHttp, DataStore, kotlinx.serialization. minSdk 26, target 34, compile 35. **Bump `versionCode` and `versionName` every release.**
- Unit tests in `app/src/test` (PrayerCalculatorTest, 12 tests) run as part of the build.
- Kiosk: `BootReceiver` (also `MY_PACKAGE_REPLACED`), `SYSTEM_ALERT_WINDOW` via adb appops, Back never leaves the app, hidden menu on long-press OK.
- Orientation by rotating content (`Modifier.quarterTurn`), set per screen in admin.
- Layout: `weight` for flexible panels, fixed dp for strips; QR size = min(width, height) of its card; table text `maxLines = 1, softWrap = false`; scale with `textScale`; at large scales keep name and time columns about equal so "Maghrib"/"Sunrise" are not clipped.
- **Self-update:** payload `app_update {version_code, version_name, url, sha256}` from `backend/static/tv-version.json`; TV installs between 1 and 3 AM via `PackageInstaller` (`USER_ACTION_NOT_REQUIRED`). Needs `adb shell appops set com.masjid.signage REQUEST_INSTALL_PACKAGES allow` once per box (done by `install-on-tv.bat`).
- **Signing:** updates must use the same key. `build-apk.bat` keeps `%USERPROFILE%\.android\debug.keystore` backed up in `android-tv\signing-key\` (git-ignored). Never lose or regenerate it.

## Build (Windows)

- `android-tv\build-apk.bat`: Temurin JDK 21 from `%LOCALAPPDATA%\masjid-jdk21` (Android Studio's Java 25 breaks Gradle 8.11), runs `testReleaseUnitTest assembleRelease`, writes `android-tv\build-log.txt`, copies `android-tv\app-release.apk`. Success = `BUILD SUCCESSFUL` and `EXIT=0`; Kotlin errors are `e: ` lines.
- Confirm the APK's `versionName` before publishing.

## Live deployment (PythonAnywhere, paid)

- Admin `https://ahmedsyed22.pythonanywhere.com/masjid/admin`; feed `/masjid/api/v1/public/prayer-times?days=N`; widget `/masjid/static/widget.js`; TV server URL **must include `/masjid`**.
- Runs inside Ahmed's **PriceBot** (Django) web app: `/var/www/ahmedsyed22_pythonanywhere_com_wsgi.py` mounts the Flask app at `/masjid` with `DispatcherMiddleware` (not in this repo). Never break PriceBot.
- Server code `~/masjid-signage/backend` (a git checkout since 2026-12-11); virtualenv `~/.virtualenvs/pricebot`; static mapping `/masjid/static/` → `~/masjid-signage/backend/static`.
- Scheduled task daily 07:12 UTC: `cron_sync.py` — imports Aladhan times on the 1st of the month or when fewer than 35 days are loaded (so "last run N days ago" is normal). Every run first saves the database to `~/masjid-backups/daily` (newest 14 kept; uploaded images are not included). `deploy\fetch-backup.ps1` copies the newest to `files\masjid-backups` on the PC; keep it private.
- **Missing as of 2026-12-11** (checked through the API): two hourly tasks, at minutes 10 and 40, running `check_offline_tvs.py`. Without them no TV offline emails are sent.
- Server-only files: `masjid.db`, `secret_key.txt`, `smtp.json` (mailbox app password for alerts; Ahmed enters it in Settings), `static/uploads/*`, `static/tv.apk`, `static/admin.apk`, `static/tv-version.json`. Backups of previous APKs and databases are in the home folder.

### Deploy backend

Ahmed pastes this into a PythonAnywhere Bash console:

```
bash ~/masjid-signage/deploy/deploy.sh
```

1. Merge to `main` with the GitHub tests green, and get Ahmed's go-ahead.
2. On the server run `deploy.sh` (newest `main`, or give a commit/tag). It backs up to `~/masjid-backups/<time>/`, switches the code, migrates and test-loads the app, and puts the old code back if a step fails. Success = `DEPLOY-OK`. It does not install packages: the virtualenv is shared with PriceBot, so do that separately and carefully if `requirements.txt` changes.
3. On the PC run `powershell -ExecutionPolicy Bypass -File deploy\reload.ps1`: shows the server's commit, reloads through the PythonAnywhere API and checks the admin, feed, widget and PriceBot. Success = `ALL OK`. `-CheckOnly` skips the reload.
   - The token is in the Windows user environment variable `PYTHONANYWHERE_API_TOKEN`. **Never print, log or commit it.**
   - Ahmed has approved reloads as part of a deploy. Fallback: he presses **Reload** on the Web tab. Touching the WSGI file is not enough.
4. Verify the feature itself on the live site before writing "deployed" in this file. Curl a TV sync payload with a screen's API key if the payload changed.
5. To go back: `deploy.sh <older commit>`, then reload. Database changes only add columns, so older code still works.

Never edit files on the server (deploys stop if you do) and never run `git clean` there: it can delete uploads, the database and keys. Test the script with `bash deploy/test_deploy.sh`.

### Publish a TV release

1. Upload `app-release.apk` (split into ≤3.5 MB parts if uploading through the browser), join on the server, check `sha256sum`, back up the old `static/tv.apk`, move the new one in.
2. Write `static/tv-version.json`: `{"version_code": N, "version_name": "x.y.z", "sha256": "...", "file": "tv.apk"}`.
3. Dashboard shows "vX installs tonight" for each TV until it updates.

## Install on an Onn / Google TV box

- Wireless debugging: `android-tv\install-on-tv.bat` asks first for the **Pair device with pairing code** pop-up's IP:port + code, then the main Wireless debugging screen's IP:port (different ports). Then screen code and PIN (Admin → Screens → Manage).
- "protocol fault": `& "$env:LOCALAPPDATA\Android\Sdk\platform-tools\adb.exe" kill-server`, then pair again. PC and box must be on the same network.
- No-PC fallback: Downloader app → `https://ahmedsyed22.pythonanywhere.com/masjid/static/tv.apk`, then allow "Install unknown apps" for Masjid Signage.
