"""Pruebas sin peticiones reales ni datos de escucha."""
from unittest.mock import Mock, patch

from src.backend.catalogo import automatico, identidades
from test.test_automatico import ARTISTA, CONTACTO, GRABACION, _resultado


def test_codigo_y_credito_sin_album():
    ficha = {'mbid': GRABACION, 'creditos': [{'mbid': ARTISTA, 'nombre': 'Eco'}],
             'ediciones': [], '_isrc_coincide': True}
    assert identidades._resolver('Eco', '', [ficha])['estado'] == 'probable'
    assert identidades._resolver('Otro', '', [ficha])['estado'] == 'sin_datos'
    assert identidades._resolver('Eco', '', [ficha, dict(ficha, mbid=ARTISTA)])[
        'estado'] == 'ambiguo'


def test_codigo_y_segundo_turno_por_titulo():
    cursor = Mock()
    cursor.fetchone.return_value = ('Luz (feat. Mar)', 'Eco', 'Sol', 'ESABC1234567')
    trabajo = ('buscar', '1', {}, 0, 10)
    with patch.object(automatico, 'pedir_json') as pedir:
        pedir.return_value = {'estado': 'ok', 'datos': {'count': 0, 'recordings': []}}
        paso = automatico._ejecutar(cursor, trabajo, CONTACTO)
        assert paso['estado'] == 'por_titulo'
        assert 'ESABC1234567' in pedir.call_args.args[1]
        automatico._terminar(cursor, trabajo, paso)
        parametros = cursor.execute.call_args.args[1][4].adapted
        pedir.return_value = {'estado': 'ok', 'datos': {'count': 1, 'recordings': [_resultado()]}}
        assert automatico._ejecutar(cursor, ('buscar', '1', parametros), CONTACTO)['estado'] == 'ok'
        assert 'ESABC1234567' not in pedir.call_args.args[1]
    assert automatico._titulo('Luz (Remix)') != 'luz'
