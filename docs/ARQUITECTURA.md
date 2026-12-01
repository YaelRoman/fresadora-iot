# Fresadora PCB conectada: arquitectura del sistema

**Proyecto:** Internet de las Cosas, Otoño 2026, Mtro. H. David Gasca Reséndiz
**Versión:** 0.2, 30 de noviembre de 2026
**Estado:** en desarrollo. El protocolo USB ya está resuelto y probado en la máquina real desde Windows. La versión 0.2 fija el alcance de la demostración (sección 0). El diseño técnico detallado está en `superpowers/specs/2026-11-30-fresadora-iot-design.md`.

Cada afirmación importante lleva una de estas marcas:

| Marca | Significado |
|---|---|
| **[C]** Confirmado | Sale de un manual, de un archivo revisado o de un cálculo repetible |
| **[P]** Propuesto | Decisión de diseño de este documento, se puede cambiar |
| **[V]** Por verificar | Depende de una prueba que aún no se ha hecho |

## 0. Cambios en la versión 0.2

Decisiones del 30 de noviembre de 2026, con la demostración en vivo dos días después. [P]

| Tema | Decisión |
|---|---|
| Control de la máquina | Directo desde la Pi con `pyusb`. Ya no se necesita una PC con Windows (modo A de la sección 10.4) |
| Protocolo USB | Resuelto: estado, posición, movimiento, husillo, ajustes de avance y husillo, envío, pausa, reanudación, cancelación y tapa probados en la máquina [C]. Ver `PROTOCOL.md` |
| Envío del trabajo | El G-code viaja tal cual por el *endpoint* masivo `0x01`, sin encabezado [C] |
| Tapa | Se lee del estado de la propia fresadora (bit `0x20000`). Se elimina el interruptor reed |
| Preparación | El Dashboard reemplaza a VPanel: mover ejes, fijar origen XY y Z, ir al origen y vista |
| Nodo ESP32 | Panel junto a la máquina: botón de inicio y reanudación, semáforo de 3 LED, zumbador pasivo, vibración MPU-6050, latido y LWT |
| Biblioteca | Archivos `.nc` ya generados, con carga desde el Dashboard y validación |
| Sonda Z0 | Extra 1. Lee el contacto en un GPIO de la Pi, no en el ESP32, para que el Wi-Fi no intervenga |
| Placa del panel | Extra 2. PCB de una capa para el ESP32, fresada con este mismo sistema como trabajo real de la demostración |
| Fuera de la demostración | Carga de KiCad y CAM en la Pi, asistente de cambio de herramienta, extracción, pantalla OLED |

Las secciones siguientes conservan la arquitectura completa. Donde contradicen esta tabla, manda esta tabla.

### Estado de implementación al 1 de diciembre de 2026

| Pieza | Estado | Evidencia |
|---|---|---|
| Servicio `fresadora-control` (Pi, systemd) | Funciona contra el simulador [C]; en la fresadora real desde la Pi, pendiente [V] | 168 pruebas en `control/`; `control/tools/e2e_check.py` sobre el broker real |
| Broker con un usuario por cliente y ACL | Instalado [C] | El usuario del tablero no puede publicar el botón (`db/README.md`) |
| Tablas `fr_*` en MariaDB | Creadas [C] | `db/schema.sql` |
| Panel ESP32 (MicroPython) | Firmware en la placa: latido, última voluntad y reconexión probados [C]; LED, zumbador, botón y MPU-6050 sin cablear [V] | `esp32/README.md`, `esp32/PRUEBA-EN-BANCO.md` |
| Tablero Node-RED | En construcción | `node-red/README.md` |
| Sonda Z0 | Código y pruebas listos; falta la prueba en banco [V] | `control/fresadora/probe.py` |
| Placa del panel | Diseño paramétrico y G-code generados; falta medir la placa ESP32 y fresar [V] | `pcb/README.md`, `jobs/panel/` |

Lo que sólo se puede confirmar en la máquina está en `HANDOFF-srm20.md` ("Linux / Pi results") y
la lista de ensayo en `demo-checklist.md`.

## 1. Resumen

El sistema convierte una Roland SRM-20 de escritorio en un equipo conectado, con una experiencia parecida a la de una impresora Bambu. La persona sube un diseño de KiCad, lo revisa desde el celular, prepara la máquina con ayuda guiada y sigue el trabajo por Wi-Fi. Todo corre en la red local, sin nube.

