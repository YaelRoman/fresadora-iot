// Un error en cualquier nodo de esta pestaña no debe dejar al navegador esperando.
if (!msg.res) { return null; }
msg.statusCode = 500;
msg.headers = { 'Cache-Control': 'no-store' };
msg.payload = { ok: false, motivo: 'error interno del servidor' };
return msg;
