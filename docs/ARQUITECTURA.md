# Fresadora PCB conectada: arquitectura del sistema

**Proyecto:** Internet de las Cosas, Otoño 2026, Mtro. H. David Gasca Reséndiz
**Versión:** 0.3, 1 de diciembre de 2026
**Estado:** construido y probado contra el simulador; falta la fresadora real. El servicio de control, el broker con sus permisos, la base de datos y el tablero están instalados en la Raspberry Pi y funcionan de punta a punta con un simulador de la fresadora. El firmware del panel está grabado en el ESP32 y se conecta, pero sus LED, zumbador, botón y sensor de vibración aún no están cableados. El protocolo USB está probado en la máquina real desde Windows, pero **la fresadora todavía no se ha manejado desde la Pi y nada se ha fresado con este sistema**. La versión 0.3 pone las secciones 4 a 12 y 14 al día con lo construido. El diseño técnico está en [`superpowers/specs/2026-11-30-fresadora-iot-design.md`](superpowers/specs/2026-11-30-fresadora-iot-design.md).

Cada afirmación importante lleva una de estas marcas:

| Marca | Significado |
|---|---|
| **[C]** Confirmado | Sale de un manual, de un archivo revisado o de un cálculo repetible |
| **[P]** Propuesto | Decisión de diseño de este documento, se puede cambiar |
| **[V]** Por verificar | Depende de una prueba que aún no se ha hecho |

## 0. Cambios de versión

### Cambios en la versión 0.3

Del 1 de diciembre de 2026, después de construir el sistema. El documento deja de describir el concepto amplio y describe lo implementado.

- **Secciones 4 y 5:** la vista de sistema y los componentes son los reales. No hay servicio CAM ni interruptor reed. El servicio CAM, el asistente de pasadas, la extracción y la pantalla quedan rotulados como siguiente fase.
- **Sección 6:** contrato MQTT tomado del código: tópicos `panel/*`, `maquina/*`, `trabajo/*` y `biblioteca/*`, órdenes aceptadas, eventos con su severidad y permisos por usuario.
- **Sección 7:** las cuatro tablas `fr_*` del esquema instalado y cómo las llena Node-RED.
- **Sección 8:** la máquina de estados tiene cinco estados (`LISTO`, `ARMADO`, `CORTANDO`, `PAUSADO`, `FALLA`), con cada transición y su disparador.
- **Sección 9:** capas de protección y tabla de fallas como están implementadas, y lo que el sistema no garantiza.
- **Secciones 10 y 11:** estado del USB desde la Pi, y despliegue real con sus herramientas de comprobación.
- **Sección 12:** qué está comprobado con pruebas automáticas y con el simulador, y qué falta verificar en hardware.
- **Sección 14:** riesgos y pendientes actuales.
- Las secciones 1 a 3, 13 y 15 solo cambian donde afirmaban algo que ya no es cierto.

### Cambios en la versión 0.2

Decisiones del 30 de noviembre de 2026, con la demostración en vivo dos días después. [P]

| Tema | Decisión |
|---|---|
| Control de la máquina | Directo desde la Pi con `pyusb`. Ya no se necesita una PC con Windows (modo A de la sección 10.4) |
| Protocolo USB | Resuelto: estado, posición, movimiento, husillo, ajustes de avance y husillo, envío, pausa, reanudación, cancelación y tapa probados en la máquina [C]. Ver [`PROTOCOL.md`](PROTOCOL.md) |
| Envío del trabajo | El G-code viaja tal cual por el *endpoint* masivo `0x01`, sin encabezado [C] |
| Tapa | Se lee del estado de la propia fresadora (bit `0x20000`). Se elimina el interruptor reed |
| Preparación | El Dashboard reemplaza a VPanel: mover ejes, fijar origen XY y Z, ir al origen y vista |
| Nodo ESP32 | Panel junto a la máquina: botón de inicio y reanudación, semáforo de 3 LED, zumbador pasivo, vibración MPU-6050, latido y LWT |
| Biblioteca | Archivos `.nc` ya generados, con carga desde el Dashboard y validación |
| Sonda Z0 | Extra 1. Lee el contacto en un GPIO de la Pi, no en el ESP32, para que el Wi-Fi no intervenga |
| Placa del panel | Extra 2. PCB de una capa para el ESP32, fresada con este mismo sistema como trabajo real de la demostración |
| Fuera de la demostración | Carga de KiCad y CAM en la Pi, asistente de cambio de herramienta, extracción, pantalla OLED |

Desde la versión 0.3 las secciones 4 a 12 y 14 ya siguen esta tabla. Lo que quedó fuera de la demostración se conserva en ellas, rotulado como siguiente fase.

### Estado de implementación al 1 de diciembre de 2026

| Pieza | Estado | Evidencia |
|---|---|---|
| Servicio `fresadora-control` (Pi, systemd) | Funciona contra el simulador [C]; en la fresadora real desde la Pi, pendiente [V] | 168 pruebas en `control/`; [`e2e_check.py`](../control/tools/e2e_check.py) sobre el broker real |
| Broker con un usuario por cliente y ACL | Instalado [C] | El usuario del tablero no puede publicar el botón ([`db/README.md`](../db/README.md)) |
| Tablas `fr_*` en MariaDB | Creadas [C] | [`db/schema.sql`](../db/schema.sql) |
| Panel ESP32 (MicroPython) | Firmware en la placa: latido, última voluntad y reconexión probados [C]; LED, zumbador, botón y MPU-6050 sin cablear [V] | 69 pruebas en `esp32/`; [`esp32/README.md`](../esp32/README.md), [`esp32/PRUEBA-EN-BANCO.md`](../esp32/PRUEBA-EN-BANCO.md) |
| Tablero Node-RED | Desplegado en la Pi y probado contra el simulador con navegador sin cabeza [C]; sin probar en un teléfono real ni con la fresadora [V] | [`node-red/README.md`](../node-red/README.md) |
| Sonda Z0 | Código y pruebas listos; falta la prueba en banco [V] | [`probe.py`](../control/fresadora/probe.py) |
| Placa del panel | Diseño paramétrico y G-code generados; falta medir la placa ESP32 y fresar [V] | [`pcb/README.md`](../pcb/README.md), [`jobs/panel/`](../jobs/panel/) |

Lo que sólo se puede confirmar en la máquina está en [`HANDOFF-srm20.md`](HANDOFF-srm20.md) («Linux / Pi results») y la lista de ensayo en [`demo-checklist.md`](demo-checklist.md). El detalle de lo comprobado y lo pendiente está en la sección 12.

## 1. Resumen

El sistema convierte una Roland SRM-20 de escritorio en un equipo conectado, con una experiencia parecida a la de una impresora Bambu. La persona sube un archivo de G-code ya generado, lo revisa desde el celular, prepara la máquina desde el tablero, inicia con un botón físico junto a la máquina y sigue el trabajo por Wi-Fi. Todo corre en la red local, sin nube. Subir directamente el diseño de KiCad y la preparación guiada paso a paso son de la siguiente fase.

![Arquitectura general](../propuesta/figuras/a_arquitectura.png)

La figura es la de la propuesta original. La vista vigente es la de la sección 4.

| Parte | Función |
|---|---|
| **Raspberry Pi 5** | Pasarela: aloja broker, flujos, base de datos, biblioteca de G-code y control de corte |
| **ESP32** | Panel junto a la máquina: botón, semáforo, zumbador y vibración (v0.2) |
| **MQTT (Mosquitto)** | Bus de órdenes, estado y telemetría entre servicios y nodo |
| **Node-RED** | Interfaz web, API de carga, orquestación, alertas e historial |
| **MariaDB** | Archivos, trabajos, eventos y lecturas de vibración |
| **Roland SRM-20** | Ejecuta el corte, conectada por USB a la Pi |

### Tres principios de diseño [P]

1. **El corte no depende del celular ni del tablero.** El proceso que alimenta la máquina vive en la Pi y sigue funcionando aunque se caigan el celular, Node-RED o la base de datos. Si se pierde el panel junto a la máquina, el corte se pausa, porque se perdió la supervisión (sección 9.3).
2. **Nada arranca a distancia.** El celular prepara y detiene, pero el husillo solo inicia con el botón físico junto a la máquina.
3. **MQTT no es un sistema de seguridad.** Sirve para supervisar y reaccionar. La protección primaria sigue siendo la tapa de la máquina, que nunca se puentea.

## 2. Problema y alcance

### 2.1 Qué implica hoy fabricar una PCB

La SRM-20 se opera desde una PC con Windows mediante VPanel, y los archivos se cargan y ajustan a mano. Para una placa de ejemplo de una capa, el proceso actual requiere **7 archivos, 4 montajes de herramienta y 4 ajustes manuales de Z0**, con un tiempo de máquina estimado de **61 minutos**. [C]

```mermaid
flowchart TB
  subgraph O["Ruta original"]
    direction LR
    O1["KiCad"] --> O2["Gerber"] --> O3["FlatCAM"] --> O4["Limpieza<br/>de G-code"] --> O5["PC con<br/>VPanel"] --> O6["SRM-20"]
  end
  subgraph A["Proceso actual"]
    direction LR
    A1["KiCad"] --> A2["Generador<br/>directo"] --> A3["7 archivos<br/>.nc"] --> A4["PC con<br/>VPanel"] --> A5["SRM-20"]
  end
  subgraph I["Con este sistema"]
    direction LR
    I1["KiCad"] --> I2["Pi: generador<br/>y biblioteca"] --> I3["Celular: revisar<br/>y preparar"] --> I4["Botón en<br/>la máquina"] --> I5["SRM-20<br/>supervisada"]
  end
  O --> A --> I
```

El tercer renglón es el objetivo. En la versión 0.3 la Pi recibe los archivos `.nc` ya generados y los valida. El generador en la Pi es de la siguiente fase.

### 2.2 Objetivos

| ID | Objetivo | Estado en la versión 0.3 |
|---|---|---|
| O1 | Guardar diseños en la máquina y reutilizarlos desde una biblioteca | Construido para archivos `.nc` |
| O2 | Generar y validar el G-code en la Pi, con vista previa | Validación y vista previa construidas. La generación es de la siguiente fase |
| O3 | Enviar trabajos por Wi-Fi desde celular o laptop | Construido, probado con el simulador |
| O4 | Guiar cambios de herramienta y ajuste de altura | Siguiente fase. Hoy el origen y Z0 se fijan desde el tablero, y la sonda tiene código sin probar en banco |
| O5 | Supervisar progreso, tapa y vibración, con pausa y cancelación remotas | Construido, probado con el simulador. La vibración solo informa |
| O6 | Registrar trabajos, eventos, lecturas y uso de herramientas | Construido, salvo el uso de herramientas |

### 2.3 Fuera de alcance

- Acceso desde internet o servicios en la nube.
- Placas de varias capas, vías metalizadas o máscara UV automatizada.
- Modificar el firmware de la SRM-20 o redistribuir software de Roland.
- Operación sin una persona presente en la máquina al arrancar.
- Usar el sistema como paro de emergencia certificado.

### 2.4 Cumplimiento del stack requerido

| Requisito | Uso en el proyecto |
|---|---|
| Raspberry Pi | Pasarela y servidor local, Pi 5 con Debian 13 |
| MQTT | Mosquitto, con los tópicos de la sección 6 |
| Node-RED | Dashboard 2.0, API de carga, reglas de aviso, escritura en base de datos |
| MariaDB | Modelo de datos de la sección 7 |
| ESP32 | Nodo con sensores y actuadores de la sección 5.4 |

## 3. Casos de uso

| ID | Actor | Caso | Resultado |
|---|---|---|---|
| CU1 | Diseñador | Subir un `.kicad_pcb` | Diseño validado, con 7 pasadas y vista previa |
| CU2 | Operador | Elegir y revisar un diseño | Ve pasadas, tiempo y herramientas |
| CU3 | Operador | Preparar la máquina | Instrucciones paso a paso y checklist con sensores |
| CU4 | Operador | Medir Z0 | Altura medida con sonda y guardada para la pasada |
| CU5 | Operador | Iniciar una pasada | Arranque con botón físico, solo si todo está listo |
| CU6 | Operador | Seguir, pausar o cancelar | Progreso y control desde el celular |
| CU7 | Sistema | Reaccionar a una condición anómala | Pausa, semáforo y alerta con causa registrada |
| CU8 | Responsable | Consultar historial | Trabajos, duración, fallas y uso de herramientas |

