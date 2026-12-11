# Masjid Digital Signage & Prayer Times System

Two parts:

| Folder | What it is |
|---|---|
| `backend/` | Flask app for **PythonAnywhere**: admin portal (Bootstrap 5), Aladhan import, Iqamah rules engine, TV sync API. SQLite, no background threads. |
| `android-tv/` | Native **Android TV app** (Kotlin, Jetpack Compose for TV) for Walmart Onn 4K / 4K Pro boxes. Runs fully offline from its cache. |
| `docs/API_CONTRACT.md` | The JSON contract between them, plus the SQLite schema and the Iqamah rules. |

**What was tested.** The backend has 13 automated tests covering the Aladhan import (with a fake Aladhan
server), the Iqamah engine, change alerts, pairing, sync, and every admin page and form, and they all
pass. The TV app's schedule logic (`PrayerCalculator`, the code that decides countdowns, highlights,
takeovers and audio triggers) has 7 unit tests, and they also pass. The full Android build could not
be run in the environment where this was written, because Google's Maven repository was not
reachable. The first time you open the project in Android Studio, Gradle downloads the libraries. If
a build error appears, it should be a small API detail and not a design problem.

---

## Part 1 – Backend on PythonAnywhere

Replace `USER` with your PythonAnywhere username throughout.

### 1. Upload the code

Use the **Files** tab to upload `masjid-signage.zip` to `/home/USER/`. Then open a **Bash console**:

```bash
cd ~
unzip masjid-signage.zip          # creates ~/masjid-signage
```

### 2. Virtualenv and packages

```bash
mkvirtualenv masjid --python=python3.11
cd ~/masjid-signage/backend
pip install -r requirements.txt
```

(Later consoles: run `workon masjid` first.)

### 3. Create the database

```bash
cd ~/masjid-signage/backend
ADMIN_PASSWORD='choose-a-long-password' python init_db.py
```

This creates `masjid.db` with sample settings, the Iqamah rules, two Jumu'ah shifts, three text
announcements and two TVs:

* `HALL-01`: Main Prayer Hall, Adhan **chime** and Iqamah chime
* `LOBBY-01`: Main Lobby, **full Adhan**, no Iqamah tone

The script prints each screen's pairing PIN.

### 4. Web app

1. **Web** tab, then **Add a new web app**, **Manual configuration**, **Python 3.11**.
2. Fill in these fields:
   * **Source code:** `/home/USER/masjid-signage/backend`
   * **Working directory:** `/home/USER/masjid-signage/backend`
   * **Virtualenv:** `/home/USER/.virtualenvs/masjid`
3. Click the **WSGI configuration file** link. Delete everything in it and paste:

   ```python
   import sys
   path = '/home/USER/masjid-signage/backend'
   if path not in sys.path:
       sys.path.insert(0, path)
   from wsgi import application  # noqa
   ```

4. **Static files**: set URL `/static/` to directory `/home/USER/masjid-signage/backend/static`.
5. Turn **Force HTTPS** on.
6. Click **Reload**, then open `https://USER.pythonanywhere.com/admin` and sign in as `admin`.

### 5. First-time setup in the admin portal

1. **Location & Sync**: enter the masjid's latitude/longitude (right-click the masjid in Google Maps),
   method (ISNA = 2 by default), Asr school, timezone. Save, then press
   **Import Current & Next Month from Aladhan**.
2. **Iqamah & Jumu'ah**: adjust the standing rules (offset or fixed per prayer), the Jumu'ah shifts,
   and any scheduled changes (e.g. "from Mar 9, Isha fixed at 8:45 PM").
3. **Settings**: masjid name, ticker, takeover message, donation URL (QR preview updates live),
   per-prayer takeover minutes, optional custom MP3s.
4. **Flyers**: upload JPG/PNG flyers, set dates and which screens show them.
5. **Password**: change the admin password.

### 6. Scheduled task (keeps times loaded)

**Tasks** tab: add a **daily** task at any time, with this command:

```
/home/USER/.virtualenvs/masjid/bin/python /home/USER/masjid-signage/backend/cron_sync.py
```

It imports the current month and the next two when fewer than 35 days are loaded, and always on the 1st.
Days you edited by hand are never overwritten.

### 7. TV offline emails (optional)

**Tasks** tab: add two **hourly** tasks, one at minute 10 and one at minute 40, both with this command:

```
/home/USER/.virtualenvs/masjid/bin/python /home/USER/masjid-signage/backend/check_offline_tvs.py
```

Then in the admin portal open **Settings → TV offline alerts**, enter who gets the emails and a Gmail or
Yahoo address with an **app password** to send from, and press **Save and send a test email**. With the
30-minute setting, the email arrives 30 to 60 minutes after a TV's last check-in. The mailbox login is
stored in `backend/smtp.json` on the server; never commit or share that file.

### Updating the backend later

Upload the changed files (or the new zip), run `pip install -r requirements.txt` if requirements
changed, and press **Reload** on the Web tab. `masjid.db` and uploads are untouched. Back up
`masjid.db` occasionally from the Files tab.

### Running the tests

```bash
cd ~/masjid-signage/backend && pip install pytest && python -m pytest -q tests
```

---

## Part 1b – Masjid Admin phone app (`admin-android/`)

