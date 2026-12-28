"""Simula la consulta opcional y sus fallos sin red ni credenciales"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from datetime import datetime, timedelta, timezone
import json
from unittest.mock import patch
#--| Utilidades de pruebas
from test.helpers import crear_conexion_mock
from test.test_fuentes import GRABACION, artista, grabacion
#--| Terceros
import httpx
import pytest
#--| Mis imports
from src.backend.catalogo import remoto

CONTACTO = 'https://example.org/contacto'
LOCAL = ({'titulo': 'Luz'}, 'uno', 1, '2026-01-01', 'CC0-1.0')


@pytest.mark.parametrize('fuente, identidad, datos', [
    ('musicbrainz', GRABACION, grabacion()),
    ('wikidata', 'Q123', {'entities': {'Q123': artista()}}),
])
def test_consulta_explicita_y_cache(fuente: str, identidad: str,
                                    datos: dict) -> None:
    conexion = crear_conexion_mock([None, (True,), None, LOCAL, LOCAL], [])
    with patch.object(remoto, 'gestionar_conexion', return_value=conexion), \
            patch.object(remoto, '_instalar') as instalar, \
            patch.object(remoto, 'obtener_json',
                         return_value=json.dumps(datos).encode()) as pedir:
        for _ in range(2):
            resultado = remoto.obtener_entidad(fuente, identidad, CONTACTO)
            assert resultado['estado'] == 'local'
        pedir.assert_called_once()
        instalar.assert_called_once()
        url, agente, _ = pedir.call_args.args
        assert identidad in url and 'spotify' not in url
        assert CONTACTO in agente and 'InstantWrapped/1.3.0' in agente
        assert 'privado' not in str(instalar.call_args.args[1])


@pytest.mark.parametrize('codigo, estado', [
    (429, 'pausa'), (503, 'pausa'), (403, 'error'), (404, 'no_existe'),
])
def test_error_proveedor(codigo: int, estado: str) -> None:
    conexion = crear_conexion_mock([None, (True,), None], [])
    error = httpx.HTTPStatusError(
        'privado', request=httpx.Request('GET', CONTACTO),
        response=httpx.Response(codigo, headers={'Retry-After': '120'}))
    with patch.object(remoto, 'gestionar_conexion', return_value=conexion), \
            patch.object(remoto, '_instalar') as instalar, \
            patch.object(remoto, 'obtener_json', side_effect=error):
        datos = remoto.obtener_entidad('musicbrainz', GRABACION, CONTACTO)
        assert datos['estado'] == estado
        if estado == 'pausa':
            assert datos['reanudar_desde'] > datetime.now(timezone.utc) + (
                timedelta(seconds=115))
        assert 'privado' not in str(datos)
        instalar.assert_not_called()


def test_reinicio_y_supervision() -> None:
    hasta = datetime.now(timezone.utc) + timedelta(seconds=10)
    conexion = crear_conexion_mock([None, (True,), (hasta,), LOCAL], [])
    with patch.object(remoto, 'gestionar_conexion', return_value=conexion), \
            patch.object(remoto, 'esperar_reanudacion') as esperar, \
            patch.object(remoto, 'obtener_json') as pedir:
        datos = remoto.obtener_entidad('musicbrainz', GRABACION, CONTACTO, True)
        esperar.assert_called_once_with(hasta, remoto.remoto_logger)
        assert datos['estado'] == 'local'
        pedir.assert_not_called()


def test_incompleto_y_bloqueado() -> None:
    conexion = crear_conexion_mock([None, (False,), None, (True,), None], [])
    with patch.object(remoto, 'gestionar_conexion', return_value=conexion), \
            patch.object(remoto, '_instalar') as instalar, \
            patch.object(remoto, 'obtener_json', return_value=b'{}') as pedir:
        for estado in ('ocupado', 'error'):
            datos = remoto.obtener_entidad('musicbrainz', GRABACION, CONTACTO)
            assert datos['estado'] == estado
        pedir.assert_called_once()
        instalar.assert_not_called()