![Arquitectura general](../propuesta/figuras/a_arquitectura.png)

| Parte | Función |
|---|---|
| **Raspberry Pi 5** | Pasarela: aloja broker, flujos, base de datos, generación de G-code y control de corte |
| **ESP32** | Panel junto a la máquina: botón, semáforo, zumbador y vibración (v0.2) |
| **MQTT (Mosquitto)** | Bus de órdenes, estado y telemetría entre servicios y nodo |
| **Node-RED** | Interfaz web, API de carga, orquestación, alertas e historial |
| **MariaDB** | Diseños, trabajos, pasadas, eventos, lecturas y uso de herramientas |
| **Roland SRM-20** | Ejecuta el corte, conectada por USB a la Pi |

### Tres principios de diseño [P]

1. **El corte no depende de la red.** El proceso que alimenta la máquina vive en la Pi y sigue funcionando aunque se caigan el celular, el Wi-Fi o Node-RED.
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

### 2.2 Objetivos

| ID | Objetivo |
|---|---|
| O1 | Guardar diseños en la máquina y reutilizarlos desde una biblioteca |
| O2 | Generar y validar el G-code en la Pi, con vista previa |
| O3 | Enviar trabajos por Wi-Fi desde celular o laptop |
| O4 | Guiar cambios de herramienta y ajuste de altura |
| O5 | Supervisar progreso, tapa y vibración, con pausa y cancelación remotas |
| O6 | Registrar trabajos, eventos, lecturas y uso de herramientas |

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

La maqueta de la interfaz está en `propuesta/figuras/d_app.png`.

## 4. Vista de sistema

```mermaid
flowchart TB
  U["Celular o laptop"]
  K["KiCad"]
  subgraph PI["Raspberry Pi 5"]
    NR["Node-RED<br/>Dashboard y API"]
    DB[("MariaDB")]
    MQ["Mosquitto<br/>broker MQTT"]
    CAM["Servicio CAM"]
    CTL["Control de corte"]
    FS[("Diseños y G-code")]
  end
  subgraph CAMPO["Junto a la máquina"]
    SENS["Tapa, vibración,<br/>sonda, botón"]
    ESP["Nodo ESP32"]
    ACT["Semáforo,<br/>extracción"]
    SRM["Roland SRM-20"]
  end
  U -- "HTTP por Wi-Fi" --> NR
  K -- "archivo de placa" --> NR
  NR --> DB
  NR <--> MQ
  NR --> FS
  MQ <--> CAM
  MQ <--> CTL
  CAM <--> FS
  FS --> CTL
  MQ <-- "MQTT por Wi-Fi" --> ESP
  SENS --> ESP
  ESP --> ACT
  CTL -- "USB" --> SRM
```

### 4.1 Red [P]

Reutiliza la configuración ya operativa de la Pi. [C]

| Elemento | Valor |
|---|---|
| Hostname | `pi-iot-08` |
| Punto de acceso | SSID `IoT-08`, interfaz `wlan1`, IP `192.168.100.113` |
| Subred | `192.168.100.112/28`, clientes en `.114` a `.126` |
| Salida externa | `wlan0`, no requerida para operar |
| Dashboard | `http://192.168.100.113:1880/dashboard` |
| Broker | `192.168.100.113:1883`, con autenticación |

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

- **Dashboard 2.0:** biblioteca, vista previa, asistente de preparación, progreso e historial.
- **API de carga:** `POST /api/disenos`, con nodo `http in` y archivos adjuntos. Se prefiere a un widget porque un `.kicad_pcb` puede ser grande. [P]
- **Orquestación:** convierte acciones de la interfaz en órdenes MQTT.
- **Historial:** es el único escritor de MariaDB y usa consultas parametrizadas.
- **Avisos:** muestra alertas. No toma decisiones de seguridad.

### 5.2 Servicio CAM

Servicio Python con `systemd`, derivado de `pcb2srm20.py`.

