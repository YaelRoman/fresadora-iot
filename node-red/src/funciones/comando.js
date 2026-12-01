// Convierte una acción del tablero en un comando MQTT: {v:1, id:<uuid>, accion, ...}.
// Solo pasan las acciones y campos de esta lista; la seguridad la decide
// fresadora-control (y el botón físico), nunca Node-RED.
const R = 'ibero/iot/alumno08/fresadora/';
const p = msg.payload;
if (msg.topic !== 'cmd' || p === null || typeof p !== 'object') { return null; }
const esSha = (v) => typeof v === 'string' && /^[0-9a-f]{64}$/.test(v);
const entero = (v, min, max) => Number.isInteger(v) && v >= min && v <= max;
const PASOS = [0.1, 1, 10];
let campos = null;

if (p.grupo === 'maquina') {
    if (p.accion === 'jog' && ['x', 'y', 'z'].includes(p.eje) && PASOS.includes(Math.abs(p.mm))) {
        campos = { eje: p.eje, mm: p.mm };
    } else if (['origen_xy', 'origen_z', 'view', 'sondear'].includes(p.accion)) {
        campos = {};
    } else if (p.accion === 'ir_origen' && ['xy', 'z'].includes(p.ejes)) {
        campos = { ejes: p.ejes };
    } else if (p.accion === 'override') {
        campos = {};
        if (p.avance !== undefined && entero(p.avance, 10, 200) && p.avance % 10 === 0) { campos.avance = p.avance; }
        if (p.husillo !== undefined && entero(p.husillo, 16, 100)) { campos.husillo = p.husillo; }
        if (!Object.keys(campos).length) { campos = null; }
    }
} else if (p.grupo === 'trabajo') {
    if (p.accion === 'armar' && esSha(p.archivo_sha256)) {
        campos = { archivo_sha256: p.archivo_sha256 };
    } else if (['pausar', 'reanudar', 'cancelar'].includes(p.accion)) {
        campos = {};
    }
} else if (p.grupo === 'biblioteca') {
    if (p.accion === 'borrar' && esSha(p.sha256)) { campos = { sha256: p.sha256 }; }
}
if (!campos) {
    node.warn('comando del tablero descartado: ' + JSON.stringify(p).slice(0, 200));
    return null;
}
const comando = { v: 1, id: crypto.randomUUID(), accion: p.accion, ...campos };
node.status({ text: `${p.grupo}/${p.accion} ${new Date().toLocaleTimeString()}` });
return { topic: `${R}${p.grupo}/cmd`, payload: comando, qos: 1, retain: false };
