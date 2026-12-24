--| 1. POBLAR DIM_FECHA
INSERT INTO analisis.dim_fecha (
    fecha, momento_dia, finde, dia,  mes, anio, 
    nombre_mes, dia_semana, nombre_dia_semana, num_semana)
SELECT DISTINCT
    (r.ts::TIMESTAMPTZ)::DATE AS fecha,
    CASE
        WHEN EXTRACT(HOUR FROM (r.ts::TIMESTAMPTZ)) BETWEEN 5 AND 8 THEN 'Madrugada'
        WHEN EXTRACT(HOUR FROM (r.ts::TIMESTAMPTZ)) BETWEEN 9 AND 13 THEN 'Mañana'
        WHEN EXTRACT(HOUR FROM (r.ts::TIMESTAMPTZ)) BETWEEN 14 AND 20 THEN 'Tarde'
        ELSE 'Noche'
    END AS momento_dia,
    EXTRACT(ISODOW FROM (r.ts::TIMESTAMPTZ)) IN (6, 7) AS finde,
    EXTRACT(DAY FROM (r.ts::TIMESTAMPTZ))::INT AS dia,
    EXTRACT(MONTH FROM (r.ts::TIMESTAMPTZ))::INT AS mes,
    EXTRACT(YEAR FROM (r.ts::TIMESTAMPTZ))::INT AS anio,
    TO_CHAR((r.ts::TIMESTAMPTZ), 'TMMonth') AS nombre_mes,
    EXTRACT(ISODOW FROM (r.ts::TIMESTAMPTZ))::INT AS dia_semana,
    TO_CHAR((r.ts::TIMESTAMPTZ), 'TMDay') AS nombre_dia_semana,
    EXTRACT(WEEK FROM (r.ts::TIMESTAMPTZ))::INT AS num_semana
FROM raw.v_reproducciones_validas r
WHERE r.spotify_track_uri IS NOT NULL
ON CONFLICT (fecha) DO NOTHING;

--| 2. POBLAR DIM_ARTISTA
INSERT INTO analisis.dim_artista (nombre)
SELECT DISTINCT TRIM(r.master_metadata_album_artist_name)
FROM raw.v_reproducciones_validas r
WHERE r.spotify_track_uri IS NOT NULL
  AND r.master_metadata_album_artist_name IS NOT NULL
  AND TRIM(r.master_metadata_album_artist_name) <> ''
ON CONFLICT (nombre) DO NOTHING;

--| 3. POBLAR DIM_ALBUM (evitando duplicar si ya existe un álbum con ese nombre)
INSERT INTO analisis.dim_album (nombre)
SELECT DISTINCT TRIM(r.master_metadata_album_album_name)
FROM raw.v_reproducciones_validas r
WHERE r.spotify_track_uri IS NOT NULL
  AND r.master_metadata_album_album_name IS NOT NULL
  AND TRIM(r.master_metadata_album_album_name) <> ''
  AND NOT EXISTS (
      SELECT 1
      FROM analisis.dim_album da
      WHERE da.nombre = TRIM(r.master_metadata_album_album_name)
        AND da.spotify_uri IS NULL);

--| 4. POBLAR DIM_CANCION (duracion_ms provisional como max ms_played)
ALTER TABLE analisis.dim_cancion
    ADD COLUMN IF NOT EXISTS enriquecida_api BOOLEAN NOT NULL DEFAULT FALSE;
INSERT INTO analisis.dim_cancion (
    uri_original, nombre, duracion_ms,
    artista_principal, nombre_album)
SELECT
    r.spotify_track_uri,
    MAX(r.master_metadata_track_name) AS nombre,
    MAX(r.ms_played)::INT AS duracion_ms,
    MAX(r.master_metadata_album_artist_name) AS artista_principal,
    MAX(r.master_metadata_album_album_name) AS nombre_album
FROM raw.v_reproducciones_validas r
WHERE r.spotify_track_uri IS NOT NULL
  AND r.master_metadata_track_name IS NOT NULL
GROUP BY r.spotify_track_uri
ON CONFLICT (uri_original) DO NOTHING;

--| 5. POBLAR DIM_CONTEXTO
INSERT INTO analisis.dim_contexto (
    shuffle, skipped, incognito,
    reason_start, reason_end, conn_country, platform)
SELECT DISTINCT
    COALESCE(r.shuffle, FALSE),
    COALESCE(r.skipped, FALSE),
    COALESCE(r.incognito_mode, FALSE),
    r.reason_start,
    r.reason_end,
    r.conn_country,
    r.platform