| Etapa | Detalle |
|---|---|
| Entrada | `.kicad_pcb` de una capa, cobre en `B.Cu` [C] |
| Geometría | `pcbnew` y `shapely` [C] |
| Salida | Archivos `.nc` y `preview.png` |
| Bloqueos ya existentes | Detiene la generación si el aislamiento une redes o si el desbaste corta cobre [C] |
| Validación nueva | Solo códigos permitidos, CRLF, ASCII y límites de carrera [P] |

Debian 13 publica KiCad 9.0.2 para `arm64`, con `pcbnew.py` y `kicad-cli`. [C] Falta medir cuánto tarda la generación en la Pi. [V]

El generador se debe adaptar antes de usarlo como servicio: separar las funciones de su línea de comandos, reportar avance y errores estructurados, y hacer configurables las reglas por placa. [P]

### 5.3 Control de corte

Servicio Python con `systemd`, único dueño del puerto USB. [P]

- Mantiene la máquina de estados del trabajo (sección 8).
- Envía el G-code, lee posición y estado, y ejecuta pausa, reanudación y cancelación.
- Aplica los bloqueos de la sección 9.
- Publica estado y eventos, y conserva un diario local en `/var/lib/fresadora/diario/`.
- No necesita MariaDB ni Node-RED durante una pasada.

Internamente separa la lógica de una interfaz `Maquina`, con implementaciones `SimuladorSRM20`, `UsbSRM20` y, si hace falta, `PuenteVPanel`. Así casi todo el sistema se puede desarrollar antes de resolver el USB. [P]

### 5.4 Nodo ESP32 [P]

**v0.2:** sin reed (la tapa se lee de la fresadora), sin sonda (va a un GPIO de la Pi) y sin extracción; se agrega un zumbador pasivo. Tabla original: Se usa MicroPython con `umqtt.simple`, como en el trabajo previo con ESP32 de la materia. Los pines evitan los de arranque del ESP32.

| Elemento | Parte | Pin | Publica o recibe |
|---|---|---|---|
| Tapa | Reed y imán | GPIO25, pull-up | `nodo/tapa` |
| Botón de inicio | Pulsador industrial | GPIO26, pull-up | `nodo/boton` |
| Sonda Z0 | Contacto herramienta-cobre | GPIO27, pull-up | `nodo/sonda/respuesta` |
| Vibración | MPU-6050, I2C | SDA 21, SCL 22 | `nodo/vibracion` |
| Semáforo | Torreta con ULN2003 | GPIO16, 17, 18 | `nodo/cmd` |
| Extracción | Módulo de relé o SSR | GPIO19 | `nodo/cmd` |

**Vibración.** El MPU-6050 guarda muestras en su FIFO. El nodo calcula RMS y pico por ventana de 1 s y publica solo esos valores. El husillo a 7,000 rpm gira a unos 117 Hz. Falta comprobar que MicroPython sostenga la lectura sin desbordar el FIFO. [V]

**Sonda.** La medición no debe depender de la latencia del Wi-Fi. La máquina baja en pasos pequeños, se detiene y entonces pregunta si hay contacto:

1. El husillo está apagado y una pinza conecta el cobre al nodo.
2. Control baja un paso, por ejemplo 0.01 mm, y espera a que la máquina se detenga.
3. Consulta el contacto con un identificador de consulta.
4. Si hay contacto, guarda Z0. Si se agota el recorrido máximo o no hay respuesta, aborta y sube.

Se debe comprobar que la herramienta tenga continuidad eléctrica con la tierra del nodo y que eso sea seguro para la electrónica. [V] Para el cepillo, Z0 se conserva como ajuste manual guiado, porque sus cerdas se deforman. [P]

**Semáforo.**

| Color | Significado |
|---|---|
| Verde | Lista, o pasada terminada |
| Ámbar fijo | Requiere acción de la persona |
| Ámbar intermitente | Sin comunicación con la Pi |
| Rojo | Cortando, no abrir |
| Rojo intermitente | Falla o paro |

### 5.5 Materiales y costo estimado

| Parte | Costo aproximado | Nota |
|---|---:|---|
| Raspberry Pi 5, 8 GB | US$175 | Ya se cuenta con una Pi 5, falta confirmar su memoria |
| ESP32 DevKit | US$10 | Ya se cuenta con uno |
| Sensores, botón, cableado | US$15 | Estimado sin cotizar |
| **Total usado en la propuesta** | **≈ US$200** | No incluye la SRM-20 |

