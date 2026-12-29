-- Intervalos de escucha en UTC. El historial original se conserva intacto.
BEGIN;
CREATE MATERIALIZED VIEW IF NOT EXISTS analisis.reparto_tiempo AS
WITH referencias AS (
    SELECT v.id_cancion, MIN((r.datos->>'duracion_ms')::bigint) AS duracion
    FROM catalogo.vinculo v
    JOIN catalogo.registro r ON r.mbid = v.grabacion
    JOIN catalogo.paquete p USING (id_paquete)
    WHERE v.vigente AND v.estado IN ('manual','probable')
      AND p.activo AND p.fuente='musicbrainz'
      AND (r.datos->>'duracion_ms')::bigint > 0
    GROUP BY v.id_cancion
    HAVING COUNT(DISTINCT r.datos->>'duracion_ms') = 1
), base AS (
    SELECT r.id_reproduccion, r.ts, r.hash_evento, r.ms_played AS original,
           LEAST(r.ms_played, COALESCE(CASE WHEN c.enriquecida_api AND c.duracion_ms > 0
                                            THEN c.duracion_ms END, m.duracion))::integer AS tramo,
           CASE WHEN raw.ts ~ '(Z|[+-][0-9]{2}(:?[0-9]{2})?)$'
                THEN raw.ts::timestamptz AT TIME ZONE 'UTC' ELSE r.ts END AS fin
    FROM analisis.reproduccion r
    LEFT JOIN raw.reproducciones raw ON raw.hash_evento=r.hash_evento
    LEFT JOIN analisis.dim_cancion c USING (id_cancion)
    LEFT JOIN referencias m USING (id_cancion)
    WHERE r.ms_played > 0
), intervalos AS MATERIALIZED (
    SELECT *, fin - tramo * INTERVAL '1 millisecond' AS inicio FROM base
), limites AS (
    SELECT inicio AS instante, 1 AS cambio FROM intervalos
    UNION ALL SELECT fin, -1 FROM intervalos
), pasos AS (
    SELECT instante, SUM(SUM(cambio)) OVER (ORDER BY instante) AS activas,
           LEAD(instante) OVER (ORDER BY instante) - instante AS largo
    FROM limites GROUP BY instante
), reloj AS MATERIALIZED (
    -- Cada milisegundo aporta 1/N a cada una de las N pistas activas.
    SELECT instante, COALESCE(SUM(EXTRACT(EPOCH FROM largo)*1000 / NULLIF(activas,0))
              OVER (ORDER BY instante ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING),0) AS valor
    FROM pasos
), reparto AS (
    SELECT i.*, f.valor - a.valor AS parte
    FROM intervalos i JOIN reloj a ON a.instante=i.inicio JOIN reloj f ON f.instante=i.fin
), acumulado AS (
    SELECT *, SUM(parte) OVER (ORDER BY fin, id_reproduccion, ts) AS total FROM reparto
)
SELECT id_reproduccion, ts, hash_evento, original, tramo,
       (ROUND(total)-ROUND(total-parte))::integer AS efectivo
FROM acumulado WHERE tramo <> original OR parte <> tramo
WITH NO DATA;

CREATE UNIQUE INDEX IF NOT EXISTS reparto_tiempo_evento
    ON analisis.reparto_tiempo (id_reproduccion, ts);
REFRESH MATERIALIZED VIEW analisis.reparto_tiempo;

CREATE OR REPLACE VIEW analisis.v_reproduccion_efectiva AS
SELECT r.id_reproduccion, r.ts, r.hash_evento, r.id_cancion, r.id_fecha,
       r.id_contexto, r.ms_played AS ms_original,
       COALESCE(t.tramo, r.ms_played) AS ms_tramo,
       COALESCE(t.efectivo, r.ms_played) AS ms_played,
       r.instante_original
FROM analisis.reproduccion r
LEFT JOIN analisis.reparto_tiempo t ON t.id_reproduccion=r.id_reproduccion
    AND t.ts=r.ts AND t.hash_evento=r.hash_evento AND t.original=r.ms_played;
COMMIT;
