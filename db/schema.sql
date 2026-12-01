-- Fresadora IoT: tablas (spec 5.6). Idempotente.
--   sudo mariadb iot08 < db/schema.sql
-- Node-RED es el unico que escribe; usa el usuario DML existente iot08@localhost.

CREATE TABLE IF NOT EXISTS fr_archivo (
  id                 INT UNSIGNED NOT NULL AUTO_INCREMENT,
  nombre             VARCHAR(255) NOT NULL,
  sha256             CHAR(64)     NOT NULL,
  bytes              INT UNSIGNED NOT NULL,
  segundos_estimados FLOAT        NOT NULL DEFAULT 0,
  ancho_mm           FLOAT        NULL,
  alto_mm            FLOAT        NULL,
  z_min_mm           FLOAT        NULL,
  creado             DATETIME(3)  NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (id),
  UNIQUE KEY uq_fr_archivo_sha256 (sha256)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- id = trabajo_id que asigna fresadora-control (no autoincremental: el diario local manda).
CREATE TABLE IF NOT EXISTS fr_trabajo (
  id          INT UNSIGNED NOT NULL,
  archivo_id  INT UNSIGNED NULL,
  estado      VARCHAR(16)  NOT NULL DEFAULT 'armado',
  z0_metodo   VARCHAR(16)  NULL,
  inicio      DATETIME(3)  NULL,
  fin         DATETIME(3)  NULL,
  motivo      VARCHAR(255) NULL,
  PRIMARY KEY (id),
  KEY ix_fr_trabajo_inicio (inicio),
  CONSTRAINT fk_fr_trabajo_archivo FOREIGN KEY (archivo_id) REFERENCES fr_archivo (id)
    ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- id = UUID del evento: reenviar el diario es idempotente (INSERT IGNORE).
CREATE TABLE IF NOT EXISTS fr_evento (
  id          CHAR(36)     NOT NULL,
  trabajo_id  INT UNSIGNED NULL,
  tipo        VARCHAR(32)  NOT NULL,
  severidad   VARCHAR(8)   NOT NULL DEFAULT 'info',
  detalle     JSON         NULL,
  creado      DATETIME(3)  NOT NULL,
  PRIMARY KEY (id),
  KEY ix_fr_evento_trabajo (trabajo_id, creado),
  KEY ix_fr_evento_creado (creado),
  CONSTRAINT fk_fr_evento_trabajo FOREIGN KEY (trabajo_id) REFERENCES fr_trabajo (id)
    ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS fr_lectura (
  id          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  trabajo_id  INT UNSIGNED NULL,
  rms_g       FLOAT        NOT NULL,
  pico_g      FLOAT        NOT NULL,
  creado      DATETIME(3)  NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (id),
  KEY ix_fr_lectura_trabajo (trabajo_id, creado),
  KEY ix_fr_lectura_creado (creado),
  CONSTRAINT fk_fr_lectura_trabajo FOREIGN KEY (trabajo_id) REFERENCES fr_trabajo (id)
    ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

GRANT SELECT, INSERT, UPDATE, DELETE ON iot08.fr_archivo TO 'iot08'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON iot08.fr_trabajo TO 'iot08'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON iot08.fr_evento  TO 'iot08'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON iot08.fr_lectura TO 'iot08'@'localhost';
