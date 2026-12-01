// Código compartido por todas las plantillas del tablero de la fresadora.
// build.mjs lo copia dentro de cada ui-template; la primera plantilla que se
// monta crea window.frApp y las demás lo reutilizan (un solo estado por pestaña
// del navegador, así cambiar de página no pierde nada).
if (!window.frApp) {
    window.frApp = (function () {
        var Vue = window.Vue;
        var s = Vue.reactive({
            cargado: false,
            errorCarga: null,
            socket: true,
            servicio: null,
            mqtt: true,
            ultimoTic: 0,
            relojServidor: 0,
            progresoViejo: false,
            maquina: null,
            trabajo: null,
            progreso: null,
            panel: { estado: null, luz: null },
            vibracion: [],
            eventos: [],
            archivos: [],
            avisos: [],
            historialVersion: 0,
            ahora: Date.now(),
            seq: 0
        });
        var app = { s: s, enviarMsg: null, pendientes: [], cargando: false, nAviso: 0 };

        // ---------------------------------------------------------------- textos

        app.ESTADOS = {
            LISTO: { titulo: 'LISTO', icono: 'mdi-check-circle', clase: 'fr-e-listo' },
            ARMADO: { titulo: 'ARMADO', icono: 'mdi-gesture-tap-button', clase: 'fr-e-armado' },
            CORTANDO: { titulo: 'CORTANDO', icono: 'mdi-cog-play', clase: 'fr-e-cortando' },
            PAUSADO: { titulo: 'PAUSADO', icono: 'mdi-pause-circle', clase: 'fr-e-pausado' },
            FALLA: { titulo: 'FALLA', icono: 'mdi-alert-octagon', clase: 'fr-e-falla' }
        };
        app.MOTIVOS = {
            maquina_no_lista: 'la fresadora no está lista',
            tapa_abierta: 'la tapa está abierta',
            panel_fuera_de_linea: 'el panel de la máquina está fuera de línea',
            overrides_no_100: 'los porcentajes de avance y husillo no están al 100 %',
            no_cabe_desde_el_origen: 'la pieza no cabe en el recorrido desde el origen actual',
            ya_hay_trabajo: 'ya hay un trabajo en curso',
            no_esta_cortando: 'no hay un trabajo cortando',
            no_esta_en_pausa: 'el trabajo no está en pausa',
            sin_trabajo: 'no hay ningún trabajo que cancelar',
            usuario: 'desde el tablero',
            tapa: 'se abrió la tapa',
            panel: 'se perdió la conexión con el panel',
            maquina: 'la fresadora no aceptó reanudar',
            usb: 'se perdió la conexión USB con la fresadora',
            tiempo_agotado: 'nadie presionó el botón a tiempo',
            reinicio_del_servicio: 'el servicio de control se reinició'
        };
        app.COMANDOS = {
            armar: 'armar el trabajo',
            pausar: 'pausar',
            reanudar: 'reanudar',
            cancelar: 'cancelar',
            jog: 'mover la fresadora',
            origen_xy: 'fijar el origen XY',
            origen_z: 'fijar el origen Z',
            ir_origen: 'ir al origen',
            view: 'ir a la posición de vista',
            sondear: 'sondear Z0',
            override: 'cambiar el porcentaje',
            validar: 'validar el archivo',
            borrar: 'borrar el archivo',
            reenviar_diario: 'reenviar el diario'
        };
        app.ESTADOS_BD = {
            armado: { texto: 'Armado', color: 'amber-darken-3' },
            cortando: { texto: 'Cortando', color: 'blue-darken-2' },
            pausado: { texto: 'En pausa', color: 'blue-grey-darken-1' },
            terminado: { texto: 'Terminado', color: 'green-darken-2' },
            cancelado: { texto: 'Cancelado', color: 'orange-darken-3' },
            falla: { texto: 'Falla', color: 'red-darken-2' },
            interrumpido: { texto: 'Interrumpido', color: 'red-darken-2' },
            expirado: { texto: 'No inició', color: 'grey-darken-1' },
            desarmado: { texto: 'No inició', color: 'grey-darken-1' }
        };

        app.motivo = function (codigo) {
            if (codigo === null || codigo === undefined || codigo === '') { return ''; }
            return app.MOTIVOS[codigo] || String(codigo);
        };
        app.mayuscula = function (texto) {
            texto = String(texto || '');
            return texto.charAt(0).toUpperCase() + texto.slice(1);
        };

        // ---------------------------------------------------------------- formato

        app.num = function (valor, decimales) {
            if (typeof valor !== 'number' || !isFinite(valor)) { return '—'; }
            return valor.toFixed(decimales === undefined ? 2 : decimales);
        };
        app.mm = function (valor) {
            if (typeof valor !== 'number' || !isFinite(valor)) { return '—'; }
            return (Math.round(valor * 100) / 100).toString();
        };
        app.duracion = function (segundos) {
            if (typeof segundos !== 'number' || !isFinite(segundos)) { return '—'; }
            segundos = Math.max(0, Math.round(segundos));
            if (segundos < 60) { return segundos + ' s'; }
            var m = Math.floor(segundos / 60);
            var r = segundos % 60;
            if (m < 60) { return m + ' min ' + (r < 10 ? '0' : '') + r + ' s'; }
            var h = Math.floor(m / 60);
            m = m % 60;
            return h + ' h ' + (m < 10 ? '0' : '') + m + ' min';
        };
        app.bytes = function (n) {
            if (typeof n !== 'number') { return '—'; }
            if (n < 1024) { return n + ' B'; }
            if (n < 1048576) { return (n / 1024).toFixed(1) + ' kB'; }
            return (n / 1048576).toFixed(1) + ' MB';
        };
        var MESES = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic'];
        var dos = function (n) { return (n < 10 ? '0' : '') + n; };
        app.hora = function (ms) {
            if (!ms) { return '—'; }
            var d = new Date(ms);
            return dos(d.getHours()) + ':' + dos(d.getMinutes()) + ':' + dos(d.getSeconds());
        };
        app.fecha = function (ms) {
            if (!ms) { return '—'; }
            var d = new Date(ms);
            var hoy = new Date();
            var dia = d.toDateString() === hoy.toDateString() ? 'hoy' : d.getDate() + ' ' + MESES[d.getMonth()];
            return dia + ', ' + dos(d.getHours()) + ':' + dos(d.getMinutes());
        };
        app.medidas = function (a) {
            var partes = [];
            if (typeof a.ancho_mm === 'number' && typeof a.alto_mm === 'number') {
                partes.push(app.mm(a.ancho_mm) + ' × ' + app.mm(a.alto_mm) + ' mm');
            }
            if (typeof a.z_min_mm === 'number') {
                partes.push('Z mín. ' + (a.z_min_mm > 0 ? '+' : '') + app.mm(a.z_min_mm) + ' mm');
            }
            return partes.join(' · ');
        };

        // ---------------------------------------------------------------- eventos

        // Devuelve { texto, icono, color } para mostrar un evento en español llano.
        app.evento = function (e) {
            var d = e.detalle || {};
            var t = e.tipo;
            var texto = t;
            var icono = 'mdi-information-outline';
            switch (t) {
            case 'armado':
                texto = 'Trabajo armado' + (d.archivo ? ' con ' + d.archivo : '') + '; espera el botón del panel';
                icono = 'mdi-gesture-tap-button';
                break;
            case 'iniciado':
                texto = 'Se presionó el botón: inició el corte';
                icono = 'mdi-play-circle-outline';
                break;
            case 'pausado':
                texto = 'Trabajo en pausa: ' + app.motivo(d.motivo);
                icono = 'mdi-pause-circle-outline';
                break;
            case 'rearmado':
                texto = 'Listo para reanudar; espera el botón del panel';
                icono = 'mdi-gesture-tap-button';
                break;
            case 'rearmado_cancelado':
                texto = 'No se reanudó: ' + app.motivo(d.motivo);
                icono = 'mdi-pause-circle-outline';
                break;
            case 'reanudado':
                texto = 'Se presionó el botón: el corte continúa';
                icono = 'mdi-play-circle-outline';
                break;
            case 'terminado':
                texto = 'Trabajo terminado' + (typeof d.segundos_corte === 'number' ? ' (' + app.duracion(d.segundos_corte) + ' de corte)' : '');
                icono = 'mdi-check-circle-outline';
                break;
            case 'cancelado':
                texto = 'Trabajo cancelado' + (typeof d.segundos_corte === 'number' ? ' a los ' + app.duracion(d.segundos_corte) + ' de corte' : '');
                icono = 'mdi-close-circle-outline';
                break;
            case 'falla':
                texto = 'Falla: ' + app.motivo(d.motivo) + '. El trabajo no se reanuda solo';
                icono = 'mdi-alert-octagon-outline';
                break;
            case 'interrumpido':
                texto = 'Trabajo interrumpido: ' + app.motivo(d.motivo);
                icono = 'mdi-alert-octagon-outline';
                break;
            case 'desarmado':
                texto = d.motivo === 'usuario' ? 'Armado cancelado desde el tablero' : 'Se desarmó: ' + app.motivo(d.motivo);
                icono = 'mdi-cancel';
                break;
            case 'armado_expirado':
                texto = 'El armado expiró: nadie presionó el botón en 60 s';
                icono = 'mdi-timer-off-outline';
                break;
            case 'boton_ignorado':
                texto = 'Se presionó el botón del panel sin un trabajo armado; no pasó nada';
                icono = 'mdi-gesture-tap';
                break;
            case 'rechazado':
                texto = 'No se pudo ' + (app.COMANDOS[d.comando] || d.comando || 'ejecutar el comando') + ': ' + app.motivo(d.motivo);
                if (d.explicacion) { texto += ' (' + d.explicacion + ')'; }
                icono = 'mdi-hand-back-left-outline';
                break;
            case 'error_maquina':
                texto = 'La fresadora devolvió un error' + (d.mensaje ? ': ' + d.mensaje : '');
                icono = 'mdi-alert-outline';
                break;
            case 'origen_fijado':
                texto = 'Origen ' + String(d.ejes || '').toUpperCase() + ' fijado';
                if (Array.isArray(d.origen_mm)) {
                    texto += ' en X ' + app.mm(d.origen_mm[0]) + ' · Y ' + app.mm(d.origen_mm[1]) + ' · Z ' + app.mm(d.origen_mm[2]) + ' mm (máquina)';
                }
                icono = 'mdi-crosshairs-gps';
                break;
            case 'z0_medido':
                texto = 'Z0 medido con la sonda: ' + app.mm(d.z0_mm) + ' mm (contacto en ' + app.mm(d.contacto_mm) + ' mm)';
                icono = 'mdi-arrow-collapse-down';
                break;
            case 'z0_fallido':
                texto = 'No se pudo medir Z0' + (d.mensaje ? ': ' + d.mensaje : '');
                icono = 'mdi-arrow-collapse-down';
                break;
            case 'maquina_desconectada':
                texto = 'La fresadora se desconectó (USB)';
                icono = 'mdi-usb-port';
                break;
            case 'maquina_reconectada':
                texto = 'La fresadora volvió a conectarse';
                icono = 'mdi-usb-port';
                break;
            case 'trabajo_huerfano':
                texto = 'La fresadora tenía un trabajo sin supervisión; se pausó';
                icono = 'mdi-alert-outline';
                break;
            case 'maquina_liberada':
                texto = 'Se liberó la fresadora (se canceló el trabajo sin supervisión)';
                icono = 'mdi-lock-open-variant-outline';
                break;
            case 'override':
                var partes = [];
                if (typeof d.avance === 'number') { partes.push('avance al ' + d.avance + ' %'); }
                if (typeof d.husillo === 'number') { partes.push('husillo al ' + d.husillo + ' %'); }
                texto = 'Porcentaje cambiado: ' + (partes.join(', ') || '—');
                icono = 'mdi-speedometer';
                break;
            default:
                texto = app.mayuscula(String(t).replace(/_/g, ' '));
                if (d.motivo) { texto += ': ' + app.motivo(d.motivo); }
                if (d.mensaje) { texto += ': ' + d.mensaje; }
            }
            var color = e.severidad === 'error' ? 'error' : (e.severidad === 'aviso' ? 'warning' : 'info');
            return { texto: app.mayuscula(texto), icono: icono, color: color };
        };

        // ---------------------------------------------------------------- avisos

        app.avisar = function (texto, color, icono, ms) {
            app.nAviso += 1;
            var aviso = { n: app.nAviso, texto: texto, color: color || 'info', icono: icono || 'mdi-information-outline' };
            s.avisos.push(aviso);
            while (s.avisos.length > 3) { s.avisos.shift(); }
            setTimeout(function () { app.cerrarAviso(aviso.n); }, ms || (color === 'error' ? 12000 : 7000));
        };
        app.cerrarAviso = function (n) {
            for (var i = 0; i < s.avisos.length; i++) {
                if (s.avisos[i].n === n) { s.avisos.splice(i, 1); return; }
            }
        };

        // ---------------------------------------------------------------- datos en vivo

        app.aplicar = function (msg) {
            var p = msg.payload;
            if (typeof msg.seq === 'number') { s.seq = msg.seq; }
            switch (msg.topic) {
            case 'maquina': s.maquina = p; break;
            case 'trabajo':
                s.trabajo = p;
                if (p && (p.estado === 'LISTO' || p.estado === 'FALLA')) { s.progreso = null; }
                break;
            case 'progreso': s.progreso = p; s.progresoViejo = false; break;
            case 'panel': s.panel = p; break;
            case 'vibracion':
                s.vibracion.push(p);
                while (s.vibracion.length > 200) { s.vibracion.shift(); }
                break;
            case 'conexion':
                s.servicio = p.servicio;
                s.mqtt = p.mqtt;
                break;
            case 'tic':
                s.servicio = p.servicio;
                s.mqtt = p.mqtt;
                s.progresoViejo = p.progreso_viejo;
                s.ultimoTic = Date.now();
                // las lecturas llevan la hora de la Raspberry: se descartan con ese mismo reloj
                s.relojServidor = p.ahora;
                while (s.vibracion.length && s.vibracion[0].t < p.ahora - 130000) { s.vibracion.shift(); }
                break;
            case 'archivos': s.archivos = p || []; break;
            case 'historial': s.historialVersion += 1; break;
            case 'evento':
                for (var i = 0; i < s.eventos.length; i++) {
                    if (s.eventos[i].id === p.id) { return; }
                }
                s.eventos.push(p);
                while (s.eventos.length > 40) { s.eventos.shift(); }
                s.historialVersion += 1;
                if (p.severidad === 'aviso' || p.severidad === 'error' || p.tipo === 'rechazado') {
                    var e = app.evento(p);
                    app.avisar(e.texto, e.color, e.icono);
                }
                break;
            }
        };
        app.recibir = function (msg) {
            if (!msg || typeof msg.topic !== 'string') { return; }
            if (!s.cargado) { app.pendientes.push(msg); return; }
            app.aplicar(msg);
        };
        // Foto completa por HTTP; lo que llegó por el socket mientras tanto se aplica después.
        app.cargar = function () {
            if (app.cargando) { return; }
            app.cargando = true;
            fetch('/fresadora/api/estado', { cache: 'no-store' })
                .then(function (r) {
                    if (!r.ok) { throw new Error('HTTP ' + r.status); }
                    return r.json();
                })
                .then(function (foto) {
                    s.servicio = foto.servicio;
                    s.mqtt = foto.mqtt;
                    s.maquina = foto.maquina;
                    s.trabajo = foto.trabajo;
                    s.progreso = foto.progreso;
                    s.panel = foto.panel || { estado: null, luz: null };
                    s.vibracion = foto.vibracion || [];
                    s.eventos = foto.eventos || [];
                    s.archivos = foto.archivos || [];
                    s.seq = foto.seq;
                    s.relojServidor = foto.ahora;
                    s.ultimoTic = Date.now();
                    s.errorCarga = null;
                    s.cargado = true;
                    s.historialVersion += 1;
                    var cola = app.pendientes;
                    app.pendientes = [];
                    cola.forEach(function (m) {
                        if (typeof m.seq !== 'number' || m.seq > foto.seq) { app.aplicar(m); }
                    });
                })
                .catch(function (error) {
                    s.errorCarga = String(error && error.message ? error.message : error);
                    setTimeout(app.cargar, 3000);
                })
                .finally(function () { app.cargando = false; });
        };
        app.json = function (ruta) {
            return fetch(ruta, { cache: 'no-store' }).then(function (r) {
                if (!r.ok) { throw new Error('HTTP ' + r.status); }
                return r.json();
            });
        };

        // ---------------------------------------------------------------- comandos

        app.cmd = function (grupo, accion, campos) {
            if (!app.enviarMsg || !s.socket) {
                app.avisar('Sin conexión con el servidor: el comando no se envió', 'error', 'mdi-lan-disconnect');
                return false;
            }
            var payload = { grupo: grupo, accion: accion };
            Object.keys(campos || {}).forEach(function (k) { payload[k] = campos[k]; });
            app.enviarMsg({ topic: 'cmd', payload: payload });
            return true;
        };

        // ---------------------------------------------------------------- estado derivado

        app.conectado = function () { return s.socket && s.mqtt && s.servicio === 'en_linea'; };
        app.estado = function () { return (s.trabajo && s.trabajo.estado) || null; };
        app.trabajoActivo = function () {
            var t = s.trabajo || {};
            return t.estado === 'CORTANDO' || t.estado === 'PAUSADO' || (t.estado === 'ARMADO' && !!t.reanudando);
        };
        app.panelEnLinea = function () { return !!(s.trabajo && s.trabajo.panel_en_linea); };
        // Por qué no se puede mover / preparar la máquina ahora ('' = sí se puede).
        app.bloqueoMaquina = function () {
            if (!s.socket) { return 'No hay conexión con el servidor.'; }
            if (!s.mqtt || s.servicio !== 'en_linea') { return 'El servicio de control está desconectado.'; }
            var m = s.maquina;
            var t = s.trabajo || {};
            if (!m || !m.conectada) { return 'La fresadora no está conectada.'; }
            if (t.maquina_ocupada_sin_trabajo) { return 'La fresadora tiene un trabajo sin supervisión. Libérala en la página Trabajo.'; }
            if (t.estado && t.estado !== 'LISTO') { return 'Hay un trabajo en estado ' + t.estado + '. Los movimientos manuales se habilitan al terminar o cancelar.'; }
            if (m.inicializando) { return 'La fresadora se está inicializando (buscando su posición de inicio).'; }
            if (m.tapa === 'abierta') { return 'La tapa está abierta. Ciérrala para mover la fresadora.'; }
            if (!m.lista) { return 'La fresadora está ocupada (' + (m.descripcion || 'en movimiento') + ').'; }
            return '';
        };
        // Condiciones para armar, en el orden en que conviene revisarlas.
        app.condiciones = function () {
            var t = s.trabajo || {};
            var c = t.condiciones || {};
            var m = s.maquina || {};
            var vivo = app.conectado();
            return [
                { ok: vivo, texto: 'Servicio de control en línea', ayuda: 'Sin el servicio no se puede enviar nada a la fresadora.' },
                { ok: vivo && !!c.maquina_lista, texto: 'Fresadora conectada y en reposo',
                  ayuda: !m.conectada ? 'La fresadora no está conectada por USB.' : (m.inicializando ? 'Se está inicializando; espera unos segundos.' : 'Está ocupada: ' + (m.descripcion || '') + '.') },
                { ok: vivo && !!c.tapa_cerrada, texto: 'Tapa cerrada', ayuda: 'Cierra la tapa de la fresadora.' },
                { ok: vivo && !!c.panel_en_linea, texto: 'Panel de la máquina en línea', ayuda: 'El panel (ESP32) no manda latidos: revisa su alimentación y el Wi-Fi.' },
                { ok: vivo && t.estado === 'LISTO' && !t.maquina_ocupada_sin_trabajo, texto: 'Sin otro trabajo en curso',
                  ayuda: t.maquina_ocupada_sin_trabajo ? 'La fresadora tiene un trabajo sin supervisión: libérala primero.' : 'Estado actual: ' + (t.estado || 'desconocido') + '.' }
            ];
        };
        // Con un trabajo en la máquina: lo que, si falla, lo pone en pausa.
        app.protecciones = function () {
            var t = s.trabajo || {};
            var m = s.maquina || {};
            var vivo = app.conectado();
            return [
                { ok: vivo, texto: 'Servicio de control en línea', ayuda: 'El corte en curso no depende del tablero, pero desde aquí no se puede pausar ni cancelar.' },
                { ok: vivo && !!m.conectada, texto: 'Fresadora conectada', ayuda: 'Se perdió la conexión USB con la fresadora.' },
                { ok: vivo && m.tapa === 'cerrada', texto: 'Tapa cerrada', ayuda: 'Con la tapa abierta el trabajo queda en pausa.' },
                { ok: vivo && !!t.panel_en_linea, texto: 'Panel de la máquina en línea', ayuda: 'Sin el panel el trabajo se pausa y no se puede reanudar.' }
            ];
        };
        app.puedeArmar = function () {
            return app.condiciones().every(function (c) { return c.ok; });
        };

        // cambia de página dentro del tablero (sin recargar)
        app.ir = function (componente, ruta) {
            var actual = componente.$route.path;
            var i = actual.indexOf('/fresadora-');
            var prefijo = i > 0 ? actual.slice(0, i) : '';
            if (actual !== prefijo + ruta) { componente.$router.push(prefijo + ruta); }
            window.scrollTo(0, 0);
        };

        setInterval(function () { s.ahora = Date.now(); }, 1000);
        return app;
    })();
}
