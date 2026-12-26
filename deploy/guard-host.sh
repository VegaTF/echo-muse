#!/bin/sh
# The account Muse runs its commands as must not reach the Echo's root shell (adb), its microphone (Wyoming) or its
# pairing port, nor the local adb server every account shares (port 5037, no login): a message Muse reads could otherwise talk it into a root shell on the speaker. The bridge, as root,
# still reaches them. Loaded at boot by echo-muse-guard.service.
set -eu
CONF=/etc/echo-muse/echo-muse.conf
value() { sed -n "s/^$1=//p" "$CONF" | tail -1 | tr -d '"'; }
MUSE_USER=${MUSE_USER:-$(systemctl show -p Environment musegadget | grep -o 'MUSEGADGET_RUN_AS=[^ ]*' | cut -d= -f2)}
MUSE_USER=${MUSE_USER:-muse}
ECHO_IP=$(getent ahostsv4 "$(value ECHO_HOST)" | awk 'NR==1 {print $1}')
ADB_PORT=$(value ECHO_ADB | sed -n 's/.*://p')
if [ -z "$ECHO_IP" ] || ! id -u "$MUSE_USER" >/dev/null 2>&1; then
    echo "echo-muse-guard: nothing to guard (no Echo address or no $MUSE_USER account)"
    exit 0
fi
nft -f - <<RULES
table inet echo_muse
delete table inet echo_muse
table inet echo_muse {
    chain output {
        type filter hook output priority 0; policy accept;
        meta skuid "$MUSE_USER" tcp dport 5037 reject
        meta skuid "$MUSE_USER" ip daddr $ECHO_IP tcp dport { ${ADB_PORT:-5555}, $(value ECHO_PORT | grep . || echo 16700), 26053 } reject
    }
}
RULES
echo "echo-muse-guard: $MUSE_USER kept off $ECHO_IP"
