# Prueba en banco del panel (unos 15 minutos)

Se hace con el panel ya cableado según [`README.md`](README.md), **antes** de
confiarle un corte. En orden; si un paso falla, se corrige y se repite antes de
seguir. Anotar el resultado en la última columna.

> **Sin ningún trabajo armado** durante toda la prueba: con un trabajo armado,
> el botón inicia el corte. En el paso 9 la fresadora está encendida pero sin
> trabajo armado y sin herramienta cortando.

## Preparación: dos terminales

**Terminal A, en la Pi (`ssh pi-iot`)** — ver todo lo que publica el panel. La
contraseña se toma del archivo de credenciales; no se escribe a mano:

```bash
R=ibero/iot/alumno08/fresadora
MQTT_CONTROL_PASS=$(sudo grep -m1 '^MQTT_CONTROL_PASS=' /etc/fresadora/credenciales.env | cut -d= -f2- | tr -d "\"'")
mosquitto_sub -h 192.168.100.113 -u control -P "$MQTT_CONTROL_PASS" -t "$R/panel/#" -v
```

Para los pasos 7 y 11 se abre **otra sesión en la Pi** con las mismas dos
primeras líneas (`R=...` y `MQTT_CONTROL_PASS=...`).

**Terminal B, en la PC con el ESP32 por USB** — consola del panel:

```bash
~/fresadora-venv/bin/mpremote connect /dev/ttyUSB0
```

## Lista

| # | Qué hacer | Qué debe verse | Resultado |
|:-:|---|---|---|
| 0 | Sin alimentación: medir con el multímetro la resistencia entre las dos patas del zumbador. Leer la lata del módulo. | Zumbador: si mide **menos de ~200 Ω** debe estar alimentado de 5V/VIN (o con 47–100 Ω en serie) y con el 1N4148 puesto, cátodo al lado de la alimentación; si es piezo (megaohms/abierto) puede ir a 3V3. Módulo: dice **ESP32-WROOM-32**. Están puestos el 10 kΩ de GPIO19 a GND, el pull-up de 4.7–10 kΩ y el 100 nF del botón. | ☐ ______ Ω |
| 1 | Terminal B: `mpremote connect /dev/ttyUSB0`, luego **Ctrl-C**. Pegar la línea *(1)* de abajo. | El panel se detiene (luces apagadas) y aparece `>>>`. En la terminal A: `…/panel/estado desconectado`. (Si se deja así, se reinicia solo a los 5 min.) | ☐ |
| 2 | LED uno por uno: línea *(2)*. | Enciende 1 s el **verde**, luego el **ámbar**, luego el **rojo**, en ese orden y nunca dos a la vez. | ☐ |
| 3 | Botón: línea *(3)*. Durante los 6 s: dejarlo en reposo, apretarlo, soltarlo y mover el cable. | `1` en reposo, `0` apretado. **Ningún `0` suelto al mover el cable.** | ☐ |
| 4 | Zumbador: línea *(4)*. Tocar el transistor al terminar. | Silencio 1 s — tono de 0.4 s — silencio. El transistor queda **frío**. Si suena antes del tono o no se calla: revisar el 10 kΩ de GPIO19 a GND. | ☐ |
| 5 | MPU-6050: líneas *(5)*, con el sensor acostado sobre la mesa. | `[104]`; WHO_AM_I `0x68` (`0x70`, `0x71`, `0x72` o `0x98` son clones que también funcionan); aceleración cerca de `(0, 0, ±1)`. Lista vacía `[]` = SDA/SCL intercambiados o falta VCC. | ☐ WHO_AM_I ____ |
| 6 | Terminal B: **Ctrl-D** (reinicia el panel). Mirar la terminal A. Golpear suavemente el sensor. | `estado en_linea`; `latido` cada segundo con `"mpu": true`; `vibracion` cada segundo con `rms_g` **menor que ~0.05** en reposo y `pico_g` que sube al golpear. Un `rms_g` constante cerca de 1.0 = sensor en falla. | ☐ rms ____ |
| 7 | **Prueba de brownout** (Wi-Fi activo, nada armado). En la otra sesión de la Pi, mandar las tres órdenes *(7)* y luego **cinco veces** la de `pausa`. | Cada orden cambia la luz y suena. En la terminal A el `latido` **sigue contando**: `seq` y `uptime_ms` nunca vuelven a empezar y no aparece `desconectado`. Si se reinicia al sonar: el zumbador está tirando el 3V3 (volver al paso 0). | ☐ |
| 8 | Botón con el panel en marcha (nada armado): a) una pulsación; b) mantenerlo 5 s; c) diez pulsaciones rápidas; d) quitar y poner la alimentación **con el botón apretado**, soltar después. | a) exactamente **una** línea `…/panel/boton`; b) sigue siendo **una**; c) **diez** líneas con números consecutivos (`b-<nonce>-N`); d) **ninguna**. | ☐ |
| 9 | **Pulsaciones falsas:** 2 minutos con el husillo y los motores a pasos de la fresadora encendidos y el cable del botón en su recorrido definitivo, sin tocar el botón. | **Cero** líneas `boton`. Si aparece alguna: alejar el cable, revisar el 100 nF y el pull-up externo. No usar el panel hasta que dé cero. | ☐ |
| 10 | Desconectar el VCC del MPU-6050 durante 1 s y volver a conectarlo. | `latido` con `"mpu": false`, y de nuevo `true` en unos 5 s, con `rms_g` bajo (nunca ~1.0). | ☐ |
| 11 | Dejar la luz como estaba: orden *(11)*, o `sudo systemctl restart fresadora-control` en la Pi. | Luz verde fija; `control` vuelve a mandar el estado real. | ☐ |

