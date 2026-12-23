"""Comprueba la clasificación de álbumes y la validación de fechas"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
from unittest.mock import MagicMock

import pytest

from src.backend import cli
from src.backend.analisis.identidades_personales import _album
from src.backend.spotify.spotify_guardado import _guardar_album_track


@pytest.mark.parametrize('tipo', ['single', 'ep', 'compilation', None, '', 'desconocido'])
def test_solo_albumes_spotify(tipo):
    """Los lanzamientos sin tipo album quedan fuera del recuento."""
    cancion = {'enriquecida_api': True,
               'albumes_locales': [{'id': 1, 'nombre': 'Lanzamiento', 'tipo_album': tipo,
                                    'spotify_uri': 'spotify:album:AAAAAAAAAAAAAAAAAAAAAA'}],
               'edicion': None, 'datos': {}, 'entidades': {}}
    assert _album(cancion) is None
    cancion['albumes_locales'] = [{'id': 4, 'nombre': 'Solo nombre', 'tipo_album': 'album'}]
    assert _album(cancion) is None


def test_album_ambiguo_no_se_cuenta_y_la_identidad_es_estable():
    """Una edición abierta no convierte un sencillo en álbum."""
    local = {'id': 1, 'nombre': 'Álbum', 'tipo_album': ' Album ',
             'spotify_uri': 'spotify:album:AAAAAAAAAAAAAAAAAAAAAA'}
    cancion = {'enriquecida_api': True, 'albumes_locales': [local],
               'edicion': 'mbid', 'entidades': {},
               'datos': {'ediciones': [{'mbid': 'mbid', 'titulo': 'Álbum'}]}}
    assert _album(cancion)['id'] == local['spotify_uri']
    cancion['enriquecida_api'] = False
    assert _album(cancion) is None
    cancion['enriquecida_api'] = True
    cancion['edicion'] = None
    assert _album(cancion)['id'] == local['spotify_uri']
    cancion['albumes_locales'].append({'id': 2, 'nombre': 'Sencillo', 'tipo_album': 'single',
                                       'spotify_uri': 'spotify:album:BBBBBBBBBBBBBBBBBBBBBB'})
    assert _album(cancion) is None
    cancion['albumes_locales'] = [{'id': 3, 'nombre': 'Sencillo', 'tipo_album': 'single',
                                  'spotify_uri': 'spotify:album:BBBBBBBBBBBBBBBBBBBBBB'}]
    cancion['edicion'] = 'mbid'
    assert _album(cancion) is None


def test_guardado_no_sobrescribe_otro_album_enlazado():
    """Un álbum ya identificado se actualiza por URI y se enlaza a la pista."""
    cursor = MagicMock()
    cursor.fetchone.return_value = (42,)
    datos = {'uri': 'spotify:album:AAAAAAAAAAAAAAAAAAAAAA', 'name': 'Álbum',
             'album_type': 'album'}
    assert _guardar_album_track(cursor, 7, datos) == 42
    consultas = [llamada.args for llamada in cursor.execute.call_args_list]
    assert consultas[0][1] == (datos['uri'],)
    assert consultas[-1][1] == (7, 42)
    assert cursor.fetchall.call_count == 0


def test_fecha_invalida_muestra_error_claro(capsys):
    """Un 29 de febrero inválido se rechaza antes de consultar la base."""
    with pytest.raises(SystemExit) as error:
        cli.main(['identidad', 'capsula', '--fecha', '2026-02-29'])
    assert error.value.code == 2
    assert 'Fecha inválida' in capsys.readouterr().err
    assert cli._fecha_iso('2028-02-29').day == 29
