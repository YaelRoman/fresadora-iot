# Node-RED: tablero, subida de archivos e historial

Flujos de Node-RED 5 + Dashboard 2.0 (`@flowfuse/node-red-dashboard` 1.32) para la fresadora.
Node-RED hace tres cosas y ninguna decide la seguridad (eso es de `fresadora-control` y del botón físico):

1. **Tablero** en el teléfono: cuatro páginas bajo `/dashboard`.
2. **Traductor**: cada acción del tablero sale como un comando MQTT `{v: 1, id: <uuid v4>, accion, ...}`.
3. **Único escritor de MariaDB** (tablas `fr_*`), siempre con consultas parametrizadas.

## Archivos

| Ruta | Qué es |
|---|---|
| `src/funciones/*.js` | Código de cada nodo `function` (un archivo por nodo) |
| `src/ui/*.vue`, `estilos.css` | Plantillas `ui-template` (Vue 3 + Vuetify) de cada página y la hoja de estilos |
| `src/ui/comun.js` | Estado compartido del navegador, textos en español y formato; se copia dentro de cada plantilla |
| `src/ui/avisos.html`, `dialogo.html` | Trozos comunes (bandas de conexión, diálogo de confirmación) |
| `build.mjs` | Genera `flows.json` desde `src/` |
| `flows.json` | **Generado.** Solo nodos con id `fr_*`, sin credenciales |
| `deploy.sh` | Compila, respalda y despliega en la Raspberry |
| `tools/fusionar.js` | (en la Pi) sustituye los nodos `fr_*` en `~/.node-red/flows.json` y cifra la credencial MQTT |
| `tools/ajustes.js` | (en la Pi) añade a `settings.js` el inicio de sesión del tablero |
| `tools/prueba_tablero.mjs` | Prueba de punta a punta con navegador sin cabeza contra el simulador |

No edites `flows.json` ni los nodos `fr_*` en el editor: el siguiente despliegue los pisa. Cambia `src/` y vuelve a desplegar.

## Qué hacen los flujos

Tres pestañas, todas con el prefijo «Fresadora»:

**1 · Estado y tablero.** Un `mqtt in` suscrito a `ibero/iot/alumno08/fresadora/#` alimenta la función
*estado central*, que guarda lo último de cada tema en `global.fr` y lo reenvía a la plantilla global del
tablero como `{topic, payload, seq}`. Las acciones del tablero entran por la misma plantilla, pasan por
*armar comando* (lista blanca de acciones y campos, `id = crypto.randomUUID()`) y salen por `mqtt out` a
`maquina/cmd`, `trabajo/cmd` o `biblioteca/cmd`. Al arrancar (5 s) y cada vez que MQTT se reconecta se
publica `trabajo/cmd reenviar_diario {trabajos: 20}`.

**2 · Base de datos.**

- `trabajo/evento` → *cola de eventos* → MariaDB. Un evento a la vez y en orden de llegada; cada evento es una
  sola consulta: `INSERT IGNORE fr_trabajo` (si trae `trabajo_id`), `INSERT IGNORE fr_evento` por `id` y, solo
  si el evento era nuevo (`ROW_COUNT() = 1`), el `UPDATE` de `fr_trabajo`:

  | Evento | Cambio en `fr_trabajo` |
  |---|---|
  | `armado` | `archivo_id` (por `detalle.archivo_sha256`), `z0_metodo` si se fijó Z0 en esta sesión |
  | `iniciado` | `inicio`, `estado = cortando` |
  | `pausado`, `rearmado_cancelado` / `reanudado` | `estado = pausado` / `cortando` (si no ha terminado) |
  | `terminado`, `cancelado`, `falla`, `interrumpido` | `estado`, `fin`, `motivo` |
  | `armado_expirado`, `desarmado` | `estado = expirado` / `desarmado`, `fin`, `motivo` (solo si nunca inició) |

  Reenviar el diario es idempotente: lo repetido no inserta ni actualiza nada.
- `panel/vibracion` → `fr_lectura`. **Con un trabajo en la máquina se guarda cada lectura** (1 por segundo, con
  su `trabajo_id`); **en reposo, 1 de cada 10** con `trabajo_id NULL`. Una vez al día se borran las lecturas de
  reposo de más de 7 días.
- `biblioteca/evento` → `fr_archivo`: `validar` aceptado hace `INSERT ... ON DUPLICATE KEY UPDATE` (llave
  `sha256`); `borrar` aceptado hace `DELETE`. Después se relee la lista y se manda a todos los tableros.

