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

-- Al inicializar una base anterior, completar solo hechos que ya existen.
-- No se reinsertan canciones, créditos ni reproducciones.
DO $$
DECLARE
    origen TEXT := COALESCE((SELECT zona_origen FROM procesamiento.publicacion WHERE id), 'UTC');
BEGIN
    IF EXISTS (SELECT 1 FROM analisis.reproduccion WHERE instante_original IS NULL) THEN
        INSERT INTO analisis.dim_contexto
            (shuffle, skipped, incognito, reason_start, reason_end, conn_country, platform)
        SELECT r.shuffle, r.skipped, COALESCE(r.incognito_mode, FALSE),
               r.reason_start, r.reason_end, r.conn_country, r.platform
        FROM analisis.reproduccion a JOIN raw.reproducciones r USING (hash_evento)
        WHERE a.instante_original IS NULL
        EXCEPT
        SELECT shuffle, skipped, incognito, reason_start, reason_end, conn_country, platform
        FROM analisis.dim_contexto;

        WITH contextos AS (
            SELECT MIN(id_contexto) AS id_contexto, shuffle, skipped, incognito,
                   reason_start, reason_end, conn_country, platform
            FROM analisis.dim_contexto
            GROUP BY shuffle, skipped, incognito, reason_start, reason_end, conn_country, platform
        )
        UPDATE analisis.reproduccion a SET
            instante_original = CASE WHEN r.ts ~ '(Z|[+-][0-9]{2}(:?[0-9]{2})?)$'
                THEN r.ts::TIMESTAMPTZ ELSE r.ts::TIMESTAMP AT TIME ZONE origen END,
            id_contexto = d.id_contexto
        FROM raw.reproducciones r JOIN contextos d
          ON jsonb_build_array(d.shuffle, d.skipped, d.incognito, d.reason_start,
                               d.reason_end, d.conn_country, d.platform)
           = jsonb_build_array(r.shuffle, r.skipped, COALESCE(r.incognito_mode, FALSE),
                               r.reason_start, r.reason_end, r.conn_country, r.platform)
        WHERE a.hash_evento = r.hash_evento AND a.instante_original IS NULL;
    END IF;
END $$;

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
