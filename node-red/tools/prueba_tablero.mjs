// Recorrido completo por el tablero real con dos clientes a la vez (teléfono
// 390x844 y escritorio 1366x800), manejando el simulador y el botón por MQTT.
// SOLO contra fresadora-control en modo simulador: se detiene si no lo es.
//
//   npm i playwright-core mqtt        (en una carpeta fuera del repositorio)
//   PI=192.168.100.113 OUT=/tmp/capturas DASHBOARD_USER=... DASHBOARD_PASS=... \
//   MQTT_CONTROL_PASS=... MQTT_PANEL_PASS=... node prueba_tablero.mjs
//
// Usa Google Chrome (CHROME=/ruta, por omisión /usr/bin/google-chrome) o, con
// NAVEGADOR=firefox, el Firefox de Playwright. TEL=360x640 y PC=1280x720 cambian
// los tamaños de las dos ventanas (por omisión 390x844 y 1366x800).
// Deja capturas en $OUT y termina con código 0 si todo pasó.
import { chromium, firefox } from 'playwright-core';
import mqtt from 'mqtt';
import { writeFileSync, mkdirSync } from 'node:fs';
import { randomUUID } from 'node:crypto';

const env = process.env;
const BASE = `http://${env.PI}:1880`;
const R = 'ibero/iot/alumno08/fresadora';
const OUT = env.OUT;
const JOBS = env.JOBS || new URL('../../jobs', import.meta.url).pathname;
mkdirSync(OUT, { recursive: true });
const dormir = (ms) => new Promise((r) => setTimeout(r, ms));
const resultados = [];
const ok = (cond, texto, detalle = '') => { resultados.push([!!cond, texto]); console.log((cond ? '  ok    ' : '  FALLA ') + texto + (cond ? '' : '  [' + detalle + ']')); return !!cond; };

// --- MQTT: control (simulador) y panel (botón, vibración)
const conectar = (user, pass) => new Promise((res, rej) => { const c = mqtt.connect(`mqtt://${env.PI}:1883`, { username: user, password: pass, clientId: 'prueba-' + user + '-' + process.pid }); c.on('connect', () => res(c)); c.on('error', rej); });
const control = await conectar('control', env.MQTT_CONTROL_PASS);
const panel = await conectar('panel', env.MQTT_PANEL_PASS);
const visto = {}; const eventos = [];
control.subscribe(R + '/#');
control.on('message', (t, p) => { const n = t.slice(R.length + 1); let v = p.toString(); try { v = JSON.parse(v); } catch (e) {} visto[n] = v; if (n === 'trabajo/evento') eventos.push(v); });
const sim = (accion) => control.publish(R + '/sim/cmd', JSON.stringify({ accion }), { qos: 1 });
const estado = () => (visto['trabajo/estado'] || {}).estado;
const esperar = async (fn, ms = 10000) => { const fin = Date.now() + ms; while (Date.now() < fin) { if (fn()) return true; await dormir(100); } return false; };
const boton = async () => { await esperar(() => (visto['panel/cmd'] || {}).armado_id, 5000); panel.publish(R + '/panel/boton', JSON.stringify({ v: 1, id: 'b-' + randomUUID().slice(0, 8), armado_id: visto['panel/cmd'].armado_id }), { qos: 1 }); };
let seq = 0; let vibrar = true; let cortando = false;
const relojVib = setInterval(() => { if (!vibrar) return; seq++; const base = cortando ? 0.06 : 0.012; const rms = base + Math.random() * base * 0.4; panel.publish(R + '/panel/vibracion', JSON.stringify({ v: 1, seq, rms_g: +rms.toFixed(4), pico_g: +(rms * (2.2 + Math.random())).toFixed(4) })); }, 1000);
control.on('message', (t, p) => { if (t.endsWith('trabajo/estado')) { try { cortando = JSON.parse(p.toString()).estado === 'CORTANDO'; } catch (e) {} } });