La torreta, el relé y el extractor deben cotizarse aparte si no están disponibles, y podrían elevar ese total. [V]

## 6. Contrato MQTT [P]

Raíz: `ibero/iot/alumno08/fresadora`, abreviada aquí como `R`.

| Tópico | Publica | Se suscribe | QoS | Retenido | Contenido |
|---|---|---|:-:|:-:|---|
| `R/servicio/control` | Control | Node-RED | 1 | Sí | `en_linea` o `desconectado` (LWT) |
| `R/servicio/cam` | CAM | Node-RED | 1 | Sí | `en_linea` o `desconectado` (LWT) |
| `R/nodo/estado` | ESP32 | Control, Node-RED | 1 | Sí | `en_linea` o `desconectado` (LWT) |
| `R/cam/cmd` | Node-RED | CAM | 1 | No | Generar pasadas |
| `R/cam/evento` | CAM | Node-RED | 1 | No | Avance, éxito o error |
| `R/trabajo/cmd` | Node-RED | Control | 1 | No | Preparar, pausar, reanudar, cancelar |
| `R/trabajo/estado` | Control | Node-RED | 1 | Sí | Estado completo actual |
| `R/trabajo/progreso` | Control | Node-RED | 0 | No | Pasada, porcentaje, posición |
| `R/trabajo/evento` | Control | Node-RED | 1 | No | Evento con identificador único |
| `R/nodo/tapa` | ESP32 | Control, Node-RED | 1 | Sí | `abierta` o `cerrada` |
| `R/nodo/boton` | ESP32 | Control | 1 | No | Pulsación con `armado_id` |
| `R/nodo/vibracion` | ESP32 | Control, Node-RED | 0 | No | RMS y pico, cada 1 s |
| `R/nodo/sonda/consulta` | Control | ESP32 | 1 | No | Consulta numerada |
| `R/nodo/sonda/respuesta` | ESP32 | Control | 1 | No | Contacto para esa consulta |
| `R/nodo/cmd` | Control | ESP32 | 1 | No | Semáforo, extracción, armado |

**Reglas.**

- Una orden nunca se retiene, para que no se repita al reconectar.
- Toda orden lleva `id`, y el receptor ignora duplicados, porque QoS 1 puede entregar dos veces.
- Cada cliente tiene usuario propio y una ACL que limita lo que puede publicar.
- Las contraseñas viven en archivos de entorno `chmod 600` en la Pi y en `secrets.py` en el ESP32, nunca en el repositorio.

**Ejemplos.**

```jsonc
// R/trabajo/cmd
{"v": 1, "id": "7f0c2d9a", "accion": "pausar", "trabajo_id": 42, "origen": "dashboard"}
```

```jsonc
// R/trabajo/estado
{"v": 1, "estado": "CORTANDO", "trabajo_id": 42, "pasada": 3, "pasadas": 7,
 "archivo": "1b_clear", "progreso": 0.41, "tapa": "cerrada", "nodo": "en_linea"}
```

```jsonc
// R/nodo/vibracion
{"v": 1, "seq": 1842, "rms_g": 0.21, "pico_g": 0.74, "uptime_ms": 912345}
```

```jsonc
// R/nodo/boton
{"v": 1, "id": "b-1843", "armado_id": "a91e", "uptime_ms": 913002}
```

## 7. Datos

Los metadatos van en MariaDB y los archivos en disco, para no guardar binarios grandes en la base.

```text
/var/lib/fresadora/
  disenos/<sha256>/placa.kicad_pcb
  disenos/<sha256>/preview.png
  disenos/<sha256>/nc/<orden>_<pasada>.nc
  diario/<trabajo_id>.jsonl
```

