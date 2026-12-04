"""Tests for the raw valid-reproductions view and transformation source."""
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_raw_schema_deduplicates_and_filters_null_safely() -> None:
    sql = (ROOT / 'sql' / '1_raw.sql').read_text(encoding='utf-8')

    assert 'CREATE TABLE IF NOT EXISTS raw.reproducciones' in sql
    assert 'hash_evento VARCHAR(32) GENERATED ALWAYS AS' in sql
    assert "md5(COALESCE(ts, '') || '|' || COALESCE(spotify_track_uri, '')" in sql
    assert 'UNIQUE (hash_evento)' in sql
    assert 'CREATE OR REPLACE VIEW raw.v_reproducciones_validas AS' in sql
    assert 'COALESCE(ms_played < 30000, FALSE)' in sql
    assert "COALESCE(platform = 'unknown', FALSE)" in sql


def test_transformation_reads_valid_view_and_reuses_raw_hash() -> None:
    sql = (ROOT / 'sql' / '3_transformacion.sql').read_text(encoding='utf-8')

    assert 'FROM raw.v_reproducciones_validas r' in sql
    assert 'raw.reproducciones' not in sql
    assert 'r.hash_evento' in sql
    assert 'DIGEST(' not in sql
