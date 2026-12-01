// Una vez al día: las lecturas de reposo (sin trabajo) de más de 7 días se borran.
return {
    topic: 'DELETE FROM fr_lectura WHERE trabajo_id IS NULL AND creado < UTC_TIMESTAMP() - INTERVAL 7 DAY',
    payload: [],
};
