# Cambios

## 0.2.0 (27/12/2026)

- Panel rediseñado: una página por sección, con versión para el móvil, y el logo de echo-muse.
- Casa en el panel: los aparatos y rutinas de Alexa en cuadros; tocar uno lo enciende o cambia brillo, color o
  temperatura.
- Música: Music Assistant junto al puente (Docker), con su cuenta y el alta de Spotify, Apple Music y demás desde
  el panel. Entra en la copia diaria.
- Las órdenes del altavoz ("para", "está") solo cuentan dichas sueltas, entre pausas: ya no cortan una frase.
- Las alarmas del panel dicen en español cuándo suenan ("hoy 14:00"); el instalador avisa si el servidor está en
  hora UTC.
- El anillo ámbar respira de forma continua, sin saltos.
- README con lo que está probado y lo que no.

## 0.1.0 (27/12/2026)

Primera versión publicada.

- Llamadas de voz con Muse desde un Echo Dot 4: palabra de activación, cierre solo, modo charla, interrupción y
  anillo sincronizado con lo que suena.
- Órdenes del propio altavoz sin pasar por Muse: volumen, parar, posponer, música del móvil.
- Temporizadores, alarmas repetidas, recordatorios hablados y avisos para la próxima llamada, con el anillo en ámbar
  mientras esperan.
- Domótica de la cuenta de Alexa sin un Echo con Alexa: lo que sabe hacer cada aparato se lee de Alexa, rutinas, y
  órdenes programadas ("apaga el aire en una hora").
- Panel web de estado y ajustes, con inicio de sesión en Amazon.
- Palabra de activación propia opcional que se entrena con el uso.
- Varios Echos en un mismo servidor.
- Seguridad: los puertos del Echo solo abiertos al servidor, la cuenta de Muse aislada del Echo y el servicio
  encerrado con systemd.
