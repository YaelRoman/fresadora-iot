// Resultado de la consulta anterior: con varias sentencias la lista es el último resultado.
let filas = msg.payload;
if (Array.isArray(filas) && filas.length && !Array.isArray(filas[0]) && filas[0] && filas[0].affectedRows !== undefined) {
    filas = filas[filas.length - 1];
}
if (!Array.isArray(filas)) { filas = []; }
return { topic: 'archivos', payload: filas.map((f) => ({ ...f })) };
