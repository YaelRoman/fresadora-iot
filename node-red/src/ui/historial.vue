<template>
    <div v-if="s" class="fr-root">
        <!-- @include avisos.html -->

        <div class="fr-cols">
            <div class="fr-col">
                <div style="display: flex; align-items: center; justify-content: space-between; padding: 0 4px">
                    <div class="fr-h2" style="margin: 0">Últimos trabajos <span class="fr-tenue">({{ visibles.length }})</span></div>
                    <v-btn variant="text" color="primary" prepend-icon="mdi-refresh" :loading="cargando" @click="cargar()">Actualizar</v-btn>
                </div>
                <div v-if="error" class="fr-banda fr-banda-error"><v-icon icon="mdi-database-alert-outline"></v-icon><div>No se pudo leer el historial ({{ error }}).</div></div>
                <label v-if="ocultos > 0 || intentos" class="fr-interruptor">
                    <input v-model="intentos" type="checkbox">
                    <span>Mostrar intentos sin iniciar<span class="fr-tenue"> ({{ ocultos }} armados que expiraron o se desarmaron)</span></span>
                </label>
                <div v-if="listo && !visibles.length" class="fr-tarjeta fr-vacio">
                    <v-icon icon="mdi-history"></v-icon>
                    {{ trabajos.length ? 'Ningún trabajo ha iniciado todavía.' : 'Todavía no hay trabajos registrados.' }}
                </div>
                <div class="fr-trabajos">
                    <div v-for="j in visibles" :key="j.id" class="fr-trabajo">
                        <button type="button" class="fr-trabajo-cab" :aria-expanded="abierto === j.id" @click="abrir(j)">
                            <span class="fr-id fr-num">#{{ j.id }}</span>
                            <span class="fr-fila-texto">
                                <b>{{ j.archivo || 'Archivo desconocido' }}</b>
                                <span class="fr-meta fr-num" style="display: block">{{ resumen(j) }}</span>
                                <span v-if="j.motivo" class="fr-meta" style="display: block">Motivo: {{ app.motivo(j.motivo) }}</span>
                            </span>
                            <span class="fr-etiqueta" :class="'bg-' + etiqueta(j).color">{{ etiqueta(j).texto }}</span>
                            <v-icon :icon="abierto === j.id ? 'mdi-chevron-up' : 'mdi-chevron-down'"></v-icon>
                        </button>
                        <ul v-if="abierto === j.id" class="fr-eventos">
                            <li v-if="!eventos[j.id]"><span></span><span></span><span class="fr-tenue">Cargando eventos…</span></li>
                            <li v-for="e in (eventos[j.id] || [])" :key="e.id">
                                <span class="fr-h fr-num">{{ app.hora(e.creado_ms) }}</span>
                                <v-icon :icon="app.evento(e).icono" :class="'fr-sev-' + e.severidad"></v-icon>
                                <span>{{ app.evento(e).texto }}<small v-if="app.evento(e).tecnico" class="fr-tecnico">Detalle técnico: {{ app.evento(e).tecnico }}</small></span>
                            </li>
                        </ul>
                    </div>
                </div>
            </div>

            <div class="fr-col">
                <div class="fr-h2" style="margin: 0; padding: 10px 4px 0">Eventos de la máquina</div>
                <div v-if="listo && !maquina.length" class="fr-tarjeta fr-vacio">
                    <v-icon icon="mdi-format-list-bulleted"></v-icon>
                    Sin eventos fuera de un trabajo (origen fijado, comandos rechazados, conexión USB…).
                </div>
                <div v-if="maquina.length" class="fr-trabajo">
                    <ul class="fr-eventos" style="border-top: 0; padding-top: 8px">
                        <li v-for="e in maquina" :key="e.id">
                            <span class="fr-h fr-num">{{ app.fecha(e.creado_ms).replace('hoy, ', '') }}</span>
                            <v-icon :icon="app.evento(e).icono" :class="'fr-sev-' + e.severidad"></v-icon>
                            <span>{{ app.evento(e).texto }}<small v-if="app.evento(e).tecnico" class="fr-tecnico">Detalle técnico: {{ app.evento(e).tecnico }}</small></span>
                        </li>
                    </ul>
                </div>
            </div>
        </div>
        <p class="fr-nota">Las horas se muestran en la hora local de este dispositivo. La base de datos las guarda en UTC.</p>
    </div>
</template>

<script>
// @include comun.js
</script>
<script>
export default {
    data() {
        return { s: null, app: null, intentos: false, trabajos: [], maquina: [], eventos: {}, abierto: null, cargando: false, listo: false, error: '', reloj: null };
    },
    computed: {
        version() { return this.s ? this.s.historialVersion : 0; },
        // un "intento sin iniciar" es un armado que expiró o se desarmó: la fresadora nunca se movió
        ocultos() {
            return this.trabajos.filter(function (j) { return !j.inicio_ms && (j.estado === 'expirado' || j.estado === 'desarmado'); }).length;
        },
        visibles() {
            if (this.intentos) { return this.trabajos; }
            return this.trabajos.filter(function (j) { return j.inicio_ms || (j.estado !== 'expirado' && j.estado !== 'desarmado'); });
        }
    },
    watch: {
        // llegó un evento nuevo: se vuelve a leer la base un momento después
        version() {
            var yo = this;
            clearTimeout(this.reloj);
            this.reloj = setTimeout(function () { yo.cargar(); }, 1200);
        }
    },
    methods: {
        cargar() {
            var yo = this;
            this.cargando = true;
            this.app.json('/fresadora/api/historial')
                .then(function (r) {
                    yo.trabajos = r.trabajos || [];
                    yo.maquina = r.maquina || [];
                    yo.error = '';
                    yo.listo = true;
                    if (yo.abierto !== null) { yo.cargarEventos(yo.abierto); }
                })
                .catch(function (e) { yo.error = String(e.message || e); })
                .finally(function () { yo.cargando = false; });
        },
        cargarEventos(id) {
            var yo = this;
            this.app.json('/fresadora/api/trabajo/' + id + '/eventos')
                .then(function (r) { yo.eventos[id] = r.eventos || []; })
                .catch(function () { yo.eventos[id] = yo.eventos[id] || []; });
        },
        abrir(j) {
            if (this.abierto === j.id) { this.abierto = null; return; }
            this.abierto = j.id;
            this.cargarEventos(j.id);
        },
        etiqueta(j) {
            return this.app.ESTADOS_BD[j.estado] || { texto: j.estado, color: 'grey-darken-1' };
        },
        resumen(j) {
            var app = this.app;
            var partes = [app.fecha(j.inicio_ms || j.creado_ms)];
            if (j.inicio_ms && j.fin_ms) {
                partes.push('duró ' + app.duracion((j.fin_ms - j.inicio_ms) / 1000));
            } else if (j.inicio_ms) {
                partes.push('en curso');
            }
            if (typeof j.segundos_corte === 'number' && j.inicio_ms && j.fin_ms && Math.abs((j.fin_ms - j.inicio_ms) / 1000 - j.segundos_corte) > 2) {
                partes.push(app.duracion(j.segundos_corte) + ' de corte');
            }
            return partes.join(' · ');
        }
    },
    mounted() {
        this.app = window.frApp;
        this.s = window.frApp.s;
        this.cargar();
    },
    unmounted() {
        clearTimeout(this.reloj);
    }
};
</script>
