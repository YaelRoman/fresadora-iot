// Estado central: junta todo lo que llega por MQTT en global.fr y manda cada
// cambio al tablero como {topic, payload, seq}. Los clientes nuevos piden la
// foto completa por HTTP (GET /fresadora/api/estado) y luego siguen este flujo.
const R = 'ibero/iot/alumno08/fresadora/';
let fr = global.get('fr');
if (!fr) {
    fr = { seq: 0, servicio: null, mqtt: false, maquina: null, trabajo: null, progreso: null,
           panel: { estado: null, luz: null, latido: 0 }, vibracion: [], eventos: [],
           archivos: [], vistos: [], historial_sucio: false };
    global.set('fr', fr);
}
const emitir = (clave, valor) => {
    fr.seq += 1;
    node.send({ topic: clave, payload: valor, seq: fr.seq });
};
const conexion = () => emitir('conexion', { servicio: fr.servicio, mqtt: fr.mqtt });

// estado de la conexión MQTT de Node-RED (nodo status)
if (msg.status) {
    const conectado = msg.status.fill === 'green';
    if (conectado !== fr.mqtt) {
        fr.mqtt = conectado;
        if (!conectado) { fr.servicio = null; }
        conexion();
    }
    return null;
}
// latido propio cada 2 s: el cliente sabe que el flujo sigue vivo
if (msg.topic === 'tic') {
    const ahora = Date.now();
    if (fr.historial_sucio) {
        fr.historial_sucio = false;
        emitir('historial', ahora);
    }
    while (fr.vibracion.length && fr.vibracion[0].t < ahora - 130000) { fr.vibracion.shift(); }
    const activo = fr.trabajo && fr.trabajo.estado === 'CORTANDO';
    emitir('tic', {
        ahora,
        servicio: fr.servicio,
        mqtt: fr.mqtt,
        latido_panel_s: fr.panel.latido ? Math.round((ahora - fr.panel.latido) / 1000) : null,
        progreso_viejo: !!(activo && fr.progreso_ts && ahora - fr.progreso_ts > 5000),
    });
    return null;
}
// lista de archivos recién leída de MariaDB
if (msg.topic === 'archivos') {
    fr.archivos = Array.isArray(msg.payload) ? msg.payload : [];
    emitir('archivos', fr.archivos);
    return null;
}
if (typeof msg.topic !== 'string' || !msg.topic.startsWith(R)) { return null; }
const nombre = msg.topic.slice(R.length);
const p = msg.payload;
const esObjeto = p !== null && typeof p === 'object' && !Array.isArray(p) && !Buffer.isBuffer(p);

switch (nombre) {
case 'servicio/control':
    fr.servicio = String(p);
    conexion();
    break;
case 'maquina/estado':
    if (esObjeto) { fr.maquina = p; emitir('maquina', p); }
    break;
case 'trabajo/estado':
    if (esObjeto) {
        fr.trabajo = p;
        if (p.estado === 'LISTO' || p.estado === 'FALLA') { fr.progreso = null; fr.progreso_ts = 0; }
        emitir('trabajo', p);
    }
    break;
case 'trabajo/progreso':
    if (esObjeto) { fr.progreso = p; fr.progreso_ts = Date.now(); emitir('progreso', p); }
    break;
case 'trabajo/evento': {
    if (!esObjeto || typeof p.id !== 'string') { break; }
    fr.historial_sucio = true;
    if (fr.vistos.includes(p.id)) { break; }          // reenvío del diario
    fr.vistos.push(p.id);
    if (fr.vistos.length > 400) { fr.vistos.splice(0, fr.vistos.length - 400); }
    const edad = Date.now() - Date.parse(p.creado);
    if (!(edad < 15000)) { break; }                  // viejo: solo va al historial
    fr.eventos.push(p);
    if (fr.eventos.length > 40) { fr.eventos.splice(0, fr.eventos.length - 40); }
    emitir('evento', p);
    break;
}
case 'panel/estado':
    fr.panel.estado = String(p);
    emitir('panel', { estado: fr.panel.estado, luz: fr.panel.luz });
    break;
case 'panel/cmd':
    if (esObjeto && typeof p.luz === 'string' && p.luz !== fr.panel.luz) {
        fr.panel.luz = p.luz;
        emitir('panel', { estado: fr.panel.estado, luz: fr.panel.luz });
    }
    break;
case 'panel/latido':
    fr.panel.latido = Date.now();
    break;
case 'panel/vibracion':
    if (esObjeto && Number.isFinite(p.rms_g) && Number.isFinite(p.pico_g)) {
        const punto = { t: Date.now(), rms: p.rms_g, pico: p.pico_g };
        fr.vibracion.push(punto);
        const limite = punto.t - 130000;
        while (fr.vibracion.length && (fr.vibracion[0].t < limite || fr.vibracion.length > 200)) {
            fr.vibracion.shift();
        }
        emitir('vibracion', punto);
    }
    break;
}
return null;
