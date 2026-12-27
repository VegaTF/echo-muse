#!/usr/bin/env bash
# Installs the bridge as a service on this host. Safe to run again after an update.
#   sudo ./install.sh              the first Echo
#   sudo ./install.sh --echo salon another one, after the first (docs/varios-echos.md)
set -euo pipefail

if [ "${1:-}" = --echo ]; then
    exec "$(dirname "$0")/deploy/add-echo.sh" "${2:-}"
fi

ROOT=$(cd "$(dirname "$0")" && pwd)
VENV=${MUSEGADGET_VENV:-/opt/musegadget/venv}
PYTHON="$VENV/bin/python"
CONF_DIR=/etc/echo-muse
CONF="$CONF_DIR/echo-muse.conf"
CONTROL_GROUP=${CONTROL_GROUP:-muse}
VOSK_MODEL=vosk-model-small-es-0.42
VOSK_URL="https://alphacephei.com/vosk/models/$VOSK_MODEL.zip"

step() { printf '\n==> %s\n' "$1"; }
fail() { printf 'error: %s\n' "$1" >&2; exit 1; }

[ "$(id -u)" = 0 ] || fail "run it with sudo"
[ -x "$PYTHON" ] || fail "no Muse Gadget SDK environment at $VENV: install and pair musegadget first (see README)"
command -v adb >/dev/null || fail "adb is missing: apt install adb"
command -v ffmpeg >/dev/null || echo "note: without ffmpeg (apt install ffmpeg) the speaker's own phrases use the local voice, not Muse's"

step "Python packages"
# uv often lives in the invoking user's ~/.local/bin, out of sudo's PATH.
UV=$(command -v uv || { [ -n "${SUDO_USER:-}" ] && sudo -u "$SUDO_USER" bash -lc 'command -v uv'; } || true)
# The SDK brings its own: Ubuntu's Python has no ensurepip for the fallback below.
[ -n "$UV" ] || { [ -x /opt/musegadget/bin/uv ] && UV=/opt/musegadget/bin/uv; } || true
if [ -n "$UV" ]; then
    "$UV" pip install -q -p "$PYTHON" -r "$ROOT/requirements.txt"
else
    "$PYTHON" -m pip --version >/dev/null 2>&1 || "$PYTHON" -m ensurepip -q
    "$PYTHON" -m pip install -q -r "$ROOT/requirements.txt"
fi

step "Speech model for the speaker's own commands"
if [ ! -d "$ROOT/models/$VOSK_MODEL" ]; then
    mkdir -p "$ROOT/models"
    tmp=$(mktemp -d)
    curl -fsSL "$VOSK_URL" -o "$tmp/model.zip"
    "$PYTHON" -I -m zipfile -e "$tmp/model.zip" "$ROOT/models/"
    rm -rf "$tmp"
fi
echo "models/$VOSK_MODEL"

step "Wake word library"
if [ ! -f "$ROOT/build/wakeword/libmuse_wakeword.so" ]; then
    echo "missing: build it with the SDK's linux/wakeword/build.sh --out $ROOT/build/wakeword (see README)"
fi

step "Configuration"
mkdir -p "$CONF_DIR"
if [ ! -f "$CONF" ]; then
    install -m 600 "$ROOT/.env.example" "$CONF"
    echo "created $CONF: fill in ECHO_HOST (MUSE_VM_ID only if the log asks for it), then: systemctl restart echo-muse-guard echo-muse"
else
    echo "$CONF kept"
fi

step "Time zone"
zone=$(timedatectl show -p Timezone --value 2>/dev/null || cat /etc/timezone 2>/dev/null || echo UTC)
if [ "$zone" = "UTC" ] || [ "$zone" = "Etc/UTC" ]; then
    # Alarms, reminders and quiet hours follow the server's clock, and Muse reads the same clock
    echo "warning: this server is on UTC; set your own zone or alarms ring at the wrong hour:"
    echo "  sudo timedatectl set-timezone Europe/Madrid   (timedatectl list-timezones for yours)"
else
    echo "$zone"
fi

step "The altavoz command"
getent group "$CONTROL_GROUP" >/dev/null || groupadd --system "$CONTROL_GROUP"
install -m 755 "$ROOT/bin/altavoz" /usr/local/bin/altavoz
echo "members of group $CONTROL_GROUP can use it (Muse's account must be one)"

step "Amazon login for smart home devices"
printf '#!/bin/sh\ncd %s && exec %s -m echo_muse.alexa_login "$@"\n' "$ROOT" "$PYTHON" > /usr/local/bin/echo-muse-alexa-login
chmod 755 /usr/local/bin/echo-muse-alexa-login
echo "optional: sudo echo-muse-alexa-login (see docs/casa.md)"

step "Services"
for unit in echo-muse.service echo-muse-guard.service echo-muse-backup.service echo-muse-backup.timer; do
    sed -e "s|@ROOT@|$ROOT|g" -e "s|@PYTHON@|$PYTHON|g" "$ROOT/deploy/$unit" > "/etc/systemd/system/$unit"
done
systemctl daemon-reload
systemctl enable --now echo-muse-backup.timer >/dev/null
systemctl enable echo-muse-guard >/dev/null && systemctl restart echo-muse-guard
systemctl enable echo-muse >/dev/null
if grep -qE '^ECHO_HOST=$' "$CONF"; then  # MUSE_VM_ID may stay empty: the account's only Muse
    echo "echo-muse enabled; start it once $CONF is filled in"
else
    "$ROOT/deploy/restart-when-idle.sh"
fi

step "Panel"
port=$(sed -n 's/^PANEL_PORT=//p' "$CONF" | tail -1)
if [ "${port:-8780}" != 0 ]; then
    echo "http://$(hostname -I | awk '{print $1}'):${port:-8780}  (from home or over a VPN; see docs/panel.md)"
    echo "password: sudo cat /var/lib/echo-muse/panel-password  (made at the first start)"
fi
