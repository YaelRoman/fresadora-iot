#!/usr/bin/env node
// Genera node-red/flows.json a partir de src/ (una fuente por nodo function y por
// ui-template). Todos los nodos llevan el prefijo fr_ y viven en sus propias
// pestañas; el archivo NO contiene credenciales.
//
//   node build.mjs            -> escribe flows.json
//   node build.mjs --check    -> falla si flows.json no está al día
//
// Nodos de configuración que ya existen en la Raspberry (Práctica 3) y que se
// reutilizan por id; cámbialos con variables de entorno si tu instalación usa otros.
import { readFileSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const AQUI = dirname(fileURLToPath(import.meta.url));
const UI_BASE = process.env.FR_UI_BASE || '555b8cd961c0b991';      // ui-base "My Dashboard" (/dashboard)
const MARIADB = process.env.FR_MARIADB || '5118862aafc9eac1';      // MySQLdatabase "MariaDB iot08 (local)"
const R = 'ibero/iot/alumno08/fresadora';

const leer = (ruta) => readFileSync(join(AQUI, 'src', ruta), 'utf8').replace(/\r\n/g, '\n');
const fn = (nombre) => leer(`funciones/${nombre}.js`).trimEnd();

// Plantillas: `<!-- @include x.html -->` y `// @include x.js` insertan src/ui/x
function plantilla(nombre) {
    let texto = leer(`ui/${nombre}`);
    texto = texto.replace(/^[ \t]*<!-- @include ([\w.-]+) -->[ \t]*$/gm, (_, archivo) => leer(`ui/${archivo}`).trimEnd());
    texto = texto.replace(/^[ \t]*\/\/ @include ([\w.-]+)[ \t]*$/gm, (_, archivo) => leer(`ui/${archivo}`).trimEnd());
    if (/@include/.test(texto)) { throw new Error(`include sin resolver en ${nombre}`); }
    return texto.trimEnd();
}

const nodos = [];
const ids = new Set();
function nodo(id, type, campos) {
    if (!id.startsWith('fr_')) { throw new Error(`id sin prefijo: ${id}`); }
    if (ids.has(id)) { throw new Error(`id repetido: ${id}`); }
    ids.add(id);
    const n = { id, type, ...campos };
    nodos.push(n);
    return n;
}

// ------------------------------------------------------------------ configuración

nodo('fr_broker', 'mqtt-broker', {
    name: 'Mosquitto local (usuario nodered, fresadora)',
    broker: '127.0.0.1', port: 1883, clientid: 'nodered-fresadora', autoConnect: true, usetls: false,
    protocolVersion: 4, keepalive: 30, cleansession: true, autoUnsubscribe: true,
    birthTopic: '', birthQos: '0', birthRetain: 'false', birthPayload: '', birthMsg: {},
    closeTopic: '', closeQos: '0', closeRetain: 'false', closePayload: '', closeMsg: {},
    willTopic: '', willQos: '0', willRetain: 'false', willPayload: '', willMsg: {},
    userProps: '', sessionExpiry: '',
});

nodo('fr_tema', 'ui-theme', {
    name: 'Fresadora',
    colors: { surface: '#14213d', primary: '#1257c9', bgPage: '#eef1f6', groupBg: '#eef1f6', groupOutline: '#eef1f6' },
    sizes: { density: 'default', pagePadding: '12px', groupGap: '12px', groupBorderRadius: '0px', widgetGap: '12px' },
});

const CORTES = [
    { name: 'Default', px: '0', cols: '3' }, { name: 'Tablet', px: '576', cols: '6' },
    { name: 'Small Desktop', px: '768', cols: '9' }, { name: 'Desktop', px: '1024', cols: '12' },
];
const PAGINAS = [
    ['biblioteca', 'Fresadora · Biblioteca', 'folder-multiple-outline'],
    ['maquina', 'Fresadora · Máquina', 'axis-arrow'],
    ['trabajo', 'Fresadora · Trabajo', 'play-circle-outline'],
    ['historial', 'Fresadora · Historial', 'history'],
];
PAGINAS.forEach(([clave, titulo, icono], i) => {
    nodo(`fr_pag_${clave}`, 'ui-page', {
        name: titulo, ui: UI_BASE, path: `/fresadora-${clave}`, icon: icono, layout: 'grid', theme: 'fr_tema',
        breakpoints: CORTES, order: 10 + i, className: 'fr-pagina', visible: 'true', disabled: 'false',
    });
    nodo(`fr_grp_${clave}`, 'ui-group', {
        name: titulo, page: `fr_pag_${clave}`, width: '12', height: '1', order: 1, showTitle: false,
        className: 'fr-grupo', visible: 'true', disabled: 'false', groupType: 'default',
    });
});

// ------------------------------------------------------------------ ayudantes de flujo

let z = null;
const pestana = (id, label, info) => { nodo(id, 'tab', { label, disabled: false, info }); z = id; };
const X = [140, 400, 660, 920, 1180];
const en = (columna, fila) => ({ z, x: X[columna], y: 60 + fila * 60 });
const comentario = (id, c, f, name, info = '') => nodo(id, 'comment', { ...en(c, f), name, info, wires: [] });
const mqttIn = (id, c, f, name, topic, wires) => nodo(id, 'mqtt in', {
    ...en(c, f), name, topic: `${R}/${topic}`, qos: '1', datatype: 'auto-detect', broker: 'fr_broker',
    nl: false, rap: true, rh: 0, inputs: 0, wires: [wires],
});
const mqttOut = (id, c, f, name) => nodo(id, 'mqtt out', {
    ...en(c, f), name, topic: '', qos: '', retain: '', respTopic: '', contentType: '', userProps: '',
    correl: '', expiry: '', broker: 'fr_broker', wires: [],
});
const LIBS = { crypto: { var: 'crypto', module: 'crypto' }, fs: { var: 'fs', module: 'fs' }, path: { var: 'path', module: 'path' } };
const funcion = (id, c, f, name, fuente, wires, libs = []) => nodo(id, 'function', {
    ...en(c, f), name, func: fn(fuente), outputs: wires.length, timeout: 0, noerr: 0, initialize: '',
    finalize: '', libs: libs.map((l) => LIBS[l]), wires,
});
const inject = (id, c, f, name, topic, { cada = '', alInicio = true, espera = '5' } = {}) => nodo(id, 'inject', {
    ...en(c, f), name, props: [{ p: 'topic', vt: 'str' }], repeat: cada, crontab: '', once: alInicio,
    onceDelay: espera, topic, wires: [[]],
});
const mysql = (id, c, f, name, wires) => nodo(id, 'mysql', { ...en(c, f), mydb: MARIADB, name, wires: [wires] });
const httpIn = (id, c, f, method, url, wires, upload = false) => nodo(id, 'http in', {
    ...en(c, f), name: `${method.toUpperCase()} ${url}`, url, method, upload, swaggerDoc: '', wires: [wires],
});
const httpOut = (id, c, f) => nodo(id, 'http response', { ...en(c, f), name: 'respuesta', statusCode: '', headers: {}, wires: [] });
const ui = (id, c, f, name, archivo, extra) => nodo(id, 'ui-template', {
    ...en(c, f), group: '', page: '', ui: '', name, order: 1, width: 0, height: 0, head: '',
    format: plantilla(archivo), storeOutMessages: false, passthru: false, resendOnRefresh: false,
    templateScope: 'local', className: '', wires: [[]], ...extra,
});

// ------------------------------------------------------------------ 1. estado y tablero

pestana('fr_tab_ui', 'Fresadora 1 · Estado y tablero',
    'MQTT -> estado central (global.fr) -> tablero, y acciones del tablero -> comandos MQTT.\n\n'
    + 'Las cuatro páginas son ui-template (Vue + Vuetify). Fuentes en node-red/src del repositorio; '
    + 'este flujo se genera con `node build.mjs`, no lo edites a mano.');

comentario('fr_c_ui1', 0, 0, 'MQTT -> estado central -> tablero (todos los clientes)');
mqttIn('fr_in_todo', 0, 1, 'fresadora/#', '#', ['fr_fn_estado']);
nodo('fr_st_mqtt', 'status', { ...en(0, 2), name: 'conexión MQTT', scope: ['fr_in_todo'], wires: [['fr_fn_estado', 'fr_fn_reenviar']] });
inject('fr_inj_tic', 0, 3, 'cada 2 s', 'tic', { cada: '2', espera: '2' }).wires = [['fr_fn_estado']];
nodo('fr_li_archivos', 'link in', { ...en(0, 4), name: 'lista de archivos', links: ['fr_lo_archivos'], wires: [['fr_fn_estado']] });
funcion('fr_fn_estado', 1, 2, 'estado central', 'estado', [['fr_ui_global']]);
ui('fr_ui_global', 2, 2, 'Global: datos en vivo, avisos y navegación', 'global.vue',
    { ui: UI_BASE, templateScope: 'widget:ui', wires: [['fr_fn_comando']] });

comentario('fr_c_ui2', 0, 6, 'Acciones del tablero -> comandos {v, id, accion}');
funcion('fr_fn_comando', 3, 2, 'armar comando', 'comando', [['fr_out_cmd']], ['crypto']);
mqttOut('fr_out_cmd', 4, 2, 'comandos');
inject('fr_inj_reenviar', 0, 7, 'al arrancar (5 s)', 'arranque', { espera: '5' }).wires = [['fr_fn_reenviar']];
funcion('fr_fn_reenviar', 1, 7, 'reenviar_diario', 'reenviar', [['fr_out_cmd']], ['crypto']);

comentario('fr_c_ui3', 0, 9, 'Páginas (ui-template): leen el estado compartido del navegador');
ui('fr_ui_biblioteca', 0, 10, 'Biblioteca', 'biblioteca.vue', { group: 'fr_grp_biblioteca' });
ui('fr_ui_maquina', 1, 10, 'Máquina', 'maquina.vue', { group: 'fr_grp_maquina' });
ui('fr_ui_trabajo', 2, 10, 'Trabajo', 'trabajo.vue', { group: 'fr_grp_trabajo' });
ui('fr_ui_historial', 3, 10, 'Historial', 'historial.vue', { group: 'fr_grp_historial' });
ui('fr_ui_css', 4, 10, 'Estilos', 'estilos.css', { ui: UI_BASE, templateScope: 'site:style' });

// ------------------------------------------------------------------ 2. base de datos

pestana('fr_tab_bd', 'Fresadora 2 · Base de datos',
    'Node-RED es el único que escribe en MariaDB (tablas fr_*), siempre con consultas parametrizadas. '
    + 'Las horas se guardan en UTC.');

comentario('fr_c_bd1', 0, 0, 'trabajo/evento -> fr_trabajo + fr_evento (en orden, uno a la vez)');
mqttIn('fr_in_evento', 0, 1, 'trabajo/evento', 'trabajo/evento', ['fr_fn_cola']);
funcion('fr_fn_cola', 1, 1, 'cola de eventos', 'cola', [['fr_my_evento']]);
mysql('fr_my_evento', 2, 1, 'escribir evento', ['fr_fn_cola', 'fr_fn_relistar']);
funcion('fr_fn_relistar', 3, 1, '¿terminó un trabajo?', 'relistar', [['fr_fn_archivo']]);
nodo('fr_catch_evento', 'catch', { ...en(2, 2), name: 'error de MariaDB', scope: ['fr_my_evento'], uncaught: false, wires: [['fr_fn_cola']] });

comentario('fr_c_bd2', 0, 4, 'panel/vibracion -> fr_lectura (todas con trabajo activo; 1 de cada 10 en reposo)');
mqttIn('fr_in_vibracion', 0, 5, 'panel/vibracion', 'panel/vibracion', ['fr_fn_lectura']);
funcion('fr_fn_lectura', 1, 5, 'lectura', 'lectura', [['fr_my_lectura']]);
mysql('fr_my_lectura', 2, 5, 'escribir lectura', []);
inject('fr_inj_purga', 0, 6, 'cada 24 h', 'purga', { cada: '86400', espera: '60' }).wires = [['fr_fn_purga']];
funcion('fr_fn_purga', 1, 6, 'borrar lecturas viejas', 'purga', [['fr_my_lectura']]);

comentario('fr_c_bd3', 0, 8, 'biblioteca/evento -> fr_archivo -> lista para el tablero');
mqttIn('fr_in_biblioteca', 0, 9, 'biblioteca/evento', 'biblioteca/evento', ['fr_fn_archivo']);
inject('fr_inj_listar', 0, 10, 'al arrancar (3 s)', 'listar', { espera: '3' }).wires = [['fr_fn_archivo']];
funcion('fr_fn_archivo', 1, 9, 'archivo validado / borrado', 'archivo', [['fr_my_archivo']]);
mysql('fr_my_archivo', 2, 9, 'fr_archivo', ['fr_fn_archivos_listos']);
funcion('fr_fn_archivos_listos', 3, 9, 'lista', 'archivos_listos', [['fr_lo_archivos']]);
nodo('fr_lo_archivos', 'link out', { ...en(4, 9), name: 'lista de archivos', mode: 'link', links: ['fr_li_archivos'], wires: [] });

// ------------------------------------------------------------------ 3. HTTP

pestana('fr_tab_http', 'Fresadora 3 · HTTP',
    'Subida de archivos, vistas previas y consultas del tablero. Todo queda detrás de httpNodeAuth (settings.js).');

comentario('fr_c_h1', 0, 0, 'Subir .nc: guardar temporal -> validar por MQTT -> responder');
httpIn('fr_http_subir', 0, 1, 'post', '/fresadora/subir', ['fr_fn_subir'], true);
mqttIn('fr_in_biblioteca2', 0, 2, 'biblioteca/evento', 'biblioteca/evento', ['fr_fn_subir']);
funcion('fr_fn_subir', 1, 1, 'subir y esperar validación', 'subir', [['fr_http_r1'], ['fr_out_validar']], ['crypto', 'fs', 'path']);
httpOut('fr_http_r1', 2, 1);
mqttOut('fr_out_validar', 2, 2, 'biblioteca/cmd');

comentario('fr_c_h2', 0, 4, 'Vista previa PNG (solo sha256 de 64 hex)');
httpIn('fr_http_preview', 0, 5, 'get', '/fresadora/preview/:sha', ['fr_fn_preview']);
funcion('fr_fn_preview', 1, 5, 'leer <sha>.png', 'preview', [['fr_http_r2']], ['fs']);
httpOut('fr_http_r2', 2, 5);

comentario('fr_c_h3', 0, 7, 'Consultas del tablero');
httpIn('fr_http_estado', 0, 8, 'get', '/fresadora/api/estado', ['fr_fn_api_estado']);
funcion('fr_fn_api_estado', 1, 8, 'foto del estado', 'api_estado', [['fr_http_r3']]);
httpOut('fr_http_r3', 2, 8);
httpIn('fr_http_historial', 0, 9, 'get', '/fresadora/api/historial', ['fr_fn_api_historial']);
funcion('fr_fn_api_historial', 1, 9, 'consulta historial', 'api_historial', [['fr_my_historial']]);
mysql('fr_my_historial', 2, 9, 'leer historial', ['fr_fn_api_historial_fin']);
funcion('fr_fn_api_historial_fin', 3, 9, 'dar formato', 'api_historial_fin', [['fr_http_r4']]);
httpOut('fr_http_r4', 4, 9);
httpIn('fr_http_eventos', 0, 10, 'get', '/fresadora/api/trabajo/:id/eventos', ['fr_fn_api_eventos']);
funcion('fr_fn_api_eventos', 1, 10, 'consulta eventos', 'api_eventos', [['fr_my_eventos'], ['fr_http_r5']]);
mysql('fr_my_eventos', 2, 10, 'leer eventos', ['fr_fn_api_eventos_fin']);
funcion('fr_fn_api_eventos_fin', 3, 10, 'dar formato', 'api_eventos_fin', [['fr_http_r5']]);
httpOut('fr_http_r5', 4, 10);
nodo('fr_catch_http', 'catch', { ...en(0, 12), name: 'errores de esta pestaña', scope: null, uncaught: false, wires: [['fr_fn_http_error']] });
funcion('fr_fn_http_error', 1, 12, 'responder 500', 'http_error', [['fr_http_r6']]);
httpOut('fr_http_r6', 2, 12);

// ------------------------------------------------------------------ salida

for (const n of nodos) {
    for (const salida of n.wires || []) {
        for (const destino of salida) {
            if (!ids.has(destino)) { throw new Error(`${n.id} -> ${destino}: no existe`); }
        }
    }
}
const texto = JSON.stringify(nodos, null, 4) + '\n';
if (/"credentials"|"password"/i.test(texto)) { throw new Error('flows.json no debe llevar credenciales'); }
const destino = join(AQUI, 'flows.json');
if (process.argv.includes('--check')) {
    if (readFileSync(destino, 'utf8') !== texto) { console.error('flows.json no está al día: corre node build.mjs'); process.exit(1); }
    console.log('flows.json al día');
} else {
    writeFileSync(destino, texto);
    console.log(`flows.json: ${nodos.length} nodos`);
}