// --- navegador
const esFirefox = env.NAVEGADOR === 'firefox';
const browser = esFirefox ? await firefox.launch() : await chromium.launch({ executablePath: env.CHROME || '/usr/bin/google-chrome', args: ['--no-sandbox'] });
const tam = (texto, w, h) => { const m = /^(\d+)x(\d+)$/.exec(texto || ''); return m ? { width: +m[1], height: +m[2] } : { width: w, height: h }; };
const cred = { username: env.DASHBOARD_USER, password: env.DASHBOARD_PASS };
const errores = [];
async function cliente(nombre, viewport, movil) {
    const ctx = await browser.newContext({ viewport, deviceScaleFactor: movil ? 2 : 1, ...(esFirefox ? {} : { isMobile: movil }), hasTouch: movil, httpCredentials: cred, locale: 'es-MX', timezoneId: 'America/Mexico_City' });
    const page = await ctx.newPage();
    page.on('console', (m) => { if (m.type() === 'error' || m.type() === 'warning') errores.push(`${nombre} [${m.type()}] ${m.text().slice(0, 240)}`); });
    page.on('pageerror', (e) => errores.push(`${nombre} [pageerror] ${String(e).slice(0, 240)}`));
    page.on('response', (r) => { if (r.status() >= 400) errores.push(`${nombre} [http ${r.status()}] ${r.url()}`); });
    await page.goto(BASE + '/dashboard/fresadora-biblioteca', { waitUntil: 'networkidle' });
    await page.waitForSelector('.fr-nav');
    return page;
}
const tel = await cliente('movil', tam(env.TEL, 390, 844), true);
const pc = await cliente('escritorio', tam(env.PC, 1366, 800), false);
const ambos = [['movil', tel], ['escritorio', pc]];
const foto = async (nombre, { completa = false, solo = null } = {}) => { for (const [n, p] of ambos) { if (solo && solo !== n) continue; await p.screenshot({ path: `${OUT}/${nombre}-${n}.png`, fullPage: completa }); } };
const ir = async (pagina) => { for (const [, p] of ambos) { await p.locator('.fr-nav button', { hasText: pagina }).click(); } await dormir(700); };
const texto = async (p, sel) => (await p.locator(sel).first().textContent().catch(() => '')) || '';
const bannerEs = async (p, titulo, ms = 8000) => { try { await p.waitForFunction((t) => { const e = document.querySelector('.fr-estado-titulo'); return e && e.textContent.trim() === t; }, titulo, { timeout: ms }); return true; } catch (e) { return false; } };

// --- 0. punto de partida
sim('cerrar_tapa'); sim('reconectar');
await dormir(1500);
if (estado() !== 'LISTO') { control.publish(R + '/trabajo/cmd', JSON.stringify({ v: 1, id: randomUUID(), accion: 'cancelar' }), { qos: 1 }); }
ok(await esperar(() => estado() === 'LISTO' && (visto['maquina/estado'] || {}).lista, 30000), 'punto de partida: LISTO y fresadora lista (simulador)');
if (!(visto['maquina/estado'] || {}).simulador) { console.log('NO es el simulador: se detiene'); process.exit(2); }

// --- 1. biblioteca: subir por la interfaz
console.log('== Biblioteca');
const subir = async (p, archivo) => { await p.locator('input[type=file]').setInputFiles(archivo); await p.locator('.fr-banda-ok, .fr-banda-error').first().waitFor({ timeout: 25000 }); return texto(p, '.fr-tarjeta .fr-banda-ok, .fr-tarjeta .fr-banda-error'); };
let r = await subir(tel, `${JOBS}/air-test.nc`);
ok(/está en la biblioteca/.test(r) && /3[0-9] s/.test(r), 'subir air-test.nc: aceptado con ~35 s', r);
await foto('01-biblioteca-subida-ok', { solo: 'movil' });
r = await subir(pc, `${JOBS}/air-test-spindle.nc`);
ok(/está en la biblioteca/.test(r), 'subir air-test-spindle.nc desde el escritorio', r);
ok(await esperar(async () => (await tel.locator('.fr-archivos .fr-archivo-nombre').allTextContents()).includes('air-test-spindle.nc'), 6000), 'el otro cliente ve el archivo nuevo sin recargar');
const malo = `${OUT}/con-s7000.nc`;
writeFileSync(malo, '(prueba)\nG21\nG90\nG54\nS7000\nG0 Z10\nG0 X0 Y0\nG1 X10 Y0 F200\nM30\n');
r = await subir(tel, malo);
ok(/rechazado/i.test(r) && /código no permitido: S7000/i.test(r), 'archivo con S7000 rechazado con el motivo', r);
await foto('02-biblioteca-rechazado', { solo: 'movil' });
writeFileSync(`${OUT}/notas.txt`, 'hola');
await tel.locator('input[type=file]').setInputFiles(`${OUT}/notas.txt`);
await dormir(500);
ok(/Solo se aceptan archivos/.test(await texto(tel, '.fr-tarjeta .fr-banda-error')), 'archivo que no es .nc: rechazado en el navegador');
await tel.locator('.fr-tarjeta .fr-banda-error button').click();
await dormir(300);
await foto('03-biblioteca', { completa: true });
const imgOk = await tel.evaluate(() => [...document.querySelectorAll('.fr-archivos img')].every((i) => i.complete && i.naturalWidth > 50));
ok(imgOk, 'las vistas previas cargan');
// ampliar vista previa
await tel.locator('.fr-archivos .fr-mini').first().click(); await dormir(900);
await foto('04-biblioteca-vista-previa', { solo: 'movil' });
await tel.getByRole('button', { name: 'Cerrar' }).click(); await dormir(400);

