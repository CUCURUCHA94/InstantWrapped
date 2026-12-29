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


def test_artista_por_spotify_sin_grabacion():
    from src.backend.catalogo import atributos
    from src.backend.analisis.datos_personales import describir

    codigo = 'x' * 22
    fila = {'item': {'value': 'http://www.wikidata.org/entity/Q123'},
            'genre': {'value': 'http://www.wikidata.org/entity/Q456'},
            'mb': {'value': ARTISTA}}
    with patch.object(atributos, 'pedir_json') as pedir:
        pedir.return_value = {'estado': 'ok', 'datos': {'results': {'bindings': [fila]}}}
        resultado = atributos.consultar('spotify:' + codigo, CONTACTO)
        assert 'P1902' in pedir.call_args.args[1]
        assert resultado['atributos']['mbid'] == ARTISTA
    assert atributos._artista([fila, dict(fila, item={'value': 'Q999'})])['estado'] == 'ambiguo'
    ficha = {'nombre': 'Luz', 'estado': None, 'datos': {}, 'entidades': {},
             'grabacion': None, 'edicion': None, 'artista_principal': 'Eco',
             'artistas_locales': [{'nombre': 'Eco', 'id': 1, 'uri': 'spotify:artist:' + codigo}],
             'atributos': {'spotify:' + codigo: resultado['atributos'],
                           'artist:' + ARTISTA: {'pais': 'ES'}}}
    datos = describir(ficha, 1)
    assert datos['generos'] == ['Q456']
    assert datos['paises'] == ['musicbrainz:ES']
    assert datos['estado_vinculo'] == 'local'
    ficha['grabacion'] = GRABACION
    ficha['atributos']['recording:' + GRABACION] = {'generos': ['mb:pop']}
    assert describir(ficha, 1)['origen_genero'] == 'grabacion:musicbrainz'


def test_generos_positivos_y_cola_de_artista():
    from src.backend.catalogo import atributos

    with patch.object(atributos, 'pedir_json') as pedir:
        pedir.return_value = {'estado': 'ok', 'datos': {'id': ARTISTA, 'country': 'ES',
            'genres': [{'name': 'Pop', 'count': 2}, {'name': 'Otro', 'count': -1}]}}
        resultado = atributos.consultar('artist:' + ARTISTA, CONTACTO)
        assert resultado['atributos'] == {'pais': 'ES', 'generos': ['mb:pop']}
    with patch.object(automatico, '_encolar') as cola:
        automatico._terminar(Mock(), ('buscar', 'spotify:' + 'x'*22, {}, 0, 3),
                             {'estado': 'ok', 'atributos': {'mbid': ARTISTA}})
        assert cola.call_args.args[2] == 'artist:' + ARTISTA


def test_correccion_privada_de_artista(tmp_path):
    import json
    import pytest
    from src.backend.analisis.datos_personales import _correcciones, describir

    ruta = tmp_path / 'artistas-locales.json'
    uri = 'spotify:artist:' + 'x'*22
    assert _correcciones(ruta) == {}
    ruta.write_text(json.dumps({uri: {'pais': 'ES', 'generos': ['Q123']}}))
    ficha = {'nombre': 'Luz', 'estado': None, 'datos': {}, 'entidades': {},
             'grabacion': None, 'edicion': None, 'artista_principal': 'Eco',
             'artistas_locales': [{'nombre': 'Eco', 'id': 1, 'uri': uri,
                                   'manual': _correcciones(ruta)[uri]}]}
    datos = describir(ficha, 1)
    assert datos['origen_genero'] == 'artista:manual'
    assert datos['origen_pais'] == ['artista:manual']
    ruta.write_text(json.dumps({uri: {'generos': ['inválido']}}))
    with pytest.raises(ValueError):
        _correcciones(ruta)


def test_historial_sin_api_y_prioridad_de_evidencia():
    from src.backend.catalogo import atributos
    from src.backend.analisis.datos_personales import describir

    cursor = Mock()
    cursor.fetchone.return_value = ('Eco', None)
    clave = 'nombre:7:firma'
    filas = [{'name': 'Eco', 'id': ARTISTA}]
    with patch.object(atributos, 'pedir_json') as pedir:
        datos = {'artists': filas, 'count': 1}
        pedir.return_value = {'estado': 'ok', 'datos': datos}
        resultado = automatico._ejecutar(cursor, ('buscar', clave, {}), CONTACTO)
        assert pedir.call_args.args[0] == 'musicbrainz'
        datos['count'] = 2
        assert atributos.por_nombre(cursor, clave, CONTACTO, automatico._literal)['estado'] == 'ambiguo'
        filas.append({'name': 'Eco', 'id': GRABACION})
        assert atributos.por_nombre(cursor, clave, CONTACTO, automatico._literal)['estado'] == 'ambiguo'
    ficha = {'nombre': 'Luz', 'estado': None, 'datos': {}, 'entidades': {},
             'grabacion': None, 'edicion': None, 'artista_principal': 'Eco',
             'artistas_locales': [{'nombre': 'Eco', 'id': 7, 'clave': clave}],
             'atributos': {clave: resultado['atributos'], 'artist:' + ARTISTA: {'pais': 'ES'},
                           'wikigenero:' + ARTISTA: {'generos': ['Q123']}}}
    assert describir(ficha, 1)['origen_genero'] == 'artista:wikidata:nombre'
    assert describir(ficha, 1)['origen_pais'] == ['artista:musicbrainz:nombre']
    ficha['datos']['creditos'] = [{'nombre': 'Eco', 'mbid': GRABACION}]
    ficha['entidades']['wikidata', 'artista', GRABACION] = {'generos': ['Q789']}
    assert describir(ficha, 1)['generos'] == ['Q789']
    assert describir(ficha, 1)['paises'] == []
