<template>
    <div v-if="s" class="fr-root">
        <!-- @include avisos.html -->

        <section class="fr-estado" :class="[banner.clase, { 'fr-viejo': !vivo }]" aria-live="polite">
            <v-icon class="fr-estado-icono" :icon="banner.icono"></v-icon>
            <div class="fr-estado-texto">
                <div class="fr-estado-titulo">{{ banner.titulo }}</div>
                <div class="fr-estado-explica">{{ banner.explica }}</div>
            </div>
            <div v-if="cuenta !== null" class="fr-estado-cuenta">
                <v-progress-circular :model-value="cuenta / 60 * 100" size="76" width="7" color="white">
                    <span class="fr-seg fr-num">{{ cuenta }} s</span>
                </v-progress-circular>
            </div>
        </section>

        <div v-if="t.maquina_ocupada_sin_trabajo && vivo" class="fr-banda fr-banda-aviso" role="alert">
            <v-icon icon="mdi-alert"></v-icon>
            <div style="flex: 1">
                <b>La fresadora tiene un trabajo que este sistema no está supervisando</b> (quedó de un reinicio). Está en pausa.
                Libérala para cancelarlo y poder usarla.
                <div style="margin-top: 10px">
                    <v-btn color="warning" variant="flat" prepend-icon="mdi-lock-open-variant-outline" @click="pedirLiberar()">Liberar máquina</v-btn>
                </div>
            </div>
        </div>

        <div class="fr-cols">
            <div class="fr-col">
                <div class="fr-tarjeta">
                    <h2>Trabajo actual</h2>
                    <div v-if="archivo" class="fr-archivo">
                        <button type="button" class="fr-mini" aria-label="Ampliar vista previa" @click="ampliar = true">
                            <img v-if="!sinImagen" :src="'/fresadora/preview/' + archivo.sha256" alt="Vista previa de la trayectoria" @error="sinImagen = true">
                            <v-icon v-else icon="mdi-image-off-outline"></v-icon>
                        </button>
                        <div style="min-width: 0">
                            <div class="fr-archivo-nombre">{{ archivo.nombre || 'Archivo sin nombre' }}</div>
                            <div class="fr-meta">Trabajo n.º {{ t.trabajo_id }} · duración estimada {{ app.duracion(archivo.segundos_estimados) }}</div>
                        </div>
                    </div>
                    <div v-else class="fr-vacio" style="padding: 10px 12px 4px">
                        <v-icon icon="mdi-inbox-outline"></v-icon>
                        No hay ningún trabajo en la máquina.
                        <div style="margin-top: 12px">
                            <v-btn color="primary" variant="flat" prepend-icon="mdi-folder-multiple-outline" @click="irBiblioteca()">Elegir archivo en Biblioteca</v-btn>
                        </div>
                    </div>

                    <div v-if="archivo" class="fr-progreso">
                        <div class="fr-progreso-cab">
                            <span class="fr-progreso-pct fr-num">{{ pct }} %</span>
                            <span class="fr-tenue fr-chico">avance aprox.</span>
                        </div>
                        <div class="fr-barra" :class="{ 'fr-barra-pausa': t.estado !== 'CORTANDO' }" role="progressbar" :aria-valuenow="pct" aria-valuemin="0" aria-valuemax="100">
                            <div :style="{ width: pct + '%' }"></div>
                        </div>
                        <div class="fr-progreso-pie fr-num">
                            <span>Transcurrido {{ app.duracion(p ? p.transcurrido_s : 0) }}</span>
                            <span>Faltan aprox. {{ app.duracion(p ? p.restante_s : archivo.segundos_estimados) }}</span>
                        </div>
                        <div v-if="s.progresoViejo" class="fr-ayuda">El avance no se ha actualizado en los últimos segundos.</div>
                    </div>

                    <div class="fr-botones">
                        <v-btn color="primary" variant="tonal" prepend-icon="mdi-pause" :disabled="!puedePausar" @click="pausar()">Pausar</v-btn>
                        <v-btn color="#177a3d" variant="flat" prepend-icon="mdi-play" :disabled="!puedeReanudar" @click="reanudar()">Reanudar</v-btn>
                        <v-btn color="error" variant="tonal" prepend-icon="mdi-close" :disabled="!puedeCancelar" @click="pedirCancelar()">Cancelar</v-btn>
                    </div>
                    <div v-if="ayudaBotones" class="fr-ayuda">{{ ayudaBotones }}</div>
                </div>

                <div class="fr-tarjeta">
                    <h2>Velocidad durante el corte</h2>
                    <div class="fr-over" :class="{ 'fr-viejo': !activo }">
                        <span>Avance</span>
                        <v-slider v-model="avance" :min="10" :max="avanceMax" :step="10" :disabled="!activo || !vivo" color="primary" hide-details thumb-size="22"
                            aria-label="Porcentaje de avance" @start="arrastra('avance')" @end="soltar('avance')" @update:model-value="teclado('avance')"></v-slider>
                        <span class="fr-over-valor fr-num">{{ avance }} %</span>
                        <span>Husillo</span>
                        <v-slider v-model="husillo" :min="16" :max="100" :step="4" :disabled="!activo || !vivo" color="primary" hide-details thumb-size="22"
                            aria-label="Porcentaje de velocidad del husillo" @start="arrastra('husillo')" @end="soltar('husillo')" @update:model-value="teclado('husillo')"></v-slider>
                        <span class="fr-over-valor fr-num">{{ husillo }} %</span>
                    </div>
                    <div class="fr-ayuda">
                        <span v-if="!activo">Se puede ajustar solo mientras hay un trabajo en la máquina. Al armar el siguiente, ambos vuelven a 100 %.</span>
                        <span v-else>El cambio se envía al soltar el control. Valores reales de la fresadora: avance {{ m.override_avance }} %, husillo {{ m.override_husillo }} %.
                            <a v-if="avanceMax < 200" href="#" @click.prevent="pedirMasAvance()">Permitir avance hasta 200 %</a>
                        </span>
                    </div>
                </div>
            </div>

            <div class="fr-col">
                <div class="fr-tarjeta">
                    <h2>{{ t.estado === 'LISTO' || !t.estado ? 'Condiciones para armar' : 'Estado de las protecciones' }}</h2>
                    <ul class="fr-lista">
                        <li v-for="(c, i) in lista" :key="i">
                            <v-icon :icon="c.ok ? 'mdi-check-circle' : 'mdi-close-circle'" :class="c.ok ? 'fr-si' : 'fr-no'"></v-icon>
                            <div>
                                <div>{{ c.texto }}</div>
                                <div v-if="!c.ok" class="fr-meta">{{ c.ayuda }}</div>
                            </div>
                        </li>
                    </ul>
                    <div class="fr-ayuda" style="margin-top: 14px">
                        <span class="fr-luz" :class="'fr-luz-' + (panelVivo ? luzClave : '')"></span>
                        Panel de la máquina: {{ panelVivo ? 'en línea' : 'fuera de línea' }}<span v-if="panelVivo && luz">, luz {{ luz }}</span>.
                        El corte solo inicia o se reanuda con el botón físico del panel.
                    </div>
                </div>

                <div class="fr-tarjeta">
                    <h2>Vibración (últimos 2 min)</h2>
                    <div v-if="serie.n === 0" class="fr-vacio">
                        <v-icon icon="mdi-vibrate-off"></v-icon>
                        Todavía no llegan lecturas del sensor de vibración del panel.
                    </div>
                    <div v-else>
                        <div class="fr-leyenda fr-num">
                            <span><i style="background: #257de0"></i>RMS <b>{{ app.num(serie.ultimo.rms, 3) }} g</b></span>
                            <span><i style="background: #f47230"></i>Pico <b>{{ app.num(serie.ultimo.pico, 3) }} g</b></span>
                        </div>
                        <div ref="graf" class="fr-graf" @pointermove="mira($event)" @pointerdown="mira($event)" @pointerleave="tip = null">
                            <svg :viewBox="'0 0 ' + ancho + ' 190'" preserveAspectRatio="none" role="img"
                                :aria-label="'Vibración: RMS ' + app.num(serie.ultimo.rms, 3) + ' g, pico ' + app.num(serie.ultimo.pico, 3) + ' g'">
                                <g v-for="g in serie.rejilla" :key="g.v">
                                    <line :x1="38" :x2="ancho - 6" :y1="g.y" :y2="g.y" stroke="#e3e8f0" stroke-width="1"></line>
                                    <text x="32" :y="g.y + 4" text-anchor="end">{{ g.texto }}</text>
                                </g>
                                <text x="38" y="186">hace 2 min</text>
                                <text :x="ancho - 6" y="186" text-anchor="end">ahora</text>
                                <text x="4" y="10">g</text>
                                <path :d="serie.pico" fill="none" stroke="#f47230" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"></path>
                                <path :d="serie.rms" fill="none" stroke="#257de0" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"></path>
                                <g v-if="tip">
                                    <line :x1="tip.x" :x2="tip.x" y1="8" y2="168" stroke="#54617a" stroke-width="1" stroke-dasharray="3 3"></line>
                                    <circle :cx="tip.x" :cy="tip.yPico" r="4" fill="#f47230" stroke="#fff" stroke-width="2"></circle>
                                    <circle :cx="tip.x" :cy="tip.yRms" r="4" fill="#257de0" stroke="#fff" stroke-width="2"></circle>
                                </g>
                            </svg>
                            <div v-if="tip" class="fr-graf-tip fr-num" :style="{ left: tip.izq + 'px' }">
                                hace {{ tip.hace }} s · RMS {{ app.num(tip.rms, 3) }} g · pico {{ app.num(tip.pico, 3) }} g
                            </div>
                        </div>
                    </div>
                </div>
            </div>
        </div>

        <p class="fr-nota">
            Este tablero no es un paro de emergencia. La protección es la tapa de la fresadora y sus propios controles:
            ante cualquier riesgo, abre la tapa o apaga la máquina.
        </p>

        <v-dialog v-model="ampliar" max-width="720">
            <v-card class="fr-dialogo">
                <div class="fr-dialogo-titulo"><span>{{ archivo ? archivo.nombre : '' }}</span></div>
                <div class="fr-dialogo-cuerpo">
                    <img v-if="archivo && !sinImagen" class="fr-grande" :src="'/fresadora/preview/' + archivo.sha256" alt="Vista previa de la trayectoria">
                    <p v-else>Este archivo no tiene vista previa.</p>
                </div>
                <div class="fr-dialogo-botones"><v-btn variant="text" size="large" @click="ampliar = false">Cerrar</v-btn></div>
            </v-card>
        </v-dialog>
        <!-- @include dialogo.html -->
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
            app: null,
            ampliar: false,
            sinImagen: false,
            avance: 100,
            husillo: 100,
            avanceMax: 150,
            tocando: '',
            esperaHasta: 0,
            relojTeclado: null,
            ancho: 600,
            tip: null,
            dlg: { abierto: false, titulo: '', lineas: [], alerta: '', bloqueo: '', boton: '', color: '', icono: '', cancelar: '', accion: null }
        };
    },
    computed: {
        t() { return this.s.trabajo || {}; },
        m() { return this.s.maquina || {}; },
        // los vigilantes (watch) se evalúan antes de montar: deben aguantar s = null
        maquinaViva() { return this.s ? this.s.maquina : null; },
        ahora() { return this.s ? this.s.ahora : 0; },
        sha() { return this.s && this.s.trabajo && this.s.trabajo.archivo ? this.s.trabajo.archivo.sha256 : ''; },
        p() { return this.s.progreso; },
        vivo() { return this.app.conectado(); },
        activo() { return this.app.trabajoActivo(); },
        archivo() { return this.t.archivo || null; },
        panelVivo() { return this.vivo && this.app.panelEnLinea(); },
        luz() {
            var nombres = { verde: 'verde', ambar: 'ámbar', rojo: 'roja', rojo_parpadeo: 'roja parpadeando' };
            return nombres[this.luzClave] || '';
        },
        // panel/cmd no es retenido: si aún no se ha visto uno, la luz se deduce del estado
        luzClave() {
            var porEstado = { LISTO: 'verde', ARMADO: 'ambar', CORTANDO: 'rojo', PAUSADO: 'ambar', FALLA: 'rojo_parpadeo' };
            return this.s.panel.luz || porEstado[this.t.estado] || '';
        },
        condiciones() { return this.app.condiciones(); },
        lista() { return this.t.estado === 'LISTO' || !this.t.estado ? this.app.condiciones() : this.app.protecciones(); },
        cuenta() {
            if (!this.vivo || this.t.estado !== 'ARMADO' || typeof this.t.expira_en_s !== 'number') { return null; }
            return this.t.expira_en_s;
        },
        pct() {
            var f = this.p && typeof this.p.fraccion === 'number' ? this.p.fraccion : 0;
            return Math.round(f * 100);
        },
        puedePausar() { return this.vivo && this.t.estado === 'CORTANDO'; },
        puedeReanudar() { return this.vivo && this.t.estado === 'PAUSADO' && !!this.t.puede_reanudar; },
        puedeCancelar() { return this.vivo && ['ARMADO', 'CORTANDO', 'PAUSADO'].indexOf(this.t.estado) !== -1; },
        ayudaBotones() {
            var t = this.t;
            if (!this.vivo) { return 'Sin conexión con el servicio de control: no se pueden enviar comandos.'; }
            if (t.estado === 'PAUSADO' && !t.puede_reanudar) {
                if (this.m.tapa === 'abierta') { return 'Reanudar se habilita al cerrar la tapa.'; }
                if (!t.panel_en_linea) { return 'Reanudar se habilita cuando el panel de la máquina vuelva a estar en línea.'; }
                return 'Reanudar se habilita cuando la fresadora esté lista.';
            }
            if (t.estado === 'PAUSADO') { return 'Reanudar vuelve a armar el trabajo: después hay que presionar el botón del panel.'; }
            if (t.estado === 'ARMADO') { return 'Cancelar desarma el trabajo; la fresadora no se ha movido' + (t.reanudando ? ' desde la pausa.' : '.'); }
            return '';
        },
        banner() {
            var app = this.app;
            var t = this.t;
            var e = app.ESTADOS[t.estado];
            if (!this.s.cargado) { return { titulo: '…', icono: 'mdi-dots-horizontal', clase: 'fr-e-nada', explica: 'Cargando el estado del trabajo.' }; }
            if (!e) { return { titulo: 'SIN DATOS', icono: 'mdi-help-circle', clase: 'fr-e-nada', explica: 'El servicio de control todavía no ha publicado el estado del trabajo.' }; }
            if (t.cancelando && this.vivo) {
                return { titulo: 'CANCELANDO', icono: 'mdi-timer-sand', clase: 'fr-e-pausado',
                         explica: 'Esperando a que la fresadora se detenga y suelte el trabajo. Si sigue moviéndose, abre la tapa o usa los controles de la máquina.' };
            }
            var nombre = t.archivo && t.archivo.nombre ? t.archivo.nombre : 'el archivo';
            var explica = '';
            var falta = null;
            if (t.estado === 'LISTO') {
                this.condiciones.forEach(function (c) { if (!c.ok && !falta) { falta = c; } });
                if (t.maquina_ocupada_sin_trabajo) {
                    explica = 'No hay trabajo nuestro en curso, pero la fresadora está ocupada. Libérala para continuar.';
                } else if (falta) {
                    explica = 'Todavía no se puede armar un trabajo: ' + falta.ayuda;
                } else {
                    explica = 'Todo en orden. Elige un archivo en Biblioteca y ármalo.';
                }
            } else if (t.estado === 'ARMADO') {
                explica = 'Presiona el botón del panel para ' + (t.reanudando ? 'reanudar' : 'iniciar') + ' — expira en ' + (typeof t.expira_en_s === 'number' ? t.expira_en_s : '…') + ' s';
            } else if (t.estado === 'CORTANDO') {
                explica = 'La fresadora está ejecutando ' + nombre + '.';
            } else if (t.estado === 'PAUSADO') {
                var porque = { usuario: 'En pausa: se pidió desde el tablero.', tapa: 'En pausa: se abrió la tapa.',
                               panel: 'En pausa: se perdió la conexión con el panel de la máquina.',
                               maquina: 'En pausa: la fresadora se pausó sola (por ejemplo, la tapa se abrió un instante).' };
                explica = porque[t.motivo] || 'El trabajo está en pausa.';
                if (this.m.tapa === 'abierta') {
                    explica += ' Cierra la tapa para poder reanudar.';
                } else if (!t.panel_en_linea) {
                    explica += ' Espera a que el panel vuelva a estar en línea.';
                } else if (t.puede_reanudar) {
                    explica += ' Toca Reanudar y después presiona el botón del panel.';
                }
            } else if (t.estado === 'FALLA') {
                explica = app.mayuscula(app.motivo(t.motivo) || 'hubo una falla') + '. Un trabajo interrumpido no se reanuda; cuando la fresadora vuelva, el estado regresa a LISTO.';
            }
            if (!this.vivo) { explica = 'Último estado conocido (sin conexión con el servicio de control).'; }
            if (this.vivo && t.estado === 'LISTO' && (falta || t.maquina_ocupada_sin_trabajo)) {
                // sin trabajo, pero todavía no se puede armar: no lo pintes de verde
                return { titulo: 'SIN TRABAJO', icono: 'mdi-alert-circle-outline', clase: 'fr-e-nada', explica: explica };
            }
            return { titulo: e.titulo, icono: e.icono, clase: e.clase, explica: explica };
        },
        serie() {
            var puntos = this.s.vibracion;
            var n = puntos.length;
            if (!n) { return { n: 0 }; }
            var W = this.ancho;
            var x0 = 38;
            var x1 = W - 6;
            var y0 = 168;
            var y1 = 10;
            // el borde derecho es "ahora" en el reloj de la Raspberry: si el sensor calla, la curva se va
            var fin = Math.max(puntos[n - 1].t, this.s.relojServidor || 0);
            var inicio = fin - 120000;
            var max = 0.05;
            var visibles = [];
            for (var i = 0; i < n; i++) {
                if (puntos[i].t >= inicio) {
                    visibles.push(puntos[i]);
                    if (puntos[i].pico > max) { max = puntos[i].pico; }
                    if (puntos[i].rms > max) { max = puntos[i].rms; }
                }
            }
            var pasos = [0.05, 0.1, 0.2, 0.3, 0.5, 1, 2, 4, 8, 16];
            var tope = pasos[pasos.length - 1];
            for (var k = 0; k < pasos.length; k++) { if (max <= pasos[k]) { tope = pasos[k]; break; } }
            var fx = function (t) { return x0 + (t - inicio) / 120000 * (x1 - x0); };
            var fy = function (v) { return y0 - Math.min(v, tope) / tope * (y0 - y1); };
            var linea = function (campo) {
                var d = '';
                var previo = null;
                visibles.forEach(function (q) {
                    // un hueco de más de 5 s corta la línea: no se inventan datos
                    d += (previo === null || q.t - previo > 5000 ? 'M' : 'L') + fx(q.t).toFixed(1) + ' ' + fy(q[campo]).toFixed(1) + ' ';
                    previo = q.t;
                });
                return d;
            };
            var rejilla = [0, 0.5, 1].map(function (f) {
                var v = tope * f;
                return { v: v, y: fy(v), texto: (Math.round(v * 1000) / 1000).toString() };
            });
            return { n: visibles.length, ultimo: puntos[n - 1], rms: linea('rms'), pico: linea('pico'), rejilla: rejilla,
                     visibles: visibles, fx: fx, fy: fy, fin: fin };
        }
    },
    watch: {
        maquinaViva() { this.sincroniza(); },
        ahora() { this.sincroniza(); this.mide(); },
        sha() { this.sinImagen = false; }
    },
    methods: {
        // los controles siguen el valor real de la fresadora salvo mientras se arrastran
        sincroniza() {
            if (this.tocando || Date.now() < this.esperaHasta) { return; }
            var m = this.m;
            if (typeof m.override_avance === 'number' && m.override_avance !== this.avance) {
                this.avance = m.override_avance;
                if (m.override_avance > this.avanceMax) { this.avanceMax = 200; }
            }
            if (typeof m.override_husillo === 'number' && m.override_husillo !== this.husillo) { this.husillo = m.override_husillo; }
        },
        mide() {
            var el = this.$refs.graf;
            if (el && el.clientWidth > 0 && el.clientWidth !== this.ancho) { this.ancho = el.clientWidth; }
        },
        arrastra(cual) { this.tocando = cual; },
        soltar(cual) {
            var campos = {};
            campos[cual] = cual === 'avance' ? this.avance : this.husillo;
            this.tocando = '';
            clearTimeout(this.relojTeclado);
            this.esperaHasta = Date.now() + 2500;      // da tiempo a que llegue el valor nuevo
            this.app.cmd('maquina', 'override', campos);
        },
        // cambio con el teclado (sin arrastrar): se envía al dejar de pulsar
        teclado(cual) {
            var yo = this;
            if (this.tocando) { return; }
            this.esperaHasta = Date.now() + 3000;
            clearTimeout(this.relojTeclado);
            this.relojTeclado = setTimeout(function () { yo.soltar(cual); }, 700);
        },
        pedirMasAvance() {
            var yo = this;
            this.confirmar({
                titulo: '¿Permitir avance de hasta 200 %?',
                lineas: ['Por encima de 150 % la herramienta avanza mucho más rápido de lo que pide el archivo y puede romperse.'],
                boton: 'Permitir hasta 200 %', color: 'warning', icono: 'mdi-speedometer',
                accion: function () { yo.avanceMax = 200; }
            });
        },
        mira(ev) {
            var el = this.$refs.graf;
            var serie = this.serie;
            if (!el || !serie.n) { return; }
            var caja = el.getBoundingClientRect();
            var x = ev.clientX - caja.left;
            var mejor = null;
            var distancia = 1e9;
            serie.visibles.forEach(function (q) {
                var d = Math.abs(serie.fx(q.t) - x);
                if (d < distancia) { distancia = d; mejor = q; }
            });
            if (!mejor) { this.tip = null; return; }
            var px = serie.fx(mejor.t);
            this.tip = { x: px, yRms: serie.fy(mejor.rms), yPico: serie.fy(mejor.pico), rms: mejor.rms, pico: mejor.pico,
                         hace: Math.round((serie.fin - mejor.t) / 1000), izq: Math.max(110, Math.min(this.ancho - 110, px)) };
        },
        irBiblioteca() { this.app.ir(this, '/fresadora-biblioteca'); },
        pausar() { this.app.cmd('trabajo', 'pausar'); },
        reanudar() { this.app.cmd('trabajo', 'reanudar'); },
        pedirCancelar() {
            var app = this.app;
            if (!this.activo) { app.cmd('trabajo', 'cancelar'); return; }      // solo armado: nada se ha movido
            this.confirmar({
                titulo: '¿Cancelar el trabajo?',
                lineas: ['La fresadora detendrá el corte y el trabajo no se podrá reanudar: habría que empezarlo de nuevo.'],
                boton: 'Sí, cancelar el trabajo', color: 'error', icono: 'mdi-close-octagon-outline', cancelar: 'No, seguir',
                accion: function () { app.cmd('trabajo', 'cancelar'); }
            });
        },
        pedirLiberar() {
            var app = this.app;
            this.confirmar({
                titulo: '¿Liberar la fresadora?',
                lineas: ['Se cancelará el trabajo que quedó en la fresadora sin supervisión. No se puede reanudar.'],
                boton: 'Sí, liberar', color: 'warning', icono: 'mdi-lock-open-variant-outline',
                accion: function () { app.cmd('trabajo', 'cancelar'); }
            });
        },
        confirmar(cfg) {
            this.dlg = { abierto: true, titulo: cfg.titulo, lineas: cfg.lineas || [], alerta: cfg.alerta || '', bloqueo: cfg.bloqueo || '',
                         boton: cfg.boton, color: cfg.color || 'primary', icono: cfg.icono || '', cancelar: cfg.cancelar || '', accion: cfg.accion };
        },
        aceptar() {
            var accion = this.dlg.accion;
            this.dlg.abierto = false;
            if (accion) { accion(); }
        }
    },
    mounted() {
        this.app = window.frApp;
        this.s = window.frApp.s;
        this.sincroniza();
    }
};
</script>
