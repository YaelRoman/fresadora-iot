// biblioteca/evento -> fr_archivo, y después se vuelve a leer la lista completa.
//   validar ok -> INSERT ... ON DUPLICATE KEY UPDATE (la llave es el sha256)
//   borrar ok  -> DELETE
// Un inject al arrancar y cada trabajo terminado (topic "listar") solo leen la lista.
const LISTA = 'SELECT id, nombre, sha256, bytes, segundos_estimados, ancho_mm, alto_mm, z_min_mm, '
            + "TIMESTAMPDIFF(MICROSECOND, '1970-01-01', creado) DIV 1000 AS creado_ms, "
            // última vez que un trabajo con este archivo llegó a "terminado" (pasos hechos de una placa)
            + "(SELECT TIMESTAMPDIFF(MICROSECOND, '1970-01-01', MAX(t.fin)) DIV 1000 FROM fr_trabajo t "
            + "WHERE t.archivo_id = fr_archivo.id AND t.estado = 'terminado') AS terminado_ms "
            + 'FROM fr_archivo ORDER BY creado DESC, id DESC';
if (msg.topic === 'listar') { return { topic: LISTA, payload: [] }; }
const p = msg.payload;
if (p === null || typeof p !== 'object' || p.ok !== true || !/^[0-9a-f]{64}$/.test(p.sha256 || '')) {
    return null;
}
const num = (x) => (Number.isFinite(x) ? x : null);
if (p.accion === 'validar') {
    const min = Array.isArray(p.min_mm) ? p.min_mm : [];
    const max = Array.isArray(p.max_mm) ? p.max_mm : [];
    const resta = (i) => (Number.isFinite(min[i]) && Number.isFinite(max[i]) ? max[i] - min[i] : null);
    return {
        topic: 'INSERT INTO fr_archivo (nombre, sha256, bytes, segundos_estimados, ancho_mm, alto_mm, z_min_mm, creado) '
             + 'VALUES (?, ?, ?, ?, ?, ?, ?, UTC_TIMESTAMP(3)) '
             + 'ON DUPLICATE KEY UPDATE nombre = VALUES(nombre), bytes = VALUES(bytes), '
             + 'segundos_estimados = VALUES(segundos_estimados), ancho_mm = VALUES(ancho_mm), '
             + 'alto_mm = VALUES(alto_mm), z_min_mm = VALUES(z_min_mm); ' + LISTA,
        payload: [String(p.nombre || p.sha256.slice(0, 12) + '.nc').slice(0, 255), p.sha256,
                  num(p.bytes) || 0, num(p.segundos_estimados) || 0, resta(0), resta(1), num(min[2])],
    };
}
if (p.accion === 'borrar') {
    return { topic: 'DELETE FROM fr_archivo WHERE sha256 = ?; ' + LISTA, payload: [p.sha256] };
}
return null;
