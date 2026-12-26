# Preparar el Echo

El puente habla con un Echo Dot 4 (nombre interno brownie) con
[echo-dot-assist](https://github.com/Gamer92000/echo-dot-assist), cuyo servicio `hassmic` sustituye a Alexa.
Instálalo primero con su [guía](https://github.com/Gamer92000/echo-dot-assist/blob/main/docs/wiki/Install-and-setup.md):
desbloquea el Echo y en un Dot 4 hace falta soldar. Otros Echo que admita ese proyecto deberían funcionar, salvo los
botones (`echo_muse/echo_shell.py` usa el dispositivo de entrada del Dot 4).

## 1. Wyoming, palabra remota y dúplex

Por USB o por `adb` sobre Wi-Fi, deja `/data/local/hassmic/hassmic.conf` así:

```sh
PROTO=wyoming
ARGS="-w remote -D"
ADB_WIFI=1
```

| Ajuste | Para qué |
|---|---|
| `PROTO=wyoming` | El Echo manda su micrófono al puente por el puerto 16700 en vez de a Home Assistant. |
| `-w remote` | La palabra de activación ("Oye Muse") la detecta el puente, no el Echo. |
| `-D` | El micrófono sigue abierto mientras suena la respuesta, para que "para" o la palabra corten a Muse. |
| `ADB_WIFI=1` | `adb` por Wi-Fi: el puente lo usa para el volumen, los botones, el Bluetooth y las copias. Es una consola de administrador sin contraseña: el puente cierra en el Echo `adb`, el micrófono y el puerto de emparejamiento a todo el que no sea su servidor (se vuelve a aplicar en cada conexión; reiniciar el Echo lo quita hasta entonces). Reserva también la IP del servidor en el router. |

Después reinicia hassmic: `adb shell 'kill -TERM $(pidof hassmic); sleep 3; setprop ctl.restart hassmic'`.

Autoriza una vez la clave adb del equipo del puente (`adb connect <ip-del-echo>:5555` y acepta la primera conexión)
y pon en `ADB_HOME` la cuenta que tiene esa clave.

## 2. La página de ajustes

Abre `http://<ip-del-echo>:28931` y entra con el botón de acción del Echo. Recomendado:

- **Anillo de luz**: crea copias atenuadas de los diseños *Listening* y *Thinking* de Amazon (cuatro pasos de
  brillo menos, con el último fotograma en bucle) y úsalas para *Listening* y *Thinking*. Deja los de Amazon en
  *Listening ends* y *Speaking*. Así el anillo queda tenue con la llamada abierta y se ilumina cuando Muse habla. Un
  diseño en bucle en *Listening ends* deja el anillo encendido al colgar.
- **LED auto brightness**: apagado, con un brillo fijo. Si no, el sensor de luz atenúa el anillo a ratos.
- **Voice › Action button › Double and triple press**: encendido. Con él, "siguiente" y "anterior" saltan canciones.
- **Music & Bluetooth › Connections › Reconnect to phones**: apagado si quieres que el móvil se conecte solo cuando
  elijas el Echo en él, y no por su cuenta cada vez que esté cerca.
- **System › Time › Time from the internet**: encendido. Con Wyoming nada más le pone la hora al Echo.

## 3. Una dirección fija

Reserva la IP del Echo en el router: `ECHO_HOST` y `ECHO_ADB` apuntan a ella.

## Bluetooth

Un móvil emparejado reproduce música en el Echo como en cualquier altavoz Bluetooth, y Muse sigue funcionando.
Emparejar uno nuevo necesita el protocolo ESPHome del Echo: di "Oye Muse, activa el Bluetooth" (o `altavoz bluetooth`)
y el puente cambia el Echo a ESPHome, abre el emparejamiento dos minutos (anillo azul) y lo devuelve a Muse en cuanto
se empareja un móvil. Mientras tanto Muse no está disponible. Si el puente se detiene a medias, restaura el Echo al
volver a arrancar.
