# echo-muse

Turns an Echo Dot 4 running [echo-dot-assist](https://github.com/Gamer92000/echo-dot-assist) (hassmic, Wyoming mode with remote wake word) into a voice terminal for Muse. The Echo streams its microphone to this bridge, which listens for "Hey Muse" and hands each turn to a Muse realtime voice call through Meta's [Muse Gadget SDK](https://github.com/meta/muse-gadget-sdk).

## Requirements

- The Echo with hassmic configured as `PROTO=wyoming` and `ARGS="-w remote"`.
- `musegadget` installed and paired on this host (`/opt/musegadget`).
- The Hey Muse library, built with the SDK's `linux/wakeword/build.sh --out build/wakeword`.

## Configuration

Environment variables (see `.env.example`), read from `/etc/echo-muse/echo-muse.conf` by the service:

- `ECHO_HOST`, `ECHO_PORT`: the Echo's address and Wyoming port.
- `MUSE_VM_ID`: the leased Muse VM to call.
- `WAKE_SENSITIVITY`: `low`, `default` or `high`.
- `FOLLOW_UP_SECONDS`: how long a call keeps listening after a reply.
- `MAX_CALL_SECONDS`: hard limit for one call.

## Run

```sh
sudo cp deploy/echo-muse.service /etc/systemd/system/
sudo systemctl enable --now echo-muse
```

Tests: `python3 -m unittest discover tests`.
