#!/bin/bash
# Deploy the backend from GitHub. Run in a PythonAnywhere Bash console:
#   bash ~/masjid-signage/deploy/deploy.sh            newest main
#   bash ~/masjid-signage/deploy/deploy.sh 1a2b3c4    a specific commit or tag (also how to go back)
#
# Backs up the database and code, switches the code, migrates the database and test-loads the app.
# If a step fails, the previous code is put back. The first run turns the uploaded folder into a
# git checkout. Files git ignores (database, secret key, smtp.json, uploads, APKs) are not touched.
# It does not reload the site: run deploy/reload.ps1 on the PC, or press Reload on the Web tab.
set -euo pipefail

APP="${MASJID_APP:-$HOME/masjid-signage}"
PY="${MASJID_PYTHON:-$HOME/.virtualenvs/pricebot/bin/python}"
REPO="${MASJID_REPO:-https://github.com/ahmedsyed22/MasjidSignage.git}"
BACKUPS="${MASJID_BACKUPS:-$HOME/masjid-backups}"
PRIVATE='(^|/)(secret_key\.txt|smtp\.json|tv-version\.json|[^/]*\.(db|apk|keystore|jks))$|/static/uploads/.*[^/]\.(png|jpe?g|webp|mp3|ogg|wav)$'

die() { echo "STOPPED: $*" >&2; exit 1; }

put_back() {
    trap - ERR
    echo "FAILED: putting the previous code back" >&2
    if [ -n "$OLD" ]; then
        git reset -q --hard "$OLD"
    else
        rm -rf "$APP/.git"
        tar -xzf "$SAVE/code.tgz" -C "$APP"
    fi
    echo "Previous code restored. Do NOT reload. The database backup is $SAVE/masjid.db" >&2
    exit 1
}

main() {
    local want="${1:-main}" new
    [ -f "$APP/backend/masjid.db" ] || die "no $APP/backend/masjid.db - wrong folder?"
    "$PY" -c "import flask" || die "Python at $PY cannot load Flask"
    cd "$APP"

    OLD=""
    if [ -d .git ]; then
        OLD=$(git rev-parse HEAD)
        [ -z "$(git status --porcelain --untracked-files=no)" ] ||
            die "files were edited on the server; see: cd $APP && git diff"
    fi

    umask 077
    SAVE="$BACKUPS/$(date +%Y%m%d-%H%M%S)"
    mkdir -p "$BACKUPS" && mkdir "$SAVE"
    echo "== Backing up to $SAVE"
    "$PY" - backend/masjid.db "$SAVE/masjid.db" <<'PYEOF'
import sqlite3, sys
src, dst = sqlite3.connect(sys.argv[1]), sqlite3.connect(sys.argv[2])
src.backup(dst)  # a consistent copy even while the site is running
assert dst.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
dst.close()
PYEOF
    tar -czf "$SAVE/code.tgz" --exclude='masjid.db*' --exclude='secret_key.txt' --exclude='smtp.json' \
        --exclude='*.apk' --exclude='uploads' --exclude='__pycache__' backend
    umask 022

    trap put_back ERR
    echo "== Getting $want from GitHub"
    if [ -z "$OLD" ]; then
        git init -q
        git symbolic-ref HEAD refs/heads/main
        git remote add origin "$REPO"
    fi
    git fetch -q --tags origin
    new=$(git rev-parse -q --verify "origin/$want^{commit}" || git rev-parse -q --verify "$want^{commit}")
    if git ls-tree -r --name-only "$new" | grep -E "$PRIVATE"; then
        echo "That version contains the private files listed above." >&2
        false
    fi
    git reset -q --hard "$new"

    echo "== Migrating the database and test-loading the app"
    (cd backend && "$PY" - <<'PYEOF'
import models
conn = models.get_connection()
models.migrate(conn)
import wsgi  # the same import the live site does
from utils.payload import build_sync_payload
for screen in models.list_screens(conn):
    payload = build_sync_payload(conn, screen, "https://example.org/masjid")
    print(f"   {screen['screen_code']}: {len(payload['days'])} days of times")
PYEOF
    )
    trap - ERR

    echo
    echo "DEPLOY-OK: $(git log -1 --format='%h %s')"
    echo "Now reload the site: deploy/reload.ps1 on the PC, or Reload on the Web tab."
    if [ -n "$OLD" ]; then
        echo "To undo: bash $APP/deploy/deploy.sh ${OLD:0:7}   then reload."
    else
        echo "To undo: rm -rf $APP/.git && tar -xzf $SAVE/code.tgz -C $APP   then reload."
    fi
}

# Everything is in functions, so git can replace this file while it runs.
main "$@"; exit
