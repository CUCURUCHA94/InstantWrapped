--| Cola aditiva de enriquecimiento. Conserva Spotify y el catálogo existente.
BEGIN;

CREATE TABLE IF NOT EXISTS catalogo.trabajo (
    tipo TEXT NOT NULL CHECK (tipo IN
        ('buscar', 'grabacion', 'ediciones', 'entidad_musicbrainz', 'wikidata',
         'entidad_wikidata')),
    clave TEXT NOT NULL,
    firma TEXT NOT NULL,
    parametros JSONB NOT NULL DEFAULT '{}'::JSONB,
    estado TEXT NOT NULL DEFAULT 'pendiente' CHECK (estado IN
        ('pendiente', 'espera', 'ok', 'sin_datos', 'ambiguo', 'error')),
    prioridad BIGINT NOT NULL DEFAULT 0,
    intentos INT NOT NULL DEFAULT 0,
    proximo TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    detalle TEXT,
    actualizado TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (tipo, clave)
);

CREATE INDEX IF NOT EXISTS idx_trabajo_pendiente
    ON catalogo.trabajo (proximo, prioridad DESC)
    WHERE estado IN ('pendiente', 'espera');

--| Evidencias de entidades relacionadas, independientes de los vínculos privados.
CREATE TABLE IF NOT EXISTS catalogo.entidad (
    fuente TEXT NOT NULL CHECK (fuente IN ('musicbrainz', 'wikidata')),
    tipo TEXT NOT NULL CHECK (tipo IN ('artista', 'grabacion', 'obra', 'edicion')),
    mbid UUID NOT NULL,
    modulo TEXT NOT NULL,
    version BIGINT NOT NULL CHECK (version > 0),
    identificador TEXT NOT NULL,
    datos JSONB NOT NULL CHECK (jsonb_typeof(datos) = 'object'),
    licencia TEXT NOT NULL CHECK (licencia = 'CC0-1.0'),
    fecha TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    vigente BOOLEAN NOT NULL DEFAULT TRUE,
    PRIMARY KEY (fuente, tipo, mbid, modulo, version)
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_entidad_vigente
    ON catalogo.entidad (fuente, tipo, mbid, modulo) WHERE vigente;

CREATE OR REPLACE VIEW catalogo.v_metadato_entidad AS
SELECT e.fuente, e.tipo, e.mbid, e.modulo, e.version, e.identificador, e.licencia,
       e.fecha, d.campo, d.valor,
       CASE WHEN d.valor = '[]'::JSONB THEN 0.0 ELSE 1.0 END AS confianza,
       CASE WHEN d.valor = '[]'::JSONB THEN 'sin_datos'
            ELSE 'observado' END AS estado
FROM catalogo.entidad e
CROSS JOIN LATERAL jsonb_each(e.datos) d(campo, valor)
WHERE e.vigente;

--| Ediciones descubiertas mediante páginas de una grabación pública.
CREATE TABLE IF NOT EXISTS catalogo.edicion_grabacion (
    grabacion UUID NOT NULL,
    edicion UUID NOT NULL,
    datos JSONB NOT NULL CHECK (jsonb_typeof(datos) = 'object'),
    fecha TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    vigente BOOLEAN NOT NULL DEFAULT TRUE,
    PRIMARY KEY (grabacion, edicion)
);

COMMIT;
