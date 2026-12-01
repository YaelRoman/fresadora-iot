#!/usr/bin/env node
// Se ejecuta EN la Raspberry (lo llama deploy.sh). Añade al final de
// ~/.node-red/settings.js un bloque marcado (y lo reemplaza si ya existe) que:
//   - protege todo lo que sirve Node-RED fuera del editor (/dashboard, /fresadora/*)
//     con usuario y contraseña (HTTP Basic, hash bcrypt) -> httpNodeAuth
//   - protege también el socket del tablero (socket.io NO pasa por httpNodeAuth):
//     solo se aceptan conexiones de un navegador que ya inició sesión
//   - sube el límite de tamaño de las peticiones a 20 MB
// adminAuth (el editor) no se toca. Para quitarlo: borra el bloque entre las marcas.
// Usuario y contraseña llegan por la entrada estándar (CLAVE=valor); en
// settings.js solo queda el hash.
//
//   sudo cat /etc/fresadora/credenciales.env | node ajustes.js [~/.node-red]
const fs = require('fs');
const path = require('path');

const dir = process.argv[2] || path.join(process.env.HOME, '.node-red');
const ruta = path.join(dir, 'settings.js');
const env = {};
for (const linea of fs.readFileSync(0, 'utf8').split('\n')) {
    const m = linea.match(/^\s*(?:export\s+)?([A-Z_][A-Z0-9_]*)=(.*)$/);
    if (m) { env[m[1]] = m[2].trim().replace(/^(['"])(.*)\1$/, '$2'); }
}
if (!env.DASHBOARD_USER || !env.DASHBOARD_PASS) { console.error('faltan DASHBOARD_USER / DASHBOARD_PASS'); process.exit(2); }

let bcrypt;
let rutaBcrypt = 'bcryptjs';
for (const base of ['/usr/lib/node_modules/node-red/node_modules/', '/usr/local/lib/node_modules/node-red/node_modules/', '']) {
    try { bcrypt = require(base + 'bcryptjs'); rutaBcrypt = base + 'bcryptjs'; break; } catch (e) { /* siguiente */ }
}
if (!bcrypt) { console.error('no se encontró bcryptjs (viene con Node-RED)'); process.exit(2); }

const INICIO = '// >>> fresadora-iot (generado por node-red/tools/ajustes.js; no editar a mano)';
const FIN = '// <<< fresadora-iot';
let texto = fs.readFileSync(ruta, 'utf8');
const a = texto.indexOf(INICIO);
const b = texto.indexOf(FIN);
let hash = null;
if (a !== -1 && b !== -1) {
    // conserva el hash si la contraseña no cambió (así las sesiones abiertas siguen valiendo)
    const previo = texto.slice(a, b).match(/const HASH = (".*?");/);
    if (previo && bcrypt.compareSync(env.DASHBOARD_PASS, JSON.parse(previo[1]))) { hash = JSON.parse(previo[1]); }
    texto = texto.slice(0, a).trimEnd() + '\n' + texto.slice(b + FIN.length).trimStart();
}
if (!hash) { hash = bcrypt.hashSync(env.DASHBOARD_PASS, 10); }

const bloque = `${INICIO}
;(function (s) {
    const crypto = require('crypto');
    let bcrypt;
    try { bcrypt = require.main.require('bcryptjs'); } catch (e) { bcrypt = require(${JSON.stringify(rutaBcrypt)}); }
    const USUARIO = ${JSON.stringify(env.DASHBOARD_USER)};
    const HASH = ${JSON.stringify(hash)};
    const llave = crypto.createHash('sha256').update(String(s.credentialSecret || '') + HASH).digest();
    const DIAS = 30;
    let buena = null;       // huella de la última cabecera Authorization válida (evita bcrypt en cada petición)

    function basica(cabecera) {
        if (typeof cabecera !== 'string' || !cabecera.startsWith('Basic ')) { return false; }
        const huella = crypto.createHash('sha256').update(cabecera).digest();
        if (buena && crypto.timingSafeEqual(huella, buena)) { return true; }
        const texto = Buffer.from(cabecera.slice(6), 'base64').toString('utf8');
        const corte = texto.indexOf(':');
        if (corte < 0 || texto.slice(0, corte) !== USUARIO) { return false; }
        if (!bcrypt.compareSync(texto.slice(corte + 1), HASH)) { return false; }
        buena = huella;
        return true;
    }
    function firma(vence) {
        return crypto.createHmac('sha256', llave).update(USUARIO + '|' + vence).digest('base64url');
    }
    function sesion(cabeceraCookie) {
        const m = /(?:^|;\\s*)fr_sesion=(\\d+)\\.([A-Za-z0-9_-]+)/.exec(String(cabeceraCookie || ''));
        if (!m || Number(m[1]) < Date.now()) { return false; }
        const esperada = Buffer.from(firma(m[1]));
        const recibida = Buffer.from(m[2]);
        return esperada.length === recibida.length && crypto.timingSafeEqual(esperada, recibida);
    }

    // /dashboard y /fresadora/*: usuario y contraseña (HTTP Basic). Al entrar se
    // entrega una cookie firmada (HttpOnly, SameSite=Strict) que vale como sesión
    // para las demás peticiones y para abrir el socket del tablero.
    s.httpNodeAuth = function (req, res, next) {
        if (req.method === 'OPTIONS') { return next(); }
        // con la cookie de sesión (solo se entrega tras entrar con contraseña) no hace
        // falta repetir el reto 401 en cada ruta nueva ni enviar dos veces una subida
        if (sesion(req.headers.cookie)) { return next(); }
        if (basica(req.headers.authorization)) {
            if (!sesion(req.headers.cookie)) {
                const vence = Date.now() + DIAS * 86400000;
                res.setHeader('Set-Cookie', 'fr_sesion=' + vence + '.' + firma(vence)
                    + '; Path=/; Max-Age=' + DIAS * 86400 + '; HttpOnly; SameSite=Strict');
            }
            return next();
        }
        res.statusCode = 401;
        res.setHeader('WWW-Authenticate', 'Basic realm="Fresadora IoT"');
        res.end('Unauthorized');
    };

    // socket.io del Dashboard 2.0 se cuelga directo del servidor HTTP, así que
    // httpNodeAuth no lo cubre: sin esto cualquiera en la red podría mandar
    // acciones al tablero sin iniciar sesión.
    s.dashboard = Object.assign({}, s.dashboard, {
        ioMiddleware: function (socket, next) {
            const peticion = socket.client.conn.request;
            if (peticion.url.indexOf('transport=websocket') !== -1) { socket.client.conn.close(); return; }
            if (socket.handshake.xdomain !== false) { socket.disconnect(true); return; }
            const h = socket.handshake.headers || {};
            if (sesion(h.cookie) || basica(h.authorization)) { return next(); }
            next(new Error('no autorizado'));
        },
    });

    s.apiMaxLength = '20mb';
})(module.exports);
${FIN}
`;
texto = texto.trimEnd() + '\n\n' + bloque;
fs.writeFileSync(ruta + '.tmp', texto, { mode: 0o600 });
// comprueba que el archivo carga antes de sustituir el bueno
const cargado = require(ruta + '.tmp');
if (typeof cargado.httpNodeAuth !== 'function' || !cargado.adminAuth) { console.error('settings.js nuevo no es válido'); process.exit(1); }
fs.renameSync(ruta + '.tmp', ruta);
console.log('settings.js: httpNodeAuth + ioMiddleware + apiMaxLength listos');