// --- 2. máquina
console.log('== Máquina');
await ir('Máquina');
await foto('05-maquina', { completa: true });
const posAntes = (visto['maquina/estado'] || {}).posicion_mm;
await tel.locator('.fr-jog-xy button', { hasText: 'X+' }).click(); await dormir(600);
const dlg = await texto(tel, '.fr-dialogo');
ok(/Mover X \+1 mm/.test(dlg) && /hacia la derecha/.test(dlg), 'jog: el diálogo dice eje, distancia y dirección', dlg);
await foto('06-maquina-confirmar-jog', { solo: 'movil' });
await dormir(1200);
ok(JSON.stringify((visto['maquina/estado'] || {}).posicion_mm) === JSON.stringify(posAntes), 'sin confirmar no se mueve nada');
await tel.locator('.fr-dialogo-si').click();
ok(await esperar(() => Math.abs(((visto['maquina/estado'] || {}).posicion_mm || [])[0] - posAntes[0] - 1) < 0.01, 6000), 'al confirmar: X +1 mm', JSON.stringify((visto['maquina/estado'] || {}).posicion_mm));
await dormir(800);
// Y+ desde el límite (Y = 152.4): bloqueado
await pc.locator('.fr-pasos button', { hasText: '10 mm' }).click();
await pc.locator('.fr-jog-xy button', { hasText: 'Y+' }).click(); await dormir(600);
ok(/se sale del recorrido/.test(await texto(pc, '.fr-dialogo')) && await pc.locator('.fr-dialogo-si').isDisabled(), 'jog fuera del recorrido: bloqueado en el diálogo');
await foto('07-maquina-jog-fuera-de-recorrido', { solo: 'escritorio' });
await pc.getByRole('button', { name: 'No, volver' }).click(); await dormir(300);
await tel.getByRole('button', { name: 'Ir a origen Z' }).click(); await dormir(600);
ok(/BAJARÁ/.test(await texto(tel, '.fr-dialogo')), 'ir a origen Z: avisa que Z baja', await texto(tel, '.fr-dialogo'));
await foto('08-maquina-confirmar-origen-z', { solo: 'movil' });
await tel.getByRole('button', { name: 'No, volver' }).click(); await dormir(300);
// primero va al origen y lo fija ahí mismo: el origen del simulador no cambia
await tel.getByRole('button', { name: 'Ir a origen XY' }).click(); await dormir(400); await tel.locator('.fr-dialogo-si').click();
ok(await esperar(() => { const w = (visto['maquina/estado'] || {}).posicion_trabajo_mm || []; return Math.abs(w[0]) < 0.01 && Math.abs(w[1]) < 0.01 && (visto['maquina/estado'] || {}).lista; }, 15000), 'ir a origen XY -> posición de trabajo X0 Y0');
await dormir(800);
await tel.getByRole('button', { name: 'Fijar origen XY' }).click(); await dormir(500);
await tel.locator('.fr-dialogo-si').click();
ok(await esperar(() => eventos.some((e) => e.tipo === 'origen_fijado'), 5000), 'fijar origen XY -> evento origen_fijado');
await dormir(800);