An Android phone app that opens the admin portal in its own window: sign-in is remembered,
flyer/logo uploads use the phone's gallery, and pulling down refreshes. Build it with
`admin-android\build-apk.bat` (output `admin-android\MasjidAdmin.apk`), or install it on a
phone from `https://USER.pythonanywhere.com/masjid/static/admin.apk` (allow "Install unknown
apps" for the browser when Android asks). The portal address is `ADMIN_URL` in
`admin-android/app/build.gradle.kts`.

## Part 2 – Android TV app (Onn 4K / 4K Pro)

### Build the APK (Windows)

1. Install **Android Studio** (it includes the JDK and Android SDK).
2. **File → Open** the `android-tv` folder. Let Gradle sync finish (first time downloads ~1 GB).
3. Build: **Build → Build App Bundle(s)/APK(s) → Build APK(s)**, or from a terminal in `android-tv`:

   ```
   gradlew.bat assembleRelease
   ```

   Output: `android-tv\app\build\outputs\apk\release\app-release.apk`

Without a `keystore.properties` file, the release APK is signed with the debug key, which is fine for
sideloading. To use your own key, copy `keystore.properties.example` to `keystore.properties` and fill
it in. Keep using the same key afterwards, because Android refuses an update signed with a different
key.

### Prepare each Onn box

1. **Settings → System → About** and click **Android TV OS build** 7 times. This enables Developer options.
2. **Settings → System → Developer options** and turn on **USB debugging**.
3. Note the box's IP: **Settings → Network & Internet →** your Wi-Fi network.
4. To stop the box from sleeping, open **Settings → System → Power & energy** (or **Energy saver**) and
   set the display-off / sleep timer to **Never**. Turn off the screensaver / Ambient mode. Menu names
   differ slightly between Onn models. The app also holds the screen on while it is in front.
5. On the **TV set** itself, turn off any "auto power off / no signal" eco timer.

### Install over Wi-Fi with ADB

Install **Android SDK Platform-Tools** (Android Studio includes it under `...\Android\Sdk\platform-tools`).

```
adb connect 192.168.1.50:5555
adb -s 192.168.1.50:5555 install -r app-release.apk
adb -s 192.168.1.50:5555 shell appops set com.masjid.signage SYSTEM_ALERT_WINDOW allow
```

The first `adb connect` shows an **Allow USB debugging?** prompt on the TV. Tick **Always allow**.
If `adb connect` is refused on a newer box, look for **Wireless debugging** in Developer options and
follow its **Pair device with pairing code** steps (`adb pair IP:PORT CODE`), then connect with the
port it shows.

The `appops` line matters: it lets the app reopen itself automatically after a power cut.
Android 10+ blocks apps from starting themselves in the background without it.

### Pair each TV

Choose either method:

* **From your laptop (easiest):**

  ```
  adb -s 192.168.1.50:5555 shell am start -n com.masjid.signage/.MainActivity --es server_url https://USER.pythonanywhere.com --es screen_code HALL-01 --es pin 123456
  ```

* **On the TV:** open **Masjid Signage** from the apps row. Enter the server URL, screen code and the
  6-digit PIN (Admin → Screens → Manage), then select **Pair this TV**.

For several TVs, edit and run `android-tv/tools/install-tvs.ps1` (PowerShell) or `install-tvs.sh`.
It connects, installs, grants the permission and pairs each box in one go.

### Portrait (vertical) TVs

In **Admin → Screens → Manage**, set **Screen orientation** for a TV mounted on its side:
*Portrait – TV turned clockwise* or *counter-clockwise*. The TV picks it up on its next sync
(or use **Force sync now** in its menu) and switches to a tall layout: clock and prayer table on
top, flyers in the middle, QR code and ticker at the bottom. If the picture is upside down,
choose the other portrait option. The hidden settings menu always stays landscape, so the
remote's arrow keys keep matching what moves.

### Using the TV

* **Long-press OK** on the remote (or Menu, if the remote has one) to open the hidden menu: Force sync,
  Test Adhan audio, Preview Iqamah screen, Stop audio, Mute this TV, 12/24-hour clock, Change screen code.
* **Back** closes the Iqamah takeover or the menu. It never exits the signage screen.
* The TV syncs every 5 minutes and caches 35 days of times, flyers and custom audio. If Wi-Fi drops it
  keeps running, including countdowns, Adhan audio and takeovers. A red **Offline** label appears in the
  header after 15 minutes without a successful sync.
* Admin changes reach the TVs within 5 minutes. **Force refresh** on a screen also clears its image cache.

### Audio

* `res/raw/adhan_chime.mp3` and `res/raw/iqamah_beep.mp3` are short generated tones.
* `res/raw/adhan_full.mp3` is only a **24-second placeholder tone, not a real Adhan**. Either upload a
  real Adhan recording under **Admin → Settings → Custom audio → Full Adhan** (every TV downloads it
  and keeps it for offline use), or replace the file in `res/raw/` before building.
* Sound plays on the Android **alarm** channel so it is not silenced by media volume. If it is too
  quiet, raise the TV's volume and the screen's volume slider in the admin panel.

---

## How times are decided

Iqamah for a date is resolved in this order:

1. A single-day override entered in the Timetable.
2. The latest rule for that prayer whose start date has arrived. Offset rules are Adhan + N minutes,
   with optional rounding to 5/10/15. Fixed rules use the same clock time every day. If a fixed time
   falls before that day's Adhan, Iqamah becomes Adhan + 5.
3. With no rule at all, Adhan + 10.

On Fridays with Jumu'ah shifts, the TV shows the Jumu'ah bar and runs the takeover at each Jumu'ah
Iqamah instead of Dhuhr's. The Dhuhr Adhan sound still plays.

The TVs show upcoming-change alerts ("Starting Saturday Dec 5: Isha Iqamah changes to 8:00 PM") for
scheduled rule changes and single-day overrides within the look-ahead window. The normal 1–2 minute
daily drift of offset rules is not announced.
