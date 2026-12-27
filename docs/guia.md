# Montaje de principio a fin

Todo lo que hay que hacer para pasar de un Echo Dot 4 de fábrica a un altavoz con Muse. Cada paso enlaza a la guía
que manda en esa parte; esta página dice el orden, lo que te vas a encontrar y cómo comprobar que vas bien.

**Nivel.** Hace falta soldar tres cables finos a unos puntos de prueba dentro del Echo y manejarse con la terminal de
Linux. Si nunca has soldado, practica antes en una placa vieja.

**Tiempo.** Una tarde: 1–2 h el Echo (abrir, soldar, desbloquear), 30 min el servidor y 15 min Muse.

**Riesgo.** Desbloquear el Echo usa un fallo de su software, anula la garantía y puede dejarlo inservible. El
desbloqueo del Dot 4 es reciente y se ha probado en pocas unidades.

## 1. Lo que necesitas

| Qué | Para qué |
|---|---|
| Echo Dot 4 (modelo B7W64E, el de la base con anillo de luz) **sin actualizar** | El altavoz. No lo configures con la app de Alexa ni lo conectes al Wi-Fi: una actualización puede cerrar el fallo que permite desbloquearlo. |
| Soldador de punta fina, flux, cable fino (26–30 AWG), un cable USB que puedas cortar, destornillador y espátula de plástico | Sacar el USB que el Echo lleva escondido en unos puntos de prueba. |
| Un PC con Linux instalado (no máquina virtual ni WSL; un USB en vivo vale) | Desbloquear el Echo. Solo se usa una vez. |
| Un equipo Linux siempre encendido, con Bluetooth LE | El servidor del puente. Puede ser el mismo PC. Probado en Ubuntu 26.04 x86_64; la Raspberry Pi 4/5 no está probada. |
| La app de Muse en el móvil y un token del SDK | Emparejar el servidor con tu cuenta de Muse. |
| Opcional: cuenta de Amazon con app de autenticación | La domótica que ya tengas en Alexa. |

## 2. Desbloquear el Echo

