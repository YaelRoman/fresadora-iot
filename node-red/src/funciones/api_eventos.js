// GET /fresadora/api/trabajo/:id/eventos -> eventos de un trabajo, en orden.
const id = String(msg.req.params.id || '');
if (!/^[0-9]{1,9}$/.test(id)) {
    msg.statusCode = 400;
    msg.payload = { ok: false, motivo: 'id inválido' };
    return [null, msg];
}
msg.topic = "SELECT id, tipo, severidad, detalle, TIMESTAMPDIFF(MICROSECOND, '1970-01-01', creado) DIV 1000 AS creado_ms "
          + 'FROM fr_evento WHERE trabajo_id = ? ORDER BY creado, tipo LIMIT 500';
msg.payload = [Number(id)];
return [msg, null];
