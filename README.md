<img src="echo_muse/panel/logo.svg" alt="" width="72">

# echo-muse

Convierte un Amazon Echo Dot 4 en un altavoz para **Muse**, el asistente de IA de Meta: dices la palabra de
activación, preguntas, te contesta y cuelga, como Alexa, pero es tu Muse, con su memoria, tu calendario y sus
herramientas. Y hace lo que se le pide a diario a un altavoz: temporizadores y alarmas, volumen, música del móvil por
Bluetooth, recordatorios y la domótica que ya tenías en Alexa, también programada. Todo se ve y se ajusta desde un
panel web.

[![tests](https://github.com/VegaTF/echo-muse/actions/workflows/tests.yml/badge.svg)](https://github.com/VegaTF/echo-muse/actions/workflows/tests.yml)

El Echo lleva [echo-dot-assist](https://github.com/Gamer92000/echo-dot-assist) en lugar de Alexa y manda su micrófono
a este puente, que corre en un equipo de casa siempre encendido. El puente detecta la palabra de activación y mantiene
una llamada de voz en tiempo real con Muse mediante el [Muse Gadget SDK](https://github.com/meta/muse-gadget-sdk).
Sin servicios en la nube propios ni costes de API.

> **Aviso.** Proyecto personal, sin relación con Amazon ni con Meta. Instalar echo-dot-assist exige abrir el Echo y
> soldar, anula la garantía y puede inutilizarlo si algo sale mal. La domótica usa la API interna de la app de Alexa,
> que Amazon puede cambiar sin avisar. Úsalo bajo tu responsabilidad.

> **¿Quieres montarlo?** La [guía de montaje de principio a fin](docs/guia.md) va paso a paso: abrir y soldar el
> Echo, preparar el servidor, emparejar Muse e instalar el puente, con cómo comprobar cada paso.

> De momento solo en **español**. Otro idioma necesita un modelo de Vosk y las frases de `echo_muse/intents.py`;
> las contribuciones son bienvenidas.

## Qué hace

| Dices | Qué pasa |
|---|---|
| "Hey Muse, ¿qué tengo mañana?" | Muse responde y la llamada se cierra. Si Muse te pregunta algo, sigue escuchando. |
| "Hey Muse" y nada más | Se cierra a los 5 s. Dicho a mitad de una frase se ignora; dicho dos veces seguidas, vale. |
| "Para", "cállate" | Corta a Muse en el acto. La palabra de activación mientras habla lo corta y te escucha. |
| "Gracias", "ya está", "adiós" | Muse acaba su frase y la llamada se cierra. |
| "Vamos a hablar un rato" | Modo charla: escucha entre respuestas hasta que te despides. |
| "Sube el volumen", "más bajo" | El volumen del propio Echo, con su sonido, sin palabras. |
| "Pon un temporizador de diez minutos" | Muse lo pone; suena como un despertador. |
| "Despiértame los laborables a las siete" | Una alarma que se repite. "Mañana no me despiertes" se salta una. |
| "Recuérdame a las cinco sacar la basura" | Un aviso corto y la frase, sin alarma; Muse te lo manda también al móvil. |
| "Para" / "Pospón quince minutos" mientras suena | La apaga / vuelve a sonar en 15 minutos exactos (9 si no dices cuántos). |
| "Activa el Bluetooth" | Dos minutos para emparejar un móvil; después vuelve a Muse. |
| "Pon Pablo Alborán", "pon la lista relax" | Desde Apple Music, Spotify o lo que conectes a [Music Assistant](docs/musica.md). |
| "Para", "continúa", "siguiente", "anterior" con música | Controla esa música o la del móvil, como en Alexa. |
| "Apaga la luz del techo", "pon el techo en azul", "pon el aire a 23" | Los aparatos de tu cuenta de Alexa, sin un Echo con Alexa ([docs/casa.md](docs/casa.md)). |
| "Activa la rutina luz ambiente" | Las rutinas que guardes en la app de Alexa. |
| "Apaga el aire en una hora", "enciende la luz los laborables a las 7" | Domótica programada, aunque el Echo esté apagado. |

Además:

- Habla como Alexa, sin rodeos: las acciones (luces, música, volumen) se confirman con un «Vale» del altavoz, y lo
  que Muse dice antes de hacer algo («voy a mirar el tiempo», «intento encender la luz») no se oye: solo la
  respuesta. No depende de que Muse obedezca; si algo falla, se oye su explicación en una frase.
- Todo suena con la voz de Muse, también recordatorios y temporizadores (se preparan al ponerlos y quedan guardados,
  así suenan aunque falle la red; sin Muse ni `ffmpeg`, con la voz local).
- La domótica no se configura aquí: lo que añadas a la app de Alexa (luces, enchufes, termostatos, cerraduras...)
  aparece solo, con lo que sabe hacer cada aparato tal como lo describe Alexa.
- Si algo falla, lo dice: sin conexión con Muse, sin control del altavoz, o, en la siguiente vez que lo llames, si
  estuvo caído un rato, no pudo sonar una alarma o no pudo hacer algo programado. Nunca habla por su cuenta para
  avisar de fallos: mientras haya avisos pendientes, el anillo respira en ámbar, como las notificaciones de Alexa.
- Muse también puede dejarte avisos así (`altavoz aviso`): un correo importante, una cita que se ha movido.
- **Panel web** ([docs/panel.md](docs/panel.md)), desde el ordenador o el móvil: estado, avisos, agenda, los
  aparatos de Alexa para encenderlos o cambiarles brillo, color o temperatura, palabra de activación, ajustes,
  música e inicio de sesión en Amazon, sin terminal.
- **Palabra de activación propia**, si tienes un modelo de [openWakeWord](https://github.com/dscripka/openWakeWord)
  ("Oye mius", en pruebas y aún sin publicar): funciona junto a "Hey Muse", guarda cada llamada etiquetada sola (si
  después pediste algo o no) y se reentrena desde el panel, opcionalmente para que solo responda a tu voz.
- **Varios Echos** en un mismo servidor, cada uno con sus alarmas y su panel ([docs/varios-echos.md](docs/varios-echos.md)).
- El anillo de luz sigue lo que de verdad suena: tenue con la llamada abierta, intenso cuando Muse habla.
- Muse puede hablar por su cuenta (`altavoz decir`), nunca en las horas de silencio salvo urgencias.
- Temporizadores y alarmas viven en el equipo del puente: suenan aunque Muse o internet fallen, y sobreviven a un
  reinicio. Copia de seguridad diaria del estado.
- Las activaciones falsas pueden guardarse para entrenar mejor la palabra de activación (`SAVE_FALSE_WAKES`).

## Estado

Todo tiene tests unitarios, y las llamadas completas se prueban además contra un Echo y un Muse simulados
(`scenarios/`). Lo que falta es probarlo con hardware real:

| Función | Estado |
|---|---|
| Llamada con Muse: activación, respuesta, cierre, "para", despedidas, modo charla | Probado en un Echo Dot 4 |
| Volumen y anillo de luz que sigue la voz | Probado en un Echo Dot 4 |
| Temporizadores y alarmas | Probado en un Echo Dot 4 |
| Encender y apagar luces de la cuenta de Alexa | Probado (bombilla Nooie) |
| Anillo ámbar con avisos pendientes | Probado en un Echo Dot 4 |
| Panel web e inicio de sesión en Amazon desde él | Probado |
| Manejar aparatos y rutinas desde el panel | Probado en el navegador; falta con un aparato real |
| "Oye mius" junto a "Hey Muse" y reentreno desde el panel | Probado en el servidor; el modelo aún no aguanta solo |
| Recordatorios y avisos dichos en la siguiente llamada | Tests y escenarios; falta en el Echo |
| Domótica programada | Tests; falta con un aparato real |
| Aire acondicionado, colores y rutinas de Alexa | Tests; falta con un aparato real |
| Bluetooth: emparejar y controlar la música del móvil | Tests; falta en el Echo |
| Varios Echos en un servidor | Sin probar: solo hay un Echo |
| Música con Music Assistant: cuenta, servicios y "pon..." | Probado en un Echo Dot 4 con Apple Music |

## Qué no incluye (de momento)

- **Pasos de rutina que no sean de domótica** (el tiempo, la agenda, música): las rutinas de la app de Alexa se
  ejecutan, pero solo sus pasos de domótica. Lo demás se lo puedes pedir a Muse.
- **Llamadas, intercomunicador entre Echos y saber quién de la casa habla.**
- **Otros idiomas** que no sean español.

## Qué necesitas

**Hardware**

- Un **Echo Dot de 4.ª generación**. Otros Echo que admita echo-dot-assist deberían funcionar, salvo los botones.
- Lo que pida echo-dot-assist para desbloquearlo: soldador, un cable USB y un PC
  ([su guía](https://github.com/Gamer92000/echo-dot-assist/blob/main/docs/wiki/Install-and-setup.md)).
- Un **PC con Linux** (no máquina virtual) para desbloquear el Echo, una sola vez.
- Un **equipo Linux siempre encendido** en la misma red, con Bluetooth LE para emparejarlo con Muse: un servidor de
  casa, un mini PC o similar (puede ser el mismo PC). Probado en Ubuntu 26.04 x86_64; el puente usa unos 180 MB de
  RAM y un 3 % de CPU. En una Raspberry Pi no está probado.

**Cuentas**

- **Muse**, con un token del Gadget SDK propio: sus [condiciones](https://gadgets.muse.ai/sdk-terms) lo limitan a uso
  personal y no comercial, y el token no se comparte.
- **Amazon**, solo para la domótica, con la verificación en dos pasos por app de autenticación.

**Software en el equipo**: `adb`, `curl`, `git`, `ffmpeg` (la voz de Muse en las frases del altavoz) y
[`uv`](https://docs.astral.sh/uv/) o `pip`.

## Instalación

Resumen para quien ya tiene el Echo desbloqueado; desde cero, la [guía de montaje](docs/guia.md).

1. **Prepara el Echo**: instala echo-dot-assist y ajústalo como cuenta [docs/echo.md](docs/echo.md).
2. **Instala el Muse Gadget SDK** en el equipo, emparéjalo con tu cuenta y compila su palabra de activación:
   `linux/wakeword/build.sh --out <este-repo>/build/wakeword`.
3. **Instala el puente**:
   ```sh
   sudo apt install adb curl git ffmpeg
   git clone https://github.com/VegaTF/echo-muse && cd echo-muse
   sudo ./install.sh
   ```
4. **Configura**: rellena `ECHO_HOST` (la IP del Echo) y `MUSE_VM_ID` (`musegadget vms`) en
   `/etc/echo-muse/echo-muse.conf`. El resto de ajustes tiene valores por defecto y está explicado en
   [.env.example](.env.example). Después:
   ```sh
   sudo usermod -aG muse <cuenta-de-muse>     # para que Muse pueda usar la orden altavoz
   sudo systemctl restart echo-muse
   ```
5. **Enséñale a Muse** a comportarse en el altavoz: [docs/muse.md](docs/muse.md).
6. **Abre el panel** en `http://<servidor>:8780` (la contraseña: `sudo cat /var/lib/echo-muse/panel-password`) e
   inicia sesión en Amazon si quieres la domótica ([docs/casa.md](docs/casa.md)).
7. **Música, si quieres** Spotify, Apple Music o Deezer en el Echo: instala Music Assistant y conéctalos desde el
   panel ([docs/musica.md](docs/musica.md)).

### Qué hace el instalador

Se puede ejecutar las veces que haga falta; no pisa tu configuración.

1. Comprueba que se ejecuta con `sudo`, que existe el entorno del SDK y que hay `adb`.
2. Instala los paquetes de Python de `requirements.txt` en el entorno del SDK.
3. Descarga el modelo de Vosk en español para las órdenes del propio altavoz (unos 40 MB, en `models/`).
4. Avisa si falta la librería de la palabra de activación del SDK.
5. Crea `/etc/echo-muse/echo-muse.conf` a partir de `.env.example`, legible solo por root.
6. Instala las órdenes `altavoz` y `echo-muse-alexa-login`, y crea el grupo `muse`.
7. Instala y activa los servicios: el puente (aislado con las protecciones de systemd), una regla de cortafuegos que
   impide a la cuenta de Muse llegar al Echo, y una copia de seguridad diaria (04:30, guarda 14 días en
   `/var/backups/echo-muse`). Si ya estaba configurado, reinicia el puente cuando no hay ninguna llamada en curso.
8. Dice la dirección del panel y dónde está su contraseña.

Otro Echo en el mismo servidor: `sudo ./install.sh --echo salon` ([docs/varios-echos.md](docs/varios-echos.md)).

Registro: `journalctl -u echo-muse -f`. Para actualizar: `git pull && sudo ./install.sh`.

Para desinstalar: `sudo systemctl disable --now echo-muse echo-muse-guard echo-muse-backup.timer` y borra
`/etc/systemd/system/echo-muse*`, `/etc/echo-muse`, `/var/lib/echo-muse`, `/usr/local/bin/altavoz` y
`/usr/local/bin/echo-muse-alexa-login`. Music Assistant, si lo instalaste:
`sudo docker compose -f deploy/music-assistant/compose.yml down` y borra `/var/lib/music-assistant`. Para devolver
Alexa al Echo, sigue la guía de echo-dot-assist.

## La orden `altavoz`

Es lo que usa Muse para manejar el altavoz; tú también puedes (miembros del grupo `muse`):

```sh
altavoz temporizador 10m pasta
altavoz alarma 07:00 trabajo --repetir laborables
altavoz lista
altavoz cancelar <id|nombre|todo>
altavoz saltar <id|nombre>
altavoz posponer [minutos]
altavoz recordatorio 17:00 "sacar la basura" [--repetir laborables]
altavoz aviso "Te ha escrito el casero"
altavoz decir "La lavadora ha terminado" [--urgente]
altavoz volumen +2
altavoz bluetooth
altavoz casa lista
altavoz casa enciende|apaga <nombre>
altavoz casa brillo <nombre> <0-100>
altavoz casa color <nombre> <color>
altavoz casa temperatura <nombre> <16-30>
altavoz casa modo <nombre> frío|calor|automático|eco
altavoz casa rutinas | rutina <nombre>
altavoz casa hacer <nombre> <operación>
altavoz casa apaga aire --en 1h          # cualquier orden de casa, más tarde
altavoz casa enciende techo --a 07:00 --repetir laborables
altavoz --echo salon lista               # con varios Echos, otro que no sea el primero
```

## Seguridad y privacidad

- El micrófono del Echo solo llega al equipo del puente. A Muse solo va lo que dices tras la palabra de activación.
- Tu contraseña de Amazon no se guarda: solo la sesión, en `/var/lib/echo-muse`, legible solo por root.
- El panel pide contraseña, firma la sesión, rechaza peticiones de otras webs y frena los intentos repetidos. Va por
  HTTP: ábrelo desde casa o por VPN, nunca a Internet ([docs/panel.md](docs/panel.md)).
- adb por Wi-Fi es una consola de administrador sin contraseña: el puente cierra en el Echo adb, el micrófono y el
  puerto de emparejamiento a todo equipo que no sea su servidor. Los primeros segundos tras reiniciar el Echo, hasta
  que el puente conecta, adb queda abierto a la red: reserva en el router las IP del Echo y del servidor.
- Muse ejecuta órdenes en el servidor con su propia cuenta, y lee textos de otros (correos, webs) que podrían intentar
  darle instrucciones. Esa cuenta no puede llegar al Echo ni a tus archivos; como mucho, usar la orden `altavoz`.
- Con `SAVE_FALSE_WAKES=1`, los 2,5 s alrededor de cada activación falsa se guardan en ese equipo y en ningún otro
  sitio. Desactivado por defecto.

## Cómo funciona

Lo cuenta [docs/arquitectura.md](docs/arquitectura.md). En corto: una llamada de Muse por cada activación; un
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

- "Oye mius" sin "Hey Muse": cuando el modelo reentrenado con el uso aguante solo. El entrenamiento del modelo base
  se publicará entonces.
- Modos por instancia de algunos aparatos (velocidad del ventilador del aire) desde Alexa.

## Licencia

[MIT](LICENSE): úsalo, modifícalo y compártelo como quieras, manteniendo el aviso de autoría.
