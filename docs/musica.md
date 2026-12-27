# Música

## Desde el móvil (incluido)

El Echo es un altavoz Bluetooth: empareja el móvil desde el panel (**Emparejar un móvil**) o diciendo «empareja el
Bluetooth». Luego, por voz: «para», «sigue», «siguiente», «anterior», «sube el volumen».

## Spotify, Apple Music, Deezer o YouTube Music en el Echo (opcional)

El Echo ya no es un altavoz de Alexa, así que las cuentas de música de la app de Alexa no llegan a él. Lo que sí sabe
es sonar desde [Music Assistant](https://www.music-assistant.io/), un servidor de música libre que conecta esos
servicios (y tu propia música) y la manda a los altavoces de casa. Se instala junto al puente y se maneja desde el
panel.

1. Instálalo (Docker, versión fijada en el archivo):

   ```bash
   sudo docker compose -f deploy/music-assistant/compose.yml up -d
   sudo chmod 700 /var/lib/music-assistant   # guarda las cuentas de música
   ```

2. En el panel, **Música › Crear cuenta**: elige usuario y contraseña de Music Assistant. El panel la crea, se queda
   solo con un token (`STATE_DIR/music-assistant.token`, 0600) y apunta Music Assistant a la dirección por la que
   entras al panel. Music Assistant solo deja crear la cuenta en los 15 minutos siguientes a arrancar: si se pasa,
   `sudo docker restart music-assistant` y otra vez. Créala nada más instalarlo: mientras no tenga cuenta, en esos
   15 minutos cualquiera de tu red podría crearla y quedarse de administrador. Si ya la tenías, el panel entra con
   ella.
3. **Conectar Spotify / Apple Music / …**: el panel sigue los pasos de Music Assistant; el inicio de sesión se abre en
   una ventana del propio servicio y vuelve solo. Spotify pide Premium; Apple Music, suscripción, y su integración
   es no oficial (el token caduca y hay que reconectar de vez en cuando).
4. En la página de ajustes del Echo (`http://<ip del Echo>:28931`): **Music & Bluetooth › Music Assistant ›
   Music Assistant without pairing**. Sin Home Assistant no hay emparejamiento seguro: con esto, cualquier Music
   Assistant de tu red puede sonar en el Echo, y en una red de casa es lo normal.
5. Si el Echo no aparece entre sus altavoces en unos segundos (aquí no apareció solo), en su proveedor **Sendspin ›
   Manual IP addresses for discovery** pon `<ip del Echo>:28928`. El resto de ajustes, en **Abrir Music Assistant**
   desde el panel (puerto 8095).

Luego, por voz: «pon Pablo Alborán», «pon Solamente tú», «pon la lista relax». Muse usa `altavoz musica`, que busca
en todos los servicios conectados y lo pone en este Echo; «para», «sigue», «siguiente» y «anterior» los hace el
altavoz solo. Con varios Echos en Music Assistant, `MUSIC_PLAYER` dice cuál es el de cada puente.

Cuando hables, el Echo baja la música (**Sound › Speaker › Music ducking**, 16 dB por defecto) y la sube al terminar.

La copia diaria (`deploy/backup.sh`) guarda `settings.json` de Music Assistant, con las cuentas conectadas cifradas.
Para recuperarlo: `sudo docker stop music-assistant`, copia el archivo a `/var/lib/music-assistant/` y
`sudo docker start music-assistant`.

Probado en esta instalación: la cuenta, el alta de Apple Music desde el panel y `altavoz musica` sonando en un Echo
Dot 4 con Music Assistant 2.11.2. Sin probar: Spotify de principio a fin.
