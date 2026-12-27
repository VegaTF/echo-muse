<img src="echo_muse/panel/logo.svg" alt="" width="72">

# echo-muse

**Tu Echo Dot, con Muse en lugar de Alexa.**

echo-muse convierte un Amazon Echo Dot de 4.ª generación en el altavoz de Muse, el asistente de IA de Meta. Lo
llamas, le preguntas y te contesta con su voz, su memoria y tus conexiones: calendario, mensajes, notas. Y sigue
haciendo lo que se espera de un altavoz de cocina: temporizadores, alarmas, música, recordatorios y las luces de
casa.

[![tests](https://github.com/VegaTF/echo-muse/actions/workflows/tests.yml/badge.svg)](https://github.com/VegaTF/echo-muse/actions/workflows/tests.yml)

## Pensado para

Quien ya usa Muse en el móvil y lo quiere también en casa, sin pantalla ni manos, con la rapidez de Alexa. Funciona
con un Echo Dot 4 desbloqueado y un ordenador de casa siempre encendido. No usa servicios en la nube propios ni tiene
costes de API.

## Así se usa

Dices «Hey Muse» y hablas como con una persona. Al otro lado está tu Muse, con todo lo que ya sabe hacer en tu
cuenta: tu correo, tu calendario, Notion, tus compras. Desde la cocina, sin sacar el móvil.

### Tu día, con Muse

| Dices | Qué pasa |
|---|---|
| «Hey Muse, ¿qué tengo mañana?» | Te lee tu calendario y cuelga. |
| «¿Cuándo es mi próximo turno?» | «Mañana, de ocho a cuatro.» |
| «Mueve el dentista al jueves a las cinco» | Cambia la cita en tu calendario. |
| «¿Me ha escrito alguien del banco?» | Busca en tu correo y te lo resume. |
| «Contesta a Laura que llego a las nueve» | Le responde desde tu correo. |
| «Apunta en Notion que hay que llamar al fontanero» | Lo añade a tu página de Notion. |
| «Busca un regalo para mi madre de menos de 30 euros» | Te cuenta lo que ha encontrado y te manda los enlaces al móvil. |
| «Cuéntame las noticias de hoy» | Un resumen hablado, corto. |

Muse puede hacer lo que permitan las apps que tengas conectadas en él: correo, calendario, Instagram, Notion,
GitHub, tiendas y [más](https://ai.meta.com/muse/). echo-muse no añade ni quita nada: es tu Muse, con voz en casa.
Recuerda lo que hablas con él, y lo que es mejor tenerlo por escrito, como una lista o un enlace, te lo manda al
móvil.

### El altavoz de siempre

| Dices | Qué pasa |
|---|---|
| «Enciende la luz» | «Vale.» Y nada más. |
| «Pon un temporizador de diez minutos» | «Diez minutos.» Suena como un despertador. |
| «Despiértame los laborables a las siete» | Una alarma que se repite. «Mañana no me despiertes» se salta una. |
| «Recuérdame a las cinco sacar la basura» | A las cinco te lo dice el altavoz, y Muse te lo manda al móvil. |
| «Para», «pospón quince minutos» | Apaga la alarma o la vuelve a poner en quince minutos. |
| «Pon Pablo Alborán», «pon la lista relax» | Suena en el Echo desde Apple Music, Spotify o Deezer. |
| «Para», «siguiente», «sube el volumen» | Controla la música y el volumen, como en Alexa. |
| «Apaga el aire en una hora» | Domótica programada, aunque el Echo esté apagado. |
| «Activa la rutina luz ambiente» | Las rutinas que tengas en la app de Alexa. |
| «Para» o «cállate» mientras habla | Muse se calla en el acto. |
| «Vamos a hablar un rato» | Modo charla: escucha entre respuestas hasta que te despides. |

## Lo que lo hace distinto

**Habla como un altavoz, no como un chat.** Las acciones se confirman con un «Vale» y la llamada se cierra. Lo que
Muse dice antes de hacer algo («voy a mirar el tiempo», «intento encender la luz») no se oye: solo la respuesta. Si
algo falla, te lo explica en una frase.

**Una sola voz.** Respuestas, recordatorios y confirmaciones suenan con la voz de Muse.

**Tu casa de Alexa, sin Alexa.** Las luces, enchufes, termostatos y rutinas de tu cuenta de Amazon funcionan desde el
primer momento. Lo que añadas en la app de Alexa aparece solo.

**No te deja tirado.** Temporizadores y alarmas viven en tu ordenador y suenan aunque caiga internet o Muse. Si algo
falló mientras no estabas, el anillo respira en ámbar, como las notificaciones de Alexa, y te lo cuenta la próxima
vez que lo llames.

**Un panel para todo.** En `http://<IP de tu servidor>:8780`, desde el móvil o el ordenador: estado, avisos, agenda,
aparatos de casa, música, ajustes e inicio de sesión en Amazon, sin terminal.

**El anillo dice la verdad.** Tenue mientras escucha, intenso cuando Muse habla, apagado cuando cuelga.

## Ficha técnica

| | |
|---|---|
| Altavoz | Echo Dot 4.ª generación con [echo-dot-assist](https://github.com/Gamer92000/echo-dot-assist) |
| Servidor | Linux siempre encendido en la misma red, con Bluetooth LE. Probado en Ubuntu 26.04 x86_64 |
| Consumo | Unos 180 MB de RAM y un 3 % de CPU |
| Palabra de activación | «Hey Muse», reconocida en tu servidor |
| Idioma | Español |
| Música | Apple Music, Spotify, Deezer y más con [Music Assistant](https://www.music-assistant.io/); la del móvil por Bluetooth |
| Domótica | La de tu cuenta de Alexa: luces, color, brillo, enchufes, termostatos, rutinas |
| Panel | Web en el puerto 8780, en tu red o por una VPN como Tailscale, con contraseña |
| Varios altavoces | Varios Echos en un mismo servidor, cada uno con sus alarmas |
| Coste | Ninguno aparte de tus cuentas de Muse y Amazon |
| Licencia | MIT |

## Estado

Probado a diario en un Echo Dot 4: llamadas con Muse, volumen, temporizadores, alarmas, recordatorios, música con
Apple Music, luces de Alexa, anillo de avisos y panel.

Funciona en pruebas, pero falta usarlo con aparatos reales: aire acondicionado, domótica programada, Bluetooth, Spotify
y varios Echos a la vez.

No incluye llamadas ni intercomunicador entre Echos, no distingue quién de la casa habla y, de las rutinas de Alexa,
solo ejecuta los pasos de domótica. Por ahora solo habla español.

## Instalación

> **Antes de empezar.** Proyecto personal, sin relación con Amazon ni con Meta. Desbloquear el Echo exige abrirlo y
> soldar, anula la garantía y puede inutilizarlo si algo sale mal. La domótica usa la API interna de la app de Alexa,
> que Amazon puede cambiar sin avisar.

### Qué necesitas

- Un **Echo Dot de 4.ª generación**, soldador, un cable USB y un **PC con Linux** (no una máquina virtual) para
  desbloquearlo una sola vez.
- Un **ordenador Linux siempre encendido** en la misma red, con Bluetooth LE: un servidor de casa o un mini PC. Puede
  ser el mismo PC.
- Una cuenta de **Muse** con un token del Gadget SDK propio. Sus [condiciones](https://gadgets.muse.ai/sdk-terms) lo
  limitan a uso personal y no comercial.
- Una cuenta de **Amazon** con verificación en dos pasos por app, solo si quieres la domótica.

### Instalación fácil, con un asistente

Un asistente de terminal como [Claude Code](https://code.claude.com/docs/en/overview) hace casi toda
la instalación por ti: instala lo necesario, ajusta el Echo, configura el puente y comprueba cada paso. Tú haces lo
que necesita tus manos o tus cuentas (desbloquear el Echo, crear el token de Muse, emparejar el móvil, iniciar sesión
en Amazon), y te avisa en cada momento. Las contraseñas y el token los escribes tú en tu terminal, nunca en el chat.

1. En el servidor, instala el asistente. Con Claude Code (necesita una cuenta de Claude de pago):
   ```sh
   curl -fsSL https://claude.ai/install.sh | bash
   ```
2. Ábrelo con `claude` y pégale esto:
   ```text
   Instala echo-muse en este servidor. Clona https://github.com/VegaTF/echo-muse en ~/echo-muse y sigue
   docs/instalar-con-asistente.md. Haz tú todo lo que puedas y párate a pedirme lo que solo puedo hacer yo.
   ```

Sirve igual con otros asistentes, como Codex o Gemini CLI. Las instrucciones que sigue están en
[docs/instalar-con-asistente.md](docs/instalar-con-asistente.md).

### Instalación completa, a mano

La [guía de montaje](docs/guia.md) cuenta cada paso en detalle y cómo comprobar que ha ido bien.

1. **Desbloquea el Echo** con echo-dot-assist siguiendo
   [su guía](https://github.com/Gamer92000/echo-dot-assist/blob/main/docs/wiki/Install-and-setup.md), y ajústalo como
   explica [docs/echo.md](docs/echo.md). En el router, reserva una IP fija para el Echo y otra para el servidor.
2. **Instala el Muse Gadget SDK** en el servidor para una cuenta propia sin sudo
   (`sudo useradd --system --create-home --shell /usr/sbin/nologin muse` y su instalador con `--run-as muse`),
   emparéjalo con tu cuenta y compila su palabra de activación:
   `linux/wakeword/build.sh --out <este-repo>/build/wakeword`.
3. **Instala echo-muse**:
   ```sh
   sudo apt install adb curl git ffmpeg
   git clone https://github.com/VegaTF/echo-muse && cd echo-muse
   sudo ./install.sh
   ```
4. **Configúralo**: en `/etc/echo-muse/echo-muse.conf`, escribe la IP del Echo en `ECHO_HOST`. El resto de ajustes
   ya viene configurado y está explicado en [.env.example](.env.example).
   ```sh
   sudo usermod -aG muse <cuenta-de-muse>     # si Muse no usa la cuenta muse: para que maneje el altavoz
   sudo systemctl restart echo-muse-guard echo-muse musegadget
   ```
5. **Enséñale a Muse** a hablar como un altavoz con las instrucciones de [docs/muse.md](docs/muse.md).
6. **Abre el panel** en `http://<IP de tu servidor>:8780`. La contraseña la da `sudo cat /var/lib/echo-muse/panel-password`.
   Desde ahí inicias sesión en Amazon para la domótica ([docs/casa.md](docs/casa.md)).
7. **Conecta tu música** si quieres Apple Music, Spotify o Deezer en el Echo: [docs/musica.md](docs/musica.md).

Di «Hey Muse» y pregúntale algo.

<details>
<summary>Qué hace el instalador</summary>

Se puede ejecutar las veces que haga falta y no pisa tu configuración.

1. Comprueba que se ejecuta con `sudo`, que existe el entorno del SDK y que hay `adb`.
2. Instala los paquetes de Python de `requirements.txt` en el entorno del SDK.
3. Descarga el modelo de Vosk en español para las órdenes del propio altavoz (unos 40 MB).
4. Crea `/etc/echo-muse/echo-muse.conf`, legible solo por root.
5. Instala las órdenes `altavoz` y `echo-muse-alexa-login`, y crea el grupo `muse`.
6. Instala y activa el servicio, una regla de cortafuegos que impide a la cuenta de Muse llegar al Echo y una copia
   de seguridad diaria (04:30, guarda 14 días en `/var/backups/echo-muse`).
7. Te dice la dirección del panel y dónde está su contraseña.

</details>

<details>
<summary>Actualizar, otro Echo y desinstalar</summary>

- **Actualizar**: `git pull && sudo ./install.sh`.
- **Otro Echo** en el mismo servidor: `sudo ./install.sh --echo salon` ([docs/varios-echos.md](docs/varios-echos.md)).
- **Ver qué hace**: `journalctl -u echo-muse -f`.
- **Desinstalar**: `sudo systemctl disable --now echo-muse echo-muse-guard echo-muse-backup.timer` y borra
  `/etc/systemd/system/echo-muse*`, `/etc/echo-muse`, `/var/lib/echo-muse`, `/usr/local/bin/altavoz` y
  `/usr/local/bin/echo-muse-alexa-login`. Si instalaste Music Assistant:
  `sudo docker compose -f deploy/music-assistant/compose.yml down` y borra `/var/lib/music-assistant`. Para volver a
  Alexa, sigue la guía de echo-dot-assist.

</details>

## Privacidad y seguridad

- El micrófono del Echo solo llega a tu servidor. A Muse solo va lo que dices después de la palabra de activación.
- Quien hable al altavoz habla con tu Muse, con tu calendario y tus mensajes, como un Alexa con tu cuenta. Tenlo en
  cuenta con invitados.
- Tu contraseña de Amazon no se guarda, solo la sesión, legible solo por root.
- El panel pide contraseña y frena los intentos repetidos. Va por HTTP: ábrelo en casa o por VPN, nunca desde
  Internet ([docs/panel.md](docs/panel.md)).
- El Echo queda cerrado a cualquier equipo que no sea tu servidor. Durante los primeros segundos tras reiniciarlo,
  hasta que el servidor conecta, su consola de administración queda abierta a tu red: por eso las IP fijas del paso 1.
- Muse maneja el altavoz con una cuenta propia en el servidor que no puede llegar al Echo ni a tus archivos.

## Más

- [Cómo funciona por dentro](docs/arquitectura.md)
- [La orden `altavoz`](docs/altavoz.md), la que usa Muse y que también puedes usar tú
- [Contribuir](docs/desarrollo.md)

## Apoyar el proyecto

echo-muse es gratis y lo seguirá siendo. Si te ha servido y quieres invitarme a un café, puedes hacerlo en
[Buy Me a Coffee](https://buymeacoffee.com/jorgevega.dev).

## Licencia

[MIT](LICENSE): úsalo, modifícalo y compártelo, manteniendo el aviso de autoría.
