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
    incognito_mode BOOLEAN);

CREATE INDEX IF NOT EXISTS idx_raw_repro_ts ON raw.reproducciones (ts);
CREATE INDEX IF NOT EXISTS idx_raw_repro_uri ON raw.reproducciones (spotify_track_uri);