**Horas:** todas las columnas `creado`, `inicio` y `fin` de las tablas `fr_*` se guardan en **UTC**
(`creado` del evento convertido de ISO 8601 a `DATETIME(3)`; `UTC_TIMESTAMP(3)` en archivos y lecturas). Las
consultas del tablero devuelven milisegundos Unix y el navegador los muestra en la hora local del teléfono.
Al consultar a mano: `CONVERT_TZ(creado, '+00:00', '-06:00')`.

**3 · HTTP.** Puntos de entrada propios (todos piden inicio de sesión):

| Método y ruta | Uso |
|---|---|
| `POST /fresadora/subir` | `multipart/form-data`, campo `archivo`, un `.nc` de hasta 8 MB. Guarda un temporal `0664` en `/var/lib/fresadora/subidas`, calcula `sha256`, publica `biblioteca/cmd validar {ruta, sha256, nombre}` y espera el `biblioteca/evento` con el mismo `id`. Responde `200 {ok: true, ...}` si entró a la biblioteca, `200 {ok: false, motivo}` si `fresadora-control` lo rechazó (p. ej. `código no permitido: S7000`), `400/413/503` si la petición no sirve o el servicio está desconectado y `202 {pendiente: true}` si la validación tarda más que la espera (20 s + 15 s por MB) |
| `GET /fresadora/preview/:sha` | PNG de la trayectoria. Solo acepta 64 caracteres hexadecimales en minúsculas; cualquier otra cosa es `400` |
| `GET /fresadora/api/estado` | Foto completa del estado para un tablero que acaba de cargar |
| `GET /fresadora/api/historial` | Últimos 50 trabajos y los 40 eventos más recientes sin trabajo |
| `GET /fresadora/api/trabajo/:id/eventos` | Eventos de un trabajo |

## El tablero

Entrada directa desde la red Wi-Fi de la Raspberry: **<http://192.168.100.113:1880/dashboard/fresadora-trabajo>**
(pide el usuario y la contraseña del tablero).

Páginas nuevas en el `ui-base` existente (las de las prácticas siguen igual y no muestran nada de la fresadora):
`/dashboard/fresadora-biblioteca`, `-maquina`, `-trabajo`, `-historial`. Quien entra por `/dashboard` cae en la
página «Aula» de la Práctica 3; las cuatro páginas aparecen en el menú lateral (☰) como «Fresadora · …». Dentro de
ellas hay una barra de navegación fija abajo y el estado del trabajo (y la etiqueta SIMULADOR) en la barra superior.

- **Biblioteca:** subir `.nc`, lista con vista previa, tiempo estimado, medidas y fecha; «Armar» (muestra el
  origen actual y lleva a Trabajo) y borrar con confirmación.
  Los archivos llamados `<placa>_<n>[letra]_<qué>.nc` (como los de `jobs/panel/`) se juntan en una tarjeta
  «Placa <placa>» con sus pasos en orden (1, 1b, 1c, 2, 3), etiqueta (`traces` Aislar pistas, `clear` Limpiar
  cobre, `rest` Repasar, `holes` Barrenos, `outline` Contorno), herramienta cuando el nombre o `pcb/README.md` la
  dicen (`vbit` fresa en V, `endmill` plana 1/64 in; limpieza, barrenos y contorno plana 1/32 in), tiempo total,
  aviso de cambio de herramienta y origen Z cuando la herramienta cambia respecto al paso anterior, «Hecho» con
  la hora del último trabajo `terminado` de ese archivo y «Siguiente» en el primer paso sin hacer. Armar un paso
  que no es el siguiente avisa pero se permite. Es solo presentación (`app.agrupar` en `src/ui/comun.js`): no
  cambia el contrato ni la base. «Hecho» no se reinicia al fresar otra placa igual; para empezar de cero, borra y
  vuelve a subir los archivos.
- **Máquina:** estado, posición de trabajo y de máquina, origen, porcentajes; movimiento manual con paso de
  0.1/1/10 mm; fijar origen XY/Z, ir a origen XY/Z, vista y, si `maquina/estado.sonda` es verdadero, sondear Z0.
  **Todo movimiento pide confirmación** con eje, distancia y dirección; todo lo que baja Z (Z−, ir a origen Z,
  sonda) lo dice con «ABAJO, hacia el material» y botón ámbar. Los controles se deshabilitan, con la razón a la
  vista, si la fresadora no está lista (`maquina/estado.lista`), hay un trabajo o se está cancelando uno.
