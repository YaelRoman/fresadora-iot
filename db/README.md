# Base de datos y broker

## MariaDB (`iot08`, tablas `fr_*`)

```bash
sudo mariadb iot08 < db/schema.sql      # idempotente
sudo mariadb iot08 -e "SHOW TABLES LIKE 'fr\_%'"   # 4 tablas
```

| Tabla | Contenido | Quién escribe |
|---|---|---|
| `fr_archivo` | Biblioteca: nombre, `sha256` único, bytes, tiempo estimado, tamaño | Node-RED, al recibir `biblioteca/evento` ok |
| `fr_trabajo` | Un renglón por trabajo. `id` = `trabajo_id` que asigna `fresadora-control` (el diario local manda, no es autoincremental) | Node-RED, desde `trabajo/evento` |
| `fr_evento` | Eventos con `id` UUID (llave primaria): reenviar el diario no duplica (`INSERT IGNORE`) | Node-RED |
| `fr_lectura` | Vibración (RMS y pico en g) | Node-RED, desde `panel/vibracion` |

Node-RED es el único que escribe, con el usuario DML existente `iot08@localhost`.
Si Node-RED o MariaDB están caídos el corte sigue: `fresadora-control` guarda cada evento en
`/var/lib/fresadora/diario/<trabajo_id>.jsonl` y Node-RED lo pide de nuevo al arrancar
(`trabajo/cmd reenviar_diario`).

## Mosquitto: usuarios y ACL

Un usuario por cliente; las contraseñas se eligen en la Pi y nunca van al repositorio.

```bash
sudo mosquitto_passwd /etc/mosquitto/passwd control     # y también: nodered, panel
sudo install -o mosquitto -g mosquitto -m 640 control/deploy/mosquitto/fresadora.acl /etc/mosquitto/fresadora.acl
sudo install -m 644 control/deploy/mosquitto/fresadora.conf /etc/mosquitto/conf.d/fresadora.conf
sudo systemctl restart mosquitto
```

| Usuario | Puede |
|---|---|
| `control` | leer y escribir `ibero/iot/alumno08/fresadora/#` |
| `nodered` | leer todo; escribir sólo `maquina/cmd`, `trabajo/cmd`, `biblioteca/cmd` |
| `panel` | escribir `panel/estado`, `panel/latido`, `panel/boton`, `panel/vibracion`; leer `panel/cmd` |
| `Ordenmoria` | todo (`#`), como antes: al activar un `acl_file` hay que declararlo |

El tablero no puede fingir el botón: `nodered` no tiene permiso de escribir `panel/boton`.
Prueba:

```bash
R=ibero/iot/alumno08/fresadora
mosquitto_sub -u control -P ... -t "$R/#" -v &
mosquitto_pub -u panel -P ... -t $R/trabajo/cmd -m x      # no llega (descartado por la ACL)
mosquitto_pub -u panel -P ... -t $R/panel/latido -m ok    # llega
```

## Servicio

```bash
./control/deploy/deploy.sh            # desde la laptop: copia control/ a la Pi e instala
sudoedit /etc/fresadora/control.env   # MQTT_PASS, PROBE_GPIO; FRESADORA_ARGS=--sim para simular
sudo systemctl restart fresadora-control && journalctl -u fresadora-control -f
```

Comprobación completa contra el simulador (nunca corre contra la fresadora real):

```bash
sudo bash -c 'set -a; . /etc/fresadora/credenciales.env; python3 /opt/fresadora/tools/e2e_check.py'
```
