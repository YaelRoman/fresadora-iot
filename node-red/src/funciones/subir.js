// POST /fresadora/subir (multipart, campo "archivo", un .nc).
// 1) guarda el archivo con nombre temporal en /var/lib/fresadora/subidas (0664)
// 2) calcula sha256 y publica biblioteca/cmd validar {ruta, sha256, nombre}
// 3) espera el biblioteca/evento con el mismo id y contesta la petición HTTP:
//    200 {ok:true,...} si entró a la biblioteca, 200 {ok:false, motivo} si
//    fresadora-control lo rechazó; 4xx/5xx solo para peticiones mal hechas o fallas
// fresadora-control valida, guarda en la biblioteca y borra el temporal.
// Salidas: 1 = respuesta HTTP, 2 = MQTT.
const SUBIDAS = '/var/lib/fresadora/subidas';
const MAX_BYTES = 8 * 1024 * 1024;        // el mismo límite que aplica fresadora-control
const ESPERA_MS = 20000;                 // + 15 s por MB: la vista previa de un archivo grande tarda
let pendientes = context.get('pendientes');
if (!pendientes) { pendientes = {}; context.set('pendientes', pendientes); }

const responder = (original, codigo, cuerpo) => {
    original.statusCode = codigo;
    original.headers = { 'Cache-Control': 'no-store' };
    original.payload = cuerpo;
    node.send([original, null]);
};

// respuesta de fresadora-control
if (!msg.req) {
    const p = msg.payload;
    if (p === null || typeof p !== 'object' || p.accion !== 'validar' || !pendientes[p.id]) { return null; }
    const espera = pendientes[p.id];
    delete pendientes[p.id];
    clearTimeout(espera.reloj);
    if (p.ok === true) {
        responder(espera.msg, 200, { ok: true, nombre: p.nombre, sha256: p.sha256, bytes: p.bytes,
                                     segundos_estimados: p.segundos_estimados });
    } else {
        responder(espera.msg, 200, { ok: false, motivo: String(p.motivo || 'archivo rechazado'),
                                     nombre: p.nombre });
    }
    return null;
}

// petición nueva
const archivos = (msg.req.files || []).filter((f) => f.fieldname === 'archivo');
if (archivos.length !== 1) {
    return responder(msg, 400, { ok: false, motivo: 'envía un solo archivo en el campo "archivo"' });
}
const archivo = archivos[0];
// multer entrega el nombre en latin1; los navegadores lo mandan en UTF-8
let nombre = Buffer.from(String(archivo.originalname || ''), 'latin1').toString('utf8');
if (nombre.includes('�')) { nombre = String(archivo.originalname || ''); }
nombre = path.basename(nombre.replace(/\\/g, '/')).replace(/[\u0000-\u001f\u007f<>"'`]/g, '').trim().slice(0, 120);
if (!/\.nc$/i.test(nombre)) {
    return responder(msg, 400, { ok: false, motivo: 'solo se aceptan archivos .nc' });
}
if (!archivo.buffer || archivo.buffer.length === 0) {
    return responder(msg, 400, { ok: false, motivo: 'el archivo está vacío' });
}
if (archivo.buffer.length > MAX_BYTES) {
    return responder(msg, 413, { ok: false, motivo: 'el archivo pesa más de 8 MB' });
}
const fr = global.get('fr') || {};
if (fr.servicio !== 'en_linea') {
    return responder(msg, 503, { ok: false, motivo: 'el servicio de control está desconectado; intenta de nuevo en un momento' });
}
const id = crypto.randomUUID();
const ruta = path.join(SUBIDAS, crypto.randomUUID().replace(/-/g, '') + '.nc');
const sha256 = crypto.createHash('sha256').update(archivo.buffer).digest('hex');
try {
    fs.writeFileSync(ruta, archivo.buffer, { mode: 0o664, flag: 'wx' });
    fs.chmodSync(ruta, 0o664);          // el umask quita la escritura de grupo
} catch (error) {
    node.error('no se pudo guardar la subida: ' + error.message);
    return responder(msg, 500, { ok: false, motivo: 'no se pudo guardar el archivo en el servidor' });
}
msg.req.files = [];                     // suelta el buffer
const bytes = archivo.buffer.length;
pendientes[id] = {
    msg,
    reloj: setTimeout(() => {
        if (!pendientes[id]) { return; }
        delete pendientes[id];
        // no se borra el temporal: control puede seguir trabajando; si lo acepta,
        // el archivo aparece en la lista por el flujo de base de datos
        responder(msg, 202, { ok: false, pendiente: true,
                              motivo: 'la validación está tardando más de lo normal; si el archivo es válido aparecerá en la lista en un momento' });
    }, ESPERA_MS + Math.ceil(bytes / 1048576) * 15000),
};
node.send([null, {
    topic: 'ibero/iot/alumno08/fresadora/biblioteca/cmd',
    payload: { v: 1, id, accion: 'validar', ruta, sha256, nombre },
    qos: 1, retain: false,
}]);
return null;