## Líneas para copiar

En el REPL del panel (terminal B, después del Ctrl-C del paso 1):

```python
# (1)
from machine import Pin, PWM, I2C; import time

# (2) LED uno por uno
for n in (16,17,18): p=Pin(n,Pin.OUT,value=1); time.sleep(1); p.value(0)

# (3) botón: 60 lecturas, una cada 100 ms
b=Pin(26,Pin.IN,Pin.PULL_UP)
for _ in range(60): print(b.value(), end=' '); time.sleep_ms(100)

# (4) zumbador: silencio - tono - silencio
w=PWM(Pin(19),freq=2000,duty_u16=0); time.sleep(1); w.duty_u16(16384); time.sleep_ms(400); w.duty_u16(0)

# (5) MPU-6050
i=I2C(0,scl=Pin(22),sda=Pin(21),freq=100000); print(i.scan())
hex(i.readfrom_mem(0x68,0x75,1)[0])
i.writeto_mem(0x68,0x6B,b'\x01'); i.writeto_mem(0x68,0x1C,b'\x10'); time.sleep_ms(100)
import panel_logic; panel_logic.accel_g(i.readfrom_mem(0x68,0x3B,6))
```

En la Pi (con `R` y `MQTT_CONTROL_PASS` definidos como en la preparación). Cada
orden lleva un `id` nuevo, porque el panel descarta los `id` repetidos:

```bash
# (7) tres órdenes, cada una con su luz y su sonido
mosquitto_pub -h 192.168.100.113 -u control -P "$MQTT_CONTROL_PASS" -q 1 -t "$R/panel/cmd" \
  -m "{\"v\":1,\"id\":\"banco-$(date +%s%N)\",\"luz\":\"ambar\",\"buzzer\":\"armado\",\"armado_id\":null}"
mosquitto_pub -h 192.168.100.113 -u control -P "$MQTT_CONTROL_PASS" -q 1 -t "$R/panel/cmd" \
  -m "{\"v\":1,\"id\":\"banco-$(date +%s%N)\",\"luz\":\"rojo\",\"buzzer\":\"pausa\",\"armado_id\":null}"
mosquitto_pub -h 192.168.100.113 -u control -P "$MQTT_CONTROL_PASS" -q 1 -t "$R/panel/cmd" \
  -m "{\"v\":1,\"id\":\"banco-$(date +%s%N)\",\"luz\":\"rojo_parpadeo\",\"buzzer\":\"fin\",\"armado_id\":null}"

# (7) la de pausa, cinco veces seguidas (el tono más largo: 0.4 s)
for k in 1 2 3 4 5; do
  mosquitto_pub -h 192.168.100.113 -u control -P "$MQTT_CONTROL_PASS" -q 1 -t "$R/panel/cmd" \
    -m "{\"v\":1,\"id\":\"banco-$(date +%s%N)\",\"luz\":\"rojo\",\"buzzer\":\"pausa\",\"armado_id\":null}"
  sleep 1
done

# (11) dejar la luz en verde, sin armado
mosquitto_pub -h 192.168.100.113 -u control -P "$MQTT_CONTROL_PASS" -q 1 -t "$R/panel/cmd" \
  -m "{\"v\":1,\"id\":\"banco-$(date +%s%N)\",\"luz\":\"verde\",\"armado_id\":null}"
```

Para mirar sólo el botón en los pasos 8 y 9:

```bash
mosquitto_sub -h 192.168.100.113 -u control -P "$MQTT_CONTROL_PASS" -t "$R/panel/boton" -v
```

## Notas

- Abrir el puerto serie puede reiniciar la placa (las líneas DTR/RTS del
  adaptador USB): es normal ver `desconectado` y `en_linea` al conectar la
  consola.
- En el paso 1, tras el Ctrl-C, `control` ve el panel fuera de línea; vuelve
  solo con el Ctrl-D del paso 6.
- La consola del panel (terminal B, después del Ctrl-D) muestra cada orden
  recibida (`cmd …`), cada pulsación (`boton …`) y los motivos de cualquier
  reconexión (`mqtt perdido: …`, `mpu-6050 perdido: …`).
