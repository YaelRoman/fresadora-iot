// Vibración -> fr_lectura. Con un trabajo en la máquina se guarda cada lectura
// (1 por segundo) con su trabajo_id; en reposo, 1 de cada 10 con trabajo_id NULL.
// La subconsulta evita romper la llave foránea si el trabajo aún no se insertó.
const p = msg.payload;
if (p === null || typeof p !== 'object' || !Number.isFinite(p.rms_g) || !Number.isFinite(p.pico_g)) {
    return null;
}
const t = (global.get('fr') || {}).trabajo || {};
const activo = ['CORTANDO', 'PAUSADO'].includes(t.estado) || (t.estado === 'ARMADO' && t.reanudando);
let tid = null;
if (activo && Number.isInteger(t.trabajo_id)) {
    tid = t.trabajo_id;
} else {
    const n = ((context.get('n') || 0) + 1) % 10;
    context.set('n', n);
    if (n !== 1) { return null; }
}
return {
    topic: 'INSERT INTO fr_lectura (trabajo_id, rms_g, pico_g, creado) '
         + 'VALUES ((SELECT id FROM fr_trabajo WHERE id = ?), ?, ?, UTC_TIMESTAMP(3))',
    payload: [tid, p.rms_g, p.pico_g],
};
