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
| `boot.py` | Arranque mínimo (consola limpia, pin del zumbador en bajo). |
| `secrets.example.py` | Plantilla de `secrets.py` (que **no** va a git). |
| `deploy.sh` | Copia todo a la placa con `mpremote` y la reinicia. |
| `panel_sim.py` | Simulador del panel en la PC (paho-mqtt), para probar sin hardware. |
| `test_panel_logic.py`, `test_main_host.py` | Pruebas (CPython). |
| `PRUEBA-EN-BANCO.md` | Lista de comprobación del hardware, paso a paso, antes de usar el panel. |

## Cableado

ESP32 DevKit con módulo **ESP32-WROOM-32** (30 o 38 pines). No se usa ningún pin
de arranque (0, 2, 5, 12, 15).

> **Antes de cablear, cuatro cosas que no son opcionales:**
>
> 1. **MEDIR la resistencia del zumbador** con el multímetro, entre sus dos
>    patas. Si es **electromagnético y mide menos de ~200 Ω** (típico: 16 a
>    50 Ω), **NO alimentarlo del pin 3V3**: cada pitido tira el regulador, el
>    ESP32 se reinicia por *brownout* y el servidor **desarma el trabajo justo
>    cuando lo arma** (el pitido de armado es el que lo tumba). En ese caso
>    alimentarlo de **5V / VIN**, o dejarlo en 3V3 con **47–100 Ω en serie**;
>    y en los dos casos poner un **1N4148 en paralelo con el zumbador, con el
>    cátodo (la banda) hacia el lado de la alimentación**. Un **disco piezo**
>    (mide megaohms o "abierto") sí puede ir directo a 3V3 y no necesita diodo.
> 2. **10 kΩ de GPIO19 a GND.** Durante el reset y al grabar el firmware el pin
>    queda al aire; sin esa resistencia la base del transistor flota y el
>    zumbador puede sonar o quedarse conduciendo.
> 3. **Botón:** además del pull-up interno, **pull-up externo de 4.7–10 kΩ a
>    3V3** y **100 nF de GPIO26 a GND, pegado a la placa**. El cable del botón
>    va **lejos del husillo y de los motores a pasos**. Una pulsación falsa con
>    un trabajo armado inicia el corte.
> 4. **Leer la lata del módulo: debe decir `ESP32-WROOM-32`.** En los módulos
>    WROVER y PICO los GPIO16 y 17 están ocupados por la memoria interna y no
>    sirven para los LED verde y ámbar.

| Elemento | GPIO | Conexión |
|---|:-:|---|
| Botón inicio/reanudar | 26 | GPIO26 — botón — GND (activo en bajo). **4.7–10 kΩ de GPIO26 a 3V3** y **100 nF de GPIO26 a GND**, junto a la placa |
| LED verde | 16 | GPIO16 — 330 Ω — ánodo LED, cátodo a GND (sólo en WROOM-32) |
| LED ámbar | 17 | GPIO17 — 330 Ω — ánodo LED, cátodo a GND (sólo en WROOM-32) |
| LED rojo | 18 | GPIO18 — 330 Ω — ánodo LED, cátodo a GND |
| Zumbador pasivo | 19 | GPIO19 (PWM) — 1 kΩ — base NPN (2N2222/BC547); **10 kΩ de GPIO19 a GND**; emisor a GND; zumbador entre **V_BZ** y colector |
| Alimentación del zumbador (V_BZ) | — | Piezo: 3V3. Electromagnético < ~200 Ω: **5V/VIN** (o 3V3 con 47–100 Ω en serie) y **1N4148 en paralelo, cátodo a V_BZ** |
| MPU-6050 SDA | 21 | GY-521 SDA |
| MPU-6050 SCL | 22 | GY-521 SCL |
| MPU-6050 alimentación | — | VCC a 3V3, GND a GND, AD0 a GND o al aire (dirección `0x68`) |

