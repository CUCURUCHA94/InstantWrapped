"""Test del importador de historial JSON a raw.reproducciones."""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from pathlib import Path
import json
from typing import Any
from unittest.mock import MagicMock, patch, call
#--| Terceros
from psycopg2.extras import execute_batch
#--| Mis imports
from src.backend.importar import importar_historial_json


#----| Test de importación exitosa sin duplicados
@patch('src.backend.importar.gestionar_conexion')
@patch('src.backend.importar.execute_batch')
def test_importar_historial_json_sin_duplicados(mock_execute_batch: MagicMock,
                                                 mock_conexion: MagicMock,
                                                 tmp_path: Path) -> None:
    """Importa JSON válidos y devuelve conteos correctos sin duplicados."""
    mock_cursor = MagicMock()
    mock_conn = MagicMock()
    mock_conn.cursor.return_value.__enter__.return_value = mock_cursor
    mock_conexion.return_value.__enter__.return_value = mock_conn

    # Simula conteo de filas antes/después para _insertar_lote_raw
    mock_cursor.fetchone.side_effect = [(0,), (3,)]  # antes=0, despues=3

    datos = [
        {'ts': '2025-01-01T12:00:00Z', 'master_metadata_track_name': 'A',
         'master_metadata_album_artist_name': 'B', 'ms_played': 1000,
         'platform': 'android', 'conn_country': 'ES',
         'master_metadata_album_album_name': 'Album1',
         'spotify_track_uri': 'spotify:track:111',
         'reason_start': 'clickrow', 'reason_end': 'trackdone',
         'shuffle': False, 'skipped': False, 'offline': False,
         'offline_timestamp': None, 'incognito_mode': False},
        {'ts': '2025-01-01T12:05:00Z', 'master_metadata_track_name': 'C',
         'master_metadata_album_artist_name': 'D', 'ms_played': 2000,
         'platform': 'ios', 'conn_country': 'ES',
         'master_metadata_album_album_name': 'Album2',
         'spotify_track_uri': 'spotify:track:222',
         'reason_start': 'playbtn', 'reason_end': 'trackdone',
         'shuffle': True, 'skipped': False, 'offline': False,
         'offline_timestamp': None, 'incognito_mode': False},
        {'ts': '2025-01-01T12:10:00Z', 'master_metadata_track_name': 'E',
         'master_metadata_album_artist_name': 'F', 'ms_played': 3000,
         'platform': 'web', 'conn_country': 'US',
         'master_metadata_album_album_name': 'Album3',
         'spotify_track_uri': 'spotify:track:333',
         'reason_start': 'remote', 'reason_end': 'trackdone',
         'shuffle': False, 'skipped': True, 'offline': False,
         'offline_timestamp': None, 'incognito_mode': False},
    ]
    (tmp_path / 'hist1.json').write_text(json.dumps(datos), encoding='utf-8')

    resultado = importar_historial_json(tmp_path)

    assert resultado['archivos'] == 1
    assert resultado['eventos_leidos'] == 3
    assert resultado['eventos_insertados'] == 3
    assert resultado['duplicados'] == 0
    mock_execute_batch.assert_called_once()
    # Verifica que se llama con tuplas de 15 elementos (campos tipados)
    args, _ = mock_execute_batch.call_args
    lote_pasado = args[2]
    assert all(len(t) == 15 for t in lote_pasado)
    # Verifica orden de campos: ts, platform, ms_played, conn_country,
    # master_metadata_track_name, master_metadata_album_artist_name,
    # master_metadata_album_album_name, spotify_track_uri,
    # reason_start, reason_end, shuffle, skipped, offline, offline_timestamp, incognito_mode
    primera = lote_pasado[0]
    assert primera[0] == '2025-01-01T12:00:00Z'  # ts
    assert primera[1] == 'android'  # platform
    assert primera[2] == 1000  # ms_played
    assert primera[3] == 'ES'  # conn_country
    assert primera[4] == 'A'  # master_metadata_track_name
    assert primera[5] == 'B'  # master_metadata_album_artist_name
    assert primera[6] == 'Album1'  # master_metadata_album_album_name
    assert primera[7] == 'spotify:track:111'  # spotify_track_uri
    assert primera[8] == 'clickrow'  # reason_start
    assert primera[9] == 'trackdone'  # reason_end
    assert primera[10] is False  # shuffle
    assert primera[11] is False  # skipped
    assert primera[12] is False  # offline
    assert primera[13] is None  # offline_timestamp
    assert primera[14] is False  # incognito_mode
    assert mock_cursor.execute.call_count >= 1  # SELECT COUNT


