// GET /fresadora/api/estado -> foto completa del estado para un cliente que acaba de cargar.
const fr = global.get('fr') || {};
msg.statusCode = 200;
msg.headers = { 'Cache-Control': 'no-store' };
msg.payload = {
    seq: fr.seq || 0,
    ahora: Date.now(),
    servicio: fr.servicio || null,
    mqtt: !!fr.mqtt,
    maquina: fr.maquina || null,
    trabajo: fr.trabajo || null,
    progreso: fr.progreso || null,
    panel: { estado: (fr.panel || {}).estado || null, luz: (fr.panel || {}).luz || null },
    vibracion: fr.vibracion || [],
    eventos: fr.eventos || [],
    archivos: fr.archivos || [],
};
return msg;
