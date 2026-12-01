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
            maquina: 'la fresadora se pausó sola (por ejemplo, la tapa se abrió un instante)',
            armado_expirado: 'el armado ya había expirado',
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

        // Los errores de la librería srm20 llegan en inglés: frase corta en español
        // para los que se reconocen; el texto original queda como detalle técnico.
        app.INGLES = [
            [/([XYZ]) target (-?[\d.]+) mm is outside (-?[\d.]+)\.\.(-?[\d.]+) mm/, function (m) {
                return 'el movimiento se sale del recorrido de la fresadora (' + m[1] + ' llegaría a ' + parseFloat(m[2]) + ' mm; el recorrido va de ' + parseFloat(m[3]) + ' a ' + parseFloat(m[4]) + ' mm)';
            }],
            [/machine refused command .*The cover is open/, function () { return 'la fresadora rechazó la orden porque la tapa está abierta'; }],
            [/machine refused command/, function () { return 'la fresadora rechazó la orden'; }],
            [/timed out waiting for/, function () { return 'la fresadora tardó demasiado en responder'; }],
            [/still homing/, function () { return 'la fresadora todavía se está inicializando'; }],
            [/machine is not idle/, function () { return 'la fresadora está ocupada'; }],
            [/the cover is open/i, function () { return 'la tapa está abierta'; }],
            [/does not match the status/, function () { return 'la posición que reporta la fresadora no es confiable; no se movió'; }],
            [/lost the machine|no SRM-20 found/, function () { return 'no se encuentra la fresadora (¿apagada o desconectada?)'; }],
            [/override must be|spindle speed must be/, function () { return 'el valor está fuera del rango que acepta la fresadora'; }],
            [/origin read back|origin not changed/, function () { return 'la fresadora no guardó el origen'; }],
            [/no job is running/, function () { return 'no hay un trabajo en la fresadora'; }],
            [/status block was short|returned \d+ bytes|offered \d+ reply bytes/, function () { return 'la fresadora respondió de forma inesperada'; }]
        ];
        // { texto, original }: original solo cuando el mensaje venía en inglés
        app.explicar = function (codigo) {
            if (codigo === null || codigo === undefined || codigo === '') { return { texto: '', original: '' }; }
            var crudo = String(codigo);
            if (app.MOTIVOS[crudo]) { return { texto: app.MOTIVOS[crudo], original: '' }; }
            for (var i = 0; i < app.INGLES.length; i++) {
                var m = app.INGLES[i][0].exec(crudo);
                if (m) { return { texto: app.INGLES[i][1](m), original: crudo }; }
            }
            return { texto: crudo, original: '' };
        };
        app.motivo = function (codigo) { return app.explicar(codigo).texto; };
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
            var tecnico = '';
            var ex;
            var tono = '';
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
                tono = 'ok';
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
                texto = d.motivo === 'armado_expirado'
                    ? 'Se presionó el botón del panel cuando el armado ya había expirado; no pasó nada'
                    : 'Se presionó el botón del panel sin un trabajo armado; no pasó nada';
                icono = 'mdi-gesture-tap';
                break;
            case 'rechazado':
                ex = app.explicar(d.motivo);
                tecnico = ex.original;
                texto = 'No se pudo ' + (app.COMANDOS[d.comando] || d.comando || 'ejecutar el comando') + ': ' + ex.texto;
                if (d.explicacion) { texto += ' (' + d.explicacion + ')'; }
                icono = 'mdi-hand-back-left-outline';
                break;
            case 'error_maquina':
                // la fresadora no confirmó una pausa / cancelación / reanudación
                var ordenes = { pausa: 'la pausa', cancelar: 'la cancelación', liberar: 'la liberación', machine_pause: 'la pausa',
                                machine_cancel: 'la cancelación', machine_resume: 'la reanudación', start_sending: 'el inicio del trabajo' };
                ex = app.explicar(d.mensaje);
                tecnico = ex.original || (ex.texto && !/Usa la tapa/.test(ex.texto) ? ex.texto : '');
                texto = 'La fresadora no ha confirmado ' + (ordenes[d.accion] || 'la orden (' + (d.accion || '?') + ')')
                      + '. El servicio sigue intentando; si la máquina no se detiene, usa la tapa o sus propios controles';
                icono = 'mdi-alert-outline';
                break;
            case 'origen_fijado':
                tono = 'ok';
                texto = 'Origen ' + String(d.ejes || '').toUpperCase() + ' fijado';
                if (Array.isArray(d.origen_mm)) {
                    texto += ' en X ' + app.mm(d.origen_mm[0]) + ' · Y ' + app.mm(d.origen_mm[1]) + ' · Z ' + app.mm(d.origen_mm[2]) + ' mm (máquina)';
                }
                icono = 'mdi-crosshairs-gps';
                break;
            case 'z0_medido':
                tono = 'ok';
                texto = 'Z0 medido con la sonda: la superficie está en Z ' + app.num(d.contacto_mm, 2) + ' mm de máquina; origen Z fijado en ' + app.num(d.z0_mm, 2) + ' mm';
                if (typeof d.offset_mm === 'number' && d.offset_mm !== 0) { texto += ' (compensación ' + (d.offset_mm > 0 ? '+' : '') + app.num(d.offset_mm, 2) + ' mm)'; }
                icono = 'mdi-arrow-collapse-down';
                break;
            case 'z0_fallido':
                ex = app.explicar(d.mensaje);
                tecnico = ex.original;
                texto = 'No se pudo medir Z0' + (ex.texto ? ': ' + ex.texto : '') + '. El origen Z no cambió';
                icono = 'mdi-arrow-collapse-down';
                break;
            case 'maquina_desconectada':
                texto = 'La fresadora se desconectó (USB)';
                icono = 'mdi-usb-port';
                break;
            case 'maquina_reconectada':
                tono = 'ok';
                texto = 'La fresadora volvió a conectarse y está lista';
                icono = 'mdi-usb-port';
                break;
            case 'trabajo_huerfano':
                texto = 'La fresadora tenía un trabajo que nadie supervisaba; se pausó. Libérala en la página Trabajo';
                icono = 'mdi-alert-outline';
                break;
            case 'maquina_liberada':
                texto = 'Se liberó la fresadora (se canceló el trabajo sin supervisión)';
                icono = 'mdi-lock-open-variant-outline';
                break;
            case 'vibracion_alta':
                texto = 'Vibración alta: pico de ' + app.num(d.pico_g, 2) + ' g (umbral ' + app.num(d.umbral_g, 2) + ' g). Es solo un aviso; el trabajo sigue';
                icono = 'mdi-vibrate';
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
                if (d.motivo) { ex = app.explicar(d.motivo); texto += ': ' + ex.texto; tecnico = ex.original; }
                if (d.mensaje) { ex = app.explicar(d.mensaje); texto += ': ' + ex.texto; tecnico = tecnico || ex.original; }
            }
            var color = e.severidad === 'error' ? 'error' : (e.severidad === 'aviso' ? 'warning' : (tono === 'ok' ? 'ok' : 'info'));
            return { texto: app.mayuscula(texto), icono: icono, color: color, tecnico: tecnico, avisar: tono === 'ok' };
        };

        // ---------------------------------------------------------------- avisos

        app.avisar = function (texto, color, icono, ms, tecnico) {
            app.nAviso += 1;
            var aviso = { n: app.nAviso, texto: texto, color: color || 'info', icono: icono || 'mdi-information-outline', tecnico: tecnico || '' };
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
                // avisan: todo lo que es aviso o error, los rechazos y las buenas noticias
                // que confirman una acción (origen fijado, Z0 medido, trabajo terminado...)
                var e = app.evento(p);
                if (p.severidad === 'aviso' || p.severidad === 'error' || p.tipo === 'rechazado' || e.avisar) {
                    app.avisar(e.texto, e.color, e.icono, 0, e.tecnico);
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
            if (t.cancelando) { return 'Se está cancelando un trabajo: espera a que la fresadora se detenga.'; }
            if (t.maquina_ocupada_sin_trabajo) { return 'La fresadora tiene un trabajo sin supervisión. Libérala en la página Trabajo.'; }
            if (t.estado && t.estado !== 'LISTO') { return 'Hay un trabajo en estado ' + t.estado + '. Los movimientos manuales se habilitan al terminar o cancelar.'; }
            if (m.inicializando) { return 'La fresadora se está inicializando (buscando su posición de inicio).'; }
            if (m.tapa === 'abierta') { return 'La tapa está abierta. Ciérrala para mover la fresadora.'; }
            if (m.husillo) { return 'El husillo está girando. Espera a que se detenga.'; }
            if (!m.lista) { return 'La fresadora está ocupada (en movimiento). Espera a que se detenga.'; }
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
                  ayuda: !m.conectada ? 'La fresadora no está conectada por USB.' : (m.inicializando ? 'Se está inicializando; espera unos segundos.' : (m.husillo ? 'El husillo sigue girando; espera a que se detenga.' : 'Está ocupada; espera a que termine de moverse.')) },
                { ok: vivo && !!c.tapa_cerrada, texto: 'Tapa cerrada', ayuda: 'Cierra la tapa de la fresadora.' },
                { ok: vivo && !!c.panel_en_linea, texto: 'Panel de la máquina en línea', ayuda: 'El panel (ESP32) no manda latidos: revisa su alimentación y el Wi-Fi.' },
                { ok: vivo && t.estado === 'LISTO' && !t.maquina_ocupada_sin_trabajo && !t.cancelando, texto: 'Sin otro trabajo en curso',
                  ayuda: t.cancelando ? 'Se está cancelando el trabajo anterior; espera a que la fresadora se detenga.' : t.maquina_ocupada_sin_trabajo ? 'La fresadora tiene un trabajo sin supervisión: libérala primero.' : 'Estado actual: ' + (t.estado || 'desconocido') + '.' }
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

        // ---------------------------------------------------------------- placas (trabajos de varios pasos)

        // Una placa se fresa con varios archivos en orden: <placa>_<n>[letra]_<qué>.nc
        // (p. ej. panel_1_traces_vbit.nc, panel_1c_rest.nc, panel_2_holes.nc, panel_3_outline.nc).
        // Herramientas según pcb/README.md del proyecto; si el nombre no lo dice, no se inventa.
        app.paso = function (archivo) {
            var m = /^(.+?)_(\d+)([a-z]?)_(.+)\.nc$/i.exec(archivo.nombre || '');
            if (!m) { return null; }
            var resto = m[4].toLowerCase();
            var tipos = [['traces', 'Aislar pistas'], ['clear', 'Limpiar cobre'], ['rest', 'Repasar'], ['holes', 'Barrenos'], ['outline', 'Contorno']];
            var tipo = '';
            var etiqueta = archivo.nombre;
            for (var i = 0; i < tipos.length; i++) {
                if (new RegExp('(^|_)' + tipos[i][0] + '(_|$)').test(resto)) { tipo = tipos[i][0]; etiqueta = tipos[i][1]; break; }
            }
            var herramienta = null;
            if (/(^|_)vbit(_|$)/.test(resto)) { herramienta = { clave: 'v', texto: 'fresa en V' }; }
            else if (/(^|_)endmill(_|$)/.test(resto)) { herramienta = { clave: 'p64', texto: 'fresa plana 1/64 in' }; }
            else if (tipo === 'rest') { herramienta = { clave: 'v', texto: 'la misma fresa en V de las pistas' }; }
            else if (tipo === 'clear' || tipo === 'holes' || tipo === 'outline') { herramienta = { clave: 'p32', texto: 'fresa plana 1/32 in' }; }
            return { placa: m[1], n: parseInt(m[2], 10), letra: m[3].toLowerCase(), numero: m[2] + m[3].toLowerCase(), tipo: tipo,
                     etiqueta: etiqueta, herramienta: herramienta, archivo: archivo };
        };
        // { placas: [{ nombre, pasos: [...], total_s, hechos, siguiente }], sueltos: [archivo...] }
        app.agrupar = function (archivos) {
            var mapa = {};
            var placas = [];
            var sueltos = [];
            (archivos || []).forEach(function (a) {
                var p = app.paso(a);
                if (!p) { sueltos.push(a); return; }
                var clave = p.placa.toLowerCase();
                if (!mapa[clave]) { mapa[clave] = { nombre: p.placa, pasos: [] }; placas.push(mapa[clave]); }
                mapa[clave].pasos.push(p);
            });
            placas.forEach(function (g) {
                g.pasos.sort(function (x, y) {
                    return x.n - y.n || (x.letra < y.letra ? -1 : (x.letra > y.letra ? 1 : 0)) || (x.archivo.nombre < y.archivo.nombre ? -1 : 1);
                });
                // dos archivos del mismo paso y tipo (pistas con fresa en V o plana) son alternativas
                var cubiertos = {};
                g.pasos.forEach(function (p) { if (p.archivo.terminado_ms) { cubiertos[p.numero + p.tipo] = true; } });
                g.total_s = 0;
                g.hechos = 0;
                g.siguiente = null;
                g.pasos.forEach(function (p, i) {
                    var previo = i > 0 ? g.pasos[i - 1] : null;
                    p.hecho = !!p.archivo.terminado_ms;
                    p.alternativa = !p.hecho && !!cubiertos[p.numero + p.tipo];
                    p.cambio = !!previo && !(previo.herramienta && p.herramienta && previo.herramienta.clave === p.herramienta.clave);
                    p.siguiente = false;
                    g.total_s += p.archivo.segundos_estimados || 0;
                    if (p.hecho) { g.hechos += 1; }
                    if (!p.hecho && !p.alternativa && !g.siguiente) { g.siguiente = p; p.siguiente = true; }
                });
            });
            return { placas: placas, sueltos: sueltos };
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
