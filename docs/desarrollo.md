# Desarrollo

## Pruebas

```sh
python3 -m unittest discover tests                    # pruebas unitarias (también en GitHub en cada cambio)
/opt/musegadget/venv/bin/python -m scenarios.run      # llamadas completas contra un Echo y un Muse simulados
```

Cada comportamiento que se nota al usarlo tiene un escenario en `scenarios/run.py`; la lógica pura, una prueba
unitaria en `tests/`. Los escenarios necesitan una voz de [Piper](https://github.com/rhasspy/wyoming-piper) en
`127.0.0.1:10200` y tardan unos seis minutos.

## Probar en el Echo real

Con el puente en marcha, crear `/run/echo-muse/wake` equivale a decir la palabra de activación, y
`/run/echo-muse/inject.pcm` (PCM a 16 kHz) sustituye al micrófono justo después: una petición de prueba sin hablar.
Para ver lo que dice Muse en el registro, `LOG_LEVEL=DEBUG` en `/etc/echo-muse/echo-muse.conf` (guarda el texto de
las respuestas: quítalo al terminar).

Para actualizar el puente sin cortar una llamada en curso: `sudo deploy/restart-when-idle.sh`.

## Activaciones falsas

Con `SAVE_FALSE_WAKES=1`, los 2,5 s alrededor de cada activación falsa se guardan en el servidor para entrenar mejor
la palabra de activación. Desactivado por defecto.

## Pendiente

- «Oye mius» sin «Hey Muse», cuando el modelo reentrenado con el uso aguante solo. El entrenamiento del modelo base
  se publicará entonces.
- Modos por instancia de algunos aparatos (velocidad del ventilador del aire) desde Alexa.