```mermaid
erDiagram
  FR_DISENO ||--o{ FR_PASADA_PLAN : define
  FR_DISENO ||--o{ FR_TRABAJO : genera
  FR_TRABAJO ||--o{ FR_PASADA_EJEC : ejecuta
  FR_PASADA_PLAN ||--o{ FR_PASADA_EJEC : instancia
  FR_HERRAMIENTA ||--o{ FR_PASADA_EJEC : usada_en
  FR_TRABAJO ||--o{ FR_EVENTO : registra
  FR_TRABAJO ||--o{ FR_LECTURA : acumula
  FR_DISENO {
    bigint id PK
    char sha256 UK
    varchar nombre
    varchar estado
    datetime creado
  }
  FR_PASADA_PLAN {
    bigint id PK
    bigint diseno_id FK
    int orden
    varchar tipo
    varchar herramienta_tipo
    varchar archivo
    int segundos_estimados
  }
  FR_TRABAJO {
    bigint id PK
    bigint diseno_id FK
    varchar estado
    datetime inicio
    datetime fin
  }
  FR_PASADA_EJEC {
    bigint id PK
    bigint trabajo_id FK
    bigint plan_id FK
    bigint herramienta_id FK
    decimal z0_mm
    varchar z0_metodo
    varchar estado
    datetime inicio
    datetime fin
  }
  FR_HERRAMIENTA {
    bigint id PK
    varchar tipo
    decimal diametro_mm
    int segundos_uso
    boolean activa
  }
  FR_EVENTO {
    char id PK
    bigint trabajo_id FK
    varchar tipo
    varchar severidad
    json detalle
    datetime creado
  }
  FR_LECTURA {
    bigint id PK
    bigint trabajo_id FK
    decimal rms_g
    decimal pico_g
    datetime creado
  }
```

Las tablas usan el prefijo `fr_` dentro de la base `iot08`. [P] `fr_evento.id` es único, de modo que reenviar eventos del diario local no crea duplicados. Las lecturas de vibración se guardan una vez por segundo, unas 3,700 filas por una placa de 61 minutos. [P]

## 8. Comportamiento

### 8.1 Subir un diseño

```mermaid
sequenceDiagram
  actor U as Diseñador
  participant N as Node-RED
  participant D as MariaDB
  participant M as MQTT
  participant C as Servicio CAM
  U->>N: POST /api/disenos con placa
  N->>N: Calcula SHA-256 y guarda archivo
  N->>D: Crea diseño en estado PROCESANDO
  N->>M: R/cam/cmd generar
  M->>C: Orden de generar
  C->>C: Genera y valida pasadas
  alt Correcto
    C->>M: R/cam/evento listo
    M->>N: Evento listo
    N->>D: Guarda pasadas, estado LISTO
    N-->>U: Vista previa y tiempo
  else Error
    C->>M: R/cam/evento error
    M->>N: Evento error
    N->>D: Estado RECHAZADO
    N-->>U: Motivo del rechazo
  end
```

### 8.2 Ejecutar una pasada

Control de corte y el ESP32 se comunican por MQTT, aunque el diagrama omite el broker para simplificar. El botón solo vale para el armado vigente. El `armado_id` impide que una pulsación vieja, entregada tarde, arranque otra pasada.

```mermaid
sequenceDiagram
  actor O as Operador
  participant N as Node-RED
  participant C as Control de corte
  participant E as ESP32
  participant S as SRM-20
  O->>N: Enviar a la fresadora
  N->>C: preparar trabajo
  C-->>O: Coloca la herramienta
  O->>N: Herramienta colocada
  N->>C: confirmar
  C->>S: Baja un paso
  C->>E: Consulta sonda
  E-->>C: Contacto
  C->>S: Fija Z0 y sube
  C->>C: Verifica tapa, nodo y Z0
  C->>E: Armar con armado_id y luz ámbar
  O->>E: Pulsa botón físico
  E->>C: boton con armado_id
  C->>E: Extracción encendida y luz roja
  C->>S: Husillo y G-code
  loop Durante el corte
    S-->>C: Posición y estado
    E-->>C: Tapa y vibración
    C-->>N: Progreso
  end
  C->>E: Luz ámbar, siguiente paso
  C-->>N: Pasada terminada
```

### 8.3 Estados del trabajo

```mermaid
stateDiagram-v2
  [*] --> LISTO
  LISTO --> HERRAMIENTA: preparar
  HERRAMIENTA --> MEDIR_Z0: herramienta confirmada
  MEDIR_Z0 --> ARMADO: Z0 válido y condiciones correctas
  MEDIR_Z0 --> FALLA: sonda sin resultado
  ARMADO --> CORTANDO: botón con armado vigente
  ARMADO --> HERRAMIENTA: expira o cambia una condición
  CORTANDO --> PAUSADO: pausa, tapa o alerta
  PAUSADO --> ARMADO: resuelto y confirmado
  CORTANDO --> PASADA_OK: fin de archivo
  PASADA_OK --> ARMADO: misma herramienta y mismo Z0
  PASADA_OK --> HERRAMIENTA: cambia herramienta
  PASADA_OK --> TERMINADO: última pasada
  CORTANDO --> CANCELADO: cancelar
  PAUSADO --> CANCELADO: cancelar
  CORTANDO --> FALLA: error de máquina o USB
  TERMINADO --> [*]
  CANCELADO --> [*]
  FALLA --> [*]
```

