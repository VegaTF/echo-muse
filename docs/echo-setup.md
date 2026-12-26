# Setting up the Echo

The bridge talks to an Echo Dot 4 (codename brownie) running
[echo-dot-assist](https://github.com/Gamer92000/echo-dot-assist), whose `hassmic` service replaces Alexa. Install it
by that project's [guide](https://github.com/Gamer92000/echo-dot-assist/blob/main/docs/wiki/Install-and-setup.md)
first: it unlocks the Echo and needs some soldering on a Dot 4. Other Echos that project supports should work too,
except the volume buttons (`echo_muse/volume.py` presses the Dot 4's input device).

## 1. Wyoming, remote wake word, duplex

Over USB or `adb` over Wi-Fi, set `/data/local/hassmic/hassmic.conf` to:

```sh
PROTO=wyoming
ARGS="-w remote -D"
ADB_WIFI=1
```

| Setting | Why |
|---|---|
| `PROTO=wyoming` | The Echo streams its microphone to the bridge on port 16700 instead of to Home Assistant. |
| `-w remote` | The wake word ("Oye Muse") is detected by the bridge, not on the Echo. |
| `-D` | The microphone stays open while a reply plays, so "para" or the wake word can cut Muse off. |
| `ADB_WIFI=1` | `adb` over Wi-Fi, which the bridge uses for the volume, Bluetooth pairing and backups. |

Then restart hassmic: `adb shell 'kill -TERM $(pidof hassmic); sleep 3; setprop ctl.restart hassmic'`.

Authorise the bridge host's adb key once (`adb connect <echo-ip>:5555`, accept on the first connection) and set
`ADB_HOME` in the configuration to the account that holds that key.

## 2. The settings page

Open `http://<echo-ip>:28931` and log in with the Echo's action button. Recommended:

- **Light ring**: create dimmed copies of Amazon's *Listening* and *Thinking* designs (four brightness steps down,
  the last frame looping) and use them for *Listening* and *Thinking*. Keep Amazon's for *Listening ends* and
  *Speaking*. The ring is then dim while a call is open and bright while Muse talks. A looping design on
  *Listening ends* leaves the ring lit after a call.
- **LED auto brightness**: off, with a fixed brightness. The light sensor dims the ring at random otherwise.
- **Music & Bluetooth › Connections › Reconnect to phones**: off if a paired phone should connect only when you pick
  the Echo on it, not by itself whenever it is in range.
- **System › Time › Time from the internet**: on. Over Wyoming nothing else sets the Echo's clock.

## 3. A fixed address

Give the Echo a DHCP reservation in the router: `ECHO_HOST` and `ECHO_ADB` point at it.

## Bluetooth

Phones paired once play music on the Echo as on any Bluetooth speaker, Muse included. Pairing a new phone needs
the Echo's ESPHome protocol: say "Oye Muse, activa el Bluetooth" (or run `altavoz bluetooth`) and the bridge switches
the Echo to ESPHome, opens pairing for two minutes (blue ring), and switches it back as soon as a phone pairs.
Muse is unavailable meanwhile. If the bridge stops halfway, it restores the Echo the next time it starts.
