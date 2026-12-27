#!/usr/bin/env bash
# Daily backup of what cannot be rebuilt from the repository: the bridge's settings, its timers and alarms,
# Music Assistant's settings and the Echo's own settings (ring designs, sounds, keys). Keeps the last BACKUP_KEEP days.
set -euo pipefail
CONF=${CONF:-/etc/echo-muse/echo-muse.conf}
# shellcheck disable=SC1090
[ -r "$CONF" ] && set -a && . "$CONF" && set +a
BACKUP_DIR=${BACKUP_DIR:-/var/backups/echo-muse}
BACKUP_KEEP=${BACKUP_KEEP:-14}
STATE_DIR=${STATE_DIR:-/var/lib/echo-muse}
ECHO_ADB=${ECHO_ADB:-${ECHO_HOST:+$ECHO_HOST:5555}}
# The account whose adb key the Echo trusts.
export HOME=${ADB_HOME:-$HOME}

umask 077
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
mkdir -p "$work/bridge" "$BACKUP_DIR"
cp -a "$CONF" "$work/bridge/" 2>/dev/null || true
cp -a "$STATE_DIR/alarms.json" "$work/bridge/" 2>/dev/null || true
# Music Assistant's settings: the music services connected from the panel (their secrets stay encrypted)
MUSIC_ASSISTANT_DATA=${MUSIC_ASSISTANT_DATA:-/var/lib/music-assistant}
cp -a "$MUSIC_ASSISTANT_DATA/settings.json" "$work/music-assistant-settings.json" 2>/dev/null || true

if [ -n "${ECHO_ADB:-}" ] && adb connect "$ECHO_ADB" >/dev/null 2>&1; then
    # The Echo's settings live here; boot.log and OTA downloads are left out.
    if adb -s "$ECHO_ADB" exec-out "tar -cf - -C /data/local/hassmic hassmic.conf led-table.json state wifi" \
            > "$work/echo-settings.tar" && [ -s "$work/echo-settings.tar" ]; then
        echo "echo settings saved"
    else
        rm -f "$work/echo-settings.tar"
        echo "warning: could not copy the Echo's settings" >&2
    fi
else
    echo "warning: the Echo is not reachable over adb" >&2
fi

target="$BACKUP_DIR/echo-muse-$(date +%Y%m%d-%H%M%S).tar.gz"
tar -czf "$target" -C "$work" .
echo "backup: $target"
ls -1t "$BACKUP_DIR"/echo-muse-*.tar.gz | tail -n +"$((BACKUP_KEEP + 1))" | xargs -r rm -f