En la versión 0.3, CU2, CU5, CU6 y CU7 están construidos y probados contra el simulador. CU1 se cumple con archivos `.nc` ya generados: subir un `.kicad_pcb` es de la siguiente fase. CU3 se hace desde la página Máquina del tablero, sin instrucciones paso a paso ni checklist. CU4 tiene el código de la sonda, sin prueba en banco. CU8 no incluye el uso de herramientas.

La maqueta original de la interfaz está en `propuesta/figuras/d_app.png`. El tablero construido se describe en la sección 5.1.

## 4. Vista de sistema

Las secciones 4 a 12 describen lo que está construido al 1 de diciembre de 2026. En ellas, **[C]** quiere decir que así está en el código del repositorio y que pasa sus pruebas automáticas o la comprobación contra el simulador. Todo lo que depende de la fresadora real manejada desde la Pi, o del panel ya cableado, va como **[V]**: la fresadora todavía no se ha movido desde la Pi, los LED, el zumbador, el botón y el MPU-6050 del panel no están cableados, y nada se ha fresado con este sistema. Lo que quedó fuera de la demostración aparece rotulado como **siguiente fase**.

```mermaid
flowchart TB
  U["Celular o laptop"]
  subgraph PI["Raspberry Pi 5"]
    NR["Node-RED<br/>tablero, subida e historial"]
    DB[("MariaDB<br/>tablas fr_")]
    MQ["Mosquitto<br/>usuarios y ACL"]
    CTL["fresadora-control<br/>único dueño del USB"]
    FS[("Disco: biblioteca,<br/>diario y subidas")]
  end
  subgraph CAMPO["Junto a la máquina"]
    ESP["Panel ESP32<br/>botón, luz, zumbador, MPU-6050"]
    SRM["Roland SRM-20<br/>con su sensor de tapa"]
  end
  U -- "HTTP por Wi-Fi, con inicio de sesión" --> NR
  NR --> DB
  NR <--> MQ
  NR -- "archivo .nc subido" --> FS
  MQ <--> CTL
  CTL <--> FS
  MQ <-- "MQTT por Wi-Fi" --> ESP
  CTL -- "USB con pyusb" --> SRM
```

Cambios respecto a la versión 0.2: no hay servicio CAM ni carga de KiCad (siguiente fase, sección 5.2), la tapa se lee de la propia fresadora y no de un interruptor, la sonda Z0 va a un GPIO de la Pi y no hay extracción. [C]

### 4.1 Red [P]

Reutiliza la configuración ya operativa de la Pi. [C]

| Elemento | Valor |
|---|---|
| Hostname | `pi-iot-08` |
| Punto de acceso | SSID `IoT-08`, interfaz `wlan1`, IP `192.168.100.113` |
| Subred | `192.168.100.112/28`, clientes en `.114` a `.126` |
| Salida externa | `wlan0`, no requerida para operar |
| Tablero | `http://192.168.100.113:1880/dashboard` (entrada directa: `/dashboard/fresadora-trabajo`), con usuario y contraseña |
| Broker | `192.168.100.113:1883`, con autenticación y ACL, sin TLS |

```mermaid
flowchart TB
  subgraph AP["Red local IoT-08"]
    C["Celular o laptop<br/>.114 a .126"]
    E["ESP32<br/>.114 a .126"]
    P["Raspberry Pi 5<br/>.113"]
  end
  C -- "1880 HTTP" --> P
  E -- "1883 MQTT" --> P
  P -- "USB" --> S["SRM-20"]
  P -. "wlan0, opcional" .-> W["Red del campus"]
```

Los navegadores no hablan MQTT directamente. Solo llegan a Node-RED, y el puerto de MariaDB no se usa desde el celular.

## 5. Componentes

### 5.1 Node-RED

Flujos de Node-RED 5 con Dashboard 2.0, generados desde [`node-red/src/`](../node-red/src/) y descritos en [`node-red/README.md`](../node-red/README.md). Node-RED hace tres cosas y ninguna decide la seguridad. [C]

- **Tablero** con cuatro páginas: Biblioteca (subir `.nc`, vista previa, tiempo estimado, armar, borrar), Máquina (estado, posición, movimiento manual de 0.1, 1 o 10 mm, fijar origen XY y Z, ir al origen, vista, sondear Z0 si hay sonda), Trabajo (estado, avance aproximado, pausar, reanudar, cancelar, porcentajes de avance y husillo, vibración, «Liberar máquina») e Historial (trabajos y eventos desde MariaDB).
- **Traductor:** cada acción del tablero pasa por una lista blanca de acciones y campos ([`comando.js`](../node-red/src/funciones/comando.js)) y sale como una orden MQTT `{"v": 1, "id": <UUID>, "accion": ...}` hacia `maquina/cmd`, `trabajo/cmd` o `biblioteca/cmd`.
- **Carga de archivos:** `POST /fresadora/subir` (`multipart/form-data`, campo `archivo`, un `.nc` de hasta 8 MB). Guarda un temporal en `/var/lib/fresadora/subidas`, calcula el SHA-256, pide la validación a `fresadora-control` y responde con el resultado. Otros puntos de entrada: `GET /fresadora/preview/:sha`, `GET /fresadora/api/estado`, `GET /fresadora/api/historial` y `GET /fresadora/api/trabajo/:id/eventos`.
- **Historial:** es el único escritor de MariaDB y usa consultas parametrizadas (sección 7).
- **Avisos:** muestra los eventos de severidad `aviso` y `error` y las órdenes rechazadas. No toma decisiones de seguridad.

El tablero se probó con un navegador sin cabeza contra el simulador ([`prueba_tablero.mjs`](../node-red/tools/prueba_tablero.mjs)). No se ha probado en un teléfono real. [V]

### 5.2 Servicio CAM (siguiente fase)

**No está construido y no hay ningún servicio `fresadora-cam` en la Pi.** La generación de G-code desde KiCad quedó fuera de la demostración (sección 0). Hoy los archivos `.nc` se generan fuera de la Pi con el generador del equipo, `pcb2srm20.py`, y se suben ya hechos al tablero. Así se obtuvieron los archivos de la placa del panel ([`pcb/README.md`](../pcb/README.md)). [C]

La idea para la siguiente fase se conserva: [P]

| Etapa | Detalle |
|---|---|
| Entrada | `.kicad_pcb` de una capa, cobre en `B.Cu` [C] |
| Geometría | `pcbnew` y `shapely` [C] |
| Salida | Archivos `.nc` y vista previa |
| Bloqueos ya existentes en el generador | Detiene la generación si el aislamiento une redes o si el desbaste corta cobre [C] |

Debian 13 publica KiCad 9.0.2 para `arm64`, con `pcbnew.py` y `kicad-cli`. [C] Falta medir cuánto tarda la generación en la Pi. [V] El generador se tendría que adaptar antes de usarlo como servicio: separar las funciones de su línea de comandos, reportar avance y errores estructurados, y hacer configurables las reglas por placa. [P]

La validación que la versión 0.2 asignaba a este servicio (códigos permitidos, ASCII, CRLF y límites de carrera) sí está construida, dentro de `fresadora-control` (secciones 5.3 y 8.5). [C]

### 5.3 Control de corte (`fresadora-control`)

Servicio Python con `systemd`, único dueño del USB de la fresadora. Código en [`control/fresadora/`](../control/fresadora/). [C]

| Módulo | Función |
|---|---|
| [`service.py`](../control/fresadora/service.py) | Un solo hilo es dueño del dispositivo y da una vuelta cada 0.2 s: lee el estado, aplica las órdenes MQTT en cola, alimenta la máquina de estados, envía el siguiente trozo del trabajo (4096 bytes) y publica lo que cambió. Los manejadores MQTT solo encolan |
| [`states.py`](../control/fresadora/states.py) | Máquina de estados del trabajo, pura, sin entradas ni salidas (sección 8.3) |
| [`contract.py`](../control/fresadora/contract.py) | Nombres de tópicos, constructores de mensajes y filtro de órdenes duplicadas (sección 6) |
| [`gcode.py`](../control/fresadora/gcode.py) | Validación del G-code, reescritura en forma canónica, límites, tiempo estimado y vista previa (sección 8.5) |
| [`journal.py`](../control/fresadora/journal.py) | Diario local de eventos, un archivo JSON-lines por trabajo (sección 7) |
| [`probe.py`](../control/fresadora/probe.py) | Búsqueda de la superficie para la sonda Z0 (extra 1) |
| [`srm20.py`](../control/srm20.py) | Protocolo de la fresadora: clase `Machine` y transporte de Windows |
| [`usb_linux.py`](../control/usb_linux.py) | Transporte `pyusb` para la Pi (sección 10.2) |
| [`sim.py`](../control/sim.py) | Simulador `SimMachine`, que responde como lo hizo la máquina en las capturas de VPanel |

- Mantiene la máquina de estados del trabajo y aplica los bloqueos de la sección 9.
- Envía el G-code, lee posición y estado, y ejecuta pausa, reanudación y cancelación comprobando contra el estado de la fresadora que la orden surtió efecto.
- Valida los archivos subidos y es el único que escribe en la biblioteca.
- Publica estado y eventos, y conserva un diario local en `/var/lib/fresadora/diario/`.
- No necesita MariaDB ni Node-RED durante un trabajo.

La lógica está separada del acceso al dispositivo por el protocolo `Transport` de `srm20.py`, con tres implementaciones: `PyUsbDevice` (Linux), `UsbPrintDevice` (Windows) y `SimMachine` (simulador). El servicio arranca con `--sim` para usar el simulador. Así se construyó y probó todo antes de conectar la fresadora a la Pi. [C]

El servicio corre hoy en la Pi **en modo simulador**. El mismo código contra la fresadora real desde la Pi no se ha ejecutado. [V]

**Sonda Z0 (extra 1).** Lee un contacto en un GPIO de la Pi (`PROBE_GPIO`, con `gpiozero`), para que el Wi-Fi no intervenga. Con el husillo apagado y la máquina libre, baja en pasos de 0.1 mm hasta tocar, sube 0.2 mm, vuelve a bajar en pasos de 0.01 mm, y fija el origen Z en el punto de contacto más `PROBE_OFFSET_MM` (0.08 mm por omisión). Se niega a empezar si la sonda ya marca contacto, aborta y regresa a la altura inicial tras 3 mm sin contacto, y nunca baja del límite inferior de Z. El algoritmo tiene pruebas automáticas [C]; falta la prueba en banco, comprobar la continuidad eléctrica entre herramienta, chasis y tierra de la Pi, y ajustar el desplazamiento contra el método del papel. [V]

### 5.4 Panel ESP32 [P]

Firmware en MicroPython 1.29.0, en [`esp32/`](../esp32/): [`main.py`](../esp32/main.py) (Wi-Fi, MQTT, pines, *watchdog*) y [`panel_logic.py`](../esp32/panel_logic.py) (lógica pura, probada en la PC). El panel nunca le manda nada a la fresadora: solo publica en `R/panel/*`, y `fresadora-control` decide. [C]

**Estado del hardware:** el firmware está grabado en la placa, y la conexión, el latido, la última voluntad y la reconexión se probaron con la placa sola [C]. Los LED, el zumbador, el botón y el MPU-6050 **no están cableados**, así que nada de lo que sigue se ha probado con sus componentes. [V] La lista de comprobación es [`esp32/PRUEBA-EN-BANCO.md`](../esp32/PRUEBA-EN-BANCO.md).

| Elemento | Parte | Pin | Tópico |
|---|---|---|---|
| Botón de inicio y reanudación | Pulsador a GND, con pull-up externo de 4.7 a 10 kΩ y 100 nF | GPIO26 | `panel/boton` |
| Luz | LED verde, ámbar y rojo, con 330 Ω cada uno | GPIO16, 17, 18 | `panel/cmd` |
| Zumbador pasivo | PWM por transistor NPN, 1 kΩ a la base y 10 kΩ del pin a GND | GPIO19 | `panel/cmd` |
| Vibración | MPU-6050 (GY-521), I2C a 100 kHz | SDA 21, SCL 22 | `panel/vibracion` |
| Presencia | Latido cada segundo y última voluntad | | `panel/latido`, `panel/estado` |

No se usa ningún pin de arranque del ESP32. El cableado completo y sus cuatro advertencias están en [`esp32/README.md`](../esp32/README.md).

**Botón.** Cuenta como pulsación solo tras 5 lecturas seguidas en bajo que abarquen 45 ms. Cada pulsación se publica con QoS 1, un `id` único y el último `armado_id` recibido. En cada pérdida del broker el panel olvida el `armado_id` y descarta la pulsación pendiente, de modo que una pulsación nunca sale con un armado aprendido antes de una desconexión. [C]

