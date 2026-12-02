<template>
    <div v-if="s" class="fr-root">
        <!-- @include avisos.html -->

        <div class="fr-cols fr-cols-iguales">
            <div class="fr-col">
                <div class="fr-tarjeta" :class="{ 'fr-viejo': !vivo }">
                    <h2>Estado de la fresadora</h2>
                    <div class="fr-chips">
                        <span v-if="m.simulador" class="fr-chip fr-chip-sim"><v-icon icon="mdi-flask-outline"></v-icon>SIMULADOR</span>
                        <span class="fr-chip" :class="m.conectada ? 'fr-chip-ok' : 'fr-chip-mal'">
                            <v-icon :icon="m.conectada ? 'mdi-usb' : 'mdi-power-plug-off-outline'"></v-icon>{{ m.conectada ? 'Conectada' : 'Desconectada' }}
                        </span>
                        <span v-if="m.conectada" class="fr-chip" style="min-width: 8.6em" :class="m.lista ? 'fr-chip-ok' : 'fr-chip-aviso'">
                            <v-icon :icon="m.lista ? 'mdi-check-circle-outline' : 'mdi-timer-sand'"></v-icon>{{ m.lista ? 'Lista' : (m.inicializando ? 'Inicializando' : 'Ocupada') }}
                        </span>
                        <span v-if="m.conectada" class="fr-chip" :class="m.tapa === 'cerrada' ? 'fr-chip-ok' : 'fr-chip-mal'">
                            <v-icon :icon="m.tapa === 'cerrada' ? 'mdi-shield-check-outline' : 'mdi-shield-alert-outline'"></v-icon>Tapa {{ m.tapa }}
                        </span>
                        <span v-if="m.husillo" class="fr-chip fr-chip-aviso"><v-icon icon="mdi-fan"></v-icon>Husillo girando</span>
                    </div>
                    <p v-if="m.conectada && !m.lista && m.descripcion && (!momentaneo || tarde)" class="fr-ayuda">Estado que reporta la fresadora: {{ m.descripcion }}.</p>
                    <p v-if="m.simulador" class="fr-ayuda">El servicio de control está usando el simulador: ninguna fresadora real se mueve.</p>

                    <h2 style="margin-top: 18px">Posición de trabajo <span class="fr-tenue" style="text-transform: none; letter-spacing: 0; font-weight: 500">(mm desde el origen)</span></h2>
                    <div class="fr-pos fr-num">
                        <div v-for="(eje, i) in ejes" :key="eje" class="fr-pos-eje">
                            <div class="fr-eje">{{ eje }}</div>
                            <div class="fr-valor">{{ app.num(trabajo[i], 2) }}</div>
                            <div class="fr-sec">máq. {{ app.num(maquina[i], 2) }}</div>
                        </div>
                    </div>
                    <dl class="fr-datos fr-num">
                        <dt>Origen de trabajo</dt>
                        <dd>{{ origenTexto }}</dd>
                        <dt>Porcentajes</dt>
                        <dd>avance {{ m.override_avance === undefined ? '—' : m.override_avance }} % · husillo {{ m.override_husillo === undefined ? '—' : m.override_husillo }} %</dd>
                    </dl>
                </div>
            </div>

            <div class="fr-col">
                <div v-if="bloqueo && (!momentaneo || tarde)" class="fr-banda fr-banda-aviso">
                    <v-icon icon="mdi-lock-outline"></v-icon>
                    <div><b>Controles deshabilitados.</b> {{ bloqueo }}</div>
                </div>

                <div class="fr-tarjeta">
                    <h2>Mover a mano</h2>
                    <div class="fr-pasos">
                        <span>Paso (mm)</span>
                        <v-btn-toggle v-model="paso" mandatory divided variant="outlined" color="primary">
                            <v-btn :value="0.01">0.01</v-btn>
                            <v-btn :value="0.1">0.1</v-btn>
                            <v-btn :value="1">1</v-btn>
                            <v-btn :value="10">10</v-btn>
                        </v-btn-toggle>
                    </div>
                    <div class="fr-jog">
                        <div class="fr-jog-xy">
                            <span></span>
                            <button type="button" class="fr-tecla" :disabled="!!bloqueo" aria-label="Mover Y positivo, hacia el fondo" @click="pedirJog('y', 1)"><v-icon icon="mdi-arrow-up"></v-icon>Y+</button>
                            <span></span>
                            <button type="button" class="fr-tecla" :disabled="!!bloqueo" aria-label="Mover X negativo, a la izquierda" @click="pedirJog('x', -1)"><v-icon icon="mdi-arrow-left"></v-icon>X−</button>
                            <span class="fr-centro">X · Y</span>
                            <button type="button" class="fr-tecla" :disabled="!!bloqueo" aria-label="Mover X positivo, a la derecha" @click="pedirJog('x', 1)"><v-icon icon="mdi-arrow-right"></v-icon>X+</button>
                            <span></span>
                            <button type="button" class="fr-tecla" :disabled="!!bloqueo" aria-label="Mover Y negativo, hacia el frente" @click="pedirJog('y', -1)"><v-icon icon="mdi-arrow-down"></v-icon>Y−</button>
                            <span></span>
                        </div>
                        <div class="fr-jog-z">
                            <button type="button" class="fr-tecla" :disabled="!!bloqueo" aria-label="Subir Z" @click="pedirJog('z', 1)"><v-icon icon="mdi-arrow-up-bold"></v-icon>Z+ sube</button>
                            <span class="fr-centro">Z</span>
                            <button type="button" class="fr-tecla fr-baja" :disabled="!!bloqueo" aria-label="Bajar Z, hacia el material" @click="pedirJog('z', -1)"><v-icon icon="mdi-arrow-down-bold"></v-icon>Z− baja<v-icon class="fr-ojo" icon="mdi-alert"></v-icon></button>
                        </div>
                    </div>
                    <p class="fr-ayuda" style="text-align: center">Cada toque mueve la fresadora un paso, sin pedir confirmación. Cuidado con Z−.</p>
                </div>

                <div class="fr-tarjeta">
                    <h2>Origen y posiciones</h2>
                    <div class="fr-acciones">
                        <v-btn variant="tonal" color="primary" :disabled="!!bloqueo" prepend-icon="mdi-crosshairs-gps" @click="pedirOrigen('xy')">Fijar origen XY</v-btn>
                        <v-btn variant="tonal" color="primary" :disabled="!!bloqueo" prepend-icon="mdi-format-vertical-align-bottom" @click="pedirOrigen('z')">Fijar origen Z</v-btn>
                        <v-btn variant="outlined" color="primary" :disabled="!!bloqueo" prepend-icon="mdi-target" @click="pedirIr('xy')">Ir a origen XY</v-btn>
                        <v-btn variant="outlined" color="warning" :disabled="!!bloqueo" prepend-icon="mdi-arrow-collapse-down" @click="pedirIr('z')">Ir a origen Z</v-btn>
                        <v-btn variant="outlined" color="primary" :disabled="!!bloqueo" prepend-icon="mdi-eye-outline" @click="pedirVista()">Vista</v-btn>
                        <v-btn v-if="m.sonda" variant="outlined" color="primary" :disabled="!!bloqueo" prepend-icon="mdi-arrow-down-thin-circle-outline" @click="pedirSonda()">Sondear Z0</v-btn>
                    </div>
                </div>
            </div>
        </div>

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
            paso: 1,
            tarde: false,
            ejes: ['X', 'Y', 'Z'],
            dlg: { abierto: false, titulo: '', lineas: [], alerta: '', bloqueo: '', boton: '', color: '', icono: '', cancelar: '', accion: null }
        };
    },
    computed: {
        m() { return this.s.maquina || {}; },
        vivo() { return this.app.conectado(); },
        bloqueo() { return this.app.bloqueoMaquina(); },
        // "ocupada (en movimiento)" dura lo que un jog: los controles se deshabilitan igual,
        // pero la banda sólo aparece si el movimiento se alarga.
        momentaneo() { return String(this.bloqueo).indexOf('La fresadora está ocupada') === 0; },
        trabajo() { return this.m.posicion_trabajo_mm || []; },
        maquina() { return this.m.posicion_mm || []; },
        origenTexto() {
            var o = this.m.origen_mm;
            var app = this.app;
            if (!o) { return '—'; }
            return 'X ' + app.num(o[0], 2) + ' · Y ' + app.num(o[1], 2) + ' · Z ' + app.num(o[2], 2) + ' mm (máquina)';
        }
    },
    watch: {
        bloqueo(v) {
            var yo = this;
            clearTimeout(this._tTarde);
            this.tarde = false;
            if (v && this.momentaneo) { this._tTarde = setTimeout(function () { yo.tarde = true; }, 3000); }
        }
    },
    methods: {
        pedirJog(eje, signo) {
            var app = this.app;
            var mm = signo * this.paso;
            var i = { x: 0, y: 1, z: 2 }[eje];
            var EJE = eje.toUpperCase();
            var baja = eje === 'z' && signo < 0;
            var hacia = {
                x: ['hacia la izquierda', 'hacia la derecha'],
                y: ['hacia el frente de la mesa', 'hacia el fondo de la mesa'],
                z: ['hacia ABAJO, acercándose al material', 'hacia arriba, alejándose del material']
            }[eje][signo > 0 ? 1 : 0];
            var distancia = String(this.paso) + ' mm';
            var lineas = ['La herramienta se moverá ' + distancia + ' ' + hacia + ' (' + EJE + (signo > 0 ? '+' : '−') + ').'];
            var bloqueo = '';
            var actual = this.maquina[i];
            var limites = this.m.limites_mm;
            if (typeof actual === 'number') {
                var destino = Math.round((actual + mm) * 1000) / 1000;
                if (typeof this.trabajo[i] === 'number') {
                    lineas.push(EJE + ' de trabajo: ' + app.num(this.trabajo[i], 2) + ' → ' + app.num(this.trabajo[i] + mm, 2) + ' mm.');
                }
                if (limites && (destino < limites[0][i] - 0.0005 || destino > limites[1][i] + 0.0005)) {
                    bloqueo = 'Ese movimiento se sale del recorrido de la fresadora (' + EJE + ' de máquina entre ' + app.num(limites[0][i], 1) + ' y ' + app.num(limites[1][i], 1) + ' mm; ahora está en ' + app.num(actual, 2) + ').';
                }
            }
            if (!bloqueo) {
                // jog manual: se envía al tocar, sin diálogo. El servicio vuelve a revisar límites y estado.
                app.cmd('maquina', 'jog', { eje: eje, mm: mm });
                return;
            }
            this.confirmar({
                titulo: baja ? '¿BAJAR la herramienta ' + distancia + '? (Z−)' : '¿Mover ' + EJE + ' ' + (signo > 0 ? '+' : '−') + distancia + '?',
                lineas: lineas,
                alerta: baja ? 'La herramienta va hacia ABAJO, hacia el material. Revisa que no vaya a chocar con la pieza, las sujeciones o la mesa.' : '',
                bloqueo: bloqueo,
                boton: baja ? 'Sí, bajar Z ' + distancia : 'Sí, mover ' + EJE + ' ' + (signo > 0 ? '+' : '−') + distancia,
                color: baja ? 'warning' : 'primary',
                icono: baja ? 'mdi-arrow-down-bold-circle-outline' : 'mdi-axis-arrow',
                accion: function () { app.cmd('maquina', 'jog', { eje: eje, mm: mm }); }
            });
        },
        pedirOrigen(ejes) {
            var app = this.app;
            var p = this.maquina;
            if (ejes === 'xy') {
                this.confirmar({
                    titulo: '¿Fijar aquí el origen XY?',
                    lineas: ['La posición actual de la herramienta (X ' + app.num(p[0], 2) + ' · Y ' + app.num(p[1], 2) + ' mm de máquina) será el punto X0 Y0 de los archivos.',
                             'Los trabajos se cortarán a partir de este punto.'],
                    boton: 'Sí, fijar origen XY', icono: 'mdi-crosshairs-gps',
                    accion: function () { app.cmd('maquina', 'origen_xy'); }
                });
            } else {
                this.confirmar({
                    titulo: '¿Fijar aquí el origen Z?',
                    lineas: ['La altura actual (Z ' + app.num(p[2], 2) + ' mm de máquina) será Z0: la superficie del material.',
                             'La punta de la herramienta debe estar tocando apenas la superficie.'],
                    alerta: 'Si Z0 queda más abajo que la superficie real, la herramienta se clavará en el material.',
                    boton: 'Sí, fijar origen Z', icono: 'mdi-format-vertical-align-bottom',
                    accion: function () { app.cmd('maquina', 'origen_z'); }
                });
            }
        },
        pedirIr(ejes) {
            var app = this.app;
            var w = this.trabajo;
            if (ejes === 'xy') {
                this.confirmar({
                    titulo: '¿Ir al origen XY?',
                    lineas: ['La herramienta se moverá en X e Y hasta el origen de trabajo (ahora está a X ' + app.num(w[0], 2) + ' · Y ' + app.num(w[1], 2) + ' mm de él).',
                             'La altura Z no cambia: asegúrate de que la herramienta esté por encima de la pieza y de las sujeciones.'],
                    boton: 'Sí, ir a origen XY', icono: 'mdi-target',
                    accion: function () { app.cmd('maquina', 'ir_origen', { ejes: 'xy' }); }
                });
            } else {
                var arriba = typeof w[2] === 'number' && w[2] > 0;
                this.confirmar({
                    titulo: arriba ? '¿BAJAR al origen Z?' : '¿Ir al origen Z?',
                    lineas: [arriba
                        ? 'La herramienta BAJARÁ ' + app.num(w[2], 2) + ' mm hasta Z0, es decir, hasta tocar la superficie del material.'
                        : 'La herramienta se moverá en Z hasta Z0, la superficie del material.'],
                    alerta: 'La herramienta va hacia ABAJO, hasta la superficie del material. Si el origen Z no corresponde a este material o hay algo debajo, chocará.',
                    boton: 'Sí, bajar a origen Z', color: 'warning', icono: 'mdi-arrow-collapse-down',
                    accion: function () { app.cmd('maquina', 'ir_origen', { ejes: 'z' }); }
                });
            }
        },
        pedirVista() {
            var app = this.app;
            this.confirmar({
                titulo: '¿Ir a la posición de vista?',
                lineas: ['La fresadora sube la herramienta y acerca la mesa al frente para revisar o cambiar la pieza.'],
                boton: 'Sí, ir a vista', icono: 'mdi-eye-outline',
                accion: function () { app.cmd('maquina', 'view'); }
            });
        },
        pedirSonda() {
            var app = this.app;
            this.confirmar({
                titulo: '¿Sondear Z0?',
                lineas: ['La herramienta bajará poco a poco, con el husillo apagado, hasta hacer contacto eléctrico con la placa; ahí se fija Z0.',
                         'Antes de continuar: pinza en el cobre de la placa y clip en la herramienta, con la punta a unos 2 mm de la superficie.'],
                alerta: 'La herramienta va hacia ABAJO, hacia el material. Sin las pinzas conectadas la sonda no detecta la placa (se detiene sola tras 3 mm y regresa).',
                boton: 'Sí, sondear Z0', color: 'warning', icono: 'mdi-arrow-down-thin-circle-outline',
                accion: function () { app.cmd('maquina', 'sondear'); }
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
    }
};
</script>
