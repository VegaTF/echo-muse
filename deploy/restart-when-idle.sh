#!/usr/bin/env bash
# Restarts the bridge only between turns, so a deploy never cuts a conversation or a ringing timer.
#   restart-when-idle.sh [NAME]   the first Echo's bridge, or the one install.sh --echo NAME added
set -euo pipefail
NAME=${1:-}
SOCKET=/run/echo-muse/${NAME:-control}.sock
UNIT=echo-muse${NAME:+@$NAME}
for _ in $(seq 1 600); do
    status=$(SOCKET=$SOCKET python3 - <<'PY'
import json, os, socket
try:
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(3); s.connect(os.environ["SOCKET"])
        s.sendall(b'{"command": "status"}\n'); print(json.loads(s.makefile().readline()).get("result", "idle"))
except OSError:
    print("idle")
PY
)
    if [ "$status" = "idle" ]; then
        systemctl restart "$UNIT"
        echo "restarted"
        exit 0
    fi
    sleep 2
done
echo "still busy after 20 min: not restarted" >&2
exit 1
