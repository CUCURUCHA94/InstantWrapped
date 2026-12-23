-- Estado derivado de v1.6. La historia original permanece en raw.
CREATE SCHEMA IF NOT EXISTS procesamiento;

CREATE TABLE IF NOT EXISTS procesamiento.publicacion (
    id BOOLEAN PRIMARY KEY DEFAULT TRUE CHECK (id),
    version BIGINT NOT NULL CHECK (version > 0),
    zona TEXT NOT NULL,
    zona_origen TEXT NOT NULL,
    ultimo_raw BIGINT NOT NULL DEFAULT 0,
    publicada TIMESTAMPTZ NOT NULL DEFAULT now()
);
ALTER TABLE procesamiento.publicacion
    ADD COLUMN IF NOT EXISTS ultimo_raw BIGINT NOT NULL DEFAULT 0;

CREATE TABLE IF NOT EXISTS procesamiento.archivo (
    sha256 TEXT PRIMARY KEY CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    nombre TEXT NOT NULL,
    estado TEXT NOT NULL CHECK (estado IN ('en_proceso', 'error', 'publicado')),
    actualizado TIMESTAMPTZ NOT NULL DEFAULT now(),
    error TEXT
);

-- Las correcciones confirmadas se conservan hasta publicar sus derivados.
CREATE TABLE IF NOT EXISTS procesamiento.cambio_raw (
    hash_evento VARCHAR(32) PRIMARY KEY
);

CREATE TABLE IF NOT EXISTS procesamiento.evento (
    hash_evento TEXT PRIMARY KEY,
    instante TIMESTAMPTZ NOT NULL,
    fecha DATE NOT NULL,
    id_cancion BIGINT NOT NULL,
    ms INTEGER NOT NULL CHECK (ms > 0),
    nombre TEXT,
    artista TEXT,
    plataforma TEXT,
    incognito BOOLEAN,
    sesion_inicio BOOLEAN NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_procesamiento_evento_fecha
    ON procesamiento.evento (fecha);

CREATE TABLE IF NOT EXISTS procesamiento.dia (
    fecha DATE PRIMARY KEY,
    reproducciones BIGINT NOT NULL,
    tiempo_ms BIGINT NOT NULL,
    canciones BIGINT NOT NULL,
    artistas BIGINT NOT NULL,
    sesiones_iniciadas BIGINT NOT NULL
);
