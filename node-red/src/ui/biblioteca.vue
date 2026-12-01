<template>
    <div v-if="s" class="fr-root">
        <!-- @include avisos.html -->

        <div class="fr-tarjeta">
            <h2>Subir un archivo</h2>
            <div class="fr-subir" :class="{ 'fr-encima': encima }" @dragover.prevent="encima = true" @dragleave.prevent="encima = false" @drop.prevent="soltar($event)">
                <input ref="entrada" type="file" accept=".nc" style="display: none" @change="elegido($event)">
                <v-btn color="primary" variant="flat" size="large" prepend-icon="mdi-upload" :loading="subiendo" :disabled="subiendo" @click="abrir()">Subir archivo .nc</v-btn>
                <div class="fr-meta">G-code para la SRM-20 (solo G00, G01, G21, G90, G54, M03, M05, M30 y F). El servicio de control lo revisa antes de aceptarlo.</div>
            </div>
            <div v-if="subiendo" class="fr-banda fr-banda-info" style="margin-top: 12px">
                <v-progress-circular indeterminate size="18" width="2"></v-progress-circular>
                <div>Subiendo y validando <b>{{ nombreSubida }}</b>… Los archivos grandes pueden tardar más de un minuto.</div>
            </div>
            <div v-else-if="resultado" class="fr-banda" :class="resultado.ok ? 'fr-banda-ok' : 'fr-banda-error'" style="margin-top: 12px" role="status">
                <v-icon :icon="resultado.ok ? 'mdi-check-circle' : 'mdi-close-octagon'"></v-icon>
                <div style="flex: 1">
                    <b>{{ resultado.titulo }}</b>
                    <div>{{ resultado.texto }}</div>
                </div>
                <button type="button" aria-label="Cerrar" style="border: 0; background: none; color: inherit; cursor: pointer" @click="resultado = null"><v-icon icon="mdi-close"></v-icon></button>
            </div>
        </div>

        <div v-if="s.cargado && noArmar" class="fr-banda fr-banda-info">
            <v-icon icon="mdi-information-outline"></v-icon>
            <div><b>Ahora no se puede armar.</b> {{ noArmar }}</div>
        </div>

        <div>
            <div class="fr-h2" style="padding: 4px 4px 0">Archivos <span class="fr-tenue">({{ s.archivos.length }})</span></div>
            <div v-if="s.cargado && !s.archivos.length" class="fr-tarjeta fr-vacio">
                <v-icon icon="mdi-folder-open-outline"></v-icon>
                La biblioteca está vacía. Sube un archivo .nc para empezar.
            </div>
            <div class="fr-archivos">
                <div v-for="a in s.archivos" :key="a.sha256" class="fr-tarjeta">
                    <div class="fr-fila">
                        <button type="button" class="fr-mini" :aria-label="'Ampliar vista previa de ' + a.nombre" @click="ver = a">
                            <img v-if="!rotas[a.sha256]" :src="'/fresadora/preview/' + a.sha256" alt="" loading="lazy" @error="rotas[a.sha256] = true">
                            <v-icon v-else icon="mdi-image-off-outline"></v-icon>
                        </button>
                        <div class="fr-fila-texto">
                            <div class="fr-archivo-nombre">{{ a.nombre }}</div>
                            <div class="fr-meta"><v-icon icon="mdi-timer-outline" size="16"></v-icon> {{ app.duracion(a.segundos_estimados) }} aprox. · {{ app.bytes(a.bytes) }}</div>
                            <div class="fr-meta">{{ app.medidas(a) }}</div>
                            <div class="fr-meta">Subido {{ app.fecha(a.creado_ms) }}<span v-if="enUso(a)"> · <b>en la máquina</b></span></div>
                        </div>
                    </div>
                    <div class="fr-fila-pie">
                        <v-btn color="primary" variant="flat" prepend-icon="mdi-shield-key-outline" style="flex: 1" :disabled="!!noArmar" @click="pedirArmar(a)">Armar</v-btn>
                        <v-btn variant="text" color="error" icon="mdi-delete-outline" :aria-label="'Borrar ' + a.nombre" :disabled="!vivo || enUso(a)" @click="pedirBorrar(a)"></v-btn>
                    </div>
                </div>
            </div>
        </div>

        <v-dialog v-model="armar.abierto" max-width="460">
            <v-card v-if="armar.archivo" class="fr-dialogo">
                <div class="fr-dialogo-titulo">
                    <v-icon icon="mdi-shield-key-outline" color="primary"></v-icon>
                    <span>¿Armar {{ armar.archivo.nombre }}?</span>
                </div>
                <div class="fr-dialogo-cuerpo">
                    <div class="fr-fila">
                        <div class="fr-mini" style="cursor: default">
                            <img v-if="!rotas[armar.archivo.sha256]" :src="'/fresadora/preview/' + armar.archivo.sha256" alt="">
                            <v-icon v-else icon="mdi-image-off-outline"></v-icon>
                        </div>
                        <div class="fr-fila-texto fr-meta">
                            <div>{{ app.duracion(armar.archivo.segundos_estimados) }} aprox.</div>
                            <div>{{ app.medidas(armar.archivo) }}</div>
                        </div>
                    </div>
                    <p>Se cortará desde el <b>origen de trabajo actual</b>: {{ origenTexto }}.</p>
                    <p>Armar no mueve la fresadora. Después tendrás 60 s para presionar el <b>botón del panel</b>, que es lo único que inicia el corte.</p>
                </div>
                <div class="fr-dialogo-botones">
                    <v-btn variant="text" size="large" @click="armar.abierto = false">No, volver</v-btn>
                    <v-btn variant="flat" size="large" color="primary" class="fr-dialogo-si" @click="confirmarArmar()">Sí, armar</v-btn>
                </div>
            </v-card>
        </v-dialog>

        <v-dialog :model-value="!!ver" max-width="720" @update:model-value="ver = null">
            <v-card v-if="ver" class="fr-dialogo">
                <div class="fr-dialogo-titulo"><span>{{ ver.nombre }}</span></div>
                <div class="fr-dialogo-cuerpo">
                    <img v-if="!rotas[ver.sha256]" class="fr-grande" :src="'/fresadora/preview/' + ver.sha256" alt="Vista previa de la trayectoria">
                    <p v-else>Este archivo no tiene vista previa.</p>
                    <p class="fr-meta">{{ app.duracion(ver.segundos_estimados) }} aprox. · {{ app.medidas(ver) }} · {{ app.bytes(ver.bytes) }}</p>
                </div>
                <div class="fr-dialogo-botones"><v-btn variant="text" size="large" @click="ver = null">Cerrar</v-btn></div>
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
            encima: false,
            subiendo: false,
            nombreSubida: '',
            resultado: null,
            rotas: {},
            ver: null,
            armar: { abierto: false, archivo: null },
            dlg: { abierto: false, titulo: '', lineas: [], alerta: '', bloqueo: '', boton: '', color: '', icono: '', cancelar: '', accion: null }
        };
    },
    computed: {
        vivo() { return this.app.conectado(); },
        noArmar() {
            var falta = null;
            this.app.condiciones().forEach(function (c) { if (!c.ok && !falta) { falta = c; } });
            return falta ? falta.ayuda : '';
        },
        origenTexto() {
            var o = (this.s.maquina || {}).origen_mm;
            var app = this.app;
            if (!o) { return 'desconocido'; }
            return 'X ' + app.num(o[0], 2) + ' · Y ' + app.num(o[1], 2) + ' · Z ' + app.num(o[2], 2) + ' mm de máquina';
        }
    },
    methods: {
        enUso(a) {
            var t = this.s.trabajo || {};
            return !!(t.archivo && t.archivo.sha256 === a.sha256);
        },
        abrir() { this.$refs.entrada.click(); },
        elegido(ev) {
            var archivo = ev.target.files && ev.target.files[0];
            ev.target.value = '';
            if (archivo) { this.subir(archivo); }
        },
        soltar(ev) {
            this.encima = false;
            var archivo = ev.dataTransfer && ev.dataTransfer.files && ev.dataTransfer.files[0];
            if (archivo && !this.subiendo) { this.subir(archivo); }
        },
        subir(archivo) {
            var yo = this;
            var app = this.app;
            if (!/\.nc$/i.test(archivo.name)) {
                this.resultado = { ok: false, titulo: 'No se subió ' + archivo.name, texto: 'Solo se aceptan archivos con extensión .nc.' };
                return;
            }
            if (archivo.size > 8 * 1024 * 1024) {
                this.resultado = { ok: false, titulo: 'No se subió ' + archivo.name, texto: 'El archivo pesa más de 8 MB.' };
                return;
            }
            var datos = new FormData();
            datos.append('archivo', archivo, archivo.name);
            this.subiendo = true;
            this.nombreSubida = archivo.name;
            this.resultado = null;
            fetch('/fresadora/subir', { method: 'POST', body: datos })
                .then(function (r) {
                    return r.json().catch(function () { return { ok: false, motivo: 'respuesta inesperada del servidor (HTTP ' + r.status + ')' }; });
                })
                .then(function (r) {
                    if (r.ok) {
                        yo.resultado = { ok: true, titulo: archivo.name + ' está en la biblioteca',
                                         texto: 'Validado: ' + app.duracion(r.segundos_estimados) + ' aprox., ' + app.bytes(r.bytes) + '.' };
                    } else if (r.pendiente) {
                        yo.resultado = { ok: false, titulo: archivo.name + ' sigue en revisión', texto: app.mayuscula(r.motivo) + '.' };
                    } else {
                        yo.resultado = { ok: false, titulo: 'Archivo rechazado: ' + archivo.name, texto: app.mayuscula(r.motivo || 'motivo desconocido') + '.' };
                    }
                })
                .catch(function () {
                    yo.resultado = { ok: false, titulo: 'No se pudo subir ' + archivo.name, texto: 'No hubo respuesta del servidor. Revisa la conexión e intenta de nuevo.' };
                })
                .finally(function () { yo.subiendo = false; });
        },
        pedirArmar(a) { this.armar = { abierto: true, archivo: a }; },
        confirmarArmar() {
            var a = this.armar.archivo;
            this.armar.abierto = false;
            if (this.app.cmd('trabajo', 'armar', { archivo_sha256: a.sha256 })) {
                this.app.ir(this, '/fresadora-trabajo');
            }
        },
        pedirBorrar(a) {
            var app = this.app;
            this.confirmar({
                titulo: '¿Borrar ' + a.nombre + '?',
                lineas: ['Se quitará de la biblioteca junto con su vista previa. Los trabajos ya hechos siguen en el historial.'],
                boton: 'Sí, borrar', color: 'error', icono: 'mdi-delete-outline',
                accion: function () { app.cmd('biblioteca', 'borrar', { sha256: a.sha256 }); }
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
