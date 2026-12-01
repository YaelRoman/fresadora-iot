const json = (x) => { try { return typeof x === 'string' ? JSON.parse(x) : (x || {}); } catch (e) { return {}; } };
msg.statusCode = 200;
msg.headers = { 'Cache-Control': 'no-store' };
msg.payload = { eventos: (Array.isArray(msg.payload) ? msg.payload : []).map((e) => ({ ...e, detalle: json(e.detalle) })) };
return msg;