**Vibración.** El firmware lee la aceleración a unos 200 Hz (rango ±8 g) y publica cada segundo el RMS y el pico de la diferencia entre la magnitud y 1 g. Es solo informativa: `fresadora-control` puede emitir un aviso si el pico supera `VIBRATION_ALERT_G`, pero ese umbral viene apagado (0) porque no está calibrado, y nunca pausa el trabajo. Sin sensor conectado el panel sigue funcionando y lo informa con `"mpu": false` en el latido. [C] Falta medir una línea base con la fresadora y comprobar que el muestreo se sostiene con el sensor real. [V]

**Luz y zumbador.**

| Luz | Significado | Valor de `luz` |
|---|---|---|
| Verde fija | Lista, o trabajo terminado | `verde` |
| Ámbar fija | Requiere acción de la persona: armado en espera del botón, o pausa | `ambar` |
| Roja fija | Cortando, no abrir. También mientras se cancela | `rojo` |
| Roja intermitente | Falla: se perdió la fresadora | `rojo_parpadeo` |
| Ámbar intermitente | El panel no tiene comunicación con la Pi | La decide el panel |
| Destello verde cada 2 s | Conectado, pero control aún no le ha dicho qué mostrar | La decide el panel |

| `buzzer` | Sonido | Cuándo |
|---|---|---|
| `armado` | Un pitido corto | Trabajo armado o rearmado, en espera del botón |
| `pausa` | Un tono grave de 0.4 s | Pausa |
| `fin` | Dos tonos | Trabajo terminado |

**Placa del panel (extra 2).** Diseño de una capa generado por programa, con ERC y DRC sin infracciones y G-code aceptado por el validador del proyecto [C]. No se ha fresado ni armado, y supone medidas del DevKit que no se han tomado (sección 14). [V] Detalle en [`pcb/README.md`](../pcb/README.md).

**Siguiente fase:** relé o SSR para la extracción, torreta industrial en lugar de los LED y pantalla OLED. El interruptor reed de la tapa se eliminó de forma definitiva, porque la fresadora ya informa su tapa.

### 5.5 Materiales y costo estimado

| Parte | Costo aproximado | Nota |
|---|---:|---|
| Raspberry Pi 5, 8 GB | US$175 | Ya se cuenta con una Pi 5, falta confirmar su memoria |
| ESP32 DevKit | US$10 | Ya se cuenta con uno |
| Sensores, botón, cableado | US$15 | Estimado sin cotizar |
| **Total usado en la propuesta** | **≈ US$200** | No incluye la SRM-20 |

La torreta, el relé y el extractor son de la siguiente fase. Deben cotizarse aparte si se agregan, y podrían elevar ese total. [V]

## 6. Contrato MQTT

Raíz: `ibero/iot/alumno08/fresadora`, abreviada aquí como `R`. Esta sección sale de [`contract.py`](../control/fresadora/contract.py), [`service.py`](../control/fresadora/service.py), [`panel_logic.py`](../esp32/panel_logic.py), [`main.py`](../esp32/main.py) y la ACL instalada. [C]

### 6.1 Tópicos

«NR» es Node-RED, que además se suscribe a `R/#` completo con QoS 1 para alimentar el tablero.

| Tópico | Publica | Se suscribe | QoS | Retenido | Contenido |
|---|---|---|:-:|:-:|---|
| `R/servicio/control` | Control | NR | 1 | Sí | Texto `en_linea` o `desconectado`. Es la última voluntad del servicio |
| `R/maquina/estado` | Control | NR | 1 | Sí | Estado de la fresadora, cada vez que cambia (6.2) |
| `R/maquina/cmd` | NR | Control | 1 | No | Órdenes de preparación (6.3) |
| `R/trabajo/cmd` | NR | Control | 1 | No | Órdenes del trabajo (6.3) |
| `R/trabajo/estado` | Control | NR | 1 | Sí | Estado completo del trabajo (6.2) |
| `R/trabajo/progreso` | Control | NR | 0 | No | Avance aproximado, cada segundo mientras hay un trabajo en la máquina (6.2) |
| `R/trabajo/evento` | Control | NR | 1 | No | Evento con UUID (6.4) |
| `R/biblioteca/cmd` | NR | Control | 1 | No | `validar` y `borrar` (6.3) |
| `R/biblioteca/evento` | Control | NR | 1 | No | Resultado de `validar` o `borrar`, con el mismo `id` de la orden (6.2) |
| `R/panel/estado` | ESP32 | Control, NR | 1 | Sí | Texto `en_linea` o `desconectado`. Es la última voluntad del panel |
| `R/panel/latido` | ESP32 | Control, NR | 0 | No | `{"v", "seq", "uptime_ms", "mpu"}`, cada segundo |
| `R/panel/boton` | ESP32 | Control | 1 | No | `{"v", "id", "armado_id"}` |
| `R/panel/vibracion` | ESP32 | Control, NR | 0 | No | `{"v", "seq", "rms_g", "pico_g"}`, cada segundo si hay MPU-6050 |
| `R/panel/cmd` | Control | ESP32, NR | 1 | No | `{"v", "id", "luz", "buzzer", "armado_id"}` |
| `R/sim/cmd` | Usuario `control` | Control, solo con `--sim` | 1 | No | Maneja el simulador (6.3). No existe en modo real |

### 6.2 Mensajes de estado

Todos los mensajes JSON llevan `"v": 1`.

| Tópico | Campos |
|---|---|
| `maquina/estado`, sin fresadora | `conectada: false`, `lista: false`, `descripcion: "desconectada"`, `tapa: "desconocida"` |
| `maquina/estado`, con fresadora | `conectada`, `lista` (libre para mover o armar), `palabra` (palabra de estado), `flags`, `descripcion`, `tapa` (`abierta` o `cerrada`), `husillo`, `inicializando`, `posicion_mm`, `posicion_trabajo_mm`, `origen_mm`, `limites_mm`, `avance_mm_min`, `lectura_husillo`, `override_avance`, `override_husillo`, `sonda` (hay sonda configurada) y, solo con el simulador, `simulador: true` |
| `trabajo/estado` | `estado` (`LISTO`, `ARMADO`, `CORTANDO`, `PAUSADO` o `FALLA`), `trabajo_id`, `motivo`, `reanudando`, `archivo` (metadatos del archivo armado, o `null`), `panel_en_linea`, `condiciones` (`maquina_lista`, `tapa_cerrada`, `panel_en_linea`), `expira_en_s` (solo en `ARMADO`), `puede_reanudar`, `maquina_ocupada_sin_trabajo`, `cancelando` |
| `trabajo/progreso` | `trabajo_id`, `fraccion`, `transcurrido_s`, `estimado_s`, `restante_s`, `bytes_enviados`, `bytes_totales`, `posicion_mm`, `aproximado: true` |
| `biblioteca/evento`, `validar` | `id`, `accion`, `ok`, `motivo`, `nombre`, `sha256` y, si fue aceptado, `bytes`, `segundos_estimados`, `min_mm`, `max_mm`, `lineas`, `husillo`, `corte_mm`, `vista_previa` |
| `biblioteca/evento`, `borrar` | `id`, `accion`, `ok`, `sha256` |
| `panel/cmd` | `id` (UUID), `luz` (`verde`, `ambar`, `rojo` o `rojo_parpadeo`), `buzzer` (`armado`, `pausa`, `fin` o `null`), `armado_id` (o `null`) |

La fresadora no informa avance. `fraccion` es el menor entre el tiempo transcurrido sobre el tiempo estimado y los bytes aceptados sobre el total, con tope de 0.99, y por eso el tablero siempre lo muestra como aproximado. [C]

### 6.3 Órdenes aceptadas

Toda orden lleva `v`, `id` y `accion`. Una orden sin `id` o sin `accion`, o con una acción desconocida, produce un evento `rechazado`.

| Tópico | `accion` | Campos | Condición |
|---|---|---|---|
| `maquina/cmd` | `jog` | `eje` (`x`, `y` o `z`), `mm` (distinto de cero, hasta ±50; el tablero solo ofrece 0.1, 1 y 10) | Máquina libre |
| | `origen_xy`, `origen_z` | | Máquina libre |
| | `ir_origen` | `ejes` (`xy` o `z`) | Máquina libre |
| | `view` | | Máquina libre |
| | `sondear` | | Máquina libre, sonda configurada y husillo apagado |
| | `override` | `avance` (10 a 200, en pasos de 10) y/o `husillo` (16 a 100) | Solo con un trabajo en la máquina |
| `trabajo/cmd` | `armar` | `archivo_sha256` | Sección 9.2 |
| | `pausar` | | Estado `CORTANDO` |
| | `reanudar` | | Estado `PAUSADO`, tapa cerrada y panel en línea |
| | `cancelar` | | Hay un trabajo armado o en la máquina, o la fresadora quedó con un trabajo sin supervisión |
| | `reenviar_diario` | `trabajos` (1 a 100, por omisión 5) | Ninguna. Vuelve a publicar los eventos del diario |
| `biblioteca/cmd` | `validar` | `ruta`, `sha256`, `nombre` | La ruta debe estar en la carpeta de subidas |
| | `borrar` | `sha256` | El archivo no está en uso |
| `sim/cmd` | `abrir_tapa`, `cerrar_tapa`, `desconectar`, `reconectar` | | Solo simulador |
| | `superficie` | `z_mm` (superficie falsa para la sonda) | Solo simulador |

«Máquina libre» quiere decir: trabajo en `LISTO`, fresadora conectada, inicio terminado, estado de reposo y ninguna cancelación en curso. Los movimientos se rechazan además si el destino sale de los límites que informa la propia fresadora (`plan_jog` en `srm20.py`).

### 6.4 Eventos en `trabajo/evento`

Cada evento es `{"v", "id", "tipo", "severidad", "detalle", "trabajo_id", "creado"}`. `id` es un UUID, `creado` es la hora UTC en ISO 8601 con milisegundos, y `trabajo_id` es `null` en los eventos que no pertenecen a un trabajo. Los eventos `armado`, `iniciado`, `terminado`, `cancelado` y `falla` llevan en `detalle` el nombre y el SHA-256 del archivo. Los tres últimos llevan también `segundos_corte` y `bytes_enviados`.

| `tipo` | Severidad | Cuándo |
|---|---|---|
| `armado` | info | Trabajo armado. `detalle.expira_s` = 60 |
| `armado_expirado` | aviso | Pasaron 60 s sin el botón |
| `desarmado` | info o aviso | Se canceló el armado (`motivo: usuario`, info) o se perdió una condición (`maquina_no_lista`, `tapa_abierta`, `panel_fuera_de_linea`, `overrides_no_100`, `usb`; aviso) |
| `boton_ignorado` | info | Botón sin armado, con un `armado_id` que no es el vigente, o con el armado ya vencido |
| `iniciado` | info | El botón inició el corte |
| `pausado` | info o aviso | `motivo`: `usuario` (info), `tapa`, `panel` o `maquina` (aviso) |
| `rearmado` | info | `reanudar` aceptado: se espera el botón |
| `rearmado_cancelado` | aviso | El rearmado se perdió: `tiempo_agotado`, `tapa` o `panel` |
| `reanudado` | info | El botón reanudó el corte |
| `terminado` | info | La fresadora terminó el trabajo |
| `cancelado` | aviso | Se canceló un trabajo que estaba en la máquina |
| `falla` | error | Se perdió el USB con un trabajo en la máquina (`motivo: usb`) |
| `interrumpido` | error | El servicio arrancó y halló un trabajo abierto en el diario (`motivo: reinicio_del_servicio`) |
| `trabajo_huerfano` | aviso | La fresadora tenía un trabajo sin supervisión y el servicio lo pausó |
| `maquina_liberada` | aviso | Se canceló ese trabajo sin supervisión |
| `maquina_desconectada` | error | Se perdió el USB sin trabajo, o no había fresadora al arrancar |
| `maquina_reconectada` | info | La fresadora volvió y terminó su inicio |
| `error_maquina` | error | La fresadora rechazó o no confirma una orden |
| `rechazado` | aviso o error | Orden que no se ejecutó, con `comando` y `motivo`. Es error cuando la rechazó la fresadora |
| `origen_fijado` | info | Se fijó el origen XY o Z |
| `override` | info | Se cambió el porcentaje de avance o de husillo |
| `z0_medido` | info | La sonda halló la superficie |
| `z0_fallido` | aviso | La sonda no halló la superficie o ya marcaba contacto |
| `vibracion_alta` | aviso | Pico sobre el umbral, a lo más uno cada 30 s. El umbral viene apagado |