Reanudar exige pulsar otra vez el botón físico.

### 8.4 Pasadas de una placa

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

Según las notas del 30 de octubre de 2026, el acabado paralelo y el cepillado aún no se habían probado en máquina. Debe comprobarse si ya hay resultados nuevos. [V]

### 8.5 Reglas del G-code [C]

- Solo `G00 G01 G21 G90 G54 M03 M05 M30 F`.
- Sin palabra `S`, sin arcos y sin cambios de herramienta en el archivo.
- ASCII con finales de línea CRLF.
- Comentarios entre paréntesis, sin corchetes ni comillas.
- Origen en la esquina inferior izquierda, con Z0 sobre el cobre.
- Coordenadas ya reflejadas para trabajar con el cobre hacia arriba.

La velocidad del husillo no está en el archivo, hoy se ajusta en VPanel. El comando `0x3004` la fija por USB, pero también enciende el husillo al instante, así que no se envía antes del trabajo. Falta comprobar qué velocidad usa `M03` sin VPanel. [V]

## 9. Seguridad y manejo de fallas

### 9.1 Capas de protección

| Capa | Mecanismo | Depende de la red |
|---|---|:-:|
| Máquina | La SRM-20 se pausa si se abre la tapa durante la operación [C] | No |
| Persona | Botón físico y presencia al arrancar [P] | Parcial |
| Control de corte | Bloqueos antes y durante el corte [P] | No para detener |
| Nodo ESP32 | Sensores redundantes, semáforo y extracción [P] | Parcial |
| Dashboard | Avisos, pausa y cancelación [P] | Sí |

Falta decidir si se agrega un **paro físico** que corte la alimentación de 24 V de la máquina. Da una detención independiente del software, pero el manual advierte que tras un paro de emergencia hay que retirar herramienta y material antes de reinicializar, porque pueden chocar. [C] Eso debe quedar en el procedimiento.

### 9.2 Condiciones para arrancar

Control solo arma una pasada si se cumple todo esto:

- Máquina lista y sin error.
- Archivo validado, con hash igual al registrado.
- Herramienta confirmada y Z0 válido para esa pasada.
- Tapa cerrada.
- Nodo en línea con datos recientes.
- Sin otro trabajo activo.

### 9.3 Respuesta a fallas

Los tiempos son valores iniciales que se ajustarán con pruebas. [P]

| Falla | Detección | Respuesta |
|---|---|---|
| Se cae el celular o el Wi-Fi del usuario | Sin efecto en Control | El corte sigue y la vista se recupera al reconectar |
| Se cae Node-RED | LWT o supervisión de `systemd` | El corte sigue, y los eventos se reenvían después |
| Se cae MariaDB | Error de escritura | El corte sigue, y el diario local conserva eventos |
| Se pierde el ESP32 | Sin datos por 3 s o LWT | Pausa, porque se perdió la supervisión |
| ESP32 sin conexión a la Pi | Sin respuesta del broker | Ámbar intermitente, extracción sin cambios |
| Tapa abierta en corte | Máquina, reed o ambos | Pausa y evento |
| Vibración alta | RMS o pico sobre umbral en N ventanas | Pausa y alerta. Umbral por herramienta, a calibrar |
| Se cae Mosquitto | Cliente MQTT de Control | Pausa, porque se perdió la supervisión |
| Falla USB o máquina sin respuesta | Control de corte | Estado FALLA y aviso en sitio. No reintenta solo |
| Se reinicia la Pi | Al arrancar, Control halla un trabajo abierto | Lo marca interrumpido. No reanuda automáticamente |

### 9.4 Latencia de pausa y cancelación

