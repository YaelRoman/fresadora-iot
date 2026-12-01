// Escritor de eventos, uno a la vez y en orden de llegada: fr_trabajo debe
// existir antes que sus fr_evento (llave foránea) y las actualizaciones de un
// trabajo no deben cruzarse. Cada evento es UNA consulta con varias sentencias;
// la salida del nodo mysql (o un error, vía catch) vuelve aquí como "_fin".
//
// Horas: MariaDB guarda UTC en todas las columnas fr_*.creado/inicio/fin.
const TERMINALES = ['terminado', 'cancelado', 'falla', 'interrumpido'];
let cola = context.get('cola');
if (!cola) { cola = []; context.set('cola', cola); }

function despachar() {
    if (context.get('ocupado') || !cola.length) { return; }
    const siguiente = cola.shift();
    context.set('ocupado', true);
    // si mysql no contesta en 8 s se sigue con el siguiente (el reenvío del diario lo repara)
    context.set('reloj', setTimeout(() => { context.set('ocupado', false); despachar(); }, 8000));
    node.status({ text: `en cola: ${cola.length}` });
    node.send(siguiente);
}

if (msg.topic === '_fin' || msg._fr_cola || msg.error) {
    clearTimeout(context.get('reloj'));
    context.set('ocupado', false);
    despachar();
    return null;
}

const e = msg.payload;
if (e === null || typeof e !== 'object' || typeof e.id !== 'string' || e.id.length !== 36
    || typeof e.tipo !== 'string' || typeof e.creado !== 'string') { return null; }
const ms = Date.parse(e.creado);
if (!Number.isFinite(ms)) { return null; }
const creado = new Date(ms).toISOString().replace('T', ' ').replace('Z', '');   // UTC, DATETIME(3)
const tid = Number.isInteger(e.trabajo_id) && e.trabajo_id > 0 ? e.trabajo_id : null;
const detalle = e.detalle !== null && typeof e.detalle === 'object' ? e.detalle : {};
const severidad = ['info', 'aviso', 'error'].includes(e.severidad) ? e.severidad : 'info';
const reciente = Date.now() - ms < 60000;

// método con el que se fijó el último Z0 (solo se anota en trabajos armados en vivo)
if (tid === null && reciente) {
    if (e.tipo === 'z0_medido') { context.set('z0', 'sonda'); }
    if (e.tipo === 'origen_fijado' && detalle.ejes === 'z') { context.set('z0', 'manual'); }
}

let sql = '';
const v = [];
if (tid !== null) {
    sql += "INSERT IGNORE INTO fr_trabajo (id, estado) VALUES (?, 'armado'); ";
    v.push(tid);
}
sql += 'INSERT IGNORE INTO fr_evento (id, trabajo_id, tipo, severidad, detalle, creado) VALUES (?, ?, ?, ?, ?, ?); '
     + 'SET @nuevo = ROW_COUNT(); ';      // 0 = evento repetido: no tocar fr_trabajo otra vez
v.push(e.id, tid, e.tipo.slice(0, 32), severidad, JSON.stringify(detalle), creado);

if (tid !== null) {
    const fin = ' WHERE id = ? AND @nuevo = 1; ';
    const motivo = typeof detalle.motivo === 'string' ? detalle.motivo.slice(0, 255) : null;
    if (e.tipo === 'armado') {
        sql += 'UPDATE fr_trabajo SET archivo_id = (SELECT id FROM fr_archivo WHERE sha256 = ?), '
             + 'z0_metodo = COALESCE(?, z0_metodo)' + fin;
        v.push(String(detalle.archivo_sha256 || ''), reciente ? (context.get('z0') || null) : null, tid);
    } else if (e.tipo === 'iniciado') {
        sql += "UPDATE fr_trabajo SET inicio = ?, estado = IF(fin IS NULL, 'cortando', estado)" + fin;
        v.push(creado, tid);
    } else if (e.tipo === 'pausado' || e.tipo === 'rearmado_cancelado') {
        sql += "UPDATE fr_trabajo SET estado = IF(fin IS NULL, 'pausado', estado)" + fin;
        v.push(tid);
    } else if (e.tipo === 'reanudado') {
        sql += "UPDATE fr_trabajo SET estado = IF(fin IS NULL, 'cortando', estado)" + fin;
        v.push(tid);
    } else if (TERMINALES.includes(e.tipo)) {
        sql += 'UPDATE fr_trabajo SET estado = ?, fin = ?, motivo = ?' + fin;
        v.push(e.tipo, creado, motivo, tid);
    } else if (e.tipo === 'armado_expirado' || e.tipo === 'desarmado') {
        sql += 'UPDATE fr_trabajo SET estado = ?, fin = ?, motivo = ? WHERE id = ? AND inicio IS NULL AND @nuevo = 1; ';
        v.push(e.tipo === 'desarmado' ? 'desarmado' : 'expirado', creado,
               e.tipo === 'desarmado' ? motivo : 'tiempo_agotado', tid);
    }
}
if (cola.length < 5000) {
    cola.push({ topic: sql, payload: v, _fr_cola: true, _fr_tipo: e.tipo });
} else {
    node.warn('cola de eventos llena: se descarta ' + e.id);
}
despachar();
return null;