### 6.5 Reglas

- Una orden nunca se retiene. Además, `fresadora-control` descarta cualquier mensaje retenido que no sea `panel/estado`, para que un latido, un botón o una orden no se repitan al reconectar.
- Toda orden lleva `id`, y el servicio ignora las repetidas (recuerda las últimas 256), porque QoS 1 puede entregar dos veces. El botón tiene su propio filtro por `id` de pulsación, y el panel descarta las órdenes `panel/cmd` repetidas.
- El panel cuenta como en línea solo si su último `latido` tiene menos de 3 s. El `en_linea` retenido no basta. Un `desconectado` lo saca de línea al instante.
- Se ignoran los mensajes de más de 64 KB.
- Las contraseñas viven en archivos de entorno con modo `600` en la Pi y en `secrets.py` en el ESP32, nunca en el repositorio.

### 6.6 Usuarios y ACL

Un usuario por cliente, según [`fresadora.acl`](../control/deploy/mosquitto/fresadora.acl). [C]

| Usuario | Quién lo usa | Puede leer | Puede publicar |
|---|---|---|---|
| `control` | `fresadora-control` | `R/#` | `R/#` |
| `nodered` | Node-RED | `R/#` | Solo `R/maquina/cmd`, `R/trabajo/cmd` y `R/biblioteca/cmd` |
| `panel` | ESP32 | Solo `R/panel/cmd` | Solo `R/panel/estado`, `R/panel/latido`, `R/panel/boton` y `R/panel/vibracion` |
| Usuario de las prácticas anteriores | Flujos previos del curso | `#` | `#` |

La consecuencia que importa: el tablero no puede fingir el botón, porque `nodered` no tiene permiso de publicar en `R/panel/boton`. La comprobación de punta a punta lo intenta y verifica que el mensaje no llega. La excepción es el usuario de las prácticas anteriores, que conserva acceso total porque al activar una ACL hay que declararlo. Quien tenga esa contraseña, o la de `control`, queda fuera de esta protección.

### 6.7 Ejemplos

```jsonc
// R/trabajo/cmd
{"v": 1, "id": "3f6c1d0e-8a57-4b0e-9d0a-1c2b3a4d5e6f", "accion": "armar",
 "archivo_sha256": "<64 caracteres hexadecimales>"}
```

```jsonc
// R/trabajo/estado
{"v": 1, "estado": "ARMADO", "trabajo_id": 42, "motivo": null, "reanudando": false,
 "archivo": {"sha256": "<sha256>", "nombre": "air-test.nc", "segundos_estimados": 35.0},
 "panel_en_linea": true,
 "condiciones": {"maquina_lista": true, "tapa_cerrada": true, "panel_en_linea": true},
 "expira_en_s": 57, "puede_reanudar": false,
 "maquina_ocupada_sin_trabajo": false, "cancelando": false}
```

```jsonc
// R/panel/cmd
{"v": 1, "id": "<uuid>", "luz": "ambar", "buzzer": "armado", "armado_id": "<32 hexadecimales>"}
```

```jsonc
// R/panel/boton
{"v": 1, "id": "b-5d1a2b8d-3", "armado_id": "<32 hexadecimales>"}
```

```jsonc
// R/trabajo/evento
{"v": 1, "id": "<uuid>", "tipo": "pausado", "severidad": "aviso",
 "detalle": {"motivo": "tapa"}, "trabajo_id": 42, "creado": "2026-12-01T05:50:12.345Z"}
```

Los valores de los ejemplos son ilustrativos. `archivo` incluye además los metadatos que se guardaron al validar.

## 7. Datos

Los metadatos van en MariaDB y los archivos en disco, para no guardar binarios grandes en la base.

### 7.1 Archivos en la Pi

```text
/var/lib/fresadora/
  trabajos/<sha256>.nc      G-code ya validado y reescrito en forma canónica
  trabajos/<sha256>.png     vista previa de la trayectoria
  trabajos/<sha256>.json    metadatos: nombre, bytes, tiempo estimado, límites, líneas
  subidas/                  temporales de la carga; control los borra al validarlos
  diario/<trabajo_id>.jsonl eventos de cada trabajo, uno por línea
  diario/0.jsonl            eventos que no pertenecen a un trabajo (rota al pasar de 1 MB)
  diario/siguiente          contador de trabajo_id
```

El diario es la fuente de verdad. Cada evento se escribe y se fuerza a disco antes de publicarse, y `trabajo_id` lo asigna `fresadora-control` desde el contador, que nunca reutiliza un número aunque se borren archivos. [C]

### 7.2 Tablas

Cuatro tablas con el prefijo `fr_` en la base `iot08`, tal como están en [`db/schema.sql`](../db/schema.sql). [C]

```mermaid
erDiagram
  FR_ARCHIVO ||--o{ FR_TRABAJO : "se usa en"
  FR_TRABAJO ||--o{ FR_EVENTO : registra
  FR_TRABAJO ||--o{ FR_LECTURA : acumula
  FR_ARCHIVO {
    int id PK
    varchar nombre
    char sha256 UK
    int bytes
    float segundos_estimados
    float ancho_mm
    float alto_mm
    float z_min_mm
    datetime creado
  }
  FR_TRABAJO {
    int id PK
    int archivo_id FK
    varchar estado
    varchar z0_metodo
    datetime inicio
    datetime fin
    varchar motivo
  }
  FR_EVENTO {
    char id PK
    int trabajo_id FK
    varchar tipo
    varchar severidad
    json detalle
    datetime creado
  }
  FR_LECTURA {
    bigint id PK
    int trabajo_id FK
    float rms_g
    float pico_g
    datetime creado
  }
```

| Tabla | Columnas | Llaves |
|---|---|---|
| `fr_archivo` | `id` INT UNSIGNED AUTO_INCREMENT, `nombre` VARCHAR(255), `sha256` CHAR(64), `bytes` INT UNSIGNED, `segundos_estimados` FLOAT, `ancho_mm` FLOAT NULL, `alto_mm` FLOAT NULL, `z_min_mm` FLOAT NULL, `creado` DATETIME(3) | PK `id`, único `sha256` |
| `fr_trabajo` | `id` INT UNSIGNED **sin** AUTO_INCREMENT, `archivo_id` INT UNSIGNED NULL, `estado` VARCHAR(16) con valor inicial `armado`, `z0_metodo` VARCHAR(16) NULL, `inicio` DATETIME(3) NULL, `fin` DATETIME(3) NULL, `motivo` VARCHAR(255) NULL | PK `id`, índice `inicio`, FK `archivo_id` → `fr_archivo` (ON DELETE SET NULL) |
| `fr_evento` | `id` CHAR(36), `trabajo_id` INT UNSIGNED NULL, `tipo` VARCHAR(32), `severidad` VARCHAR(8), `detalle` JSON NULL, `creado` DATETIME(3) | PK `id`, índices (`trabajo_id`, `creado`) y `creado`, FK `trabajo_id` → `fr_trabajo` (ON DELETE SET NULL) |
| `fr_lectura` | `id` BIGINT UNSIGNED AUTO_INCREMENT, `trabajo_id` INT UNSIGNED NULL, `rms_g` FLOAT, `pico_g` FLOAT, `creado` DATETIME(3) | PK `id`, índices (`trabajo_id`, `creado`) y `creado`, FK `trabajo_id` → `fr_trabajo` (ON DELETE SET NULL) |

Las cuatro son InnoDB con `utf8mb4`. `fr_trabajo.id` es el `trabajo_id` que asigna `fresadora-control`, y `fr_evento.id` es el UUID del evento. No hay tablas de diseños, pasadas planeadas ni herramientas: eran parte del flujo desde KiCad y quedan para la siguiente fase.

### 7.3 Cómo las llena Node-RED

Node-RED es el único que escribe, con el usuario `iot08@localhost`, que solo tiene permisos de datos (SELECT, INSERT, UPDATE, DELETE) sobre estas tablas. [C]

- **Eventos** ([`cola.js`](../node-red/src/funciones/cola.js)). Cada `trabajo/evento` entra a una cola que escribe uno a la vez y en orden de llegada. Para cada evento: `INSERT IGNORE` en `fr_trabajo` si trae `trabajo_id`, `INSERT IGNORE` en `fr_evento` por su UUID y, solo si el evento era nuevo, la actualización de `fr_trabajo`:

  | Evento | Cambio en `fr_trabajo` |
  |---|---|
  | `armado` | `archivo_id` (por el SHA-256 del evento) y `z0_metodo` (`sonda` o `manual`, si se fijó Z0 en la sesión) |
  | `iniciado` | `inicio`, `estado = cortando` |
  | `pausado`, `rearmado_cancelado` | `estado = pausado` |
  | `reanudado` | `estado = cortando` |
  | `terminado`, `cancelado`, `falla`, `interrumpido` | `estado` igual al tipo del evento, `fin`, `motivo` |
  | `armado_expirado`, `desarmado` | `estado = expirado` o `desarmado`, `fin`, `motivo`, solo si el trabajo nunca inició |

- **Reenvío del diario.** Al arrancar Node-RED, y cada vez que su conexión MQTT se recupera, publica `trabajo/cmd reenviar_diario {"trabajos": 20}`. Control vuelve a publicar los eventos de sus últimos trabajos, y como la llave es el UUID lo repetido no inserta ni actualiza nada. Así entra al historial lo que pasó mientras Node-RED o MariaDB estaban caídos.
- **Biblioteca** ([`archivo.js`](../node-red/src/funciones/archivo.js)). Un `biblioteca/evento` de `validar` aceptado hace `INSERT ... ON DUPLICATE KEY UPDATE` con llave `sha256`. Uno de `borrar` hace `DELETE`.
- **Vibración** ([`lectura.js`](../node-red/src/funciones/lectura.js)). Con un trabajo en la máquina se guarda cada lectura, una por segundo, con su `trabajo_id`. En reposo se guarda 1 de cada 10, con `trabajo_id` nulo, y una vez al día se borran las de reposo con más de 7 días.
- **Horas.** Todas las columnas `creado`, `inicio` y `fin` se guardan en UTC. El tablero las recibe como milisegundos Unix y las muestra en la hora local del teléfono.

## 8. Comportamiento

### 8.1 Subir un archivo

```mermaid
sequenceDiagram
  actor U as Operador
  participant N as Node-RED
  participant C as fresadora-control
  participant D as MariaDB
  U->>N: POST /fresadora/subir con un .nc
  N->>N: Guarda un temporal y calcula SHA-256
  N->>C: biblioteca/cmd validar (ruta, sha256, nombre)
  C->>C: Comprueba hash, valida y reescribe el G-code
  alt Aceptado
    C->>C: Guarda .nc, .png y .json en la biblioteca
    C->>N: biblioteca/evento ok con tiempo y límites
    N->>D: Inserta o actualiza fr_archivo
    N-->>U: Aparece con vista previa y tiempo estimado
  else Rechazado
    C->>N: biblioteca/evento con el motivo
    N-->>U: Motivo del rechazo
  end
```

Los mensajes entre Node-RED y `fresadora-control` pasan por el broker, aunque los diagramas lo omiten. La carga desde KiCad con generación de pasadas es de la siguiente fase (sección 8.6).

### 8.2 Ejecutar un trabajo

Un trabajo es un archivo `.nc`. El botón solo vale para el armado vigente: el `armado_id` impide que una pulsación vieja, entregada tarde, arranque otro trabajo.

```mermaid
sequenceDiagram
  actor O as Operador
  participant N as Node-RED
  participant C as fresadora-control
  participant E as Panel ESP32
  participant S as SRM-20
  O->>N: En Máquina, mover y fijar origen XY y Z
  N->>C: maquina/cmd (cada una con confirmación)
  C->>S: Movimiento u origen
  O->>N: En Biblioteca, Armar y confirmar
  N->>C: trabajo/cmd armar
  C->>S: Porcentajes a 100, lee origen y límites
  C->>C: Revalida el archivo y comprueba que cabe
  C->>E: panel/cmd ámbar, pitido y armado_id
  O->>E: Pulsa el botón físico
  E->>C: panel/boton con armado_id
  C->>E: panel/cmd rojo
  C->>S: G-code en trozos
  loop Durante el corte
    S-->>C: Estado y posición, cada 0.2 s
    E-->>C: Latido y vibración, cada segundo
    C-->>N: Estado, progreso y eventos
  end
  C->>E: panel/cmd verde y pitido de fin
  C-->>N: Evento terminado
```