El manual indica que cancelar elimina los datos en salida y remite a una sección sobre la demora de ese borrado, lo que sugiere un búfer en la ruta de datos. [C] Por eso los bytes enviados no equivalen a líneas ya cortadas. El progreso debe basarse en la posición leída, y hay que medir cuánto tardan en surtir efecto la pausa y la cancelación. [V]

### 9.5 Seguridad informática [P]

- Red local con WPA2 y sin puertos expuestos a internet.
- Node-RED con `adminAuth` y `credentialSecret`.
- Autenticación también para el Dashboard y la API de carga, para que cualquiera en la red no pueda operar la máquina.
- MQTT con usuarios y ACL por servicio.
- Usuario de MariaDB limitado a operaciones de datos.
- Los archivos subidos se tratan como no confiables: límite de tamaño, nombre generado por hash y procesamiento con un usuario sin privilegios.

## 10. Comunicación USB con la SRM-20

**v0.2:** la prueba de viabilidad ya se hizo con capturas de VPanel, y el control funciona en la máquina real desde Windows. Falta repetirlo desde la Pi con `pyusb`. Detalle en `PROTOCOL.md` y `HANDOFF-srm20.md`. Lo que sigue es el registro original.

### 10.1 Qué se sabe

Análisis estático de VPanel v1.10 y `SRM20ControlAPI.dll`. No se ha ejecutado VPanel ni se ha conectado la máquina para esta prueba. [C]

- Ambos binarios son x86 nativos de 32 bits.
- La DLL concentra el acceso al dispositivo, y usa `CreateFileA`, `ReadFile`, `WriteFile`, `DeviceIoControl` y funciones de impresión de Windows.
- Busca el dispositivo bajo `Enum\USB` y `Enum\USBPRINT`.
- Los códigos `DeviceIoControl` parecen comandos de fabricante de impresora USB, pendiente de cotejar con el encabezado del WDK. [V]
- VPanel maneja los estados Ready, Busy, Move, Pause, CoverOpen e Initialize.
- Se identificaron identificadores numéricos de comandos, pero **no su significado**.

### 10.2 Qué falta saber

- Qué comando corresponde a husillo, movimiento manual, origen, pausa, cancelación y posición.
- Cómo se enmarcan los comandos en USB.
- Si un archivo NC se puede transmitir desde Linux y cómo se reporta su avance.
- Si la máquina acepta estos comandos desde un host que no sea el controlador de Windows.

### 10.3 Prueba de viabilidad

1. Instalar USBPcap y Wireshark en la PC con VPanel.
2. Sin herramienta y sin material, capturar una acción a la vez: conexión, reposo, posición, movimiento por eje, husillo, origen, corte al aire, pausa, reanudación, cancelación y tapa.
3. Relacionar cada captura con los comandos identificados.
4. Reproducir desde la Pi con `libusb`, en este orden: lectura de estado, movimiento pequeño, husillo y corte al aire con pausa y cancelación.

**Criterio de aceptación:** la Pi debe leer posición y estado, mover, fijar origen, controlar el husillo, transmitir un archivo NC y pausar y detener de forma confiable. Detener debe funcionar antes de cualquier corte real.

### 10.4 Modos de operación

| Función | A. USB completo | B. Transmisión básica | C. PC con VPanel |
|---|:-:|:-:|:-:|
| Biblioteca, CAM y vista previa | Sí | Sí | Sí |
| Tapa, vibración e historial | Sí | Sí | Sí |
| Envío directo desde la Pi | Sí | Sí | No |
| Progreso real | Sí | Por verificar | Estimado |
| Pausa y cancelación remotas | Sí | Por verificar | No |
| Z0 con sonda automática | Sí | No | No |
| Arranque con botón físico | Sí | Por verificar | No |
| Requiere PC con Windows | No | Parcial | Sí |

- **Modo A:** objetivo del proyecto.
- **Modo B:** hipótesis intermedia. La Pi envía el NC como dispositivo de impresión USB, y VPanel o la PC siguen resolviendo origen y ajustes. [V]
- **Modo C:** respaldo. La Pi publica los archivos en una carpeta de red y la PC los carga en la lista de salida de VPanel. La arquitectura IoT se conserva.

No se redistribuyen binarios ni desensamblado de Roland con el proyecto.

## 11. Despliegue en la Pi [P]

