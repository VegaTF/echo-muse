# La orden `altavoz`

Es lo que usa Muse para manejar el altavoz, y la puedes usar tú desde el servidor si tu cuenta está en el grupo
`muse`.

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
altavoz musica "Pablo Alborán" [--tipo artista|cancion|disco|lista|radio]
altavoz musica para|sigue|siguiente|anterior|quita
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

`altavoz --help` y `altavoz <orden> --help` explican cada una.