### 8.3 Estados del trabajo

Tal como están en [`states.py`](../control/fresadora/states.py) y [`service.py`](../control/fresadora/service.py). [C] Probado con pruebas automáticas y contra el simulador. En la fresadora real, [V].

```mermaid
stateDiagram-v2
  [*] --> LISTO
  LISTO --> ARMADO: armar con las condiciones cumplidas
  ARMADO --> CORTANDO: botón con el armado_id vigente
  ARMADO --> LISTO: 60 s sin botón, condición perdida o cancelar
  CORTANDO --> PAUSADO: pausar, tapa, panel o máquina
  PAUSADO --> ARMADO: reanudar, con tapa cerrada y panel en línea
  ARMADO --> PAUSADO: rearmado que vence o pierde tapa o panel
  CORTANDO --> LISTO: terminado o cancelar
  PAUSADO --> LISTO: cancelar
  LISTO --> FALLA: se pierde el USB
  ARMADO --> FALLA: se pierde el USB
  CORTANDO --> FALLA: se pierde el USB
  PAUSADO --> FALLA: se pierde el USB
  FALLA --> LISTO: la fresadora vuelve y termina su inicio
```

`ARMADO` se usa dos veces: para iniciar un trabajo (`reanudando: false`) y para reanudar uno pausado (`reanudando: true`). No existen estados separados para terminado o cancelado: el trabajo vuelve a `LISTO` y el resultado queda en el evento.

| Desde | Disparador | Hacia | Qué hace el servicio |
|---|---|---|---|
| `LISTO` | `trabajo/cmd armar` con todas las condiciones de la sección 9.2 | `ARMADO` | Nuevo `trabajo_id` y `armado_id`, evento `armado`, luz ámbar y pitido. El armado vence en 60 s |
| `LISTO` | `armar` sin alguna condición, o con otro trabajo presente | `LISTO` | Evento `rechazado` con el motivo |
| `ARMADO` | `panel/boton` con el `armado_id` vigente, dentro de los 60 s | `CORTANDO` | Porcentajes a 100, empieza a enviar el archivo, evento `iniciado`, luz roja |
| `ARMADO` | Botón con otro `armado_id`, o vencido | `ARMADO` | Evento `boton_ignorado`. Una pulsación repetida con el mismo `id` no hace nada |
| `ARMADO` | Pasan 60 s | `LISTO` | Evento `armado_expirado`, luz verde |
| `ARMADO` | Se pierde una condición: máquina no lista, tapa abierta, panel fuera de línea o porcentajes distintos de 100 | `LISTO` | Evento `desarmado` con el motivo |
| `ARMADO` | `trabajo/cmd cancelar` | `LISTO` | Evento `desarmado`, motivo `usuario`. Nada se movió |
| `CORTANDO` | `trabajo/cmd pausar` | `PAUSADO`, motivo `usuario` | Envía la pausa a la fresadora y comprueba que tomó efecto |
| `CORTANDO` | La fresadora informa tapa abierta | `PAUSADO`, motivo `tapa` | No envía nada: la fresadora se pausa sola |
| `CORTANDO` | Último latido del panel con 3 s o más, o `panel/estado desconectado` | `PAUSADO`, motivo `panel` | Envía la pausa a la fresadora |
| `CORTANDO` | La fresadora informa pausa sin que se le pidiera (por ejemplo, la tapa se abrió y cerró entre dos lecturas) | `PAUSADO`, motivo `maquina` | No envía nada. Se ignora durante 2 s después de reanudar |
| `CORTANDO` | Todos los bytes enviados y la fresadora de vuelta en reposo | `LISTO` | Evento `terminado`, luz verde y pitido de fin |
| `PAUSADO` | `trabajo/cmd reanudar`, con tapa cerrada y panel en línea | `ARMADO`, `reanudando: true` | Nuevo `armado_id`, evento `rearmado`, pitido. Conserva el motivo de la pausa. Vence en 60 s |
| `PAUSADO` | `reanudar` con la tapa abierta o el panel fuera de línea | `PAUSADO` | Evento `rechazado` (`tapa_abierta` o `panel_fuera_de_linea`) |
| `ARMADO` reanudando | Botón con el `armado_id` vigente | `CORTANDO` | Envía la reanudación a la fresadora, evento `reanudado`, luz roja |
| `ARMADO` reanudando | La fresadora rechaza la reanudación | `PAUSADO`, motivo `tapa` o `maquina` | Evento `error_maquina`. No se anuncia `reanudado` |
| `ARMADO` reanudando | Pasan 60 s, se abre la tapa o se pierde el panel | `PAUSADO` | Evento `rearmado_cancelado` (`tiempo_agotado`, `tapa` o `panel`) |
| `CORTANDO`, `PAUSADO` o `ARMADO` reanudando | `trabajo/cmd cancelar` | `LISTO`, con `cancelando: true` | Evento `cancelado` y secuencia de cancelación, descrita abajo |
| Cualquiera | Error de USB, o fresadora apagada o desconectada | `FALLA`, motivo `usb` | Evento `falla` si había un trabajo en la máquina, `desarmado` si solo estaba armado, `maquina_desconectada` si no había nada. Luz roja intermitente. No reintenta el trabajo |
| `FALLA` | El servicio reabre el USB (lo intenta cada 2 s), espera el fin del inicio de la fresadora y relee origen y límites | `LISTO` | Evento `maquina_reconectada`. **Nunca reanuda** |

**Cancelación con verificación.** El estado pasa a `LISTO` de inmediato, pero `trabajo/estado` lleva `cancelando: true` hasta que la fresadora deja de informar un trabajo. Mientras tanto la máquina no cuenta como lista, no se puede armar ni mover, el tablero muestra CANCELANDO y la luz del panel se queda en rojo en vez de verde. El servicio sigue la secuencia de VPanel: pausa si no estaba pausada, orden de cancelar y, cuando la fresadora informa «cancelado» y la tapa está cerrada, la orden que la saca de la pausa. Si la fresadora rechaza una orden, la repite cada segundo. Si en 15 s no confirma, emite `error_maquina`. Lo mismo vale para una pausa: mientras el servicio diga `PAUSADO` y la fresadora siga sin informar pausa, reenvía la orden cada segundo y avisa al quinto intento fallido. La intención es no decir nunca «pausado» o «libre» mientras la máquina corta. [C] Los tiempos reales en la fresadora están por medir. [V]

**Reinicio del servicio con un trabajo abierto.** Al arrancar, el servicio busca en el diario el último trabajo con `iniciado` y sin evento final. Si lo halla, publica `interrumpido` y no lo reanuda. Si además la fresadora sigue con ese trabajo, queda como trabajo sin supervisión: el servicio lo pausa, publica `trabajo_huerfano` y `maquina_ocupada_sin_trabajo: true`, y el tablero ofrece «Liberar máquina», que envía `trabajo/cmd cancelar` y ejecuta la secuencia de cancelación (evento `maquina_liberada`). Lo mismo ocurre si solo se desconectó el cable USB y la fresadora conservó su trabajo. [C] En la fresadora real, [V].

### 8.4 Pasadas de una placa

Una placa completa son varios archivos. Hoy cada pasada es un archivo de la biblioteca y un trabajo aparte: la persona cambia la herramienta, vuelve a fijar Z0 desde la página Máquina y arma el siguiente. El asistente que encadena las pasadas y guía los cambios de herramienta es de la siguiente fase. [C]

Tiempos calculados desde el G-code de la placa de ejemplo con avance programado y movimientos rápidos a 1,800 mm/min. No incluyen aceleración, cambios de herramienta ni ajustes. [C]

| # | Pasada | Herramienta | Z0 | Tiempo |
|:-:|---|---|:-:|---:|
| 1 | Pistas | V-bit de 30° | Nuevo | 13.8 min |
| 2 | Detalle | Mismo V-bit | Se conserva | 2.6 min |
| 3 | Limpieza | Fresa de 0.8 mm | Nuevo | 14.6 min |
| 4 | Acabado paralelo | Misma fresa | Se conserva | 16.7 min |
| 5 | Barrenos | Misma fresa | Se conserva | 6.0 min |
| 6 | Cepillado | Cepillo | Nuevo | 3.7 min |
| 7 | Contorno | Fresa de 0.8 mm | Nuevo | 3.6 min |
| | **Total** | **4 montajes** | **4 ajustes** | **61.1 min** |

Según las notas del 30 de octubre de 2026, el acabado paralelo y el cepillado aún no se habían probado en máquina. Debe comprobarse si ya hay resultados nuevos. [V] Las pasadas de la placa del panel y sus tiempos están en [`pcb/README.md`](../pcb/README.md).

### 8.5 Reglas del G-code [C]

Las aplica [`gcode.py`](../control/fresadora/gcode.py) al subir un archivo y otra vez al armarlo. Es una lista blanca estricta: lo que la fresadora podría leer de otro modo que el validador se rechaza, no se adivina.

- Solo `G00 G01 G21 G90 G54 M03 M05 M30`, la palabra `F` y coordenadas `X`, `Y`, `Z`. Cualquier otra palabra se rechaza con su motivo, por ejemplo `código no permitido: S7000`. Sin arcos y sin cambios de herramienta.
- ASCII, sin caracteres de control, hasta 8 MB.
- Comentarios entre paréntesis, sin corchetes ni comillas.
- `G21`, `G90` y `G54` deben aparecer antes del primer movimiento. Un `G01` necesita un avance `F` de hasta 3,000 mm/min. Cada código `M` va solo en su línea.
- Debe terminar con `M30`, sin nada después.
- Coordenadas de hasta ±1,000 mm. El recorrido real se comprueba al armar (sección 9.2).

**Reescritura canónica.** El archivo que se guarda en la biblioteca no es el que se subió: se reconstruye desde las palabras ya analizadas, en mayúsculas, con `G00` y `G01`, tres decimales, sin comentarios y con finales de línea CRLF, en el mismo estilo de los archivos que ya se han fresado en esta máquina. Lo que recibe la fresadora es exactamente lo que se validó.

El tiempo estimado sale del mismo análisis: distancia entre avance, con movimientos rápidos a 1,800 mm/min y sin aceleraciones.

Las reglas de proceso no cambian: origen en la esquina inferior izquierda, Z0 sobre el cobre y coordenadas ya reflejadas para trabajar con el cobre hacia arriba. El validador no puede comprobarlas.

La velocidad del husillo no está en el archivo. El comando `0x3004` la fija por USB, pero también enciende el husillo al instante, así que el servicio no lo envía nunca: el husillo solo arranca con el `M03` del archivo. Falta comprobar qué velocidad usa `M03` sin VPanel. [V]

### 8.6 Siguiente fase: flujo completo desde KiCad

Lo que la versión 0.2 describía y no está construido. Se conserva como objetivo. [P]

1. **Subir un diseño.** La persona sube un `.kicad_pcb`. Node-RED lo guarda por su SHA-256 y pide al servicio CAM (sección 5.2) que genere y valide las pasadas. El diseño queda listo con su vista previa, o rechazado con su motivo.
2. **Asistente de pasadas.** El trabajo recorre las pasadas de la sección 8.4. Entre una y otra el sistema indica qué herramienta colocar, espera la confirmación, mide Z0 con la sonda cuando la herramienta cambió y arma la siguiente pasada. Requiere estados que hoy no existen (colocar herramienta, medir Z0, pasada terminada) y las tablas de diseños, pasadas y herramientas.
3. **Extracción.** El panel enciende el extractor al iniciar el corte y lo apaga al terminar.

## 9. Seguridad y manejo de fallas

### 9.1 Capas de protección

| Capa | Mecanismo | Depende de la red |
|---|---|:-:|
| Máquina | La SRM-20 se pausa sola si se abre la tapa durante un trabajo, y rechaza la reanudación mientras siga abierta [C, visto en la máquina desde Windows] | No |
| Botón físico | Ningún trabajo inicia ni se reanuda sin el botón del panel con el `armado_id` vigente. Lo exige `fresadora-control`, y la ACL del broker impide que el tablero publique el botón [C] | Sí: el botón viaja por Wi-Fi, pero solo sirve para arrancar. Si la red falla, no arranca |
| Latido del panel | Sin un latido en los últimos 3 s no se puede armar, y un corte en curso se pausa [C] | Sí |
| Tapa | Se lee del bit `0x20000` del estado de la propia fresadora, por USB. Tapa abierta bloquea armar y reanudar [C] | No |
| Validación del archivo | Lista blanca de G-code y reescritura canónica (sección 8.5) [C] | No |
| Recorrido | Al armar se comprueba que el archivo cabe desde el origen actual (sección 9.2) [C] | No |
| Porcentajes | Avance y husillo vuelven a 100 % al armar y al iniciar, porque la fresadora conserva el último valor [C] | No |
| Protocolo | Solo se envían a la fresadora los comandos confirmados en [`PROTOCOL.md`](PROTOCOL.md) [C] | No |
| Tablero | Confirmación antes de cada movimiento manual, de armar, de cancelar un trabajo en la máquina, de liberar la máquina, de borrar un archivo y de permitir un avance mayor de 150 %. Lo que baja Z lo advierte de forma explícita [C] | Sí |
| Acceso | Usuario y contraseña para el tablero, para las rutas `/fresadora/*` y para el *socket* del tablero (sección 9.5) [C] | Sí |