#----| Test de importación con duplicados (ON CONFLICT DO NOTHING)
@patch('src.backend.importar.gestionar_conexion')
@patch('src.backend.importar.execute_batch')
def test_importar_historial_json_con_duplicados(mock_execute_batch: MagicMock,
                                                 mock_conexion: MagicMock,
                                                 tmp_path: Path) -> None:
    """Importa JSON donde algunos hash_evento ya existen en BD."""
    mock_cursor = MagicMock()
    mock_conn = MagicMock()
    mock_conn.cursor.return_value.__enter__.return_value = mock_cursor
    mock_conexion.return_value.__enter__.return_value = mock_conn

    # Simula: antes=5, despues=7 (solo 2 insertados de 4 leídos)
    mock_cursor.fetchone.side_effect = [(5,), (7,)]

    datos = [
        {'ts': '2025-01-01T12:00:00Z', 'master_metadata_track_name': 'A',
         'master_metadata_album_artist_name': 'B', 'ms_played': 1000,
         'platform': 'android', 'conn_country': 'ES',
         'master_metadata_album_album_name': 'Album1',
         'spotify_track_uri': 'spotify:track:111',
         'reason_start': 'clickrow', 'reason_end': 'trackdone',
         'shuffle': False, 'skipped': False, 'offline': False,
         'offline_timestamp': None, 'incognito_mode': False},
        {'ts': '2025-01-01T12:05:00Z', 'master_metadata_album_artist_name': 'D', 'ms_played': 2000,
         'platform': 'ios', 'conn_country': 'ES',
         'master_metadata_album_album_name': 'Album2',
         'spotify_track_uri': 'spotify:track:222',
         'reason_start': 'playbtn', 'reason_end': 'trackdone',
         'shuffle': True, 'skipped': False, 'offline': False,
         'offline_timestamp': None, 'incognito_mode': False},
        {'ts': '2025-01-01T12:10:00Z', 'master_metadata_track_name': 'E',
         'master_metadata_album_artist_name': 'F', 'ms_played': 3000,
         'platform': 'web', 'conn_country': 'US',
         'master_metadata_album_album_name': 'Album3',
         'spotify_track_uri': 'spotify:track:333',
         'reason_start': 'remote', 'reason_end': 'trackdone',
         'shuffle': False, 'skipped': True, 'offline': False,
         'offline_timestamp': None, 'incognito_mode': False},
        {'ts': '2025-01-01T12:15:00Z', 'master_metadata_track_name': 'G',
         'master_metadata_album_artist_name': 'H', 'ms_played': 4000,
         'platform': 'android', 'conn_country': 'ES',
         'master_metadata_album_album_name': 'Album4',
         'spotify_track_uri': 'spotify:track:444',
         'reason_start': 'clickrow', 'reason_end': 'trackdone',
         'shuffle': False, 'skipped': False, 'offline': False,
         'offline_timestamp': None, 'incognito_mode': False},
    ]
    (tmp_path / 'hist2.json').write_text(json.dumps(datos), encoding='utf-8')

    resultado = importar_historial_json(tmp_path)

    assert resultado['archivos'] == 1
    assert resultado['eventos_leidos'] == 4
    assert resultado['eventos_insertados'] == 2  # solo 2 nuevos
    assert resultado['duplicados'] == 2
    mock_execute_batch.assert_called_once()
    args, _ = mock_execute_batch.call_args
    lote_pasado = args[2]
    assert all(len(t) == 15 for t in lote_pasado)


#----| Test de importación con directorio vacío
@patch('src.backend.importar.gestionar_conexion')
def test_importar_historial_json_sin_archivos(mock_conexion: MagicMock,
                                               tmp_path: Path) -> None:
    """Directorio sin JSON devuelve ceros y no abre conexión."""
    resultado = importar_historial_json(tmp_path)

    assert resultado == {'archivos': 0, 'eventos_leidos': 0,
                         'eventos_insertados': 0, 'duplicados': 0}
    mock_conexion.assert_not_called()


