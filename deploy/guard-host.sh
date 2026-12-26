#!/bin/sh
# The account Muse runs its commands as must not reach the Echo's root shell (adb), its microphone (Wyoming) or its
# pairing port, nor the local adb server every account shares (port 5037, no login): a message Muse reads could
# otherwise talk it into a root shell on the speaker. The bridge, as root, still reaches them. One rule set for every
# Echo: echo-muse.conf with Muse's account `muse`, and each NAME.conf (install.sh --echo NAME) with `muse-NAME`.
# Loaded at boot by echo-muse-guard.service.
set -eu
value() { sed -n "s/^$2=//p" "$1" | tail -1 | tr -d '"'; }
rules=""
for conf in /etc/echo-muse/*.conf; do
    [ -f "$conf" ] || continue
    name=$(basename "$conf" .conf)
    if [ "$name" = echo-muse ]; then
        user=${MUSE_USER:-$(systemctl show -p Environment musegadget | grep -o 'MUSEGADGET_RUN_AS=[^ ]*' | cut -d= -f2)}
        user=${user:-muse}
    else
        user=muse-$name
    fi
    ip=$(getent ahostsv4 "$(value "$conf" ECHO_HOST)" | awk 'NR==1 {print $1}')
    if [ -z "$ip" ] || ! id -u "$user" >/dev/null 2>&1; then
        echo "echo-muse-guard: $name skipped (no Echo address or no $user account)"
        continue
    fi
    adb_port=$(value "$conf" ECHO_ADB | sed -n 's/.*://p')
    port=$(value "$conf" ECHO_PORT)
    rules="$rules
        meta skuid \"$user\" tcp dport 5037 reject
        meta skuid \"$user\" ip daddr $ip tcp dport { ${adb_port:-5555}, ${port:-16700}, 26053 } reject"
    echo "echo-muse-guard: $user kept off $ip"
done
[ -n "$rules" ] || { echo "echo-muse-guard: nothing to guard"; exit 0; }
nft -f - <<RULES
table inet echo_muse
delete table inet echo_muse
table inet echo_muse {
    chain output {
        type filter hook output priority 0; policy accept;$rules
    }
}
RULES