Todas las capas de `fresadora-control` están probadas con pruebas automáticas y contra el simulador. Ninguna se ha ejercitado con la fresadora conectada a la Pi. [V]

**Lo que el sistema no garantiza.**

- **No es un paro de emergencia.** Pausar y cancelar pasan por el Wi-Fi, el broker, el servicio y el USB, y su demora en la fresadora real no se ha medido (sección 9.4). El tablero lo dice en la página Trabajo. Ante cualquier riesgo se abre la tapa o se apaga la máquina.
- Si `fresadora-control` o la Pi se caen durante un corte, la fresadora sigue ejecutando lo que ya recibió. El servicio pausa ese trabajo cuando vuelve a arrancar (sección 8.3), pero mientras tanto nadie lo supervisa.
- No detecta choques, herramienta rota, material mal sujeto ni un origen mal puesto. La comprobación de recorrido solo conoce los límites de la máquina, no las mordazas ni el material.
- La vibración no detiene nada: es una gráfica y, si se calibra, un aviso.
- Una pulsación falsa del botón con un trabajo armado inicia el corte. El firmware filtra rebotes, pero el ruido eléctrico del husillo sobre el cable del botón no se ha probado (sección 14).
- La ACL no protege contra quien tenga la contraseña de `control` o la del usuario de las prácticas anteriores.

Falta decidir si se agrega un **paro físico** que corte la alimentación de 24 V de la máquina. Da una detención independiente del software, pero el manual advierte que tras un paro de emergencia hay que retirar herramienta y material antes de reinicializar, porque pueden chocar. [C] Eso debe quedar en el procedimiento.

### 9.2 Condiciones para arrancar

`fresadora-control` solo arma un trabajo si se cumple todo esto. Si falta algo, publica `rechazado` con el motivo. [C]

| Condición | Motivo del rechazo |
|---|---|
| El archivo está en la biblioteca, bajo su SHA-256, y vuelve a pasar la validación | `el archivo no está en la biblioteca`, `archivo inválido: ...` |
| No hay otro trabajo: el estado es `LISTO` | `ya_hay_trabajo` |
| Fresadora conectada, con su inicio terminado, en reposo, sin trabajo propio, sin orden en curso, con el husillo apagado y sin cancelación pendiente | `maquina_no_lista` |
| Tapa cerrada | `tapa_abierta` |
| Panel en línea: último latido con menos de 3 s | `panel_fuera_de_linea` |
| Avance y husillo en 100 %. El servicio los regresa a 100 antes de comprobarlo | `overrides_no_100` |
| El archivo cabe: origen de trabajo actual más los límites del archivo, dentro del recorrido que informa la fresadora, en los tres ejes | `no_cabe_desde_el_origen`, con la explicación del eje que se sale |

El hash del contenido se comprueba al subir el archivo. Al armar, el archivo se localiza por su nombre, que es ese hash, y se vuelve a validar, pero el hash no se recalcula.

Después de armar, las condiciones de máquina, tapa, panel y porcentajes se vigilan cinco veces por segundo. Si una se pierde antes del botón, el trabajo se desarma. Con el armado vigente todavía falta la pulsación física dentro de los 60 s.

### 9.3 Respuesta a fallas

Los tiempos están en el código y se ajustarán con las pruebas en la máquina. [P] El comportamiento está probado con el simulador. En la fresadora real, [V].

| Falla | Detección | Respuesta |
|---|---|---|
| Se cae el celular o el Wi-Fi del usuario | Sin efecto en control | El corte sigue. Al reconectar, el tablero pide la foto completa del estado |
| Se cae Node-RED | Sin efecto en control | El corte sigue y los eventos quedan en el diario. Al volver, Node-RED pide `reenviar_diario` y el historial se completa |
| Se cae MariaDB | Error o silencio de la base | El corte sigue. La cola de Node-RED continúa con el siguiente evento tras 8 s, y el reenvío del diario repara lo que faltó |
| Se pierde el panel ESP32 | Sin latido por 3 s, o `desconectado` | Pausa con motivo `panel`. No se puede armar ni reanudar hasta que vuelva. Con latidos simulados, la pausa llegó a los 3.0 s |
| El panel pierde el broker | Sin respuesta del broker por 12 s, o error de red | Ámbar intermitente, olvida el `armado_id` y descarta la pulsación pendiente. Reintenta solo, y se reinicia tras 10 minutos sin broker |
| Tapa abierta en corte | Bit de tapa en el estado de la fresadora | La fresadora se pausa sola. Estado `PAUSADO` con motivo `tapa`, aviso y pitido. Reanudar se rechaza hasta cerrarla |
| Tapa abierta y cerrada entre dos lecturas | La fresadora informa pausa | `PAUSADO` con motivo `maquina`. Reanudar exige el botón como cualquier otra pausa. Supone que la fresadora no continúa sola al cerrar la tapa [V] |
| Vibración alta | Pico sobre `VIBRATION_ALERT_G` | Solo un aviso, a lo más cada 30 s. No pausa. Umbral apagado hasta calibrarlo |
| Se cae Mosquitto | Los latidos dejan de llegar | Pausa con motivo `panel` a los 3 s, porque se perdió la supervisión. Se deduce del código, no hay una prueba específica [V] |
| La fresadora rechaza una pausa o una cancelación | El estado no muestra el cambio | Reintento cada segundo y evento `error_maquina`. El estado publicado no se da por bueno hasta que la fresadora lo confirma |
| Falla USB, fresadora apagada o desconectada | Error al leer o escribir | Estado `FALLA`, evento `falla`, luz roja intermitente. El servicio reabre cada 2 s, espera el inicio de la fresadora y vuelve a `LISTO`. No reanuda |
| Se reinicia `fresadora-control` o la Pi con un trabajo abierto | Al arrancar, el diario tiene un trabajo sin evento final | Evento `interrumpido`. Si la fresadora conserva el trabajo, lo pausa y el tablero ofrece «Liberar máquina». No reanuda |
| Orden mal formada, repetida o desconocida | Validación de la orden | Se ignora la repetida. Las demás producen `rechazado`. Un error dentro de una vuelta del servicio se registra y la siguiente empieza limpia |
| El servicio termina por un error | `systemd` | Lo reinicia a los 3 s (`Restart=on-failure`) y aplica el renglón del reinicio |

### 9.4 Latencia de pausa y cancelación

El manual indica que cancelar elimina los datos en salida y remite a una sección sobre la demora de ese borrado, lo que sugiere un búfer en la ruta de datos. [C] Por eso los bytes enviados no equivalen a líneas ya cortadas.

Lo que se hizo al respecto: el servicio envía el archivo en trozos de 4096 bytes, un paquete USB a la vez y con un límite de 200 ms por vuelta, de modo que nunca deja de leer el estado por más de eso. Mientras la fresadora está en pausa deja de aceptar datos, y el servicio lo trata como espera, no como falla. El avance se informa como aproximado, y pausa y cancelación se dan por hechas solo cuando el estado de la fresadora las confirma. [C]

Lo que falta medir en la máquina: cuánto tardan en surtir efecto la pausa, la reanudación y la cancelación, cuántos bytes acepta la fresadora antes de llenar su búfer, y cuánto tarda en aparecer el bit de trabajo después del primer envío. El servicio espera ese bit hasta 5 s antes de creer que una cancelación terminó. [V]

### 9.5 Seguridad informática

- Red local con WPA2 y sin puertos expuestos a internet. [P]
- **Tablero.** `httpNodeAuth` pide usuario y contraseña (HTTP Basic, con el hash bcrypt en `settings.js`) para `/dashboard` y para `/fresadora/*`. El *socket* del Dashboard 2.0 no pasa por `httpNodeAuth`, así que un `ioMiddleware` propio solo acepta conexiones que traigan la *cookie* de sesión firmada que se entrega al entrar con contraseña, o la cabecera de autorización. Sin esto cualquiera en la red podría mandar acciones sin iniciar sesión. El editor de Node-RED conserva su `adminAuth`. Código en [`ajustes.js`](../node-red/tools/ajustes.js). [C]
- **La contraseña del tablero viaja por HTTP sin cifrar**, y MQTT va sin TLS. Es aceptable solo dentro de la red Wi-Fi de la Pi (sección 14). [C]
- MQTT con un usuario por cliente y ACL (sección 6.6). [C]
- Usuario de MariaDB limitado a operaciones de datos. [C]
- **Archivos subidos**, tratados como no confiables: solo `.nc`, hasta 8 MB, guardados con un nombre aleatorio y luego bajo su SHA-256. `fresadora-control` solo valida rutas que estén en la carpeta de subidas, y la vista previa solo se sirve si el nombre son 64 caracteres hexadecimales. [C]
- `fresadora-control` corre con el usuario sin privilegios `fresadora`, con `NoNewPrivileges`, `ProtectSystem=full`, `ProtectHome` y `PrivateTmp`. [C]
- En el repositorio no hay contraseñas: los archivos de entorno y `esp32/secrets.py` están excluidos, y solo se versionan las plantillas. [C]

## 10. Comunicación USB con la SRM-20

### 10.1 Qué está resuelto

El protocolo se obtuvo del análisis estático de `SRM20ControlAPI.dll` y de capturas USB de VPanel haciendo una acción a la vez. Está documentado en [`PROTOCOL.md`](PROTOCOL.md) e implementado en [`srm20.py`](../control/srm20.py). [C]

| Función | Estado |
|---|---|
| Identificación, estado y posición | Probado en la máquina desde Windows [C] |
| Movimiento, vista e ir al origen | Probado en la máquina desde Windows [C] |
| Husillo y porcentajes de avance y husillo | Probado en la máquina desde Windows [C] |
| Envío de un trabajo, pausa, reanudación y cancelación | Probado en la máquina desde Windows, con el envío por la cola de impresión [C] |
| Detección de tapa abierta | Probado en la máquina desde Windows [C] |
| Fijar el origen de trabajo (`0x3336`) | Decodificado de las capturas. Nuestro código nunca lo ha enviado a la máquina [V] |
| Todo lo anterior desde la Pi con `pyusb` | **No se ha ejecutado** [V] |

Hechos de la máquina que el servicio respeta: acceso exclusivo al USB, coordenadas en milésimas de milímetro, el bloque de estado va una lectura atrasado, los porcentajes persisten después de un trabajo, no hay contador de avance, y al encenderse la fresadora se reenumera y tarda unos 8 s en su inicio. Detalle en [`HANDOFF-srm20.md`](HANDOFF-srm20.md). [C]

### 10.2 Transporte en la Pi

[`usb_linux.py`](../control/usb_linux.py) habla con el dispositivo `0b75:039f`. Las órdenes y lecturas son transferencias de control del fabricante, y el trabajo son los bytes del archivo tal cual por el *endpoint* masivo `0x01`, sin encabezado. [C]

- La fresadora es de clase impresora, así que el módulo `usblp` del núcleo puede tomarla. El transporte lo desconecta al abrir. Si aun así falla, el respaldo es poner `usblp` en la lista negra. [V]
- La regla [`99-srm20.rules`](../control/deploy/99-srm20.rules) da acceso al grupo `fresadora`, sin root. [C]
- Los datos se escriben un paquete USB a la vez. `pyusb` no dice cuánto pasó de una transferencia que venció, y de este modo un paquete entra o no entra y la cuenta de bytes queda exacta. Supone que una escritura que vence no transfirió nada. [V]
- En la Pi, `pyusb` tiene su biblioteca `libusb` funcionando con el usuario `fresadora` e informa de forma limpia que no hay fresadora. Es lo único comprobado sin la máquina. [C]

### 10.3 Qué falta verificar en la máquina

