// Pide a fresadora-control que reenvíe su diario local: lo que pasó mientras
// Node-RED estaba apagado entra al historial (INSERT IGNORE descarta lo repetido).
// Se dispara al arrancar (inject a los 5 s) y cada vez que MQTT se reconecta.
if (msg.status) {
    if (msg.status.fill !== 'green') { return null; }
    const ultima = context.get('ultima') || 0;
    if (Date.now() - ultima < 30000) { return null; }
}
context.set('ultima', Date.now());
return {
    topic: 'ibero/iot/alumno08/fresadora/trabajo/cmd',
    payload: { v: 1, id: crypto.randomUUID(), accion: 'reenviar_diario', trabajos: 20 },
    qos: 1, retain: false,
};
