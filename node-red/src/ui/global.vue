<!-- Se muestra en TODAS las páginas del tablero (ámbito "ui"), pero solo dibuja
     algo en las de la fresadora. Recibe los datos en vivo, guarda el estado
     compartido (window.frApp), muestra avisos y la barra de navegación, y es la
     única plantilla que manda acciones a Node-RED. -->
<template>
    <div v-if="s && visible" class="fr-global">
        <teleport to="#app-bar-actions">
            <div class="fr-barra-estado">
                <span v-if="s.maquina && s.maquina.simulador" class="fr-pastilla fr-pastilla-sim" title="El servicio usa el simulador: ninguna fresadora se mueve"><span class="fr-solo-ancho">SIMULADOR</span><span class="fr-solo-movil">SIM</span></span>
                <span class="fr-pastilla" :class="pastilla.clase">
                    <v-icon :icon="pastilla.icono"></v-icon>{{ pastilla.texto }}
                </span>
            </div>
        </teleport>
        <div class="fr-avisos" aria-live="assertive">
            <div v-for="a in s.avisos" :key="a.n" class="fr-aviso" :class="'fr-aviso-' + a.color" role="alert">
                <v-icon :icon="a.icono"></v-icon>
                <div>{{ a.texto }}<small v-if="a.tecnico" class="fr-tecnico">Detalle técnico: {{ a.tecnico }}</small></div>
                <button type="button" aria-label="Cerrar aviso" @click="cerrar(a.n)"><v-icon icon="mdi-close"></v-icon></button>
            </div>
        </div>
        <nav class="fr-nav" aria-label="Páginas de la fresadora">
            <button v-for="p in paginas" :key="p.ruta" type="button" :class="{ 'fr-activa': ruta === p.ruta }" @click="ir(p.ruta)">
                <v-icon :icon="p.icono"></v-icon>
                <span>{{ p.nombre }}</span>
                <span v-if="p.ruta === '/fresadora-trabajo' && punto" class="fr-punto" :style="{ background: punto }"></span>
            </button>
        </nav>
    </div>
</template>

<script>
// @include comun.js
</script>
<script>
export default {
    data() {
        return {
            s: null,
            paginas: [
                { ruta: '/fresadora-biblioteca', nombre: 'Biblioteca', icono: 'mdi-folder-multiple-outline' },
                { ruta: '/fresadora-maquina', nombre: 'Máquina', icono: 'mdi-axis-arrow' },
                { ruta: '/fresadora-trabajo', nombre: 'Trabajo', icono: 'mdi-play-circle-outline' },
                { ruta: '/fresadora-historial', nombre: 'Historial', icono: 'mdi-history' }
            ]
        };
    },
    computed: {
        // la ruta puede llegar con o sin el prefijo /dashboard según la versión del tablero
        ruta() {
            var r = this.$route.path;
            var i = r.indexOf('/fresadora-');
            return i === -1 ? '' : r.slice(i);
        },
        visible() { return this.$route.path.indexOf('/fresadora-') !== -1; },
        pastilla() {
            var app = window.frApp;
            if (!this.s.cargado) { return { texto: '…', icono: 'mdi-dots-horizontal', clase: 'fr-e-nada' }; }
            if (!app.conectado()) { return { texto: 'SIN CONEXIÓN', icono: 'mdi-lan-disconnect', clase: 'fr-e-falla' }; }
            if (this.s.trabajo && this.s.trabajo.cancelando) { return { texto: 'CANCELANDO', icono: 'mdi-timer-sand', clase: 'fr-e-pausado' }; }
            var e = app.ESTADOS[app.estado()];
            // LISTO pero todavía no se puede armar: neutro, igual que el banner de Trabajo
            if (app.estado() === 'LISTO' && !app.puedeArmar()) { return { texto: 'SIN TRABAJO', icono: 'mdi-alert-circle-outline', clase: 'fr-e-nada' }; }
            if (!e) { return { texto: 'SIN DATOS', icono: 'mdi-help', clase: 'fr-e-nada' }; }
            return { texto: e.titulo, icono: e.icono, clase: e.clase };
        },
        punto() {
            var colores = { ARMADO: '#f2a600', CORTANDO: '#1257c9', PAUSADO: '#3d4a63', FALLA: '#e03a31' };
            return colores[window.frApp.estado()] || '';
        }
    },
    watch: {
        visible() { document.body.classList.toggle('fr-activo', this.visible); }
    },
    methods: {
        ir(ruta) {
            window.frApp.ir(this, ruta);
        },
        cerrar(n) { window.frApp.cerrarAviso(n); }
    },
    mounted() {
        var app = window.frApp;
        var yo = this;
        var socket = this.$socket;
        this.s = app.s;
        app.enviarMsg = function (msg) { yo.send(msg); };
        socket.on('msg-input:' + this.id, function (msg) { app.recibir(msg); });
        app.s.socket = socket.connected;
        if (!app.socketListo) {
            app.socketListo = true;
            socket.on('connect', function () { app.s.socket = true; app.cargar(); });
            socket.on('disconnect', function () { app.s.socket = false; });
        }
        app.cargar();
        document.body.classList.toggle('fr-activo', this.visible);
    },
    unmounted() {
        document.body.classList.remove('fr-activo');
    }
};
</script>
