#!/usr/bin/env node
// Se ejecuta EN la Raspberry (lo llama deploy.sh) con Node-RED detenido.
// 1) Sustituye en ~/.node-red/flows.json los nodos fr_* por los de flows.json
//    del repositorio; todo lo demás (Práctica 3) queda igual.
// 2) Guarda el usuario/contraseña del broker "fr_broker" en flows_cred.json,
//    cifrado como lo hace Node-RED: AES-256-CTR, llave sha256(credentialSecret),
//    {"$": iv en hex (32) + base64(cifrado)}.
// La contraseña llega por la entrada estándar como líneas CLAVE=valor
// (contenido de /etc/fresadora/credenciales.env); nunca se escribe en claro.
//
//   sudo cat /etc/fresadora/credenciales.env | node fusionar.js <flows.json nuevo> [~/.node-red]
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');

const nuevoArchivo = process.argv[2];
const dir = process.argv[3] || path.join(process.env.HOME, '.node-red');
if (!nuevoArchivo) { console.error('uso: fusionar.js <flows.json> [dir]'); process.exit(2); }

const env = {};
for (const linea of fs.readFileSync(0, 'utf8').split('\n')) {
    const m = linea.match(/^\s*(?:export\s+)?([A-Z_][A-Z0-9_]*)=(.*)$/);
    if (m) { env[m[1]] = m[2].trim().replace(/^(['"])(.*)\1$/, '$2'); }
}
if (!env.MQTT_NODERED_PASS) { console.error('falta MQTT_NODERED_PASS en la entrada estándar'); process.exit(2); }

const ajustes = require(path.join(dir, 'settings.js'));
const flowsRuta = path.join(dir, ajustes.flowFile || 'flows.json');
const credRuta = flowsRuta.replace(/\.json$/, '_cred.json');
if (typeof ajustes.credentialSecret !== 'string') { console.error('settings.js no tiene credentialSecret fijo'); process.exit(2); }
const llave = crypto.createHash('sha256').update(ajustes.credentialSecret).digest();

// --- flujos
const actuales = JSON.parse(fs.readFileSync(flowsRuta, 'utf8'));
const nuevos = JSON.parse(fs.readFileSync(nuevoArchivo, 'utf8'));
if (!nuevos.every((n) => typeof n.id === 'string' && n.id.startsWith('fr_'))) {
    console.error('el archivo nuevo tiene nodos sin prefijo fr_'); process.exit(2);
}
const conservados = actuales.filter((n) => !String(n.id).startsWith('fr_'));
const idsConservados = new Set(conservados.map((n) => n.id));
for (const n of nuevos) {
    for (const campo of ['ui', 'mydb']) {
        if (n[campo] && !n[campo].startsWith('fr_') && !idsConservados.has(n[campo])) {
            console.error(`${n.id}: el nodo de configuración ${campo}=${n[campo]} no existe en esta instalación`);
            process.exit(2);
        }
    }
}
const fusion = conservados.concat(nuevos);

// --- credenciales
function descifrar(texto) {
    const iv = Buffer.from(texto.substring(0, 32), 'hex');
    const d = crypto.createDecipheriv('aes-256-ctr', llave, iv);
    return JSON.parse(d.update(texto.substring(32), 'base64', 'utf8') + d.final('utf8'));
}
function cifrar(objeto) {
    const iv = crypto.randomBytes(16);
    const c = crypto.createCipheriv('aes-256-ctr', llave, iv);
    return iv.toString('hex') + c.update(JSON.stringify(objeto), 'utf8', 'base64') + c.final('base64');
}
let cred = {};
if (fs.existsSync(credRuta)) {
    const guardado = JSON.parse(fs.readFileSync(credRuta, 'utf8'));
    cred = guardado.$ ? descifrar(guardado.$) : guardado;      // falla aquí si la llave no es la correcta
}
const antes = Object.keys(cred).filter((k) => !k.startsWith('fr_')).sort().join(',');
for (const k of Object.keys(cred)) { if (k.startsWith('fr_')) { delete cred[k]; } }
cred.fr_broker = { user: 'nodered', password: env.MQTT_NODERED_PASS };
const cifrado = cifrar(cred);
const vuelta = descifrar(cifrado);
if (Object.keys(vuelta).filter((k) => !k.startsWith('fr_')).sort().join(',') !== antes || vuelta.fr_broker.user !== 'nodered') {
    console.error('la verificación del cifrado falló; no se escribió nada'); process.exit(1);
}

fs.writeFileSync(flowsRuta + '.tmp', JSON.stringify(fusion, null, 4));
fs.renameSync(flowsRuta + '.tmp', flowsRuta);
fs.writeFileSync(credRuta + '.tmp', JSON.stringify({ $: cifrado }), { mode: 0o600 });
fs.renameSync(credRuta + '.tmp', credRuta);
console.log(`flows.json: ${conservados.length} nodos conservados + ${nuevos.length} fr_ = ${fusion.length}; credenciales: ${Object.keys(cred).length} nodos`);
