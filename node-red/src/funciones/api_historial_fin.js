const r = Array.isArray(msg.payload) ? msg.payload : [[], []];
const json = (x) => { try { return typeof x === 'string' ? JSON.parse(x) : (x || {}); } catch (e) { return {}; } };
msg.statusCode = 200;
msg.headers = { 'Cache-Control': 'no-store' };
msg.payload = {
    trabajos: (r[0] || []).map((t) => ({ ...t, segundos_corte: t.segundos_corte === null ? null : Number(t.segundos_corte) })),
    maquina: (r[1] || []).map((e) => ({ ...e, detalle: json(e.detalle) })),
};
return msg;
