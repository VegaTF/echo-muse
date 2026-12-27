# Varios Echos

Cada Echo es un aparato propio para Muse: se vincula aparte y Muse lo ve como otro dispositivo ("Echo del salón").
Todos comparten el servidor, el inicio de sesión de Amazon y los modelos de la palabra de activación. Cada uno tiene
sus alarmas, sus avisos y su volumen.

> Sin probar con dos Echos reales todavía: el primero funciona igual que siempre, y el resto usa las mismas piezas
> con otro nombre.

## Añadir uno

1. Prepara el Echo como el primero ([guía](guia.md), pasos de desbloqueo y ajustes).
2. En el servidor, con un nombre corto en minúsculas:

   ```sh
   sudo ./install.sh --echo salon
   ```

3. Rellena `ECHO_HOST` en `/etc/echo-muse/salon.conf` (y `MUSE_VM_ID` igual que en el primero, si lo pusiste).
4. Vincúlalo con Muse como un aparato nuevo (el instalador te da el comando exacto).
5. `sudo systemctl restart musegadget@salon echo-muse@salon echo-muse-guard`

## Cómo se reparte

| | Primer Echo | Echo `salon` |
|---|---|---|
| Configuración | `/etc/echo-muse/echo-muse.conf` | `/etc/echo-muse/salon.conf` |
| Servicios | `musegadget`, `echo-muse` | `musegadget@salon`, `echo-muse@salon` |
| Cuenta de Muse | `muse` | `muse-salon` |
| Estado | `/var/lib/echo-muse` | `/var/lib/echo-muse/salon` |

`altavoz` va solo al Echo correcto: Muse ejecuta sus comandos con la cuenta de ese Echo. Tú, desde la terminal,
eliges con `altavoz --echo salon lista` (sin `--echo`, el primero).
