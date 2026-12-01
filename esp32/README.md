# Panel de operador (ESP32, MicroPython)

Botón de inicio/reanudar, luz de tres colores, zumbador y sensor de vibración
MPU-6050. Habla MQTT con la Pi (contrato en la especificación, §5.5). El panel
**nunca** manda nada a la fresadora: sólo publica en `R/panel/*`; el servicio
`control` decide.

`R = ibero/iot/alumno08/fresadora`

| Archivo | Para qué |
|---|---|
| `panel_logic.py` | Lógica pura (antirrebote, patrones de luz, ventana de vibración, melodías, cola del botón). Corre igual en CPython y MicroPython. |
| `main.py` | Firmware: Wi-Fi, MQTT (`umqtt.simple`), pines, watchdog. |
| `boot.py` | Arranque mínimo (consola limpia). |
| `secrets.example.py` | Plantilla de `secrets.py` (que **no** va a git). |
| `deploy.sh` | Copia todo a la placa con `mpremote` y la reinicia. |
| `panel_sim.py` | Simulador del panel en la PC (paho-mqtt), para probar sin hardware. |
| `test_panel_logic.py`, `test_main_host.py` | Pruebas (CPython). |

## Cableado

ESP32 DevKit (ESP32-WROOM, 30 o 38 pines). No se usa ningún pin de arranque
(0, 2, 5, 12, 15).

| Elemento | GPIO | Conexión |
|---|:-:|---|
| Botón inicio/reanudar | 26 | GPIO26 — botón — GND (pull-up interno, activo en bajo) |
| LED verde | 16 | GPIO16 — 330 Ω — ánodo LED, cátodo a GND |
| LED ámbar | 17 | GPIO17 — 330 Ω — ánodo LED, cátodo a GND |
| LED rojo | 18 | GPIO18 — 330 Ω — ánodo LED, cátodo a GND |
| Zumbador pasivo | 19 | GPIO19 (PWM) — 1 kΩ — base NPN (2N2222/BC547); emisor a GND; zumbador entre 3V3 y colector |
| MPU-6050 SDA | 21 | GY-521 SDA |
| MPU-6050 SCL | 22 | GY-521 SCL |
| MPU-6050 alimentación | — | VCC a 3V3, GND a GND, AD0 a GND o al aire (dirección `0x68`) |

```
                      ESP32 DevKit
                   +----------------+
   3V3 ------------| 3V3        GND |------------ GND (común)
                   |                |
   GND --[BOTON]---| GPIO26         |
                   |                |
                   | GPIO16 |--[330]--(LED verde)--|>|-- GND
                   | GPIO17 |--[330]--(LED ambar)--|>|-- GND
                   | GPIO18 |--[330]--(LED rojo )--|>|-- GND
                   |                |
                   | GPIO19 |--[1k]--B  NPN (2N2222 / BC547)
                   |                |     E --- GND
                   |                |     C --- (-) ZUMBADOR (+) --- 3V3
                   |                |
                   | GPIO21 (SDA) |-------- SDA  +-----------+
                   | GPIO22 (SCL) |-------- SCL  | MPU-6050  |
                   |            3V3 |------- VCC  |  GY-521   |
                   |            GND |------- GND  +-----------+
                   +----------------+
```

El GY-521 ya trae resistencias pull-up en SDA/SCL. El firmware funciona sin
nada conectado: si no hay MPU-6050 no publica `vibracion`, informa
`"mpu": false` en el latido y lo vuelve a buscar cada 5 s (se puede conectar en
caliente).

## Instalación

Herramientas en la PC: `pip install esptool mpremote` (en este proyecto están en
`~/fresadora-venv/bin/`).

1. **MicroPython** (una sola vez). Probado con `ESP32_GENERIC` v1.29.0 en un
   ESP32-D0WD-V3. Descargar el `.bin` de
   <https://micropython.org/download/ESP32_GENERIC/> y:

   ```bash
   esptool --port /dev/ttyUSB0 erase-flash
   esptool --port /dev/ttyUSB0 --baud 460800 write-flash 0x1000 ESP32_GENERIC-20260824-v1.29.0.bin
   ```

2. **Credenciales.** `cp secrets.example.py secrets.py` y poner los valores
   reales (red Wi-Fi de la Pi, usuario MQTT `panel` y su contraseña,
   `MQTT_PANEL_PASS` en `/etc/fresadora/credenciales.env` de la Pi).
   `secrets.py` está en `.gitignore`.

3. **Copiar el firmware y reiniciar:**

   ```bash
   ./deploy.sh              # o: ./deploy.sh /dev/ttyUSB1
   ```

   Desde entonces el panel arranca solo al recibir alimentación.

Consola serie: `mpremote connect /dev/ttyUSB0`. Con Ctrl-C el panel se detiene
(apaga luces y corta MQTT, así que el broker publica `desconectado`) y queda el
REPL; el watchdog lo reinicia solo a los 5 minutos, o al momento con Ctrl-D.

## Verificación con mosquitto

En la Pi (o cualquier equipo de la red), con el usuario `control`:

