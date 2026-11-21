"""Test de importaciones"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from pathlib import Path
import json
#--| Terceros
from unittest.mock import MagicMock, patch
#--| Mis imports
from src.backend.importar import (
    importar_json_entrante,
    mapear_reproduccion,
    obtener_ruta_destino,
)
from config.settings import settings



#----| Test de resolución de ruta destino con sobrescritura
def test_obtener_ruta_destino(tmp_path: Path) -> None:
    """Verifica que devuelve carpeta_destino / nombre_archivo y reemplaza si existe."""
    archivo_previo = tmp_path / 'historial.json'
    archivo_previo.write_text('[{"ts": "2025-01-01T10:00:00Z"}]',
                              encoding='utf-8')
    ruta_resultante = obtener_ruta_destino(tmp_path, 'historial.json')
    assert ruta_resultante == archivo_previo
    assert not archivo_previo.exists()


#----| Test de mapeo de registro JSON a tupla
def test_mapear_reproduccion_valida_y_sin_ts() -> None:
    """Comprueba el mapeo correcto de campos y el rechazo si falta 'ts'."""
    registro_ok = {
        'ts': '2025-05-10T18:30:00Z',
        'platform': 'android',
        'ms_played': 185000,
        'conn_country': 'ES',
        'master_metadata_track_name': 'Cancion Prueba',
        'master_metadata_album_artist_name': 'Artista Prueba',
        'master_metadata_album_album_name': 'Album Prueba',
        'spotify_track_uri': 'spotify:track:123456',
        'reason_start': 'trackdone',
        'reason_end': 'trackdone',
        'shuffle': False,
        'skipped': False,
        'offline': False,
        'offline_timestamp': 0,
        'incognito_mode': False,
    }
    tupla = mapear_reproduccion(registro_ok)
    assert tupla is not None
    assert tupla[0] == '2025-05-10T18:30:00Z'
    assert tupla[4] == 'Cancion Prueba'
    assert tupla[7] == 'spotify:track:123456'
    assert mapear_reproduccion({'platform': 'ios'}) is None


#----| Test de importación usando archivos analizador_test*.json
@patch('src.backend.importar.gestionar_conexion')
def test_importar_archivos_analizador_test(mock_conexion: MagicMock,
                                           tmp_path: Path) -> None:
    """Importa archivos analizador_test*.json (de ENTR_DIR si existen o en tmp_path)."""
    mock_cursor = MagicMock()
    mock_conn = MagicMock()
    mock_conn.cursor.return_value.__enter__.return_value = mock_cursor
    mock_conexion.return_value.__enter__.return_value = mock_conn
    carpeta_entrante = Path(settings.ENTR_DIR)
    archivos_reales = sorted(
        carpeta_entrante.glob('Streaming_History_Audio_test*.json'))

    if archivos_reales:
        #Copiamos los analizador_test*.json a tmp_path para no mover ni alterar los originales
        carpeta_origen_test = tmp_path / 'entrante'
        carpeta_origen_test.mkdir()
        esperado_total = 0
        for arch in archivos_reales:
            datos = json.loads(arch.read_text(encoding='utf-8'))
            if isinstance(datos, list):
                esperado_total += sum(
                    1 for item in datos
                    if isinstance(item, dict) and item.get('ts'))
            (carpeta_origen_test / arch.name).write_text(
                arch.read_text(encoding='utf-8'), encoding='utf-8')
    else:
        #Fallback con archivo analizador_test_muestra.json si aún no hay archivos en ENTR_DIR
        carpeta_origen_test = tmp_path / 'entrante'
        carpeta_origen_test.mkdir()
        muestra = [
            {
                'ts': '2025-01-01T12:00:00Z',
                'ms_played': 120000,
                'spotify_track_uri': 'spotify:track:t1'
            },
            {
                'ts': '2025-01-01T12:03:00Z',
                'ms_played': 150000,
                'spotify_track_uri': 'spotify:track:t2'
            },
            {
                'ts': '2025-01-01T12:06:00Z',
                'ms_played': 90000,
                'spotify_track_uri': 'spotify:track:t3'
            },
            {
                'ts': '2025-01-01T12:08:00Z',
                'ms_played': 200000,
                'spotify_track_uri': 'spotify:track:t4'
            },
        ]
        (carpeta_origen_test / 'analizador_test_muestra.json').write_text(
            json.dumps(muestra), encoding='utf-8')
        esperado_total = 4

    carpeta_proc_test = tmp_path / 'procesado'
    carpeta_proc_test.mkdir()

    total = importar_json_entrante(carpeta_entrada=carpeta_origen_test,
                                   carpeta_procesado=carpeta_proc_test,
                                   mover_procesados=True,
                                   tamano_lote=2)

    assert total == esperado_total
    assert not list(carpeta_origen_test.glob('*.json'))
    assert len(list(carpeta_proc_test.glob('*.json'))) >= 1
    assert mock_cursor.executemany.called
