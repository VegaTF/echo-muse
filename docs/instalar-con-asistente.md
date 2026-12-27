# Instalar echo-muse con un asistente

Instrucciones para un asistente de terminal (Claude Code, Codex, Gemini CLI…) que instala echo-muse en el servidor
de una persona. Si eres esa persona, no hace falta que lo leas: dale al asistente el mensaje del
[README](../README.md#instalación-fácil-con-un-asistente).

## Para el asistente

Montas echo-muse de principio a fin en el equipo donde te ejecutas, que será el servidor: dependencias, Muse, el Echo,
el puente y las comprobaciones. Hay tareas que solo puede hacer la persona: tocar el Echo, su móvil o sus cuentas.
Ahí te paras, le dices exactamente qué hacer y compruebas el resultado antes de seguir.

Si no estás ya en la carpeta de echo-muse, clónala: `git clone https://github.com/VegaTF/echo-muse ~/echo-muse`.
Esa es `<echo-muse>` en los pasos.

Reglas, durante toda la instalación:

- **Habla en el idioma de la persona**, con frases cortas y sin jerga. Una tarea suya cada vez, con lo que verá en
  pantalla.
- **Los secretos se quedan en su terminal.** El token de Muse, la contraseña de Amazon, la del panel y las de las
  cuentas de música las escribe o las lee ella, nunca pasan por el chat. Tú no las lees: no muestres
  `/etc/echo-muse/echo-muse.conf` ni archivos de `/var/lib/musegadget` o `/var/lib/echo-muse`; para un valor
  concreto, `sudo grep '^CLAVE=' /etc/echo-muse/echo-muse.conf`, y solo de las claves que esta guía nombra.
- **Su terminal** es una segunda ventana o sesión SSH en el servidor, abierta por ella. Ahí ejecuta lo que pide
  escribir algo oculto o una contraseña: tú no tienes un terminal interactivo, y lo que se ejecuta dentro de tu
  sesión acaba en el chat.
- **sudo.** Prueba `sudo -n true`. Si funciona, ejecuta tú los comandos con sudo. Si no, al empezar cada paso
  escribe sus comandos con sudo en un guion (`/tmp/echo-muse-paso<N>.sh`), enséñaselo, y que lo ejecute en su
  terminal con `sudo bash /tmp/echo-muse-paso<N>.sh` y te diga cómo ha terminado. Bórralo después.
- **Apunta por dónde vas** en `~/.echo-muse-instalacion` (el número del último paso hecho). Si la instalación se
  corta, retómala desde ahí. Bórralo al terminar.
- **Comprueba cada paso** con su «Hecho cuando» antes de pasar al siguiente. Si algo falla, busca la causa en los
  registros (`journalctl -u echo-muse`, `journalctl -u musegadget`) y en la tabla «Si algo falla» de
  [guia.md](guia.md).
- **Pide permiso antes** de instalar o cambiar algo que esta guía no lista: otros paquetes, el cortafuegos, la red.
- La [guía de montaje](guia.md) es la versión para personas de estos mismos pasos: consúltala para el detalle.

## 1. El equipo

Comprueba y cuéntale a la persona lo que encuentres:

- Linux con systemd y `apt`. Probado solo en Ubuntu 26.04 x86_64; otras versiones, sin garantía.
- Python 3.12 o más nuevo (`python3 --version`). Con uno anterior, las dependencias no se instalan: para aquí.
- Bluetooth: `ls /sys/class/bluetooth` lista un adaptador (`hci0`). Sin él, Muse no se puede emparejar: para aquí.
- Unos 3 GB libres en disco.
- La zona horaria de su casa (`timedatectl`). Si sale UTC, pregúntale dónde vive y ponla con
  `sudo timedatectl set-timezone <zona>`: alarmas y recordatorios siguen el reloj del servidor.

Instala las herramientas:

```sh
sudo apt-get update
sudo apt-get install -y adb curl git ffmpeg build-essential unzip
```

`build-essential` y `unzip` son para compilar la palabra de activación.

**Hecho cuando** `adb version`, `git --version`, `ffmpeg -version` y `cc --version` responden, y la zona horaria es
la suya.

## 2. El Echo desbloqueado

Pregunta a la persona si su Echo Dot 4 ya tiene echo-dot-assist.

Si no lo tiene, explícale qué supone: abrir el Echo, soldar tres cables a puntos de prueba y usar un fallo de su
software, lo que anula la garantía y puede dejarlo inservible. El Echo tiene que estar **sin actualizar**: que no lo
conecte a la app de Alexa. Si acepta, guíala por la
[guía del Dot 4 de echo-dot-assist](https://github.com/Gamer92000/echo-dot-assist/blob/main/devices/brownie/README.md),
paso a paso. Tú no lanzas el desbloqueo: lo ejecuta ella siguiendo esa guía, en un PC con Linux real, no una máquina
virtual. Al final, el Echo se conecta a su Wi-Fi.

Pídele que reserve en el router una IP fija para el Echo y otra para el servidor, y que te diga la del Echo.

**Hecho cuando** `curl -s -o /dev/null -w '%{http_code}' http://<ip-del-echo>:28931` devuelve un código distinto de
`000`.

## 3. El Echo, para echo-muse

Sigue [echo.md](echo.md), apartado 1. Lo haces tú por `adb`, con tu cuenta:

1. `adb connect <ip-del-echo>:5555`. Si no conecta, el `adb` por Wi-Fi está apagado: pídele que conecte el Echo por
   USB al PC del desbloqueo (los cables siguen soldados) y que ponga `ADB_WIFI=1` en el archivo del punto 2 desde
   allí. Si sale `unauthorized`, prueba `adb kill-server` y vuelve a conectar; si sigue, para y pide ayuda en las
   incidencias del repositorio.
2. Deja `/data/local/hassmic/hassmic.conf` con `PROTO=wyoming`, `ARGS="-w remote -D"` y `ADB_WIFI=1`, sin tocar
   otras líneas, y reinicia hassmic con el comando de echo.md.

Después, su tarea: abrir `http://<ip-del-echo>:28931`, entrar pulsando el botón de acción del Echo (el del punto) y
aplicar los ajustes del apartado 2 de echo.md. Dale la lista en su idioma.

**Hecho cuando** `adb -s <ip-del-echo>:5555 shell echo ok` responde `ok` y `hassmic.conf` tiene los tres valores.

## 4. Muse en el servidor

Muse corre en una cuenta propia, sin contraseña ni sudo: podrá hacer en el servidor lo mismo que esa cuenta, y el
cortafuegos del puente le impide llegar al Echo.

1. **Tú:** crea la cuenta y descarga el SDK:
   ```sh
   sudo useradd --system --create-home --shell /usr/sbin/nologin muse
   git clone https://github.com/meta/muse-gadget-sdk /tmp/muse-gadget-sdk
   ```
2. **Su tarea:** crear un token en [gadgets.muse.ai](https://gadgets.muse.ai/settings/sdk-tokens) (Account › SDK
   tokens) y aceptar sus [condiciones](https://gadgets.muse.ai/sdk-terms): uso personal y no comercial.
3. **Su tarea, en su terminal:** instalar el SDK para la cuenta `muse`. El instalador pide el token sin mostrarlo y
   después el emparejamiento:
   ```sh
   bash /tmp/muse-gadget-sdk/linux/install.sh --run-as muse
   ```
   Cuando lo pida, en la app de Muse: Ajustes › Dispositivos › Modo desarrollador › **Permitir dispositivos de la
   comunidad** y **Añadir dispositivo**. Aparece como `MuseGadgetXXXXXX`.
4. **Tú:** compila su palabra de activación dentro de echo-muse:
   ```sh
   bash /tmp/muse-gadget-sdk/linux/wakeword/build.sh --out <echo-muse>/build/wakeword
   ```

**Hecho cuando** la línea `paired:` de `sudo musegadget info` dice `yes`, `systemctl is-active musegadget` dice `active` y existe
`<echo-muse>/build/wakeword/libmuse_wakeword.so`.

## 5. El puente

Desde la carpeta de echo-muse:

```sh
sudo ./install.sh
```

En `/etc/echo-muse/echo-muse.conf` cambia solo estas líneas, con `sudo sed -i 's|^CLAVE=.*|CLAVE=valor|'`:

- `ECHO_HOST`: la IP del Echo.
- `ADB_HOME`: tu home (`echo $HOME`), la cuenta cuya clave `adb` autorizó el Echo en el paso 3.
- `QUIET_HOURS`: pregúntale a qué horas no quiere avisos; por defecto, `23:00-08:00`.

`MUSE_VM_ID` se queda vacío: el puente llama al único Muse de la cuenta. Si tiene varios, el registro lo dice y
nombra sus identificadores.

```sh
sudo systemctl restart echo-muse-guard echo-muse musegadget
```

**Hecho cuando** `journalctl -u echo-muse -n 50` tiene `connected to the Echo at`, `Echo ports … open only to` y
`Muse transport ready`, sin `Muse not ready`; y `sudo nft list table inet echo_muse` muestra las reglas de la
cuenta `muse`.

## 6. Enseñar a Muse

Sigue [muse.md](muse.md). Antes, ajusta el texto a lo que tiene: sus horas de silencio, y quita lo que no vaya a
usar, como la música o la domótica. Luego mándalo con el comando `send-user-msg` de muse.md.

**Hecho cuando** Muse contesta con una confirmación.

## 7. La primera prueba

Pídele que diga «Hey Muse, ¿qué hora es?» mientras miras `journalctl -u echo-muse -f`.

**Hecho cuando** el registro muestra `wake word heard` y `Muse working`, y ella confirma que ha oído la respuesta.
Luego, «Hey Muse, pon un temporizador de un minuto» y, cuando suene, «Hey Muse, para».

## 8. El panel

El panel queda en `http://<ip-del-servidor>:8780`. **Su tarea, en su terminal:** ver la contraseña con
`sudo cat /var/lib/echo-muse/panel-password` y entrar.

**Hecho cuando** ella ha entrado en el panel.

## 9. Opcionales

Pregúntale cuáles quiere:

- **Domótica de Alexa** ([casa.md](casa.md)). Necesita la verificación en dos pasos de Amazon con una app de
  autenticación. **Su tarea:** iniciar sesión en el panel (Estado › Amazon) o, en su terminal,
  `sudo echo-muse-alexa-login`. **Hecho cuando** `sudo altavoz casa lista` muestra sus aparatos.
- **Spotify, Apple Music, Deezer o YouTube Music en el Echo** ([musica.md](musica.md)). Necesita Docker: pídele
  permiso e instálalo con `sudo apt-get install -y docker.io docker-compose-v2`. **Tú:** el paso 1 de musica.md.
  **Su tarea, nada más arrancar** (Music Assistant solo deja crear la cuenta los primeros 15 minutos): la cuenta y
  los servicios desde el panel, y el ajuste del Echo del paso 4 de musica.md. **Hecho cuando**
  `sudo altavoz musica "<algo que le guste>"` suena en el Echo.
- **Música del móvil por Bluetooth:** que diga «Hey Muse, activa el Bluetooth» y empareje el móvil
  ([echo.md](echo.md#bluetooth)). **Hecho cuando** suena una canción del móvil en el Echo.

## 10. Al terminar

Borra `/tmp/muse-gadget-sdk`, los guiones `/tmp/echo-muse-paso*.sh` y `~/.echo-muse-instalacion`. Dale un resumen
corto:

- qué ha quedado instalado y lo que no haya salido, con el motivo;
- el panel, `http://<ip-del-servidor>:8780`;
- cómo ver lo que hace, `journalctl -u echo-muse -f`, y cómo actualizar, `git pull && sudo ./install.sh` en
  `<echo-muse>`.
