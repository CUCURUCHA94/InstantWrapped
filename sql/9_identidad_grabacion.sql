-- Agrupa publicaciones de una misma grabación solo con evidencia convergente.
-- No cambia eventos, pistas originales ni sus relaciones con álbumes.
BEGIN;

CREATE INDEX IF NOT EXISTS idx_dim_cancion_isrc
    ON analisis.dim_cancion (isrc)
    WHERE isrc IS NOT NULL AND BTRIM(isrc) <> '';

CREATE OR REPLACE VIEW analisis.v_cancion_identidad AS
WITH pistas AS (
    SELECT c.id_cancion,
           c.nombre,
           c.artista_principal,
           c.duracion_ms,
           CASE WHEN UPPER(BTRIM(c.isrc)) ~ '^[A-Z]{2}[A-Z0-9]{3}[0-9]{7}$'
                THEN UPPER(BTRIM(c.isrc)) END AS isrc,
           LOWER(REGEXP_REPLACE(BTRIM(c.nombre),
                '[[:space:][:punct:]]+', ' ', 'g')) AS titulo_normalizado,
           COALESCE(
               (SELECT STRING_AGG(
                           LOWER(REGEXP_REPLACE(BTRIM(a.nombre),
                               '[[:space:][:punct:]]+', ' ', 'g')),
                           '|' ORDER BY LOWER(BTRIM(a.nombre)), a.id_artista)
                FROM analisis.artista_cancion ac
                JOIN analisis.dim_artista a USING (id_artista)
                WHERE ac.id_cancion = c.id_cancion),
               CASE WHEN NULLIF(BTRIM(c.artista_principal), '') IS NOT NULL
                    THEN 'principal:' || LOWER(REGEXP_REPLACE(
                         BTRIM(c.artista_principal),
                         '[[:space:][:punct:]]+', ' ', 'g')) END
           ) AS creditos_normalizados
    FROM analisis.dim_cancion c
), grupos AS (
    SELECT isrc, titulo_normalizado, creditos_normalizados,
           MIN(id_cancion) AS id_cancion_identidad,
           COUNT(*)::BIGINT AS pistas_equivalentes
    FROM pistas
    WHERE isrc IS NOT NULL
      AND titulo_normalizado <> ''
      AND creditos_normalizados IS NOT NULL
      AND duracion_ms > 0
    GROUP BY isrc, titulo_normalizado, creditos_normalizados
    HAVING COUNT(*) > 1
       AND COUNT(*) FILTER (WHERE duracion_ms > 0) = COUNT(*)
       AND MAX(duracion_ms) - MIN(duracion_ms)
           <= GREATEST(2000, AVG(duracion_ms)::DOUBLE PRECISION * 0.015)
)
SELECT p.id_cancion,
       COALESCE(g.id_cancion_identidad, p.id_cancion) AS id_cancion_identidad,
       COALESCE(g.pistas_equivalentes, 1)::BIGINT AS pistas_equivalentes,
       (g.id_cancion_identidad IS NOT NULL) AS agrupada_por_isrc
FROM pistas p
LEFT JOIN grupos g
  ON g.isrc = p.isrc
 AND g.titulo_normalizado = p.titulo_normalizado
 AND g.creditos_normalizados = p.creditos_normalizados;

COMMIT;
