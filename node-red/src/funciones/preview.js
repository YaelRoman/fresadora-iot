// GET /fresadora/preview/:sha -> <sha>.png de la biblioteca.
// Solo acepta 64 caracteres hexadecimales: no hay forma de salir de la carpeta.
const sha = String(msg.req.params.sha || '');
msg.headers = { 'Cache-Control': 'private, max-age=300' };   // corto: al volver a subir un archivo su vista previa se regenera
if (!/^[0-9a-f]{64}$/.test(sha)) {
    msg.statusCode = 400;
    msg.headers = { 'Content-Type': 'text/plain; charset=utf-8', 'Cache-Control': 'no-store' };
    msg.payload = 'sha inválido';
    return msg;
}
try {
    msg.payload = fs.readFileSync(`/var/lib/fresadora/trabajos/${sha}.png`);
    msg.statusCode = 200;
    msg.headers['Content-Type'] = 'image/png';
    msg.headers['X-Content-Type-Options'] = 'nosniff';
} catch (error) {
    msg.statusCode = 404;
    msg.headers = { 'Content-Type': 'text/plain; charset=utf-8', 'Cache-Control': 'no-store' };
    msg.payload = 'sin vista previa';
}
return msg;
