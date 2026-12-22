"""Verifica vínculos conservadores y el progreso por prioridad"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from unittest.mock import patch
#--| Terceros
import pytest
#--| Mis imports
from src.backend.catalogo import identidades
from src.backend.catalogo.fuentes import proyectar
from test.helpers import crear_conexion_mock
from test.test_fuentes import ARTISTA, EDICION, GRABACION, grabacion


def test_identidad_y_edicion() -> None:
    ficha = proyectar('musicbrainz', grabacion())
    resolver = identidades._resolver
    assert resolver('Eco', 'Otro', [ficha])['estado'] == 'candidato'
    assert resolver('Eco', '', [ficha])['grabacion'] is None
    assert resolver('Otra', 'Sol', [ficha])['estado'] == 'sin_datos'
    datos = resolver('eco', ' SOL ', [ficha, ficha])
    assert datos['estado'] == 'probable' and datos['edicion'] == EDICION
    ficha['ediciones'].append({'mbid': EDICION[:-1] + '8', 'titulo': 'Sol'})
    datos = resolver('Eco', 'Sol', [ficha])
    assert datos['grabacion'] == GRABACION and datos['edicion'] is None


def test_homonimos_y_versiones() -> None:
    ficha = proyectar('musicbrainz', grabacion())
    otra = {**ficha, 'mbid': GRABACION[:-1] + '9'}
    datos = identidades._resolver('Eco', 'Sol', [ficha, otra])
    assert datos['estado'] == 'ambiguo' and datos['grabacion'] is None
    assert len(datos['candidatos']) == 2
    ficha['creditos'].append({'mbid': ARTISTA[:-1] + '7', 'nombre': 'Eco'})
    assert identidades._resolver('Eco', 'Sol', [ficha])['estado'] == 'ambiguo'


def test_alias_acreditado_no_cambia_identidad() -> None:
    datos = grabacion()
    datos['artist-credit'][0]['name'] = 'Eco en directo'
    ficha = proyectar('musicbrainz', datos)
    assert ficha['creditos'][0]['nombre'] == 'Eco'
    for nombre in ('Eco', 'Eco en directo'):
        assert identidades._resolver(nombre, 'Sol', [ficha])[
            'grabacion'] == GRABACION
    assert identidades._resolver('', 'Sol', [ficha])['estado'] == 'sin_datos'


def test_lote_priorizado_y_reanudacion() -> None:
    ficha = proyectar('musicbrainz', grabacion())
    lote = [(1, 'Eco', 'Sol', 3, None, ficha),
            (2, 'Otra', 'Sol', 1, None, None),
            (3, 'Eco', 'Sol', 4, GRABACION, ficha)]
    conexion = crear_conexion_mock([(True,), (7,), (True,), (7,)], [lote, []])
    with patch.object(identidades, 'gestionar_conexion', return_value=conexion):
        with patch.object(identidades, 'execute_values') as guardar:
            datos = identidades.enriquecer(3)
            assert datos['estados'] == {
                'probable': 1, 'sin_datos': 1, 'manual': 1}
            assert identidades.enriquecer(3)['procesadas'] == 0
            guardar.assert_called_once()
            assert guardar.call_args.args[2][0][:3] == (1, 7, 3)
    cursor = conexion.__enter__.return_value.cursor.return_value.__enter__()
    sql, parametros = cursor.execute.call_args.args
    assert parametros == (None, None, None, [5, 25, 100, 500], 3)
    assert 't.veces DESC, t.dias DESC' in sql and 't.tiempo DESC' in sql
    assert 'v.vigente IS NOT TRUE' in sql and 'v.nivel < t.nivel' in sql
    assert 'cache_spotify' not in sql and 'duracion_ms' not in sql


def test_ampliacion_y_seleccion_manual() -> None:
    ficha = proyectar('musicbrainz', grabacion())
    conexion = crear_conexion_mock([(True,), (7,), (True,), (7,)],
                                   [[], [('Eco', 'Sol', ficha)]])
    with patch.object(identidades, 'gestionar_conexion', return_value=conexion):
        identidades.enriquecer(10, 4)
        cursor = conexion.__enter__.return_value.cursor.return_value.__enter__()
        assert cursor.execute.call_args.args[1][:3] == (4, 4, 4)
        with patch.object(identidades, 'execute_values') as guardar:
            datos = identidades.vincular(9, GRABACION)
            assert datos['estado'] == 'manual'
            assert guardar.call_args.args[2][0][2] == 4


@pytest.mark.parametrize('nivel', [0, 1, 2, 3, 4])
def test_niveles_y_revision(nivel: int) -> None:
    fila = ('probable', 0.8, nivel, [GRABACION], GRABACION, EDICION, None, 7)
    conexion = crear_conexion_mock([fila + (True,), fila + (False,), None], [[]])
    with patch.object(identidades, 'gestionar_conexion', return_value=conexion):
        assert identidades.consultar_cancion(1)['nivel'] == nivel
        cursor = conexion.__enter__.return_value.cursor.return_value.__enter__()
        campos = cursor.execute.call_args.args[1][2]
        assert ('duracion_ms' in campos) == (nivel >= 1)
        assert ('ediciones' in campos) == (nivel >= 2)
        assert ('obras' in campos) == (nivel >= 3)
        assert identidades.consultar_cancion(1)['estado'] == 'pendiente'
        assert identidades.consultar_cancion(2)['estado'] == 'pendiente'