La prueba es [`pi_spike.py`](../control/tools/pi_spike.py), con la tabla de resultados en [`HANDOFF-srm20.md`](HANDOFF-srm20.md), «Linux / Pi results». Toma unos 20 minutos, sin herramienta y con la cama vacía. Al 1 de diciembre todos sus renglones están pendientes. [V]

| Paso | Esperado |
|---|---|
| `id` | Identificación `MDL:SRM-20`, estado `0x82`, posición y origen |
| `jog` | X avanza 1 mm y regresa |
| `origin` | Lee el origen, escribe el mismo valor y lo vuelve a leer igual |
| `air` con `air-test.nc` | `0x983` → `0x83` → `0x82`, unos 35 s |
| `air` con `air-test-spindle.nc` | Estados con husillo y lectura del husillo |
| `pause-test` | Pausa, reanudación y cancelación surten efecto. Anotar las demoras |

Preguntas que esa prueba responde: tamaño del paquete masivo, si la escritura se bloquea hasta que la máquina consume los datos, tamaño del búfer, velocidad del husillo con `M03` sin VPanel, demoras de pausa y cancelación, si la fresadora sigue en pausa tras abrir y cerrar la tapa, y cuánto tarda en aparecer el bit de trabajo.

**Criterio de aceptación:** si `id` o `air` no pasan, se detiene la integración y se usa el respaldo de la sección 10.4. Detener debe funcionar antes de cualquier corte real.

### 10.4 Modos de operación

| Modo | Qué es | Estado |
|---|---|---|
| **A. USB directo desde la Pi** | `fresadora-control` con `pyusb`. Sin PC con Windows | Elegido y construido [C]. En la máquina, [V] |
| B. Puente con Windows | `srm20.py` con su transporte de Windows en una laptop junto a la fresadora, conectada al mismo broker | Respaldo si falla la prueba de la sección 10.3. El transporte existe y está probado en la máquina [C]. El puente MQTT no está escrito [P] |
| C. PC con VPanel | La Pi conserva biblioteca e historial, y el corte se lanza a mano desde VPanel | Último recurso. Sin arranque con botón, pausa ni cancelación remotas |

La hipótesis intermedia de la versión 0.1, enviar el archivo como impresora USB y dejar el resto a VPanel, se descartó: el modo A cubre todo.

Para distinguir un problema de la Pi de uno del protocolo, el mismo código corre desde WSL en la laptop con la fresadora conectada por `usbipd`.

No se redistribuyen binarios ni desensamblado de Roland con el proyecto.

## 11. Despliegue en la Pi

Instalado en la Pi el 1 de diciembre de 2026, con `fresadora-control` en modo simulador. [C]

### 11.1 Servicios

| Unidad | Usuario | Depende de | Nota |
|---|---|---|---|
| `mosquitto.service` | `mosquitto` | Red | Ya existía. Se agregaron usuarios y ACL |
| `mariadb.service` | `mysql` | Disco | Ya existía. Se agregaron las tablas `fr_*` |
| `nodered.service` | El usuario de Node-RED, agregado al grupo `fresadora` | Mosquitto, MariaDB | Ya existía. Se agregaron los nodos `fr_*`, sin tocar los flujos de las prácticas |
| `fresadora-control.service` | `fresadora`, con los grupos `fresadora` y `gpio` | Mosquitto (`After` y `Wants`) | Nuevo. Arranca al encender y se reinicia a los 3 s si falla |

No existe `fresadora-cam.service` (sección 5.2).

### 11.2 Archivos y directorios

| Ruta en la Pi | Contenido |
|---|---|
| `/opt/fresadora/` | Código: `srm20.py`, `sim.py`, `usb_linux.py`, el paquete `fresadora/` y `tools/` |
| `/var/lib/fresadora/{trabajos,diario,subidas}` | Datos (sección 7.1). Dueño `fresadora:fresadora`, modo `2775`, para que Node-RED pueda dejar las subidas |
| `/etc/fresadora/control.env` | Configuración del servicio, modo `600`. Plantilla: [`control.env.example`](../control/deploy/control.env.example) |
| `/etc/fresadora/credenciales.env` | Contraseñas de los usuarios MQTT y del tablero. Solo root, modo `600`, nunca en el repositorio |
| `/etc/systemd/system/fresadora-control.service` | Unidad: [`fresadora-control.service`](../control/deploy/fresadora-control.service) |
| `/etc/udev/rules.d/99-srm20.rules` | Acceso del grupo `fresadora` al USB de la fresadora |
| `/etc/mosquitto/conf.d/fresadora.conf`, `/etc/mosquitto/fresadora.acl` | ACL del broker ([`control/deploy/mosquitto/`](../control/deploy/mosquitto/)) |
| `~/.node-red/` | Flujos, credencial MQTT cifrada y el bloque de inicio de sesión en `settings.js`. Cada despliegue deja un respaldo |

Variables de `control.env`: `MQTT_HOST`, `MQTT_PORT`, `MQTT_USER`, `MQTT_PASS`, `LIBRARY_DIR`, `JOURNAL_DIR`, `UPLOAD_DIR`, `PROBE_GPIO` (vacío = sin sonda), `PROBE_OFFSET_MM`, `VIBRATION_ALERT_G` (0 = apagado) y `FRESADORA_ARGS`.

### 11.3 Cómo se despliega

| Pieza | Comando, desde la laptop | Qué hace |
|---|---|---|
| Control | [`control/deploy/deploy.sh`](../control/deploy/deploy.sh) | Copia `control/` a la Pi y corre [`install.sh`](../control/deploy/install.sh): crea usuario, grupo y carpetas, instala código, regla `udev` y unidad, conserva `control.env` si ya existe y reinicia el servicio. Se puede repetir |
| Base de datos | `sudo mariadb iot08 < db/schema.sql`, en la Pi | Crea las tablas si no existen ([`db/README.md`](../db/README.md)) |
| Broker | `mosquitto_passwd` e instalar los dos archivos de la ACL, en la Pi | Pasos en [`db/README.md`](../db/README.md) |
| Node-RED | [`node-red/deploy.sh`](../node-red/deploy.sh) | Genera `flows.json` desde `src/`, respalda, sustituye solo los nodos `fr_*`, guarda la credencial MQTT cifrada, ajusta `settings.js` y reinicia Node-RED |
| Panel | [`esp32/deploy.sh`](../esp32/deploy.sh) | Copia el firmware a la placa con `mpremote` y la reinicia. Antes se crea `secrets.py` desde [`secrets.example.py`](../esp32/secrets.example.py) |

### 11.4 Simulador o fresadora real

El modo se elige en `/etc/fresadora/control.env`:

- `FRESADORA_ARGS=--sim`: simulador. Ninguna fresadora se mueve. `maquina/estado` lleva `"simulador": true` y el tablero muestra la marca SIMULADOR. **Es el modo actual.**
- `FRESADORA_ARGS=` vacío: fresadora real por USB. Después, `sudo systemctl restart fresadora-control`.

El modo real no se ha arrancado en la Pi, ni siquiera sin fresadora conectada. Ese camino solo lo cubren las pruebas automáticas. [V]

### 11.5 Cómo se comprueba

| Herramienta | Uso | Qué revisa |
|---|---|---|
| [`doctor.py`](../control/tools/doctor.py) | `sudo python3 /opt/fresadora/tools/doctor.py`, en la Pi | Solo lee, no mueve ni cambia nada. Servicios activos, modo, fresadora visible en el USB, regla `udev`, broker y contraseñas, ACL, estado que publica el servicio, latidos del panel, tablas, que el tablero pida contraseña, red, disco y reloj. Código de salida 0 = todo listo |
| [`e2e_check.py`](../control/tools/e2e_check.py) | En la Pi, con las credenciales cargadas (comando en [`db/README.md`](../db/README.md)) | Recorrido completo sobre el broker real (sección 12.2). Se niega a correr si el servicio no es el simulador |
| `journalctl -u fresadora-control -f` | En la Pi | Bitácora del servicio. Con la fresadora real debe mostrar `mill opened` y `mill ready` |

### 11.6 Repositorio

```text
Proyecto/              repositorio público fresadora-iot
  docs/        arquitectura, protocolo, especificaciones, planes y lista de la demostración
  control/     biblioteca SRM-20, servicio de control, simulador, pruebas, despliegue y herramientas
  esp32/       firmware del panel y sus pruebas
  node-red/    flujos y tablero
  db/          esquema de MariaDB y pasos del broker
  jobs/        biblioteca inicial: pruebas al aire y archivos de la placa del panel
  pcb/         placa del panel
  propuesta/   propuesta de una página y figuras
  spikes/      pruebas desechables
  reference/   copia del proceso de fabricación (local, no se versiona)
  captures/    capturas USB (local, no se versiona)
```

## 12. Plan de construcción y validación

La entrega es una demostración en vivo el 2 de diciembre de 2026. El diseño está en [la especificación](superpowers/specs/2026-11-30-fresadora-iot-design.md), el orden de trabajo en [el plan](superpowers/plans/2026-12-01-fresadora-iot-demo.md) y lo que se hizo, con sus desviaciones, en [la bitácora](superpowers/AUTONOMOUS-LOG.md).

### 12.1 Estado por fase

| Fase | Entregable | Estado al 1 de diciembre |
|---|---|---|
| 0. Viabilidad | Capturas USB y protocolo | Hecho, en la máquina desde Windows [C] |
| 1. Base IoT | Tópicos, ACL, tablas y simulador | Hecho. Un trabajo simulado completo llega al historial [C] |
| 2. Panel | ESP32 con botón, luz, zumbador y vibración | Firmware hecho y grabado. Falta cablear y hacer la prueba en banco [V] |
| 3. CAM | Servicio y biblioteca desde KiCad | Siguiente fase. La biblioteca de archivos `.nc` sí está hecha [C] |
| 4. Interfaz | Tablero y carga | Hecho y desplegado. Falta probarlo en un teléfono real [V] |
| 5. Máquina | Control real desde la Pi, primero al aire | Pendiente: sección 10.3 [V] |
| 6. Integración | Ensayo de la demostración y placa real | Pendiente: [`demo-checklist.md`](demo-checklist.md) [V] |
| Extra 1 | Sonda Z0 | Código y pruebas hechos. Falta la prueba en banco [V] |
| Extra 2 | Placa del panel | Diseño y G-code hechos. Falta medir, fresar y armar [V] |

### 12.2 Lo que ya está comprobado

**Pruebas automáticas, medidas el 1 de diciembre de 2026.** [C]

| Conjunto | Pruebas | Qué cubre |
|---|---:|---|
| `control/test_srm20.py` | 41 | Protocolo y clase `Machine` contra el simulador que reproduce las capturas |
| `control/test_usb_linux.py` | 9 | Transporte `pyusb` con un dispositivo simulado |
| `control/test_gcode.py` | 19 | Lista blanca, reescritura canónica, límites y tiempo estimado |
| `control/test_states.py` | 30 | Máquina de estados: armado, vencimiento, botón, pausas, reanudación, cancelación, USB |
| `control/test_contract.py` | 15 | Mensajes, filtro de duplicados y diario |
| `control/test_probe.py` | 6 | Búsqueda de la superficie con la sonda |
| `control/test_service.py` | 48 | Servicio completo contra el simulador y un bus MQTT en memoria |
| **Total `control/`** | **168** | Todas pasan |
| `esp32/test_panel_logic.py` | 38 | Antirrebote, luces, ventana de vibración, melodías, cola del botón |
| `esp32/test_main_host.py` | 31 | `main.py` con el hardware simulado en la PC |
| **Total `esp32/`** | **69** | Todas pasan |

Se corren con `python -m unittest discover -p 'test_*.py'` dentro de `control/`, y con `python -m unittest esp32/test_panel_logic.py esp32/test_main_host.py` desde la raíz. Ninguna necesita la fresadora, el ESP32 ni la Pi.

**De punta a punta contra el simulador, en la Pi y sobre el broker real** ([`e2e_check.py`](../control/tools/e2e_check.py), última corrida registrada en la bitácora). [C] El guion hace de tablero con el usuario `nodered` y de panel con el usuario `panel`:

- Servicio en línea y archivo válido aceptado con su tiempo estimado. Archivo con `S7000` rechazado con su motivo.
- El botón sin armado no hace nada. Un trabajo armado espera el botón. Un botón publicado con el usuario del tablero no llega (ACL).
- Trabajo completo: armar, botón, luz roja, progreso, `terminado`, regreso a `LISTO`.
- Tapa abierta pausa con motivo `tapa`. Reanudar se rechaza con la tapa abierta. Al cerrarla, reanudar rearma y el botón continúa.
- Sin latidos, pausa con motivo `panel` a los 3.0 s.
- Cancelar regresa a `LISTO` con la máquina en reposo.
- Movimiento manual de 1 mm en X.
- USB desconectado: `falla` y estado `FALLA`. Al reconectar vuelve a `LISTO` y no reanuda.
- El reenvío del diario republica los mismos identificadores de evento.

