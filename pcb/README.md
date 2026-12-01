# Placa del panel de operador (extra 2)

Placa de una sola capa para el panel del ESP32 (`esp32/`): recibe el DevKit de 38 pines
en dos tiras hembra y lleva el GY-521 (MPU-6050), los tres LED con sus resistencias, el
zumbador con su transistor y la bornera del botón. Está pensada para fresarse en la
Roland SRM-20 con el generador del equipo (`pcb2srm20.py`) y subirse por el tablero como
el trabajo real de la demostración.

**Estado: diseñada y verificada por programa; no se ha fresado ni armado.** Antes de
fresar hay que medir el DevKit y revisar la lista de [pendientes](#pendiente-de-verificar).

| | |
|---|---|
| Tamaño (variante por omisión) | 68.90 × 54.62 mm |
| Cobre | sólo `B.Cu` (cara de soldadura), sin vías y **sin puentes** |
| Pistas | 0.6 mm señales, 0.8 mm `+3V3` y `GND` (mínimo permitido 0.5) |
| Separación mínima | 0.64 mm (entre pads vecinos de las tiras); regla 0.4 |
| Pads | broca + 0.9 mm |
| Barrenos | 69 de componentes (0.8, 0.9, 1.0 y 1.3 mm) + 4 de montaje M3 (3.2 mm) |
| Separación entre filas supuesta | **25.4 mm** (ESP32-DevKitC V4 oficial) |

## Archivos

| Ruta | Qué es |
|---|---|
| `panel/gen_panel.py` | **Fuente de todo.** Constantes arriba; genera placa, esquemático, proyecto y reglas |
| `panel/build.sh` | Flujo completo: genera, ERC, DRC con paridad, dibujos, G-code y revisión |
| `panel/panel.kicad_pcb`, `.kicad_sch`, `.kicad_pro`, `.kicad_dru` | Proyecto KiCad 9 (generado: no editar a mano, se sobrescribe) |
| `panel/panel_netlist.json` | Redes de la placa (red → pads) |
| `panel/panel_drc.rpt`, `panel_erc.rpt` | Informes de KiCad |
| `panel/export/panel_montaje.svg` | Vista superior (lado de componentes) con cobre y dibujo de montaje |
| `panel/export/panel_cobre_espejo.svg` | Cobre en espejo, como queda sobre la fresadora |
| `panel/export/panel_esquematico.svg` | Esquemático |
| `../jobs/panel/panel_*.nc`, `panel_preview.png` | G-code y vista previa de las trayectorias |

## Esquemático y redes

```
                      ESP32 DevKit (U1)
                   +----------------+
   3V3 (L1) -------| 3V3        GND |------- GND (R1, R7 y L14, unidos en la placa)
                   |                |
   GND --[J2]------| GPIO26 (L10)   |
                   |   GPIO16 (R12) |--[R3 330]--(D3 verde)--|>|-- GND
                   |   GPIO17 (R11) |--[R2 330]--(D2 ambar)--|>|-- GND
                   |   GPIO18 (R9)  |--[R1 330]--(D1 rojo )--|>|-- GND
                   |   GPIO19 (R8)  |--[R4 1k]--B  Q1 (NPN)
                   |                |              E --- GND
                   |                |              C --- (-) BZ1 (+) --- 3V3
                   |                |              C ---|>|--- 3V3   (D4, opcional)
                   |   GPIO21 (R6)  |-------- SDA  +---------+
                   |   GPIO22 (R3)  |-------- SCL  | GY-521  |
                   |                |   3V3 - VCC  |  (J1)   |
                   |                |   GND - GND  +---------+
                   +----------------+
```

`L n` = pin n de la fila izquierda (J2 del DevKitC), `R n` = pin n de la fila derecha (J3);
el pin 1 es el del extremo de la antena. Es el mismo cableado de `esp32/README.md`.

| Red | Pads |
|---|---|
| `+3V3` | U1.L1 (3V3), J1.1 (VCC), BZ1.1 (+), D4.1 (cátodo) |
| `GND` | U1.R1, U1.R7, U1.L14, J1.2, J2.2, D1.1, D2.1, D3.1 (cátodos), Q1.1 (emisor) |
| `/SDA` | U1.R6 (GPIO21), J1.4 |
| `/SCL` | U1.R3 (GPIO22), J1.3 |
| `/BTN` | U1.L10 (GPIO26), J2.1 |
| `/LED_R`, `/LED_A`, `/LED_G` | U1.R9 (GPIO18) – R1.1; U1.R11 (GPIO17) – R2.1; U1.R12 (GPIO16) – R3.1 |
| `/LED_R_A`, `/LED_A_A`, `/LED_G_A` | R1.2 – D1.2; R2.2 – D2.2; R3.2 – D3.2 (ánodos) |
| `/BUZ` | U1.R8 (GPIO19), R4.1 |
| `/Q_B` | R4.2, Q1.2 (base) |
| `/Q_C` | Q1.3 (colector), BZ1.2 (−), D4.2 (ánodo) |

Los pines XDA, XCL, AD0 e INT del GY-521 y los demás pines del DevKit tienen pad (para
soldar la tira completa) pero no van a ningún lado. AD0 al aire = dirección `0x68` (el
módulo trae su resistencia a GND).

Cómo se resolvió en una capa sin puentes: `+3V3` sale del pin 1 izquierdo, pasa por
arriba de las dos filas y baja **por debajo de las resistencias** (entre sus pads) hasta
el zumbador; GPIO19 baja igual. El `GND` tiene un tronco bajo el DevKit que une los tres
pines de tierra y sigue por el borde inferior hasta los cátodos de los LED.

## Lista de materiales

| Ref | Parte | Notas |
|---|---|---|
| U1 | 2 tiras hembra 1×19, paso 2.54 mm | zócalo del DevKit de 38 pines (se pueden cortar de tiras de 40) |
| J1 | tira hembra 1×8, paso 2.54 mm | para el GY-521; pad cuadrado = VCC |
| J2 | bornera de tornillo 2 polos, paso 5.08 mm | botón; pad cuadrado = GPIO26, el otro = GND |
| R1, R2, R3 | 330 Ω ¼ W | acostadas, 10.16 mm entre patas |
| R4 | 1 kΩ ¼ W | acostada, 10.16 mm |
| D1, D2, D3 | LED 5 mm rojo, ámbar, verde | pad cuadrado = cátodo (pata corta, lado plano), hacia el borde derecho |
| Q1 | 2N2222A / PN2222A o BC547 (TO-92) | patas abiertas en triángulo; **ver orientación abajo** |
| BZ1 | zumbador pasivo 12 mm, 7.6 mm entre pines | pad cuadrado = (+) |
| D4 | 1N4148 (opcional) | en paralelo con el zumbador, banda (cátodo) hacia el pad cuadrado = `+3V3` |
| H1–H4 | 4 tornillos M3 | barrenos de 3.2 mm a 3.5 mm de cada borde |

D4 no está en el cableado del protoboard: si el zumbador es magnético (bobina), protege a
Q1 del pico al cortar la corriente. Se puede dejar sin poner.

**Orientación de Q1.** Los pads son E (cuadrado, arriba), B (a la izquierda) y C (abajo),
vistos desde el lado de componentes con la antena hacia arriba.
- 2N2222A / PN2222A (E-B-C mirando la cara plana, patas abajo): cara plana hacia la
  **izquierda** (hacia el DevKit).
- BC547 y P2N2222A (C-B-E): cara plana hacia la **derecha**.

Confirmar el orden de patas en la hoja de datos del transistor que se tenga.

## Cómo medir y regenerar

Todo se mide de centro a centro de pin, con el vernier.

```
        vista superior del DevKit (antena arriba)

            +--------[ antena ]--------+
   pin 1 -> o 3V3                  GND o <- pin 1
            o EN                  IO23 o
            o VP                  IO22 o
            :                          :
            o 5V                   CLK o <- pin 19
            +---------[ USB ]----------+
            |<----------- A ---------->|

   A = separación entre las dos filas (centro a centro). Es más fácil medir por
       fuera de los pines (cara externa a cara externa) y restar el grueso de un
       pin (0.64 mm). Esperado: 22.86, 25.4 o 27.94 mm.
   Comprobar también: 19 pines por fila y 45.72 mm del pin 1 al pin 19.

   zumbador (por debajo)        GY-521 (por arriba)
        ( o       o )           VCC o
          |<- B ->|             GND o      la tira queda del lado
                                SCL o      izquierdo y el módulo
                                SDA o      hacia la derecha
                                 :
```

| Medida | Constante en `gen_panel.py` | Por omisión |
|---|---|---|
| A, separación entre filas del DevKit | `ROW_SPACING_MM` | 25.4 |
| B, pines del zumbador (admite 5.0 a 9.0) | `BUZZER_PITCH_MM` | 7.6 |
| C, de la fila derecha a la tira del GY-521 (≥ 10.16) | `GY521_DX_MM` | 10.16 |
| D, paso de la bornera | `TERMINAL_PITCH_MM` | 5.08 |
| Orden de pines del DevKit | `J2_LEFT`, `J3_RIGHT` | DevKitC V4 |

Después de cambiar las constantes:

```bash
cd pcb/panel
./build.sh
```

`build.sh` regenera la placa y el esquemático, corre ERC y DRC (se detiene si hay
cualquier infracción), exporta los SVG, vuelve a crear `jobs/panel/*.nc` y los pasa por
`control/fresadora/gcode.py`. Debe terminar con `TODO BIEN`. Para probar una medida sin
tocar el archivo: `./build.sh --row 22.86` (también `--buzzer`, `--gy-dx`).

Requisitos: KiCad 9 (`/usr/bin/python3` con `pcbnew` y `kicad-cli`), el entorno
`~/fresadora-venv` del proyecto y un entorno aparte que vea `pcbnew` y tenga `shapely` y
`matplotlib`. `build.sh` lo crea solo en `~/fresadora-pcb-venv` si no existe (equivale a
`/usr/bin/python3 -m venv --system-site-packages ~/fresadora-pcb-venv` más
`pip install shapely matplotlib`).

Las posiciones de la mitad derecha están referidas a la fila derecha del DevKit: al
cambiar `ROW_SPACING_MM` esa mitad se desplaza completa y la placa crece o encoge. Se
probaron 22.86, 25.4 y 27.94 mm, y el zumbador a 6.5 mm: DRC sin infracciones y G-code
aceptado en todos los casos.

## Resultado del DRC

`kicad-cli pcb drc --severity-all --schematic-parity` con las reglas de `panel.kicad_dru`
(sin cobre en `F.Cu`, sin vías, pista ≥ 0.5 mm, alimentación ≥ 0.8 mm, separación
≥ 0.4 mm, anillo ≥ 0.4 mm, borde ≥ 0.5 mm):

- 0 infracciones (errores y advertencias), 0 pads sin conectar, 0 diferencias con el esquemático.
- ERC del esquemático: 0 errores, 0 advertencias. En `panel.kicad_pro` se ignoran los
  avisos de "biblioteca no configurada" porque los símbolos y huellas van dentro de los
  archivos (no hay biblioteca `panel` instalada).
- Prueba de que las reglas sí se aplican: con la separación mínima puesta en 0.7 mm el
  DRC marca 43 infracciones (los pads vecinos de las tiras, a 0.64 mm).

La paridad placa–esquemático sólo demuestra que los dos archivos coinciden; ambos salen
de la misma tabla de `gen_panel.py`. Que esa tabla sea la correcta se revisó contra
`esp32/README.md`.

## G-code

Generado con el script del equipo, sin modificarlo y desde donde está (no se copia al
repositorio):

```bash
~/fresadora-pcb-venv/bin/python reference/pcb_process/scripts/srm20/pcb2srm20.py \
    pcb/panel/panel.kicad_pcb jobs/panel
```

El script lee el cobre de `B.Cu`, lo pone en espejo (placa vista por el lado del cobre,
como queda en la máquina), coloca X0 Y0 en la esquina inferior izquierda del contorno y
simula cada pasada: informó "OK, every net isolated" con las dos herramientas y aceptó
las pasadas de limpieza. Sólo usa `G00 G01 G21 G90 G54 M03 M05 M30 F`, con CRLF.
Los comentarios de cada archivo empiezan con "MOW panel": es un texto fijo del script.

Orden de fresado y herramientas (Z0 = superficie del cobre en todos; origen G54 en la
esquina inferior izquierda de la placa):

| # | Archivo | Herramienta | Profundidad | Límites X / Y (mm) | Tiempo de corte¹ |
|---|---|---|---|---|---|
| 1 | `panel_1_traces_vbit.nc` **o** `panel_1_traces_endmill.nc` | V 30°, punta 0.1 mm / fresa plana 1/64" (0.4 mm) | −0.08 (3 pasadas) / −0.10 (2 pasadas) | 7.7–65.2 / 1.5–53.6 · 7.6–65.4 / 1.3–53.8 | 15 min / 10 min |
| 2 (opc.) | `panel_1c_rest.nc` | la misma V, mismo Z0 | −0.10 | 4.0–64.2 / 2.9–51.7 | 2 min |
| 3 (opc.) | `panel_1b_clear.nc` | fresa plana 1/32" (0.8 mm) | −0.10 | 0.1–68.8 / 0.1–54.5 | 23 min |
| 4 (opc.) | `panel_1b_clear_2_parallel.nc` | la misma 1/32" | −0.12 | 0.1–68.8 / 0.1–54.5 | 30 min |
| 5 | `panel_2_holes.nc` | fresa plana 1/32" | −1.8 (13 taladrados, 60 fresados en círculo) | 2.3–66.6 / 2.3–52.6 | 5 min |
| 6 | `panel_3_outline.nc` | fresa plana 1/32" | −1.8 en 3 pasadas | **−0.4**–69.3 / **−0.4**–55.0 | 4 min |

¹ Tiempo que calcula `gcode.check` (sin aceleraciones); el real es algo mayor. El
generador estima 28 min para la limpieza y 41 min para la paralela.

- Lo mínimo es 1, 5 y 6. Las pasadas 2 a 4 quitan todo el cobre que no es pista ni pad
  (evita puentes de soldadura); según las notas del equipo la paralela (4) no se había
  probado en máquina al 2026-10-30.
- Los pasos 5 y 6 atraviesan la placa (1.6 mm + 0.2 mm): hace falta tabla de sacrificio.
- El contorno sale 0.4 mm fuera del origen en X e Y: dejar al menos 1 mm de material
  alrededor y no poner el origen pegado al límite de la máquina. Material mínimo
  recomendable: 72 × 58 mm.
- Todos los archivos suben a Z 5 mm sobre el cobre y viajan a 0.5 mm: no debe haber
  nada que sobresalga del cobre.
- Al cambiar de herramienta se vuelve a poner Z0 sobre el cobre; X e Y no se tocan.
- No hay texto en cobre: el generador sólo lee pistas, zonas y pads. La placa se
  identifica con `export/panel_montaje.svg`; el pin 1 de cada conector, los cátodos, el
  emisor y el (+) del zumbador tienen pad cuadrado.

Revisión con el verificador del proyecto (`gcode.check`), los 7 archivos: `True`.

```
panel_1_traces_endmill.nc     True  min (7.565, 1.305, -0.1)   max (65.395, 53.805, 5.0)  575 s
panel_1_traces_vbit.nc        True  min (7.735, 1.475, -0.08)  max (65.225, 53.635, 5.0)  899 s
panel_1b_clear.nc             True  min (0.095, 0.095, -0.1)   max (68.805, 54.525, 5.0)  1360 s
panel_1b_clear_2_parallel.nc  True  min (0.095, 0.105, -0.12)  max (68.805, 54.515, 5.0)  1829 s
panel_1c_rest.nc              True  min (4.03, 2.875, -0.1)    max (64.236, 51.709, 5.0)  129 s
panel_2_holes.nc              True  min (2.296, 2.295, -1.8)   max (66.605, 52.565, 5.0)  314 s
panel_3_outline.nc            True  min (-0.395, -0.395, -1.8) max (69.295, 55.015, 5.0)  253 s
```

## Armado

1. Soldar primero lo bajo: R1–R4 y D4; luego Q1, los LED, el zumbador, la bornera y al
   final las tiras hembra (con el DevKit y el GY-521 puestos para que queden derechas).
2. Todo se monta por la cara sin cobre y se suelda por la del cobre.
3. El DevKit va con la antena hacia el borde donde está el pad cuadrado (3V3) y el USB
   hacia el borde opuesto; el conector USB queda al ras del borde de la placa.
4. El GY-521 se enchufa con VCC en el pad cuadrado y el módulo hacia la derecha, sobre
   la placa (queda a unos 11 mm de altura; debajo no hay componentes altos).
5. Antes de poner el DevKit: continuidad entre los tres pads de GND, y que no haya
   continuidad entre `+3V3` y `GND`.

## Pendiente de verificar

- [ ] **Separación entre filas del DevKit (A).** Se supuso 25.4 mm, la del ESP32-DevKitC
      V4 oficial; muchos clones de 38 pines miden 22.86 mm. Si no es 25.4, cambiar
      `ROW_SPACING_MM` y correr `build.sh`. Con la medida equivocada el DevKit no entra.
- [ ] **Orden de pines contra la serigrafía de la placa real.** Se usaron las tablas J2
      y J3 de la guía de usuario del ESP32-DevKitC V4 de Espressif
      (<https://docs.espressif.com/projects/esp-dev-kits/en/latest/esp32/esp32-devkitc/user_guide.html>).
      Esa página da el orden de cada fila pero **no dice con palabras qué fila queda a
      cada lado**; que J2 (3V3) es la izquierda con la antena arriba se tomó de su
      figura de pines, de memoria. Comprobar en la placa, con la antena hacia arriba y
      vista desde arriba: arriba a la izquierda `3V3`, arriba a la derecha `GND`;
      fila izquierda pin 10 = `26` y pin 14 = `GND`; fila derecha pin 3 = `22`,
      6 = `21`, 7 = `GND`, 8 = `19`, 9 = `18`, 11 = `17`, 12 = `16`. Si algo no coincide,
      corregir `J2_LEFT` / `J3_RIGHT`; si las filas están intercambiadas hay que rehacer
      la colocación.
- [ ] **Zumbador:** distancia entre pines (B) y cuál es el (+).
- [ ] **GY-521:** que el orden de la tira sea VCC, GND, SCL, SDA, XDA, XCL, AD0, INT y
      que, con VCC arriba y los pines hacia abajo, el módulo quede a la derecha de la
      tira. Si queda al revés taparía el DevKit.
- [ ] **Bornera:** paso (5.0 o 5.08 mm) y diámetro de pata (barreno de 1.3 mm).
- [ ] **Transistor:** orden de patas del que se tenga (ver "Orientación de Q1").
- [ ] **Barrenos de 0.8 mm** (resistencias, D4, Q1): se taladran de un golpe con la
      fresa de 0.79 mm; si alguna pata no entra, subir `DRILL_SMALL` a 0.9.
- [ ] **Antena:** el borde superior queda 4.7 mm arriba del pin 1, así que hay algo de
      placa bajo el extremo de la antena. Si se nota en el Wi-Fi, correr la limpieza de
      cobre (pasos 2 a 4) o recortar ese borde.
- [ ] **Corriente del zumbador:** se alimenta del 3V3 del DevKit, igual que en el
      protoboard; si el ESP32 se reinicia al sonar, revisar el consumo del zumbador.
- [ ] **Alimentación del zumbador y protecciones (decidir antes de fresar).** En la
      placa el zumbador se alimenta de `+3V3`. Medir su resistencia: si da menos de
      ~200 Ω (electromagnético), la placa debería alimentarlo de 5V/VIN (o llevar una
      resistencia en serie) y D4 (1N4148) deja de ser opcional: hay que montarlo. Además
      el diseño todavía no tiene la resistencia de GPIO19 a GND (10 kΩ), el pull-up
      externo del botón (4.7–10 kΩ a 3V3) ni los 100 nF en la entrada del botón; ver
      `esp32/README.md`, "Cableado". No se cambió el generador de la PCB.
- [ ] **Material:** que la placa virgen mida al menos 72 × 58 mm y 1.6 mm de grueso
      (el script corta a 1.8 mm).
- [ ] Nada de esto se ha fresado, armado ni probado con el hardware. La vista previa
      (`jobs/panel/panel_preview.png`) es una simulación.
