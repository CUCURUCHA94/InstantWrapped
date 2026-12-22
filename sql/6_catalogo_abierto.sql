--| Solo estructuras nuevas. No modifica las tablas ni la cola de Spotify.
BEGIN;

CREATE SCHEMA IF NOT EXISTS catalogo;

--| Versiones completas por módulo. El cambio de versión es transaccional.
CREATE TABLE IF NOT EXISTS catalogo.paquete (
    id_paquete BIGSERIAL PRIMARY KEY,
    fuente TEXT NOT NULL CHECK (fuente IN ('musicbrainz', 'wikidata')),
    modulo TEXT NOT NULL,
    version INT NOT NULL CHECK (version > 0),
    licencia TEXT NOT NULL CHECK (licencia = 'CC0-1.0'),
    fecha DATE NOT NULL,
    sha256 CHAR(64) NOT NULL,
    cantidad INT NOT NULL CHECK (cantidad > 0),
    activo BOOLEAN NOT NULL DEFAULT FALSE,
    instalado TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (fuente, modulo, version)
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_paquete_activo
    ON catalogo.paquete (fuente, modulo) WHERE activo;

CREATE TABLE IF NOT EXISTS catalogo.registro (
    id_paquete BIGINT NOT NULL REFERENCES catalogo.paquete (id_paquete),
    identificador TEXT NOT NULL,
    mbid UUID NOT NULL,
    datos JSONB NOT NULL CHECK (jsonb_typeof(datos) = 'object'),
    PRIMARY KEY (id_paquete, identificador)
);

CREATE INDEX IF NOT EXISTS idx_registro_mbid ON catalogo.registro (mbid);
CREATE INDEX IF NOT EXISTS idx_registro_identificador
    ON catalogo.registro (identificador);
CREATE INDEX IF NOT EXISTS idx_registro_titulo
    ON catalogo.registro (LOWER(datos->>'titulo'));

--| La confianza indica transcripción directa, no certeza de la coincidencia.
CREATE OR REPLACE VIEW catalogo.v_metadato AS
SELECT p.fuente, p.modulo, p.version, p.licencia, p.fecha,
        r.identificador, r.mbid, d.campo, d.valor,
        CASE WHEN d.valor = '[]'::jsonb THEN 0.0 ELSE 1.0 END AS confianza,
        CASE WHEN d.valor = '[]'::jsonb THEN 'sin_datos'
            ELSE 'observado' END AS estado
FROM catalogo.paquete p
JOIN catalogo.registro r USING (id_paquete)
CROSS JOIN LATERAL jsonb_each(r.datos) d(campo, valor)
WHERE p.activo;

--| Correspondencias privadas y reanudación. Nunca forman parte del paquete.
CREATE TABLE IF NOT EXISTS catalogo.vinculo (
    id_cancion BIGINT PRIMARY KEY REFERENCES analisis.dim_cancion (id_cancion),
    revision BIGINT NOT NULL,
    vigente BOOLEAN NOT NULL DEFAULT TRUE,
    nivel SMALLINT NOT NULL CHECK (nivel BETWEEN 0 AND 4),
    estado TEXT NOT NULL CHECK (estado IN
        ('sin_datos', 'ambiguo', 'candidato', 'probable', 'manual')),
    confianza NUMERIC(3,2) NOT NULL CHECK (confianza BETWEEN 0 AND 1),
    candidatos UUID[] NOT NULL,
    grabacion UUID,
    edicion UUID,
    actualizado TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS catalogo.pausa (
    fuente TEXT PRIMARY KEY CHECK (fuente IN ('musicbrainz', 'wikidata')),
    reanudar_desde TIMESTAMPTZ NOT NULL
);

COMMIT;
