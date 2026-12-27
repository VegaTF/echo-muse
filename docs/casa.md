# Domótica con tu cuenta de Alexa

El altavoz controla los aparatos de tu cuenta de Alexa (bombillas, enchufes, interruptores...) con las mismas
llamadas que hace la app de Alexa cuando pulsas un botón. Funciona con todo lo que funcione con Alexa, sin un Echo
conectado a Amazon, sin Home Assistant y sin tocar el Echo de Muse.

## Iniciar sesión (una vez)

Necesitas la verificación en dos pasos de Amazon con una **app de autenticación** (Google Authenticator, Microsoft
Authenticator, 1Password...): los códigos por SMS no sirven aquí. Actívala en amazon.es › Cuenta › Inicio de sesión y
seguridad › Verificación en dos pasos.

Después, en el [panel](panel.md): **Estado › Amazon › Iniciar sesión**. O en la terminal del servidor:
`sudo echo-muse-alexa-login`.

Te pide el email, la contraseña y el código de la app. La contraseña no se guarda: solo la sesión que devuelve
Amazon, en `STATE_DIR/alexa-login.json`, legible solo por root. Para cerrar la sesión, borra ese archivo.

## Uso

Muse lo hace solo cuando se lo pides ("oye Muse, apaga la luz del techo"). A mano:

```sh
altavoz casa lista
altavoz casa enciende Bombilla
altavoz casa apaga "Luz del techo"
altavoz casa brillo Estante 40
altavoz casa color Techo azul
altavoz casa color Bombilla blanco cálido
altavoz casa temperatura aire 23
altavoz casa modo aire frío
altavoz casa rutinas
altavoz casa rutina "Luz ambiente"
```

`casa lista` dice qué sabe hacer cada aparato, tal como lo describe Alexa en ese momento: lo que añadas a la app
aparece solo, de cualquier tipo. Encender, apagar, brillo, color, blanco, temperatura y modo tienen orden propia; el
resto de operaciones que anuncie un aparato (cerrar una cerradura, un interruptor) salen con su nombre de Alexa y se
mandan tal cual: `altavoz casa hacer Puerta lock`.

Las rutinas son las que guardes en la app de Alexa. Como tu Echo ya no es un Echo de Alexa, no las lanza Amazon: el
puente lee sus pasos y da él las órdenes. Hace los de domótica que el aparato admita; los que no son de domótica (el
tiempo, la agenda) se saltan y lo dice. Si una rutina apunta a un aparato que borraste y volviste a añadir, edítala en
la app y vuelve a elegirlo.

Los nombres son los de la app de Alexa, sin importar mayúsculas ni tildes. Si dos aparatos se llaman igual, se manda
a los dos y basta con que uno responda.

## Límites

- Es la API interna de la app de Alexa, no una oficial: si Amazon la cambia, dejará de funcionar hasta adaptarla.
- Encender, apagar, brillo, color (rojo, naranja, amarillo, verde, cian, azul, morado, rosa y tres blancos),
  temperatura (16–30 °C) y modo del aire o termostato (frío, calor, automático, eco). Cada orden llega solo a los
  aparatos que la admiten en Alexa; los demás contestan que no.
