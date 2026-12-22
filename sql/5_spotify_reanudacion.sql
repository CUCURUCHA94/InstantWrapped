--| Estado técnico independiente de las respuestas de Spotify
BEGIN;

DO $$
BEGIN
    IF NOT pg_try_advisory_xact_lock(187946211) THEN
        RAISE EXCEPTION 'Hay un enriquecimiento de Spotify activo';
    END IF;
END $$;

CREATE TABLE IF NOT EXISTS cache_spotify.control_reanudacion (
    proveedor VARCHAR(40) PRIMARY KEY,
    motivo VARCHAR(40) NOT NULL,
    reanudar_desde TIMESTAMPTZ,
    actualizado TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CHECK (motivo IN ('cuota', 'espera', 'cuota_sin_espera', 'acceso_denegado'))
);

COMMIT;