// --- 3. armar desde la biblioteca
console.log('== Trabajo');
await ir('Biblioteca');
const tarjeta = tel.locator('.fr-archivos .fr-tarjeta', { hasText: 'air-test.nc' }).first();
await tarjeta.getByRole('button', { name: 'Armar' }).click(); await dormir(700);
await foto('09-biblioteca-confirmar-armar', { solo: 'movil' });
await tel.locator('.fr-dialogo-si').click();
ok(await bannerEs(tel, 'ARMADO'), 'armar desde la interfaz -> ARMADO (y lleva a la página Trabajo)');
await pc.locator('.fr-nav button', { hasText: 'Trabajo' }).click();
ok(await bannerEs(pc, 'ARMADO'), 'el otro cliente también ve ARMADO');
await dormir(2500);
const expl = await texto(tel, '.fr-estado-explica');
ok(/Presiona el botón del panel para iniciar — expira en \d+ s/.test(expl), 'ARMADO: explica y cuenta regresiva', expl);
await foto('10-trabajo-armado');
await dormir(2000);
ok(estado() === 'ARMADO', 'armado espera el botón (nada inicia solo)');
await boton();
ok(await bannerEs(tel, 'CORTANDO'), 'botón del panel -> CORTANDO');
await dormir(7000);
const pct = parseInt(await texto(tel, '.fr-progreso-pct'), 10);
ok(pct > 5 && pct < 100, 'avance aproximado visible', String(pct));
await foto('11-trabajo-cortando');
await foto('11b-trabajo-cortando-completa', { completa: true, solo: 'movil' });
// porcentaje de avance con el teclado en el escritorio (+10 %)
await pc.locator('[aria-label="Porcentaje de avance"]').first().focus().catch(() => {});
await pc.locator('.fr-over .v-slider').first().locator('.v-slider-thumb').focus();
await pc.keyboard.press('ArrowRight');
ok(await esperar(() => (visto['maquina/estado'] || {}).override_avance === 110, 5000), 'control de avance: 110 % llega a la fresadora', String((visto['maquina/estado'] || {}).override_avance));
await dormir(1500);
ok(/110/.test(await texto(tel, '.fr-over-valor')), 'el otro cliente muestra el avance real (110 %)', await texto(tel, '.fr-over-valor'));
await foto('12-trabajo-avance-110', { solo: 'escritorio' });
// tapa abierta
sim('abrir_tapa');
ok(await bannerEs(tel, 'PAUSADO'), 'abrir la tapa -> PAUSADO');
await dormir(1200);
const ex2 = await texto(tel, '.fr-estado-explica');
ok(/se abrió la tapa/.test(ex2) && /Cierra la tapa/.test(ex2), 'PAUSADO explica el motivo (tapa)', ex2);
ok(await tel.getByRole('button', { name: 'Reanudar' }).isDisabled(), 'Reanudar deshabilitado con la tapa abierta');
await foto('13-trabajo-pausado-por-tapa');
await foto('13b-trabajo-pausado-por-tapa-completa', { completa: true, solo: 'movil' });
sim('cerrar_tapa');
ok(await esperar(async () => !(await tel.getByRole('button', { name: 'Reanudar' }).isDisabled()), 6000), 'al cerrar la tapa se habilita Reanudar');
await tel.getByRole('button', { name: 'Reanudar' }).click();
ok(await bannerEs(tel, 'ARMADO'), 'Reanudar -> ARMADO de nuevo');
await dormir(800);
ok(/para reanudar/.test(await texto(tel, '.fr-estado-explica')), 'pide el botón para reanudar');
await foto('14-trabajo-rearmado', { solo: 'movil' });
await boton();
ok(await bannerEs(tel, 'CORTANDO'), 'botón -> continúa CORTANDO');
await dormir(2500);
await tel.getByRole('button', { name: 'Pausar' }).click();
ok(await bannerEs(tel, 'PAUSADO'), 'Pausar desde la interfaz -> PAUSADO');
await dormir(800);
await foto('15-trabajo-pausado-usuario', { solo: 'movil' });
await tel.getByRole('button', { name: 'Cancelar' }).click(); await dormir(600);
await foto('16-trabajo-confirmar-cancelar', { solo: 'movil' });
await tel.locator('.fr-dialogo-si').click();
ok(await bannerEs(tel, 'LISTO', 12000), 'Cancelar (con confirmación) -> LISTO');
await dormir(1200);
await foto('17-trabajo-cancelado-aviso', { solo: 'movil' });
const idCancelado = (eventos.filter((e) => e.tipo === 'cancelado').pop() || {}).trabajo_id;

