// Después de escribir un evento "terminado": se relee la lista de archivos para
// que la biblioteca marque el paso como hecho en todos los tableros.
if (msg._fr_tipo !== 'terminado') { return null; }
return { topic: 'listar' };
