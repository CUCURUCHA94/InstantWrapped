CREATE SCHEMA IF NOT EXISTS cache_spotify;

--| 1. CACHE DE PETICIONES SPOTIFY
CREATE TABLE IF NOT EXISTS cache_spotify.peticion (
    clave VARCHAR(120) PRIMARY KEY,
    tipo VARCHAR(20) NOT NULL,
    spotify_id VARCHAR(40) NOT NULL,
    estado VARCHAR(12) NOT NULL DEFAULT 'pendiente'
        CHECK (estado IN ('pendiente', 'ok', 'no_existe', 'error')),
    respuesta JSONB,
    intentos INT NOT NULL DEFAULT 0,
    ultimo_error TEXT,
    prioridad BIGINT NOT NULL DEFAULT 0,
    aplicada BOOLEAN NOT NULL DEFAULT FALSE,
    creado TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    actualizado TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_peticion_tipo_estado_prioridad
    ON cache_spotify.peticion (tipo, estado, prioridad DESC);

--| 2. DATOS DE CATALOGO SPOTIFY
ALTER TABLE analisis.dim_cancion
    ADD COLUMN IF NOT EXISTS isrc VARCHAR(15);

CREATE TABLE IF NOT EXISTS analisis.catalogo_album (
    uri_artista VARCHAR(255) NOT NULL,
    spotify_uri VARCHAR(255) NOT NULL,
    nombre VARCHAR(255) NOT NULL,
    tipo_album VARCHAR(50),
    fecha_lanzamiento VARCHAR(20),
    total_tracks INT,
    PRIMARY KEY (uri_artista, spotify_uri)
);

CREATE TABLE IF NOT EXISTS analisis.catalogo_cancion (
    spotify_uri VARCHAR(255) PRIMARY KEY,
    nombre VARCHAR(255) NOT NULL,
    duracion_ms INT,
    explicita BOOLEAN,
    numero_pista INT,
    uri_album VARCHAR(255),
    uris_artistas TEXT[]
);

CREATE INDEX IF NOT EXISTS idx_catalogo_cancion_uri_album
    ON analisis.catalogo_cancion (uri_album);

--| 3. VISTA DE COBERTURA DE ARTISTAS
CREATE OR REPLACE VIEW analisis.v_artista_cobertura AS
SELECT
    artista.spotify_uri,
    artista.nombre,
    (
        SELECT COUNT(DISTINCT lower(cancion.nombre))
        FROM analisis.artista_cancion AS relacion
        JOIN analisis.dim_cancion AS cancion
            ON cancion.id_cancion = relacion.id_cancion
        WHERE relacion.id_artista = artista.id_artista
    ) AS canciones_escuchadas,
    (
        SELECT COUNT(DISTINCT lower(cancion_catalogo.nombre))
        FROM analisis.catalogo_cancion AS cancion_catalogo
        WHERE artista.spotify_uri = ANY(cancion_catalogo.uris_artistas)
    ) AS canciones_catalogo
FROM analisis.dim_artista AS artista
WHERE artista.spotify_uri IS NOT NULL;
