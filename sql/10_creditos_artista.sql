-- Conserva el orden de los créditos de Spotify para distinguir principales
-- y colaboradores. Las asociaciones existentes que coinciden con el artista
-- del historial se reconocen como principales.
BEGIN;

ALTER TABLE analisis.artista_cancion
    ADD COLUMN IF NOT EXISTS orden_credito SMALLINT
    CHECK (orden_credito IS NULL OR orden_credito >= 0);
ALTER TABLE analisis.artista_cancion
    ADD COLUMN IF NOT EXISTS origen TEXT NOT NULL DEFAULT 'historial'
    CHECK (origen IN ('historial', 'spotify_api'));

UPDATE analisis.artista_cancion ac
SET orden_credito = 0
FROM analisis.dim_cancion c, analisis.dim_artista a
WHERE c.id_cancion = ac.id_cancion
  AND a.id_artista = ac.id_artista
  AND ac.orden_credito IS NULL
  AND LOWER(BTRIM(a.nombre)) = LOWER(BTRIM(c.artista_principal));

COMMIT;
