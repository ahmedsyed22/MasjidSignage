#!/bin/bash
# Masjid signage backend v1.5.0 deploy. Run in a PythonAnywhere Bash console:
#   bash ~/deploy_v1_5.sh
# Expects ~/masjid-backend-v1.5.zip (uploaded on the Files page).
# Touches only ~/masjid-signage/backend. Never touches PriceBot or the WSGI file.
set -euo pipefail

APP=~/masjid-signage
ZIP=~/masjid-backend-v1.5.zip
PY=~/.virtualenvs/pricebot/bin/python
STAMP=$(date +%Y%m%d-%H%M%S)

[ -f "$ZIP" ] || { echo "Missing $ZIP - upload it on the Files page first."; exit 1; }
[ -f "$APP/backend/masjid.db" ] || { echo "No $APP/backend/masjid.db - wrong folder?"; exit 1; }

echo "== Backing up database and code"
cp "$APP/backend/masjid.db" ~/masjid.db.backup-$STAMP
(cd "$APP" && zip -q -r ~/masjid-backend-before-v1.5-$STAMP.zip backend \
    -x 'backend/static/uploads/*' 'backend/static/*.apk' 'backend/masjid.db' '*/__pycache__/*')
echo "   ~/masjid.db.backup-$STAMP"
echo "   ~/masjid-backend-before-v1.5-$STAMP.zip"

echo "== Unpacking new code"
(cd "$APP" && unzip -q -o "$ZIP")

echo "== Migrating database"
cd "$APP/backend"
"$PY" - <<'PYEOF'
import models
from utils.payload import build_sync_payload
conn = models.get_connection()
models.migrate(conn)
s = models.get_settings(conn)
print(f"   Iqamah countdown: {s['iqamah_countdown_minutes']} min, message: {s['iqamah_countdown_message']!r}")
for scr in models.list_screens(conn):
    p = build_sync_payload(conn, scr, "https://ahmedsyed22.pythonanywhere.com/masjid")
    sc, m = p["screen"], p["masjid"]
    print(f"   {scr['screen_code']}: show_donations={sc['show_donations']} "
          f"show_announcements={sc['show_announcements']} "
          f"countdown={m['iqamah_countdown_minutes']} days={len(p['days'])}")
PYEOF

echo
echo "DEPLOY-OK. Now press Reload on the Web tab."
echo "To undo: cp ~/masjid.db.backup-$STAMP $APP/backend/masjid.db and"
echo "  (cd $APP && unzip -o ~/masjid-backend-before-v1.5-$STAMP.zip), then Reload."
