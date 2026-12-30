# Panel

Para ver cómo está todo y cambiar los ajustes sin terminal, desde el ordenador o el móvil: `http://<servidor>:8780`.
Cada sección es su propia página (`#casa`, `#musica`…), así que el botón atrás y los enlaces guardados funcionan.

- **Estado**: si el Echo, Muse y la sesión de Amazon funcionan, qué hacer si no, los avisos que te dirá en la
  próxima llamada y **Reiniciar el puente**.
- **Agenda**: alarmas, recordatorios y acciones programadas, con un botón para quitar cada una.
- **Casa**: los aparatos y rutinas de tu app de Alexa; toca uno para encenderlo, cambiar brillo, color o temperatura.
- **Palabra de activación**: «Hey Muse», «oye mius», el verificador de voz y la sensibilidad. «Hey Muse» se quita
  solo con «oye mius» activo: se despierta con la tele más a menudo. **Reentrenar con lo grabado** usa
  las llamadas que el altavoz ha ido guardando (unos dos minutos, en segundo plano).
- **Ajustes**: horas de silencio, esperas, móviles de casa.
- **Música**: la cuenta de Music Assistant y los servicios conectados a él ([música](musica.md)).
- **Amazon**: inicia sesión con correo, contraseña y código, sin terminal.

Guardar reinicia el puente en cuanto el altavoz está libre: nunca corta una llamada ni una alarma.

## Contraseña

La primera vez se crea sola: `sudo cat /var/lib/echo-muse/panel-password`. Para elegir otra, `PANEL_PASSWORD=` en
`/etc/echo-muse/echo-muse.conf` (cambiarla cierra las sesiones abiertas). Cinco fallos seguidos desde una dirección
la hacen esperar cinco minutos.

## Seguridad

El panel va por HTTP sin cifrar, como los de Pi-hole o Home Assistant en casa. Ábrelo desde tu red o por una VPN como
Tailscale, nunca abierto a Internet. Con un cortafuegos como ufw, ábrelo solo a tu red:
`sudo ufw allow from 192.168.1.0/24 to any port 8780`. `PANEL_PORT=0` lo apaga.
