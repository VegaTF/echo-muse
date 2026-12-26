#!/usr/bin/env bash
# Restarts the bridge only between turns, so a deploy never cuts a conversation or a ringing timer.
set -euo pipefail
for _ in $(seq 1 600); do
    status=$(python3 - <<'PY'
import json, socket
try:
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(3); s.connect("/run/echo-muse/control.sock")
        s.sendall(b'{"command": "status"}\n'); print(json.loads(s.makefile().readline()).get("result", "idle"))
except OSError:
    print("idle")
PY
)
    if [ "$status" = "idle" ]; then
        systemctl restart echo-muse
        echo "restarted"
        exit 0
    fi
    sleep 2
done
echo "still busy after 20 min: not restarted" >&2
exit 1
