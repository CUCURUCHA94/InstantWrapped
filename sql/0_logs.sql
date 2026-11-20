CREATE SCHEMA IF NOT EXISTS logs;

CREATE TABLE IF NOT EXISTS logs.logs (
    id_log BIGSERIAL PRIMARY KEY,
    fecha_creacion TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    nivel VARCHAR(20) NOT NULL,
    modulo VARCHAR(100) NOT NULL,
    mensaje TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_logs_fecha ON logs.logs (fecha_creacion);
CREATE INDEX IF NOT EXISTS idx_logs_nivel ON logs.logs (nivel);