| Unidad | Usuario | Depende de |
|---|---|---|
| `mosquitto.service` | `mosquitto` | Red |
| `mariadb.service` | `mysql` | Disco |
| `nodered.service` | Servicio Node-RED | Mosquitto, MariaDB |
| `fresadora-cam.service` | `fresadora-cam` | Mosquitto |
| `fresadora-control.service` | `fresadora` | Mosquitto, regla `udev` del USB |

```text
Proyecto/              repositorio público fresadora-iot
  docs/        arquitectura, protocolo, especificaciones y planes
  control/     biblioteca SRM-20, servicio de control, simulador y pruebas
  esp32/       firmware del panel
  node-red/    flujos y Dashboard
  db/          esquema de MariaDB
  jobs/        biblioteca inicial (pruebas al aire)
  pcb/         placa del panel
  propuesta/   propuesta de una página y figuras
  spikes/      pruebas desechables
  reference/   copia del proceso de fabricación (local, no se versiona)
  captures/    capturas USB (local, no se versiona)
```

## 12. Plan de construcción y validación [P]

**v0.2:** la entrega es una demostración en vivo el 2 de diciembre de 2026. El orden de trabajo y el guion de la demostración están en la especificación de diseño. La tabla original queda como referencia.

| Fase | Entregable | Se da por lista cuando |
|---|---|---|
| 0. Viabilidad | Capturas USB y decisión de modo | Se cumple o descarta la sección 10.3 |
| 1. Base IoT | Tópicos, ACL, tablas y simulador | Un trabajo simulado completo llega al historial |
| 2. Nodo | ESP32 con sensores y actuadores | Tapa, botón, LWT y semáforo funcionan de punta a punta |
| 3. CAM | Servicio y biblioteca | Una placa de ejemplo produce pasadas válidas en la Pi |
| 4. Interfaz | Dashboard y carga | Los cuatro pasos funcionan desde un celular |
| 5. Máquina | Control real, primero en vacío | Corte al aire con pausa y cancelación |
| 6. Integración | Placa real | Una PCB completa, con evidencia y registro |

### Pruebas clave

| Prueba | Resultado esperado |
|---|---|
| Publicar `pausar` dos veces con el mismo `id` | Se aplica una sola vez |
| Pulsar el botón sin armado o con `armado_id` viejo | No arranca |
| Desconectar el ESP32 durante un corte simulado | Pausa dentro del tiempo definido |
| Apagar Node-RED durante un corte simulado | Sigue y el historial se completa después |
| Abrir la tapa en corte al aire | Pausa y evento registrado |
| Reiniciar la Pi con un trabajo activo | Queda interrumpido, sin reanudar |
| Cargar un archivo inválido | Se rechaza con motivo |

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

La columna del proyecto describe objetivos, no funciones ya construidas. La Carvera Air es la alternativa más cercana en precio y conectividad. La ventaja del proyecto es aprovechar una SRM-20 existente, con flujo directo desde KiCad y datos abiertos.

## 14. Riesgos y pendientes

### 14.1 Riesgos

| Riesgo | Impacto | Mitigación |
|---|---|---|
| No se logra el control USB | Alto | Simulador, modos B y C |
| Pausa o paro con demora | Alto | Medir antes de cortar, tapa como protección primaria |
| Sonda sin continuidad o con riesgo eléctrico | Medio | Prueba en banco, Z0 manual guiado como respaldo |
| Vibración poco útil para detectar fallas | Medio | Calibrar por herramienta, usarla como aviso si no discrimina |
| CAM lenta en la Pi | Medio | Generar en segundo plano o desde laptop |
| Lectura del MPU-6050 limitada en MicroPython | Medio | Usar FIFO, bajar la tasa o pasar ese módulo a C |
| Pasadas aún no probadas | Medio | Probarlas antes de la demostración |

### 14.2 Decisiones pendientes

| Pendiente | Responsable |
|---|---|
| Confirmar qué software de KiCad a G-code recomendaba Roland. FlatCAM es una suposición | Yael |
| Confirmar sensores y actuadores del nodo, incluida la sonda | Yael |
| Decidir si se agrega paro físico por corte de alimentación | Yael y profesor |
| Confirmar disponibilidad de la fresadora para la captura USB | Yael |
| Confirmar fecha de entrega | Yael |
| Confirmar memoria de la Pi 5 | Yael |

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
