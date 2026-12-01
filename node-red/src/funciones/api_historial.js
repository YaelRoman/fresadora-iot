// GET /fresadora/api/historial -> últimos 50 trabajos + eventos recientes sin trabajo.
// Las horas salen como milisegundos Unix (la base guarda UTC); el navegador las
// muestra en la hora local del teléfono.
const MS = (c) => `TIMESTAMPDIFF(MICROSECOND, '1970-01-01', ${c}) DIV 1000`;
msg.topic =
    `SELECT t.id, t.estado, t.motivo, t.z0_metodo, ${MS('t.inicio')} AS inicio_ms, ${MS('t.fin')} AS fin_ms, `
  + "COALESCE(a.nombre, (SELECT JSON_UNQUOTE(JSON_EXTRACT(e.detalle, '$.archivo')) FROM fr_evento e "
  + "WHERE e.trabajo_id = t.id AND e.tipo = 'armado' ORDER BY e.creado LIMIT 1)) AS archivo, "
  + 'a.sha256, '
  + `(SELECT ${MS('MIN(e.creado)')} FROM fr_evento e WHERE e.trabajo_id = t.id) AS creado_ms, `
  + '(SELECT COUNT(*) FROM fr_evento e WHERE e.trabajo_id = t.id) AS eventos, '
  + "(SELECT JSON_EXTRACT(e.detalle, '$.segundos_corte') FROM fr_evento e WHERE e.trabajo_id = t.id "
  + "AND e.tipo IN ('terminado', 'cancelado', 'falla') LIMIT 1) AS segundos_corte "
  + 'FROM fr_trabajo t LEFT JOIN fr_archivo a ON a.id = t.archivo_id ORDER BY t.id DESC LIMIT 50; '
  + `SELECT id, tipo, severidad, detalle, ${MS('creado')} AS creado_ms FROM fr_evento `
  + 'WHERE trabajo_id IS NULL ORDER BY creado DESC LIMIT 40';
msg.payload = [];
return msg;