**Tablero**, con dos navegadores sin cabeza a la vez contra el simulador ([`prueba_tablero.mjs`](../node-red/tools/prueba_tablero.mjs)): según la bitácora, 39 de 39 comprobaciones en Chrome y en Firefox, y 53 de 53 en la segunda revisión. [C]

**Panel**, con la placa sola: conexión, latido, última voluntad y reconexión. [C]

### 12.3 Lo que falta verificar en hardware

Nada de esta lista se ha hecho. [V] En orden:

1. **Panel.** Medir la resistencia del zumbador antes de alimentarlo, poner el pull-up y los 100 nF del botón, cablear y correr [`esp32/PRUEBA-EN-BANCO.md`](../esp32/PRUEBA-EN-BANCO.md): LED, botón, zumbador, MPU-6050, prueba de caída de tensión al sonar y dos minutos sin pulsaciones falsas con el husillo y los motores encendidos.
2. **Fresadora desde la Pi.** La prueba de la sección 10.3. Es la compuerta: `pyusb` nunca ha hablado con la fresadora.
3. **Servicio en modo real.** Cambiar `FRESADORA_ARGS` y revisar con `doctor.py`.
4. **Ensayo.** [`demo-checklist.md`](demo-checklist.md), dos veces, la primera sin herramienta: subir y rechazar archivos, mover y fijar origen, armar, dejar vencer, botón, progreso y vibración, tapa, panel desconectado, pausar y cancelar, historial, y las pruebas de robustez (apagar Node-RED, reiniciar el servicio, «Liberar máquina», apagar la fresadora, botón sin armar, archivo que no cabe, acceso sin contraseña).
5. **Sonda.** Continuidad entre herramienta, chasis y tierra de la Pi, prueba en banco y ajuste del desplazamiento.
6. **Placa del panel.** Medir el DevKit, revisar la serigrafía, regenerar si hace falta y fresar.
7. **Tablero en un teléfono real.**

### 12.4 Pruebas clave

| Prueba | Resultado esperado | Automática | Simulador en la Pi | Fresadora real |
|---|---|:-:|:-:|:-:|
| Publicar una orden dos veces con el mismo `id` | Se aplica una sola vez | Sí | | [V] |
| Pulsar el botón sin armado o con `armado_id` viejo | No arranca | Sí | Sí | [V] |
| Publicar el botón con el usuario del tablero | El broker lo descarta | | Sí | No aplica |
| Dejar vencer el armado | Vuelve a `LISTO` a los 60 s | Sí | | [V] |
| Desconectar el panel durante un corte | Pausa en 3 s | Sí | Sí, latidos simulados | [V] |
| Apagar Node-RED durante un corte | Sigue, y el historial se completa después | Reenvío del diario | Reenvío del diario | [V] |
| Abrir la tapa en corte al aire | Pausa y evento registrado | Sí | Sí | [V] |
| Reiniciar el servicio con un trabajo activo | Queda interrumpido y en pausa, sin reanudar | Sí | | [V] |
| Apagar la fresadora durante un corte | `FALLA`, y al volver `LISTO` sin reanudar | Sí | Sí | [V] |
| Cargar un archivo inválido | Se rechaza con motivo | Sí | Sí | No aplica |
| Armar un archivo que no cabe desde el origen | Se rechaza con el eje que se sale | Sí | | [V] |

## 13. Comparación

### 13.1 Equivalencias con Bambu

| Experiencia Bambu | Aquí |
|---|---|
| Enviar y reimprimir | Biblioteca de diseños en la Pi |
| Vista previa del laminado | Vista previa de pasadas |
| Calibración asistida | Preparación guiada y sonda Z0 |
| Monitoreo desde la app | Dashboard con progreso y sensores |
| Historial | Registro en MariaDB |

### 13.2 Mercado

Precios en USD consultados en noviembre de 2026, sujetos a cambio.

| | SRM-20 + proyecto | SRM-20 sola | Bantam Desktop CNC | LPKF ProtoMat E44 | Makera Carvera Air |
|---|---|---|---|---|---|
| Precio | ≈ $200, con la máquina ya disponible | $4,895 | $6,999 | Cotización, usada ≈ $6,500 | $1,999 en oferta, lista $2,699 |
| Área (mm) | 203 × 152 × 60 | 203 × 152 × 60 | 178 × 229 × 83 | 229 × 305 × 5 | 300 × 200 × 130 |
| Husillo | 7,000 rpm | 7,000 rpm | 28,000 rpm | 40,000 rpm | 13,000 rpm |
| Conexión | Wi-Fi (objetivo) | USB | USB | USB | Wi-Fi y USB |

La columna del proyecto describe objetivos. Lo que ya está construido y lo que falta verificar está en la sección 12, y el flujo directo desde KiCad es de la siguiente fase. La Carvera Air es la alternativa más cercana en precio y conectividad. La ventaja del proyecto es aprovechar una SRM-20 existente, con flujo directo desde KiCad y datos abiertos.

## 14. Riesgos y pendientes

### 14.1 Riesgos

Riesgos vigentes al 1 de diciembre de 2026, con la demostración al día siguiente.

| Riesgo | Impacto | Mitigación |
|---|---|---|
| Primera ejecución de `pyusb` contra la fresadora: el módulo `usblp` puede retener el dispositivo, y no se sabe cómo se comportan las escrituras masivas ni el búfer | Alto | Prueba de la sección 10.3 en orden de riesgo. El mismo código desde WSL para aislar la Pi. Respaldo: modo B de la sección 10.4 |
| Supuestos del servicio sin confirmar en la máquina: una escritura que vence no transfirió nada, la fresadora sigue en pausa tras abrir y cerrar la tapa, y el bit de trabajo aparece en menos de 5 s | Alto | Están listados en [`HANDOFF-srm20.md`](HANDOFF-srm20.md), cada uno con la observación que lo confirma o lo descarta |
| Pausa o cancelación con demora | Alto | Medirlas antes de cortar. La tapa es la protección primaria. El servicio no da por hecha una pausa hasta que la fresadora la confirma |
| El servicio en modo real nunca se ha arrancado, y la orden de fijar el origen (`0x3336`) nunca se ha enviado desde nuestro código | Alto | La primera prueba de origen escribe el mismo valor que acaba de leer. Primer ensayo sin herramienta y con `air-test.nc` |
| Alimentación del zumbador: si es electromagnético y se alimenta de 3V3, cada pitido puede tirar el regulador y reiniciar el ESP32. El pitido de armado haría que el trabajo se desarme justo al armarlo | Alto | Medir su resistencia antes de cablear. Si es baja, alimentarlo de 5 V o con resistencia en serie, y poner el diodo. Paso 7 de la prueba en banco |
| Ruido en el botón: una pulsación falsa con un trabajo armado inicia el corte | Alto | Pull-up externo, 100 nF junto a la placa y cable lejos del husillo y los motores. Antirrebote de 5 lecturas en 45 ms. Paso 9 de la prueba en banco: cero pulsaciones en 2 minutos. El armado vence a los 60 s |
| El panel no está cableado y sin botón no se puede iniciar nada | Alto | Cablear y probar en banco primero. [`panel_sim.py`](../esp32/panel_sim.py) puede hacer de panel desde una PC, solo para ensayar |
| Si `fresadora-control` o la Pi fallan a mitad de un corte, la fresadora sigue con lo que ya recibió | Medio | Una persona presente y la tapa al alcance. Al volver, el servicio pausa el trabajo y ofrece liberarlo |
| Placa del panel: la separación entre filas del DevKit se supuso en 25.4 mm y no se ha medido, no se ha comprobado qué fila queda de cada lado, el zumbador va a 3V3 y faltan la resistencia de GPIO19 a GND, el pull-up y los 100 nF del botón | Medio | Es un extra: la demostración funciona con el panel en protoboard. Medir, revisar la lista de [`pcb/README.md`](../pcb/README.md) y regenerar antes de fresar |
| La contraseña del tablero viaja por HTTP sin cifrar en el Wi-Fi local, y MQTT va sin TLS | Medio | Usarlo solo en la red de la Pi. La sesión continúa con una *cookie* firmada. HTTPS queda para la siguiente fase |
| El usuario de las prácticas anteriores conserva acceso total al broker, y en la Pi queda un acceso temporal de administración usado para la instalación | Medio | Retirar el acceso temporal, según la lista de [la bitácora](superpowers/AUTONOMOUS-LOG.md). Restringir ese usuario después de la demostración |
| Sonda sin continuidad o con riesgo eléctrico | Medio | Multímetro y prueba en banco antes de usarla. Z0 manual desde el tablero como respaldo |
| Lectura del MPU-6050 sin probar con el sensor real, y vibración poco útil para detectar fallas | Bajo | El panel funciona sin sensor. La vibración solo es gráfica y aviso, nunca pausa. Calibrar con una línea base |
| El tablero no se ha probado en un teléfono real | Medio | Probarlo en el ensayo. Hay pruebas con navegador sin cabeza a tamaño de teléfono |
| Reloj de la Pi sin sincronizar, porque no necesita internet: las horas del historial pueden salir corridas | Bajo | `doctor.py` lo avisa |
| Pasadas de limpieza paralela y cepillado aún no probadas en máquina | Medio | Solo afectan a una placa real. Lo mínimo para la placa del panel son pistas, barrenos y contorno |

### 14.2 Decisiones pendientes

| Pendiente | Responsable |
|---|---|
| Decidir cómo se alimenta el zumbador, después de medirlo | Yael |
| Decidir si la placa del panel se fresa en la demostración o queda para después | Yael |
| Decidir si se agrega paro físico por corte de alimentación | Yael y profesor |
| Calibrar o dejar apagado el umbral de vibración | Yael |
| Confirmar qué software de KiCad a G-code recomendaba Roland. FlatCAM es una suposición | Yael |
| Confirmar fecha de entrega | Yael |
| Confirmar memoria de la Pi 5 | Yael |

### 14.3 Riesgos y pendientes que ya no aplican

- «No se logra el control USB»: el protocolo está resuelto y probado en la máquina desde Windows. Lo que queda es el transporte en la Pi, primer renglón de la tabla.
- «CAM lenta en la Pi»: el servicio CAM es de la siguiente fase.
- Disponibilidad de la fresadora para la captura USB: las capturas ya se hicieron.
- Confirmar sensores y actuadores del nodo: quedaron definidos en la sección 5.4.

## 15. Fuentes

**Del proyecto**

- `propuesta/Propuesta_Fresadora_IoT.docx`: propuesta de una página.
- `spikes/vpanel_re/FINDINGS.md`: análisis de VPanel.
- `reference/pcb_process/manuals/SRM-20_USE_EN_R4.pdf`: manual de Roland. Especificaciones p. 151, VPanel p. 11 a 17, pausa y cancelación p. 104 y 105, mensajes p. 144.
- `reference/pcb_process/manuals/Manual_PCB_SRM-20.pdf`: procedimiento de fabricación.
- `reference/pcb_process/process_notes/AGENT_HANDOFF_SRM-20.md`: reglas de G-code y orden de pasadas.
- `reference/pcb_process/scripts/srm20/pcb2srm20.py`: generador.
- `reference/pcb_process/examples/hero_descent_v01/Pico/Export/SRM-20/`: G-code usado para los tiempos.

**Externas**

- [KiCad en Debian 13](https://packages.debian.org/trixie/kicad)
- [Archivos de KiCad para arm64](https://packages.debian.org/trixie/arm64/kicad/filelist)
- [Bantam Tools Desktop CNC](https://www.bantamtools.com/products/bantam-tools-desktop-cnc-milling-machine)
- [Makera Carvera Air](https://www.makera.com/products/carvera-air)
- [LPKF ProtoMat E44](https://cdn.shopify.com/s/files/1/0369/4811/5515/files/lpkf_protomat_e44_en.pdf)
- [E44 usada en Machinio](https://www.machinio.com/cat/protomat)
- [Roland SRM-20 en PDI](https://www.pdi3d.com/Roland_SRM_20_p/roland-srm-20.htm)
- [Precio de Raspberry Pi 5](https://www.notebookcheck.net/Raspberry-Pi-confirms-new-pricing-for-popular-single-board-computers.1264226.0.html)