- **Trabajo:** estado en grande con explicación (y cuenta regresiva al armar), archivo y avance aproximado,
  pausar / reanudar / cancelar, avance % (10–150, hasta 200 con confirmación) y husillo % (16–100) que se envían
  al soltar el control, condiciones para armar, luz del panel, vibración de los últimos 2 minutos y «Liberar
  máquina» cuando la fresadora quedó con un trabajo sin supervisión. Mientras `trabajo/estado.cancelando` es
  verdadero el estado dice CANCELANDO y qué hacer si la máquina no se detiene.
- **Historial:** trabajos con estado, hora, duración y motivo; cada uno se abre para ver sus eventos en español.
  Los armados que nunca iniciaron (expiraron o se desarmaron) quedan ocultos hasta marcar «Mostrar intentos sin
  iniciar».
- **En todas:** avisos para eventos `aviso`/`error`, comandos rechazados y confirmaciones (origen fijado, Z0
  medido, trabajo terminado, fresadora reconectada); `boton_ignorado` solo va al historial. Una banda avisa
  cuando no hay conexión con el servidor, con el broker o con `servicio/control` (el estado mostrado se marca
  como «último conocido»).
- **Textos:** los códigos de `motivo` y los tipos de evento se traducen en `src/ui/comun.js` (`MOTIVOS`,
  `evento()`). Los mensajes en inglés de la librería `srm20` que se reconocen (`INGLES`: fuera de recorrido,
  orden rechazada, tapa abierta, tiempo agotado…) se muestran con una frase en español y el texto original
  debajo como «Detalle técnico».

Cómo se mantiene el estado con varios teléfonos: Dashboard 2.0 guarda solo el último mensaje de cada widget, así
que un tablero que acaba de cargar pide la foto completa por HTTP y después aplica los mensajes en vivo con
`seq` mayor. Los mensajes en vivo van a todos los clientes; nada depende de `msg._client`.

## Requisitos en la Raspberry

- Node-RED 5 con `@flowfuse/node-red-dashboard` y `node-red-node-mysql`, `credentialSecret` fijo en `settings.js`
  y `functionExternalModules: true` (las funciones usan `crypto`, `fs` y `path`).
- Los nodos de configuración de la Práctica 3: `ui-base` «My Dashboard» y `MySQLdatabase` «MariaDB iot08 (local)».
  Sus ids están en `build.mjs` (`FR_UI_BASE`, `FR_MARIADB`); `fusionar.js` se niega a desplegar si no existen.
- Tablas de `db/schema.sql` y cuentas de Mosquitto de `control/deploy/mosquitto` (usuario `nodered`).
- El usuario de Node-RED en el grupo `fresadora` (`sudo usermod -aG fresadora ordenmoria` y reiniciar Node-RED)
  para escribir en `/var/lib/fresadora/subidas`.
- `/etc/fresadora/credenciales.env` (root, `600`) con `MQTT_NODERED_PASS`, `DASHBOARD_USER` y `DASHBOARD_PASS`.

## Compilar y desplegar

```bash
cd node-red
node build.mjs          # solo genera flows.json
./deploy.sh             # compila y despliega en la Pi (ssh pi-iot); ./deploy.sh otro-host
```

`deploy.sh` copia `flows.json` y las dos herramientas a la Pi y ahí: respalda, detiene Node-RED, sustituye **solo**
los nodos `fr_*` (los demás flujos quedan idénticos), guarda la credencial MQTT, ajusta `settings.js` y arranca.
Node-RED se reinicia (unos 10 s); un corte en curso no se entera, y lo que pase mientras tanto llega al
historial con `reenviar_diario`.

### Dónde quedan las credenciales

- **Broker MQTT** (`nodered`): solo en `~/.node-red/flows_cred.json`, cifrada con el `credentialSecret` de
  `settings.js` (AES-256-CTR, igual que Node-RED). `fusionar.js` la lee de `/etc/fresadora/credenciales.env`.
- **MariaDB:** las del nodo `MySQLdatabase` que ya existía; no se tocan.
- **Tablero:** `settings.js` guarda el usuario y el hash bcrypt de la contraseña, dentro del bloque marcado
  `// >>> fresadora-iot ... // <<< fresadora-iot`.
- En este repositorio no hay ninguna: `grep -i pass flows.json` solo encuentra la propiedad `passthru` de los
  `ui-template`.

### Inicio de sesión del tablero

`ajustes.js` define `httpNodeAuth`: `/dashboard` y `/fresadora/*` piden usuario y contraseña (HTTP Basic); esto
también protege los tableros de las prácticas. `adminAuth` (el editor) no cambia.