FROM raw.v_reproducciones_validas r
WHERE r.spotify_track_uri IS NOT NULL
  AND NOT EXISTS (
      SELECT 1 FROM analisis.dim_contexto d
      WHERE d.shuffle IS NOT DISTINCT FROM COALESCE(r.shuffle, FALSE)
        AND d.skipped IS NOT DISTINCT FROM COALESCE(r.skipped, FALSE)
        AND d.incognito IS NOT DISTINCT FROM COALESCE(r.incognito_mode, FALSE)
        AND d.reason_start IS NOT DISTINCT FROM r.reason_start
        AND d.reason_end IS NOT DISTINCT FROM r.reason_end
        AND d.conn_country IS NOT DISTINCT FROM r.conn_country
        AND d.platform IS NOT DISTINCT FROM r.platform)
ON CONFLICT (shuffle, skipped, incognito, reason_start, reason_end, conn_country, platform)
DO NOTHING;

--| 6. POBLAR TABLAS PUENTE
------| Artista - Cancion
INSERT INTO analisis.artista_cancion (id_cancion, id_artista, orden_credito)
SELECT DISTINCT dc.id_cancion, da.id_artista, 0
FROM raw.v_reproducciones_validas r
JOIN analisis.dim_cancion dc ON dc.uri_original = r.spotify_track_uri
JOIN analisis.dim_artista da ON da.nombre = TRIM(r.master_metadata_album_artist_name)
WHERE r.spotify_track_uri IS NOT NULL
  AND r.master_metadata_album_artist_name IS NOT NULL
ON CONFLICT (id_cancion, id_artista) DO NOTHING;
------| Cancion - Album
INSERT INTO analisis.cancion_album (id_cancion, id_album)
SELECT DISTINCT dc.id_cancion, dal.id_album
FROM raw.v_reproducciones_validas r
JOIN analisis.dim_cancion dc ON dc.uri_original = r.spotify_track_uri
JOIN analisis.dim_album dal ON dal.nombre = TRIM(r.master_metadata_album_album_name)
  AND dal.spotify_uri IS NULL
WHERE r.spotify_track_uri IS NOT NULL
  AND r.master_metadata_album_album_name IS NOT NULL
ON CONFLICT (id_cancion, id_album) DO NOTHING;
------| Album - Artista
INSERT INTO analisis.album_artista (id_album, id_artista)
SELECT DISTINCT dal.id_album, da.id_artista
FROM raw.v_reproducciones_validas r
JOIN analisis.dim_album dal ON dal.nombre = TRIM(r.master_metadata_album_album_name)
  AND dal.spotify_uri IS NULL
JOIN analisis.dim_artista da ON da.nombre = TRIM(r.master_metadata_album_artist_name)
WHERE r.spotify_track_uri IS NOT NULL
  AND r.master_metadata_album_album_name IS NOT NULL
  AND r.master_metadata_album_artist_name IS NOT NULL
ON CONFLICT (id_album, id_artista) DO NOTHING;

--| 7. POBLAR HECHOS REPRODUCCION 
INSERT INTO analisis.reproduccion (
    ts, hash_evento, id_cancion,
    id_fecha, id_contexto, ms_played)
SELECT (r.ts::TIMESTAMPTZ)::TIMESTAMP AS ts,
    r.hash_evento, dc.id_cancion,
    df.id_fecha, dctx.id_contexto, r.ms_played
FROM raw.v_reproducciones_validas r
LEFT JOIN analisis.dim_cancion dc
    ON dc.uri_original = r.spotify_track_uri
LEFT JOIN analisis.dim_fecha df
    ON df.fecha = (r.ts::TIMESTAMPTZ)::DATE
LEFT JOIN analisis.dim_contexto dctx
    ON dctx.shuffle IS NOT DISTINCT FROM COALESCE(r.shuffle, FALSE)
   AND dctx.skipped IS NOT DISTINCT FROM COALESCE(r.skipped, FALSE)
   AND dctx.incognito IS NOT DISTINCT FROM COALESCE(r.incognito_mode, FALSE)
   AND dctx.reason_start IS NOT DISTINCT FROM r.reason_start
   AND dctx.reason_end IS NOT DISTINCT FROM r.reason_end
   AND dctx.conn_country IS NOT DISTINCT FROM r.conn_country
   AND dctx.platform IS NOT DISTINCT FROM r.platform
WHERE r.spotify_track_uri IS NOT NULL
ON CONFLICT (hash_evento, ts) DO NOTHING;
