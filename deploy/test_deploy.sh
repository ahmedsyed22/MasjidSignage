#!/bin/bash
# Tests deploy.sh against a made-up server folder. Never touches the network or the live site.
#   bash deploy/test_deploy.sh [python with the backend requirements installed]
set -euo pipefail
HERE="$(cd "$(dirname "$0")/.." && pwd)"
export MASJID_PYTHON="${1:-python}"
export PYTHONIOENCODING=utf-8 PYTHONDONTWRITEBYTECODE=1
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
export MASJID_APP="$T/masjid-signage" MASJID_REPO="$T/github" MASJID_BACKUPS="$T/backups"
BEFORE=9260242   # what the live server ran before the first git deploy
DB="$MASJID_APP/backend/masjid.db"
PRIVATE_FILES="secret_key.txt smtp.json static/tv.apk static/tv-version.json static/uploads/flyers/eid.jpg"

ok() { echo "ok - $*"; }
bad() { echo "NOT OK - $*"; cat "$T/log"; exit 1; }
deploy() { bash "$HERE/deploy/deploy.sh" "$@" >"$T/log" 2>&1; }
code() { (cd "$MASJID_APP/backend" && cat app.py models.py | sha256sum); }
private() { (cd "$MASJID_APP/backend" && sha256sum $PRIVATE_FILES); }
sql() { "$MASJID_PYTHON" -c "import sqlite3,sys; print(sqlite3.connect(sys.argv[1]).execute(sys.argv[2]).fetchone()[0])" "$DB" "$1"; }
publish() { git -C "$MASJID_REPO" add -A -f && git -C "$MASJID_REPO" commit -q -m "$1"; }

git clone -q "$HERE" "$MASJID_REPO"
git -C "$MASJID_REPO" checkout -q -B main "$(git -C "$HERE" rev-parse HEAD)"
git -C "$MASJID_REPO" config user.name test
git -C "$MASJID_REPO" config user.email test@example.org

# The server as it is today: uploaded files, no git
mkdir -p "$MASJID_APP"
git -C "$HERE" archive "$BEFORE" backend | tar -x -C "$MASJID_APP"
(cd "$MASJID_APP/backend" && ADMIN_PASSWORD=test-only-password "$MASJID_PYTHON" init_db.py >/dev/null)
for f in $PRIVATE_FILES; do echo "private $f" > "$MASJID_APP/backend/$f"; done
PRIV=$(private); START=$(code); SCREENS=$(sql "SELECT COUNT(*) FROM screens")
[ "$SCREENS" -gt 0 ]

same_private() { [ "$(private)" = "$PRIV" ] && [ "$(sql 'SELECT COUNT(*) FROM screens')" = "$SCREENS" ] || bad "$1: private files or data changed"; }

deploy no-such-version && bad "unknown version accepted"
[ "$(code)" = "$START" ] && [ ! -d "$MASJID_APP/.git" ] || bad "failed first run not undone"
same_private "failed first run"; ok "a failed first run puts the old code back"

sleep 1; deploy || bad "first run"
grep -q DEPLOY-OK "$T/log" && [ -f "$MASJID_APP/backend/utils/offline_alert.py" ] || bad "first run"
[ "$(sql 'SELECT offline_alert_enabled FROM settings')" = 0 ] || bad "alerts should start off"
[ -z "$(git -C "$MASJID_APP" status --porcelain)" ] || bad "server folder not clean"
same_private "first run"; ok "first run switches to git, migrates, keeps private files"
if tar -tzf "$(ls -d "$MASJID_BACKUPS"/* | tail -1)/code.tgz" | grep -E 'secret_key|smtp|\.db|\.apk|uploads/'; then bad "private files in code backup"; fi
ok "code backup has no private files"

GOOD=$(git -C "$MASJID_APP" rev-parse HEAD)
echo "# next" >> "$MASJID_REPO/backend/app.py"; publish next
sleep 1; deploy || bad "second run"
tail -1 "$MASJID_APP/backend/app.py" | grep -q "# next" || bad "second run did not update"
same_private "second run"; ok "next deploy gets the newest main"

sleep 1; deploy "${GOOD:0:7}" || bad "go back"
[ "$(git -C "$MASJID_APP" rev-parse HEAD)" = "$GOOD" ] || bad "go back"
same_private "go back"; ok "can go back to an earlier commit"

echo "raise RuntimeError('broken')" >> "$MASJID_REPO/backend/app.py"; publish broken
sleep 1; deploy && bad "broken code accepted"
[ "$(git -C "$MASJID_APP" rev-parse HEAD)" = "$GOOD" ] || bad "broken deploy not undone"
same_private "broken deploy"; ok "code that does not load is undone"

git -C "$MASJID_REPO" reset -q --hard HEAD~1
echo leak > "$MASJID_REPO/backend/smtp.json"; publish leak
sleep 1; deploy && bad "private file accepted"
[ "$(git -C "$MASJID_APP" rev-parse HEAD)" = "$GOOD" ] || bad "private-file deploy not undone"
same_private "private file"; ok "refuses a version that contains private files"

echo "# edited on server" >> "$MASJID_APP/backend/app.py"
sleep 1; deploy && bad "server edit overwritten"
tail -1 "$MASJID_APP/backend/app.py" | grep -q "edited on server" || bad "server edit lost"
ok "stops if files were edited on the server"
echo "All deploy tests passed"