El socket del Dashboard 2.0 (`/dashboard/socket.io`) **no** pasa por `httpNodeAuth`, así que sin más cualquiera
en la red podría mandar acciones al tablero sin iniciar sesión. Por eso el mismo bloque define
`dashboard.ioMiddleware`: al entrar con contraseña el navegador recibe una cookie firmada (`fr_sesion`,
`HttpOnly`, `SameSite=Strict`, 30 días) y el socket solo acepta conexiones con esa cookie o con la cabecera
`Authorization`. La misma cookie vale como sesión para las peticiones HTTP siguientes, así el navegador no
repite el reto 401 en cada ruta ni envía dos veces una subida.

Para cambiar la contraseña: edita `/etc/fresadora/credenciales.env` y vuelve a correr `./deploy.sh`.

### Restaurar un respaldo

Cada despliegue deja `~/.node-red/backup-fresadora-<fecha>-<hora>/` con `flows.json`, `flows_cred.json` y
`settings.js` (se conservan el primero y los 12 más recientes). El primero es el estado anterior a este trabajo.

```bash
ssh pi-iot
cd ~/.node-red && ls -d backup-fresadora-*
sudo systemctl stop nodered
cp -p backup-fresadora-<el que quieras>/{flows.json,flows_cred.json,settings.js} .
sudo systemctl start nodered
```

## Probar con el simulador

Con `fresadora-control --sim` en marcha (`maquina/estado` trae `"simulador": true` y el tablero muestra la
etiqueta SIMULADOR):

```bash
R=ibero/iot/alumno08/fresadora
# tapa y USB del simulador (usuario control)
mosquitto_pub -u control -P "$MQTT_CONTROL_PASS" -t $R/sim/cmd -m '{"accion":"abrir_tapa"}'    # cerrar_tapa | desconectar | reconectar
# botón del panel: usa el armado_id del último panel/cmd
mosquitto_sub -u control -P "$MQTT_CONTROL_PASS" -t $R/panel/cmd -C 1
mosquitto_pub -u panel -P "$MQTT_PANEL_PASS" -t $R/panel/boton -m '{"v":1,"id":"b-123","armado_id":"<armado_id>"}'
# vibración de mentira para la gráfica
mosquitto_pub -u panel -P "$MQTT_PANEL_PASS" -t $R/panel/vibracion -m '{"v":1,"seq":1,"rms_g":0.02,"pico_g":0.07}'
```

Guion a mano: subir `jobs/air-test.nc` (aparece con vista previa y ~32 s) → subir un archivo con una línea
`S7000` (rechazado con `código no permitido: S7000`) → Armar → botón → abrir tapa (PAUSADO con el motivo) →
cerrar, Reanudar, botón → Cancelar → Historial.

`tools/prueba_tablero.mjs` hace ese recorrido completo con dos navegadores a la vez (teléfono y escritorio),
toma capturas y revisa la consola; su encabezado dice cómo correrlo (`NAVEGADOR=firefox`, `TEL=360x640` y
`PC=1280x720` cambian navegador y tamaños). Se niega a continuar si el servicio no es el simulador.

Sonda en el simulador: `sim/cmd {"accion":"superficie","z_mm":-22}` pone una superficie falsa en Z −22 mm de
máquina; baja la herramienta a unos −20.5 mm y usa «Sondear Z0». Reiniciar `fresadora-control` devuelve el origen
del simulador a su valor inicial.

## Limitaciones conocidas

- Reiniciar Node-RED borra el estado en memoria: la gráfica de vibración empieza vacía y la luz del panel se
  deduce del estado hasta el siguiente `panel/cmd` (ese tema no es retenido).
- La lista de la biblioteca sale de `fr_archivo`. Un archivo que se valide mientras Node-RED está apagado (solo
  posible con otra herramienta, como `e2e_check.py`) no aparece hasta volver a subirlo.
- Al borrar un archivo, sus trabajos conservan el nombre (se toma del evento `armado`) pero pierden `archivo_id`.
- Los textos que vienen de `fresadora-control` se muestran tal cual; un error de la librería `srm20` que no
  esté en la lista de patrones reconocidos se ve en inglés.
- La vista previa se guarda 5 minutos en la caché del navegador: tras volver a subir un archivo puede tardar ese
  tiempo en verse la imagen nueva.
- El avance es una estimación del servicio (tiempo y bytes aceptados), por eso siempre dice «aprox.».
- El tablero no es un paro de emergencia y lo dice: la protección es la tapa y los controles de la fresadora.
- Varios teléfonos pueden mandar comandos a la vez; `fresadora-control` aplica el primero y rechaza el resto.
- La contraseña del tablero viaja por HTTP sin cifrar: úsalo solo en la red Wi-Fi de la Raspberry.