#----| Test de importación con JSON inválido (se omite)
@patch('src.backend.importar.gestionar_conexion')
@patch('src.backend.importar.execute_batch')
def test_importar_historial_json_invalido(mock_execute_batch: MagicMock,
                                           mock_conexion: MagicMock,
                                           tmp_path: Path) -> None:
    """Archivo JSON malformado se salta y no rompe la importación."""
    mock_cursor = MagicMock()
    mock_conn = MagicMock()
    mock_conn.cursor.return_value.__enter__.return_value = mock_cursor
    mock_conexion.return_value.__enter__.return_value = mock_conn
    mock_cursor.fetchone.side_effect = [(0,), (2,)]

    (tmp_path / 'malo.json').write_text('no es json', encoding='utf-8')
    datos_ok = [
        {'ts': '2025-01-01T12:00:00Z', 'master_metadata_track_name': 'A',
         'master_metadata_album_artist_name': 'B', 'ms_played': 1000,
         'platform': 'android', 'conn_country': 'ES',
         'master_metadata_album_album_name': 'Album1',
         'spotify_track_uri': 'spotify:track:111',
         'reason_start': 'clickrow', 'reason_end': 'trackdone',
         'shuffle': False, 'skipped': False, 'offline': False,
         'offline_timestamp': None, 'incognito_mode': False},
        {'ts': '2025-01-01T12:05:00Z', 'master_metadata_track_name': 'C',
         'master_metadata_album_artist_name': 'D', 'ms_played': 2000,
         'platform': 'ios', 'conn_country': 'ES',
         'master_metadata_album_album_name': 'Album2',
         'spotify_track_uri': 'spotify:track:222',
         'reason_start': 'playbtn', 'reason_end': 'trackdone',
         'shuffle': True, 'skipped': False, 'offline': False,
         'offline_timestamp': None, 'incognito_mode': False},
    ]
    (tmp_path / 'bueno.json').write_text(json.dumps(datos_ok), encoding='utf-8')

    resultado = importar_historial_json(tmp_path)

    assert resultado['archivos'] == 2
    assert resultado['eventos_leidos'] == 2
    assert resultado['eventos_insertados'] == 2
    assert resultado['duplicados'] == 0
    mock_execute_batch.assert_called_once()
    args, _ = mock_execute_batch.call_args
    lote_pasado = args[2]
    assert all(len(t) == 15 for t in lote_pasado)


#----| Test de importación con eventos sin 'ts' (se ignoran)
@patch('src.backend.importar.gestionar_conexion')
@patch('src.backend.importar.execute_batch')
def test_importar_historial_json_sin_ts(mock_execute_batch: MagicMock,
                                         mock_conexion: MagicMock,
                                         tmp_path: Path) -> None:
    """Eventos sin campo 'ts' no se cuentan ni insertan."""
    mock_cursor = MagicMock()
    mock_conn = MagicMock()
    mock_conn.cursor.return_value.__enter__.return_value = mock_cursor
    mock_conexion.return_value.__enter__.return_value = mock_conn
    mock_cursor.fetchone.side_effect = [(0,), (1,)]

    datos = [
        {'master_metadata_track_name': 'A', 'ms_played': 1000},  # sin ts
        {'ts': '2025-01-01T12:00:00Z', 'master_metadata_track_name': 'B',
         'master_metadata_album_artist_name': 'C', 'ms_played': 2000,
         'platform': 'android', 'conn_country': 'ES',
         'master_metadata_album_album_name': 'Album1',
         'spotify_track_uri': 'spotify:track:111',
         'reason_start': 'clickrow', 'reason_end': 'trackdone',
         'shuffle': False, 'skipped': False, 'offline': False,
         'offline_timestamp': None, 'incognito_mode': False},
    ]
    (tmp_path / 'hist3.json').write_text(json.dumps(datos), encoding='utf-8')

    resultado = importar_historial_json(tmp_path)

    assert resultado['eventos_leidos'] == 1
    assert resultado['eventos_insertados'] == 1
    assert resultado['duplicados'] == 0
    mock_execute_batch.assert_called_once()
    args, _ = mock_execute_batch.call_args
    lote_pasado = args[2]
    assert all(len(t) == 15 for t in lote_pasado)