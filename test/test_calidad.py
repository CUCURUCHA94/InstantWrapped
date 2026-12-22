"""Pruebas del diagnóstico local de calidad"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from unittest.mock import patch
#--| Terceros
import pytest
#--| Mis imports
from src.backend.analisis.calidad import obtener_diagnostico_calidad
from test.helpers import crear_conexion_mock


@pytest.mark.parametrize(('duracion', 'revisar'), [
    (200000, True), (850000, False), (None, None), (0, None),
])
def test_maximo_exacto_y_catalogo(duracion, revisar):
    """Compara 888.000 ms con el catálogo sin alterar el evento."""
    conexion = crear_conexion_mock([
        (5, 1, 1, 1, 0, 1),
        (888000, 1, 'Canción', 'spotify:track:ejemplo', 'Versión',
         duracion, 'spotify:album:ejemplo', 'trackdone', False, 2),
    ], [])
    with patch('src.backend.analisis.calidad.gestionar_conexion',
               return_value=conexion):
        resultado = obtener_diagnostico_calidad()
    assert resultado['maximo']['tiempo_ms'] == 888000
    assert resultado['maximo']['revisar'] is revisar
    assert resultado['conteos']['negativos'] == 1
    cursor = conexion.__enter__.return_value.cursor.return_value.__enter__.return_value
    consulta = cursor.execute.call_args_list[1].args[0]
    assert 'cat.spotify_uri = c.uri_original' in consulta
    assert 'IS NOT DISTINCT FROM ctx.reason_end' in consulta


def test_diagnostico_vacio():
    """No inventa un máximo cuando faltan duraciones positivas."""
    conexion = crear_conexion_mock([(0, 0, 0, 0, 0, 0), None], [])
    with patch('src.backend.analisis.calidad.gestionar_conexion',
               return_value=conexion):
        resultado = obtener_diagnostico_calidad()
    assert resultado['maximo'] is None
    assert resultado['conteos']['total'] == 0
