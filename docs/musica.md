# Música

## Desde el móvil (incluido)

El Echo es un altavoz Bluetooth: empareja el móvil desde el panel (**Emparejar un móvil**) o diciendo «empareja el
Bluetooth». Luego, por voz: «para», «sigue», «siguiente», «anterior», «sube el volumen».

## Spotify, Apple Music, Deezer o YouTube Music en el Echo (opcional)

El Echo ya no es un altavoz de Alexa, así que las cuentas de música de la app de Alexa no llegan a él. Lo que sí sabe
es sonar desde [Music Assistant](https://www.music-assistant.io/), un servidor de música libre que conecta esos
servicios (y tu propia música) y la manda a los altavoces de casa.

1. Instala Music Assistant en el mismo servidor ([su guía](https://www.music-assistant.io/installation/), con Docker
   sin Home Assistant) y añade tus servicios de música en su web.
2. En la página de ajustes del Echo (`http://<ip del Echo>:28931`): **Music & Bluetooth › Music Assistant ›
   Music Assistant without pairing**. Sin Home Assistant no hay emparejamiento seguro: con esto, cualquier Music
   Assistant de tu red puede sonar en el Echo, y en una red de casa es lo normal.
3. Music Assistant encuentra el Echo solo. Si está en otra subred, en su proveedor **Sendspin › Manual IP addresses
   for discovery** pon `<ip del Echo>:28928`.

Cuando hables, el Echo baja la música (**Sound › Speaker › Music ducking**, 16 dB por defecto) y la sube al terminar.

Sin probar en esta instalación todavía: la parte del Echo viene de la documentación de echo-dot-assist.
