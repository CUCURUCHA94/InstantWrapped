CREATE SCHEMA IF NOT EXISTS analisis;

--| 1. DIM FECHA
CREATE TABLE IF NOT EXISTS analisis.dim_fecha (
    id_fecha SERIAL PRIMARY KEY,
    fecha DATE NOT NULL UNIQUE,
    momento_dia VARCHAR(20),
    finde BOOLEAN,
    dia INT,
    mes INT,
    anio INT,
    nombre_mes VARCHAR(20),
    dia_semana INT,
    nombre_dia_semana VARCHAR(20),
    num_semana INT
);

--| 2. DIM CANCION
CREATE TABLE IF NOT EXISTS analisis.dim_cancion (
    id_cancion BIGSERIAL PRIMARY KEY,
    uri_original VARCHAR(255) UNIQUE,
    nombre VARCHAR(255) NOT NULL,
    duracion_ms INT,
    explicita BOOLEAN,
    numero_pista INT,
    artista_principal VARCHAR(255),
    nombre_album VARCHAR(255),
    enriquecida_api boolean NOT NULL DEFAULT false
);

--| 3. DIM ARTISTA
CREATE TABLE IF NOT EXISTS analisis.dim_artista (
    id_artista BIGSERIAL PRIMARY KEY,
    spotify_uri VARCHAR(255) UNIQUE,
    nombre VARCHAR(255) NOT NULL UNIQUE
);

--| 4. DIM ALBUM
CREATE TABLE IF NOT EXISTS analisis.dim_album (
    id_album BIGSERIAL PRIMARY KEY,
    spotify_uri VARCHAR(255) UNIQUE,
    nombre VARCHAR(255) NOT NULL,
    tipo_album VARCHAR(50),
    fecha_lanzamiento VARCHAR(20),
    total_tracks INT
);

--| 5. DIM CONTEXTO
CREATE TABLE IF NOT EXISTS analisis.dim_contexto (
    id_contexto BIGSERIAL PRIMARY KEY,
    shuffle BOOLEAN,
    skipped BOOLEAN,
    incognito BOOLEAN,
    reason_start VARCHAR(50),
    reason_end VARCHAR(50),
    conn_country VARCHAR(50),
    platform VARCHAR(100),
    UNIQUE (shuffle, skipped, incognito, reason_start, reason_end, conn_country, platform)
);

--| 6. TABLAS PUENTE (Relaciones Muchos a Muchos)

-- Artista - Cancion
CREATE TABLE IF NOT EXISTS analisis.artista_cancion (
    id_cancion BIGINT NOT NULL,
    id_artista BIGINT NOT NULL,
    orden_credito SMALLINT CHECK (orden_credito IS NULL OR orden_credito >= 0),
    origen TEXT NOT NULL DEFAULT 'historial'
        CHECK (origen IN ('historial', 'spotify_api')),
    PRIMARY KEY (id_cancion, id_artista),
    FOREIGN KEY (id_cancion) REFERENCES analisis.dim_cancion (id_cancion),
    FOREIGN KEY (id_artista) REFERENCES analisis.dim_artista (id_artista)
);

-- Cancion - Album
CREATE TABLE IF NOT EXISTS analisis.cancion_album (
    id_cancion BIGINT NOT NULL,
    id_album BIGINT NOT NULL,
    PRIMARY KEY (id_cancion, id_album),
    FOREIGN KEY (id_cancion) REFERENCES analisis.dim_cancion (id_cancion),
    FOREIGN KEY (id_album) REFERENCES analisis.dim_album (id_album)
);

-- Album - Artista
CREATE TABLE IF NOT EXISTS analisis.album_artista (
    id_album BIGINT NOT NULL,
    id_artista BIGINT NOT NULL,
    PRIMARY KEY (id_album, id_artista),
    FOREIGN KEY (id_album) REFERENCES analisis.dim_album (id_album),
    FOREIGN KEY (id_artista) REFERENCES analisis.dim_artista (id_artista)
);

--| 7. TABLA DE HECHOS: REPRODUCCION
CREATE TABLE IF NOT EXISTS analisis.reproduccion (
    id_reproduccion BIGSERIAL,
    ts TIMESTAMP NOT NULL,
    hash_evento VARCHAR(64) NOT NULL,

    -- Claves foráneas a dimensiones
    id_cancion BIGINT,
    id_fecha INT,
    id_contexto BIGINT,

    -- Datos de la reproducción
    usuario VARCHAR(255),
    ms_played INT,

    PRIMARY KEY (id_reproduccion, ts),
    UNIQUE (hash_evento, ts),
    FOREIGN KEY (id_cancion) REFERENCES analisis.dim_cancion (id_cancion),
    FOREIGN KEY (id_fecha) REFERENCES analisis.dim_fecha (id_fecha),
    FOREIGN KEY (id_contexto) REFERENCES analisis.dim_contexto (id_contexto)
) PARTITION BY RANGE (ts);

-- ts conserva la partición y los filtros históricos. El instante no depende
-- de la zona de la sesión que consulta una reproducción.
ALTER TABLE analisis.reproduccion
    ADD COLUMN IF NOT EXISTS instante_original TIMESTAMPTZ;

-- PARTICIONES POR AÑO
CREATE TABLE IF NOT EXISTS analisis.reproduccion_2020 PARTITION OF analisis.reproduccion
    FOR VALUES FROM ('2020-01-01') TO ('2021-01-01');

CREATE TABLE IF NOT EXISTS analisis.reproduccion_2021 PARTITION OF analisis.reproduccion
    FOR VALUES FROM ('2021-01-01') TO ('2022-01-01');

CREATE TABLE IF NOT EXISTS analisis.reproduccion_2022 PARTITION OF analisis.reproduccion
    FOR VALUES FROM ('2022-01-01') TO ('2023-01-01');

CREATE TABLE IF NOT EXISTS analisis.reproduccion_2023 PARTITION OF analisis.reproduccion
    FOR VALUES FROM ('2023-01-01') TO ('2024-01-01');

CREATE TABLE IF NOT EXISTS analisis.reproduccion_2024 PARTITION OF analisis.reproduccion
    FOR VALUES FROM ('2024-01-01') TO ('2025-01-01');

CREATE TABLE IF NOT EXISTS analisis.reproduccion_2025 PARTITION OF analisis.reproduccion
    FOR VALUES FROM ('2025-01-01') TO ('2026-01-01');

CREATE TABLE IF NOT EXISTS analisis.reproduccion_2026 PARTITION OF analisis.reproduccion
    FOR VALUES FROM ('2026-01-01') TO ('2027-01-01');

CREATE TABLE IF NOT EXISTS analisis.reproduccion_default PARTITION OF analisis.reproduccion DEFAULT;

--| 8. INDICES DE RENDIMIENTO
CREATE INDEX IF NOT EXISTS idx_repro_ts_brin ON analisis.reproduccion USING BRIN (ts);
CREATE INDEX IF NOT EXISTS idx_repro_fecha ON analisis.reproduccion (id_fecha);
CREATE INDEX IF NOT EXISTS idx_repro_cancion ON analisis.reproduccion (id_cancion);
CREATE INDEX IF NOT EXISTS idx_repro_context ON analisis.reproduccion (id_contexto);
CREATE INDEX IF NOT EXISTS idx_repro_usuario ON analisis.reproduccion (usuario);
