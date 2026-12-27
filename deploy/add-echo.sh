#!/usr/bin/env bash
# Another Echo on this server: its own Muse gadget (paired on its own), Muse account muse-NAME, configuration
# /etc/echo-muse/NAME.conf and services musegadget@NAME and echo-muse@NAME. Run install.sh for the first Echo first.
set -euo pipefail

NAME=${1:-}
ROOT=$(cd "$(dirname "$0")/.." && pwd)
VENV=${MUSEGADGET_VENV:-/opt/musegadget/venv}
CONF=/etc/echo-muse/$NAME.conf

fail() { printf 'error: %s\n' "$1" >&2; exit 1; }
[ "$(id -u)" = 0 ] || fail "run it with sudo"
[[ "$NAME" =~ ^[a-z][a-z0-9]{0,15}$ ]] || fail "a short name in lowercase letters and digits: install.sh --echo salon"
[ "$NAME" != echo-muse ] || fail "that name is the first Echo's"
[ -f /etc/echo-muse/echo-muse.conf ] || fail "install the first Echo first: sudo ./install.sh"

# Muse's account for this Echo: altavoz, run by it, reaches only this Echo's socket (group muse-NAME)
id -u "muse-$NAME" >/dev/null 2>&1 || useradd --system --create-home --shell /usr/sbin/nologin "muse-$NAME"
echo "account muse-$NAME"

if [ ! -f "$CONF" ]; then
    # STATE_DIR is the service's own (/var/lib/echo-muse/NAME): a line here would override it
    grep -v -e '^STATE_DIR=' -e '^PANEL_PORT=' "$ROOT/.env.example" > "$CONF"
    # Its own panel, on the next port after the ones taken
    echo "PANEL_PORT=$((8780 + $(ls /etc/echo-muse/*.conf | wc -l) - 1))" >> "$CONF"
    chmod 600 "$CONF"
    echo "created $CONF: fill in ECHO_HOST (MUSE_VM_ID as in the first one, if you set it)"
fi

for unit in musegadget@.service echo-muse@.service; do
    sed -e "s|@ROOT@|$ROOT|g" -e "s|@PYTHON@|$VENV/bin/python|g" -e "s|@VENV@|$VENV|g" \
        "$ROOT/deploy/$unit" > "/etc/systemd/system/$unit"
done
systemctl daemon-reload
systemctl enable "musegadget@$NAME" "echo-muse@$NAME" >/dev/null
systemctl restart echo-muse-guard 2>/dev/null || true

cat <<NEXT

Next, for the Echo "$NAME":
  1. Fill in $CONF (ECHO_HOST, and MUSE_VM_ID as in the first one if you set it).
  2. Pair it with Muse as its own device:
       sudo MUSEGADGET_STATE_DIR=/var/lib/musegadget-$NAME MUSEGADGET_RUN_AS=muse-$NAME $VENV/bin/musegadget pair
  3. sudo systemctl restart musegadget@$NAME echo-muse@$NAME echo-muse-guard
In Muse it shows as a device of its own: tell it there which room it is in.
Its panel: http://<this server>:$(sed -n 's/^PANEL_PORT=//p' "$CONF")
NEXT