Lo hace [echo-dot-assist](https://github.com/Gamer92000/echo-dot-assist), no este proyecto. Sigue su página del
[Echo Dot 4](https://github.com/Gamer92000/echo-dot-assist/blob/main/devices/brownie/README.md) al pie de la letra.
En resumen:

1. **Abrir.** Los tornillos están bajo la goma de la base.
2. **Soldar** masa, D− y D+ del USB a sus puntos de prueba. Antes, tapa con cinta el punto que lleva 12 V; nunca
   conectes los 5 V del USB. El Echo sigue alimentado con su cargador.
3. **Desbloquear e instalar** con gamer-firebreak desde el PC con Linux. Guarda la clave que genera
   (`secrets/update.key`) y deja los cables soldados: son la única vuelta atrás si algo se rompe.
4. **Conectarlo a tu Wi-Fi** como explica su guía.

Su guía da por hecho Home Assistant. echo-muse no lo usa: en el paso 5 el Echo pasa a hablar con el puente.

**Vas bien si** el Echo arranca con el anillo encendido y su página de ajustes abre en `http://<ip-del-echo>:28931`.

## 3. Preparar el servidor

1. Linux actualizado, en la misma red que el Echo y siempre encendido.
2. Reserva en el router una IP fija para el Echo (y mejor también para el servidor).
3. Herramientas: `sudo apt install adb curl git ffmpeg` y [`uv`](https://docs.astral.sh/uv/). `ffmpeg` es para que
   las frases del propio altavoz suenen con la voz de Muse; sin él, usa una voz local.
4. La zona horaria de tu casa, no UTC (muchos servidores vienen así): `sudo timedatectl set-timezone Europe/Madrid`.
   Alarmas, recordatorios y horas de silencio siguen el reloj del servidor, y Muse lee el mismo.

## 4. Muse en el servidor

Con el [Muse Gadget SDK](https://github.com/meta/muse-gadget-sdk/tree/main/linux), el kit oficial de Meta para
conectar un equipo Linux a Muse:

1. Crea un token en [gadgets.muse.ai](https://gadgets.muse.ai/settings/sdk-tokens) (Account › SDK tokens) y lee sus
   [condiciones](https://gadgets.muse.ai/sdk-terms): uso personal y no comercial, el token es tuyo y no se comparte.
2. Crea una cuenta propia para Muse, sin contraseña ni sudo: Muse podrá hacer en el servidor lo mismo que ella.
   `sudo useradd --system --create-home --shell /usr/sbin/nologin muse`. Instala el SDK con su instalador para esa
   cuenta (`bash install.sh --run-as muse`): te pide el token sin mostrarlo. Queda en `/opt/musegadget`.
3. En la app de Muse: Ajustes › Dispositivos › Modo desarrollador › **Permitir dispositivos de la comunidad**, y
   luego **Añadir dispositivo**. Aparece como `MuseGadgetXXXXXX`.
4. Compila su palabra de activación ("Hey Muse") dentro del repositorio de echo-muse, una vez clonado (paso 5):
   `linux/wakeword/build.sh --out <echo-muse>/build/wakeword`.

**Vas bien si** la línea `paired:` de `sudo musegadget info` dice `yes`.

## 5. Ajustar el Echo para echo-muse

Sigue [docs/echo.md](echo.md): Wyoming en lugar de Home Assistant, palabra de activación en el servidor, micrófono
abierto mientras habla, `adb` por Wi-Fi y los ajustes de luz y botones.

**Vas bien si** desde el servidor funciona `adb connect <ip-del-echo>:5555` y `adb shell echo ok` responde `ok`.

## 6. Instalar el puente

```sh
git clone https://github.com/VegaTF/echo-muse && cd echo-muse
sudo ./install.sh
sudoedit /etc/echo-muse/echo-muse.conf      # ECHO_HOST
sudo systemctl restart echo-muse-guard echo-muse musegadget
```

Lo que hace el instalador está en el [README](../README.md#instalación-completa-a-mano), en «Qué hace el instalador».

**Vas bien si** `journalctl -u echo-muse -f` dice que el Echo está conectado y, al decir "Hey Muse", el anillo se
enciende y Muse contesta.

El panel queda en `http://<servidor>:8780`. Su contraseña es la de `PANEL_PASSWORD` si la pusiste en la
configuración; si no, la da `sudo cat /var/lib/echo-muse/panel-password`.

## 7. Enseñar a Muse

Mándale el mensaje de [docs/muse.md](muse.md) para que sepa que habla desde un altavoz: respuestas cortas, sin
narrar las acciones y con la orden `altavoz` para temporizadores, alarmas y volumen.

## 8. Opcional

- **Domótica de Alexa:** [docs/casa.md](casa.md).
- **Spotify, Apple Music o Deezer en el Echo:** [docs/musica.md](musica.md).
- **Música del móvil:** "Hey Muse, activa el Bluetooth" y empareja el móvil ([docs/echo.md](echo.md#bluetooth)).

## Si algo falla

| Síntoma | Mira |
|---|---|
| No hace caso a "Hey Muse" | `journalctl -u echo-muse -f` mientras lo dices; sube `WAKE_SENSITIVITY` a `high`. |
| El registro dice que no encuentra el Echo | La IP en `ECHO_HOST`, y que el Echo tenga `PROTO=wyoming` ([docs/echo.md](echo.md)). |
| Se activa pero Muse no contesta | `journalctl -u echo-muse`: si tu cuenta tiene varios Muse, dice qué poner en `MUSE_VM_ID`. Y `sudo musegadget info` y el servicio `musegadget`. |
| Muse anuncia lo que va a hacer o se enrolla | Vuelve a mandarle el mensaje de [docs/muse.md](muse.md). |
| «Pon…» no suena en el Echo | Que el Echo salga entre los altavoces de Music Assistant ([docs/musica.md](musica.md)). |
| Volumen, botones o Bluetooth no responden | `adb connect <ip-del-echo>:5555` desde el servidor y `ADB_HOME` en la configuración. |
| Quieres volver a Alexa | La guía de echo-dot-assist explica cómo deshacerlo. |