```
                      ESP32 DevKit (WROOM-32)
                   +----------------+
   3V3 ------------| 3V3        GND |------------ GND (común)
   5V  ------------| VIN / 5V       |
                   |                |
   3V3 --[4.7-10k]--+               |
   GND --[BOTON]----+--| GPIO26     |    cable del botón lejos del husillo
   GND --[100 nF]---+               |    y de los motores; 100 nF junto a la placa
                   |                |
                   | GPIO16 |--[330]--(LED verde)--|>|-- GND
                   | GPIO17 |--[330]--(LED ambar)--|>|-- GND
                   | GPIO18 |--[330]--(LED rojo )--|>|-- GND
                   |                |
                   | GPIO19 |--+--[1k]--B  NPN (2N2222 / BC547)
                   |           |          E --- GND
                   |         [10k]        C ---+--- (-) ZUMBADOR (+) ---+--- V_BZ
                   |           |               |                        |
                   |          GND              +---- A  1N4148  K ------+
                   |                |
                   |                |   V_BZ = 3V3 si el zumbador es piezo (sin diodo);
                   |                |   V_BZ = 5V/VIN si mide menos de ~200 ohm
                   |                |   (o 3V3 con 47-100 ohm en serie con el zumbador),
                   |                |   siempre con el 1N4148, catodo (banda) a V_BZ.
                   |                |
                   | GPIO21 (SDA) |-------- SDA  +-----------+
                   | GPIO22 (SCL) |-------- SCL  | MPU-6050  |
                   |            3V3 |------- VCC  |  GY-521   |
                   |            GND |------- GND  +-----------+
                   +----------------+
```

Antes de conectar el panel a la fresadora, hacer la prueba en banco de
[`PRUEBA-EN-BANCO.md`](PRUEBA-EN-BANCO.md) (unos 15 minutos).

El GY-521 ya trae resistencias pull-up en SDA/SCL. El firmware funciona sin
nada conectado: si no hay MPU-6050 no publica `vibracion`, informa
`"mpu": false` en el latido y lo vuelve a buscar cada 5 s (se puede conectar en
caliente). El bus I²C va a 100 kHz (cables sueltos cerca de motores).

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

- **Botón:** antirrebote: cuenta como pulsación sólo tras **5 lecturas seguidas
  en bajo que además abarquen 45 ms**; cualquier lectura en alto reinicia la
  cuenta (dos lecturas ruidosas separadas por una pausa del programa no son
  una pulsación). Mantenerlo apretado es una sola pulsación, y lo que el pin
  lea al arrancar se toma como reposo. Cada pulsación se publica al momento con
  QoS 1, un `id` único `b-<nonce>-<n>` (el *nonce* es aleatorio en cada
  arranque, así los `id` no se repiten tras un reinicio) y el último
  `armado_id` recibido por `panel/cmd` (`null` si no hay). Mientras el broker
  no la confirme (PUBACK) se reenvía cada segundo con el mismo `id` y la marca
  DUP, **sólo en la misma conexión** y como mucho 5 s, o hasta que cambie el
  `armado_id`.
- **Pérdida del broker:** en **cada** pérdida o reconexión, por corta que sea,
  el panel **olvida el `armado_id`** y **descarta la pulsación pendiente**;
  las pulsaciones hechas sin broker se descartan en el momento. Así una
  pulsación nunca sale con un `armado_id` aprendido antes de una desconexión.
  `control` vuelve a mandar el estado (luz y `armado_id`) cuando el panel
  publica `en_linea`. (Ya no existe la regla anterior de "se conserva si la
  caída duró menos de 5 s".)
- **Suscripción:** si el broker rechaza la suscripción a `panel/cmd`
  (SUBACK `0x80`) o no la confirma en 3 s, la conexión se da por fallida: se
  cierra, se espera y se reintenta, y la consola dice el motivo. Hasta estar
  suscrito el panel no publica `latido` (no aparenta estar vivo si no puede
  recibir órdenes).
- **Presencia:** `control` debe decidir si el panel está en línea por la edad
  del `latido` (< 3 s), no por el `estado` retenido.
- **Vibración:** aceleración a ~200 Hz (rango ±8 g); cada segundo se publica el
  RMS y el pico de `| |a| − 1 g |` en g. Sólo es informativa. Tras configurar
  el sensor no se muestrea durante 100 ms; las lecturas con los 6 bytes en
  `0x00` o en `0xFF` se descartan (20 seguidas = sensor en falla), y cada
  segundo se relee `PWR_MGMT_1`: si el sensor se reinició (vuelve a estar
  dormido aunque siga respondiendo) se marca `"mpu": false` y se vuelve a
  detectar y configurar a los 5 s. Un `rms_g` constante cercano a 1.0 sería
  un sensor en falla, no vibración; el firmware no lo publica.
- **Zumbador:** PWM al 25 %. Un temporizador corta el tono 50 ms después de su
  duración programada aunque el programa esté detenido en la red; además se
  fuerza a silencio al arrancar, al perder el broker, antes de cada intento de
  conexión y en cualquier salida del programa.
- **Reconexión:** Wi-Fi y MQTT se reintentan solos (espera de 1 s que se duplica
  hasta 15 s; la espera vuelve a 1 s cuando la suscripción queda confirmada).
  Un CONNACK mal formado cuenta como un fallo más de conexión, no reinicia la
  placa. Si el broker calla 12 s se da por perdido. Tras 10 min sin broker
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