```bash
R=ibero/iot/alumno08/fresadora
mosquitto_sub -h 192.168.100.113 -u control -P "$MQTT_CONTROL_PASS" -t "$R/panel/#" -v
```

Qué debe verse:

- `…/panel/estado en_linea` (retenido) al conectar.
- `…/panel/latido {"v":1,"seq":N,"uptime_ms":…,"mpu":true|false}` cada segundo.
- `…/panel/vibracion {"v":1,"seq":N,"rms_g":…,"pico_g":…}` cada segundo si hay
  MPU-6050; los valores suben al golpear el sensor.
- Al desenchufar el ESP32: `…/panel/estado desconectado` en unos 15 s
  (keepalive de 10 s × 1.5).

Mandar una orden al panel (cada orden lleva un `id` distinto; el panel descarta
los `id` repetidos):

```bash
mosquitto_pub -h 192.168.100.113 -u control -P "$MQTT_CONTROL_PASS" -q 1 \
  -t "$R/panel/cmd" -m '{"v":1,"id":"t1","luz":"ambar","buzzer":"armado","armado_id":"a1"}'
```

Debe encender el ámbar y sonar un pitido corto. Al presionar el botón se
publica `…/panel/boton {"v":1,"id":"b-<nonce>-<n>","armado_id":"a1"}`.

> Cuidado: con `control` en marcha y un trabajo armado, el botón **inicia el
> corte**. Las pruebas de botón se hacen sin trabajo armado o con la fresadora
> apagada.

## Luz y zumbador

| Luz | Significado | Valor de `luz` |
|---|---|---|
| Verde fija | Lista, o pasada terminada | `verde` |
| Ámbar fija | Requiere acción de la persona (p. ej. armado: presionar el botón) | `ambar` |
| Roja fija | Cortando, no abrir | `rojo` |
| Roja intermitente (2 Hz) | Falla o paro | `rojo_parpadeo` |
| Ámbar intermitente (1 Hz) | Sin comunicación con la Pi (sin Wi-Fi o sin broker) | — |
| Destello verde corto cada 2 s | Conectado, pero `control` aún no ha mandado ningún estado desde la (re)conexión | — |
| Apagada | `luz: "apagado"`, o panel detenido / sin alimentación | `apagado` |

Al perder el broker el panel olvida el último color: pasa a ámbar intermitente
y, al reconectar, espera a que `control` le diga qué mostrar (nunca repone un
color viejo).

| Zumbador (`buzzer`) | Sonido | Cuándo |
|---|---|---|
| `armado` | 2000 Hz, 100 ms | Trabajo armado, esperando el botón |
| `fin` | 1500 Hz 150 ms + 2000 Hz 150 ms | Pasada terminada |
| `pausa` | 800 Hz, 400 ms | Pausa |

## Comportamiento

- **Botón:** antirrebote de 30 ms. Cada pulsación se publica con QoS 1 y un
  `id` único `b-<nonce>-<n>` (el *nonce* es aleatorio en cada arranque, así los
  `id` no se repiten tras un reinicio) y con el último `armado_id` recibido por
  `panel/cmd` (`null` si no hay). Se reenvía con el mismo `id` hasta que el
  broker la confirma. Si el broker se cae un momento, la pulsación se conserva
  y sale al reconectar **sólo** si tiene menos de 5 s y el `armado_id` sigue
  siendo el mismo; si no, se descarta. Tras más de 5 s sin broker el panel
  olvida el `armado_id`.
- **Presencia:** `control` debe decidir si el panel está en línea por la edad
  del `latido` (< 3 s), no por el `estado` retenido.
- **Vibración:** aceleración a ~200 Hz (rango ±8 g); cada segundo se publica el
  RMS y el pico de `| |a| − 1 g |` en g. Sólo es informativa.
- **Reconexión:** Wi-Fi y MQTT se reintentan solos (espera de 1 s que se duplica
  hasta 15 s). Si el broker calla 12 s se da por perdido. Tras 10 min sin broker
  el panel se reinicia.
- **Watchdog:** 20 s; si el programa se cuelga, la placa se reinicia.

## Pruebas

Desde la raíz del repositorio:

```bash
python3 -m unittest esp32/test_panel_logic.py   # lógica pura
python3 -m unittest esp32/test_main_host.py     # main.py con hardware simulado
```

## Simulador (sin hardware)

```bash
PANEL_MQTT_PASS='…' python3 esp32/panel_sim.py --host 192.168.100.113
```

Publica `estado` (con LWT), `latido` y una `vibracion` sintética cada segundo, y
atiende `panel/cmd`. Enter = presionar el botón (usa el último `armado_id`),
`v 0.4` = nivel de vibración en g, `q` = salir avisando, Ctrl-C = cortar sin
avisar (el broker publica el LWT). Opciones útiles: `--press S`,
`--auto-press S` (presiona solo S segundos después de cada armado nuevo),
`--duration S`, `--no-mpu`, `--hard-exit`; variables `PANEL_MQTT_HOST`,
`PANEL_MQTT_PORT`, `PANEL_MQTT_USER`, `PANEL_MQTT_PASS`. Requiere
`paho-mqtt` 2.x. No usarlo con el panel real encendido: los dos publicarían
latido.
