# echo-muse

Convierte un Amazon Echo Dot en un altavoz para **Muse**, el asistente de IA de Meta: dices "Oye Muse", preguntas, te
contesta y cuelga, como Alexa, pero es tu Muse, con su memoria, tu calendario y sus herramientas. Y hace lo que se le
pide a diario a un altavoz: temporizadores y alarmas, volumen y música del móvil por Bluetooth.

El Echo lleva [echo-dot-assist](https://github.com/Gamer92000/echo-dot-assist) en lugar de Alexa y manda su micrófono
a este puente, que corre en un servidor de casa, detecta la palabra de activación y mantiene una llamada de voz en
tiempo real con Muse mediante el [Muse Gadget SDK](https://github.com/meta/muse-gadget-sdk). Sin servicios en la
nube propios ni costes de API.

[![tests](https://github.com/VegaTF/echo-muse/actions/workflows/tests.yml/badge.svg)](https://github.com/VegaTF/echo-muse/actions/workflows/tests.yml)

> De momento solo en **español**. Otro idioma necesita un modelo de Vosk y las frases de `echo_muse/intents.py`;
> las contribuciones son bienvenidas.

## Qué hace

| Dices | Qué pasa |
|---|---|
| "Oye Muse, ¿qué tengo mañana?" | Muse responde y la llamada se cierra. Si Muse te pregunta algo, sigue escuchando. |
| "Oye Muse" y nada más | Se cierra a los 5 s. Dicho a mitad de una frase se ignora; dicho dos veces seguidas, vale. |
| "Para", "cállate" | Corta a Muse en el acto. "Oye Muse" mientras habla lo corta y te escucha. |
| "Gracias", "ya está", "adiós" | Muse acaba su frase y la llamada se cierra. |
| "Vamos a hablar un rato" | Modo charla: escucha entre respuestas hasta que te despides. |
| "Sube el volumen", "más bajo" | El volumen del propio Echo, con su sonido, sin palabras. |
| "Pon un temporizador de diez minutos" | Muse lo pone; suena como un despertador. |
| "Despiértame los laborables a las siete" | Una alarma que se repite. "Mañana no me despiertes" se salta una. |
| "Para" / "Pospón quince minutos" mientras suena | La apaga / vuelve a sonar en 15 minutos exactos (9 si no dices cuántos). |
| "Activa el Bluetooth" | Dos minutos para emparejar un móvil; después vuelve a Muse. |
| "Para", "pausa", "continúa", "siguiente", "anterior" con música | Controla la música del móvil, como en Alexa. |
| "Apaga la luz del techo", "pon el estante al 40 %" | Los aparatos de tu cuenta de Alexa, sin Echo con Alexa ([docs/casa.md](docs/casa.md)). |

Muse también puede hablar por su cuenta (`altavoz decir`): nunca en las horas de silencio salvo urgencias, y solo
si hay alguien en casa si le dices qué móviles mirar. Si el altavoz deja de funcionar, te llega un aviso.

## Qué necesitas

- Un Echo Dot 4 con echo-dot-assist (otros Echo que admita deberían funcionar casi todo).
- Un equipo Linux en la misma red y siempre encendido (un servidor de casa o una Raspberry Pi 4/5), con `adb`.
- Una cuenta de Muse con el Gadget SDK instalado y emparejado en ese equipo (`/opt/musegadget`).
- La librería de la palabra de activación del SDK, compilada con su `linux/wakeword/build.sh --out build/wakeword`.

## Instalación

1. Prepara el Echo: [docs/echo.md](docs/echo.md).
2. En el equipo:
   ```sh
   git clone https://github.com/VegaTF/echo-muse && cd echo-muse
   sudo ./install.sh
   ```
   Instala los paquetes de Python en el entorno del SDK, descarga el modelo de Vosk, instala la orden `altavoz` y
   los servicios (el puente y una copia de seguridad diaria), y crea `/etc/echo-muse/echo-muse.conf`.
3. Rellena `ECHO_HOST` y `MUSE_VM_ID` en ese archivo (cada ajuste está explicado en [.env.example](.env.example)),
   añade la cuenta de Muse al grupo `muse` y ejecuta `sudo systemctl restart echo-muse`.
4. Enseña a Muse a comportarse en el altavoz: [docs/muse.md](docs/muse.md).

Registro: `journalctl -u echo-muse -f`. Tras actualizar con `git pull`, vuelve a ejecutar `sudo ./install.sh`.

## La orden `altavoz`

Es lo que usa Muse para manejar el altavoz; tú también puedes (miembros del grupo `muse`):

```sh
altavoz temporizador 10m pasta
altavoz alarma 07:00 trabajo --repetir laborables
altavoz lista
altavoz cancelar <id|nombre|todo>
altavoz saltar <id|nombre>
altavoz posponer [minutos]
altavoz decir "La lavadora ha terminado" [--urgente]
altavoz volumen +2
altavoz bluetooth
altavoz casa enciende|apaga <nombre>   # domótica de tu cuenta de Alexa
```

## Cómo funciona

Lo cuenta [docs/arquitectura.md](docs/arquitectura.md). En corto: una llamada de Muse por cada "Oye Muse"; un
reconocedor de vocabulario cerrado (Vosk) para las órdenes del propio altavoz; una máquina de estados que decide
cuándo ha terminado la llamada; y el anillo y los sonidos del Echo sincronizados con lo que de verdad suena.

## Desarrollo

```sh
python3 -m unittest discover tests                    # pruebas unitarias (también en GitHub en cada cambio)
/opt/musegadget/venv/bin/python -m scenarios.run      # llamadas completas contra un Echo y un Muse simulados
```

Los escenarios necesitan una voz de [Piper](https://github.com/rhasspy/wyoming-piper) en `127.0.0.1:10200`. Con el
puente en marcha, crear `/run/echo-muse/wake` equivale a decir la palabra de activación, y `/run/echo-muse/inject.pcm`
(PCM a 16 kHz) sustituye al micrófono justo después: una petición de prueba en el Echo real.

## Pendiente

- La palabra de activación es "Hey Muse", la del SDK; se está entrenando un modelo para "Oye Muse" (`training/`).
- Domótica: termostatos y aire acondicionado de la cuenta de Alexa.

## Licencia

[MIT](LICENSE): úsalo, modifícalo y compártelo como quieras, manteniendo el aviso de autoría.