// --- 4. rechazo -> aviso en español
control.publish(R + '/trabajo/cmd', JSON.stringify({ v: 1, id: randomUUID(), accion: 'pausar' }), { qos: 1 });   // control puede escribir en todo R
await dormir(1500);
const aviso = (await tel.locator('.fr-aviso').allTextContents()).join(' | ');
ok(/No se pudo pausar: no hay un trabajo cortando/.test(aviso), 'comando rechazado -> aviso en español', aviso);
await foto('18-aviso-rechazado');

// --- 5. trabajo completo hasta terminar (con el segundo archivo)
await ir('Biblioteca');
await pc.locator('.fr-archivos .fr-tarjeta', { hasText: 'air-test-spindle.nc' }).first().getByRole('button', { name: 'Armar' }).click(); await dormir(500);
await pc.locator('.fr-dialogo-si').click();
ok(await bannerEs(pc, 'ARMADO'), 'armar air-test-spindle.nc desde el escritorio');
await boton();
ok(await bannerEs(pc, 'CORTANDO'), 'CORTANDO (segundo trabajo)');
await tel.locator('.fr-nav button', { hasText: 'Trabajo' }).click();
ok(await bannerEs(tel, 'LISTO', 90000), 'el trabajo termina solo y vuelve a LISTO');
const idTerminado = (eventos.filter((e) => e.tipo === 'terminado').pop() || {}).trabajo_id;
await dormir(1500);

// --- 6. historial
console.log('== Historial');
await ir('Historial'); await dormir(1800);
const primera = await texto(tel, '.fr-trabajo');
ok(new RegExp('#' + idTerminado).test(primera) && /Terminado/.test(primera), 'historial: el último trabajo aparece como Terminado', primera.slice(0, 120));
for (const [, p] of ambos) { await p.locator('.fr-trabajo-cab', { hasText: '#' + idCancelado }).click(); }
await dormir(1500);
const evs = await tel.locator('.fr-trabajo', { hasText: '#' + idCancelado }).locator('.fr-eventos li').allTextContents();
ok(evs.length >= 8 && evs.some((e) => /se abrió la tapa/.test(e)) && evs.some((e) => /Trabajo cancelado/.test(e)), 'historial: eventos del trabajo en español', evs.join(' | ').slice(0, 300));
await foto('19-historial-expandido');
await foto('19b-historial-completo', { completa: true, solo: 'escritorio' });

// --- 7. servicio de control desconectado (se simula publicando el LWT y se restaura)
await ir('Trabajo');
control.publish(R + '/servicio/control', 'desconectado', { qos: 1, retain: true });
await dormir(2500);
ok(/servicio de control está desconectado/.test(await texto(tel, '.fr-banda-error')), 'servicio/control desconectado -> banda de aviso y estado atenuado');
await foto('20-servicio-desconectado');
control.publish(R + '/servicio/control', 'en_linea', { qos: 1, retain: true });
await dormir(2500);
ok(!(await tel.locator('.fr-banda-error').count()), 'al volver el servicio la banda desaparece');

// --- 8. sensor de vibración: gráfica con datos
await dormir(500);
await pc.locator('.fr-graf').hover({ position: { x: 300, y: 80 } }).catch(() => {});
await dormir(400);
await foto('21-trabajo-vibracion', { completa: true });

vibrar = false; clearInterval(relojVib);
await dormir(500);
console.log('\n== consola del navegador');
console.log(errores.length ? errores.join('\n') : 'sin errores ni advertencias');
const fallas = resultados.filter((x) => !x[0]).length;
console.log(`\n${resultados.length - fallas}/${resultados.length} comprobaciones correctas; trabajos: cancelado #${idCancelado}, terminado #${idTerminado}`);
await browser.close(); control.end(); panel.end();
process.exit(fallas ? 1 : 0);
