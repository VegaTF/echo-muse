# Cambios

## Sin publicar

- "Enciende la bombilla", "apaga el techo": dicho así, suelto, el altavoz lo hace por sí mismo con los nombres de
  tus aparatos en Alexa, al momento y sin depender de que Muse entienda el nombre. Si el aparato no responde, lo
  dice. Lo demás ("enciende la bombilla mañana", colores, brillo) sigue siendo de Muse.
- Una llamada con "oye mius" ya no se corta sola: 1 de cada 10 veces el detector de "Hey Muse" saltaba con el
  audio del principio de la llamada en cuanto Muse empezaba a hablar, y su respuesta se perdía.
- "¿Cuánto le queda al temporizador de la pasta?" ya no cuelga la llamada: el altavoz oía "basta" justo cuando
  Muse empezaba a responder y lo tomaba por "para".
- El modo conversación solo se abre con su frase ("vamos a hablar"): "borra todas las alarmas" lo abría y Muse
  acababa contestando al ruido de la habitación.
- Tras una respuesta sin pregunta la llamada se cierra aunque haya voces en la habitación: la tele o alguien
  hablando la mantenían abierta y Muse les contestaba ("¿qué ibas a decir?").
- "Hey Muse" se puede quitar desde el panel y dejar solo "oye mius": en una casa con tele, "Hey Muse" causaba casi
  todas las activaciones falsas (13 de cada 16 desde el 27/12), y "oye mius" con su verificador apenas ninguna.
- Encender o apagar un aparato desenchufado ya no responde "Vale": Alexa a veces acepta la orden sin decir nada, así
  que el altavoz mira además si Alexa lo da por alcanzable.

## 0.2.0 (27/12/2026)

- Instalación con un asistente de terminal: un mensaje y el asistente monta todo, parándose solo en lo que necesita
  tus manos o tus cuentas ([docs/instalar-con-asistente.md](docs/instalar-con-asistente.md)).
- `MUSE_VM_ID` ya no hace falta si tu cuenta tiene un solo Muse; con varios, el registro dice cuáles hay. La guía
  manual pedía un comando del SDK que no existe (`musegadget vms`).
- Muse se instala en una cuenta propia sin sudo, también en la guía manual.
- Panel rediseñado: una página por sección, con versión para el móvil, y el logo de echo-muse.
- Casa en el panel: los aparatos y rutinas de Alexa en cuadros; tocar uno lo enciende o cambia brillo, color o
  temperatura.
- Música: Music Assistant junto al puente (Docker), con su cuenta y el alta de Spotify, Apple Music y demás desde
  el panel. Entra en la copia diaria.
- Las órdenes del altavoz ("para", "está") solo cuentan dichas sueltas, entre pausas: ya no cortan una frase.
- Las alarmas del panel dicen en español cuándo suenan ("hoy 14:00"); el instalador avisa si el servidor está en
  hora UTC.
- El anillo ámbar respira de forma continua, sin saltos.
- Muse habla como Alexa en el altavoz: tras una acción, un «Vale» del propio altavoz; lo que anuncia antes de
  hacer algo («voy a mirar el tiempo») no se oye; si algo falla, una frase con el motivo.
- Música por voz con Music Assistant: «pon Pablo Alborán» suena en el Echo, y «para», «siguiente» o «continúa»
  la controlan.
- La voz del altavoz es la de Muse, también en recordatorios y temporizadores; los recordatorios se dicen una vez.
- La propia voz de Muse ya no corta ni cierra la llamada («…para ti», «no tienes nada»), ni Muse se responde a sí
  misma; «más» o «todo» sueltos tampoco la cierran.
- Tras el «Vale» de una acción, la llamada se cierra al momento, sin esperar a que Muse termine.
- Lo que hablas con el altavoz va a un chat propio de Muse, aparte del principal.
- Tras el «Vale», Muse termina en silencio y ya no manda su respuesta al móvil como notificación.
- Peticiones que acaban en una palabra de orden («pon un temporizador… para el té») van a Muse y no cortan la
  llamada; con una tele de fondo las órdenes siguen funcionando.
- «Sube el volumen» funciona siempre, también cuando el reconocedor duda del «el».
- «Baja la persiana» o «sube a la terraza» van a Muse; antes cambiaban el volumen.
- Tras una orden del altavoz («baja», «para», «gracias») Muse ya no manda su respuesta al móvil, ni se oye, ni
  vuelve a subir el volumen si también lo ha hecho él.
- «Para» pausa la música aunque Muse ya esté preparando su respuesta.
- Lo que Muse anuncia antes de actuar («voy a activar el temporizador…») no se oye ni a medias.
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
