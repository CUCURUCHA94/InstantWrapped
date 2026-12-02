CREATE SCHEMA IF NOT EXISTS raw;

CREATE TABLE IF NOT EXISTS raw.reproducciones (
    id_raw BIGSERIAL PRIMARY KEY,
    ts VARCHAR(50) NOT NULL,
    platform VARCHAR(100),
    ms_played INT,
    conn_country VARCHAR(50),
    master_metadata_track_name VARCHAR(255),
    master_metadata_album_artist_name VARCHAR(255),
    master_metadata_album_album_name VARCHAR(255),
    spotify_track_uri VARCHAR(255),
    reason_start VARCHAR(50),
    reason_end VARCHAR(50),
    shuffle BOOLEAN,
    skipped BOOLEAN,
    offline BOOLEAN,
    offline_timestamp BIGINT,
    incognito_mode BOOLEAN,
    hash_evento VARCHAR(32) GENERATED ALWAYS AS (
        md5(concat_ws(
            '|',
            COALESCE(ts, ''),
            COALESCE(spotify_track_uri, ''),
            COALESCE(ms_played::TEXT, ''),
            COALESCE(platform, '')
        ))
    ) STORED,
    UNIQUE (hash_evento));

CREATE INDEX IF NOT EXISTS idx_raw_repro_ts ON raw.reproducciones (ts);
CREATE INDEX IF NOT EXISTS idx_raw_repro_uri ON raw.reproducciones (spotify_track_uri);

CREATE OR REPLACE VIEW raw.v_reproducciones_validas AS
SELECT *
FROM raw.reproducciones
WHERE NOT (
    COALESCE(ms_played < 30000, FALSE)
    AND COALESCE(platform = 'unknown', FALSE)
);
