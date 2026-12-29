"""Verifica entidades abiertas y módulos con respuestas sintéticas"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from hashlib import sha256
import json
from unittest.mock import MagicMock, patch
from urllib.parse import parse_qs, urlsplit
#--| Utilidades de pruebas
from test.test_fuentes import ARTISTA, EDICION, GRABACION, OBRA
#--| Terceros
import pytest
#--| Mis imports
from src.backend.catalogo import entidades, paquetes, remoto
from src.backend import cli

CONTACTO = 'https://example.org/instantwrapped'


def obra() -> dict:
    """Obra ficticia con un compositor y datos fuera de la proyección."""
    return {'id': OBRA, 'title': 'Luz', 'type': 'Song', 'iswcs': ['T-123.456.789-0'],
            'relations': [{'target-type': 'artist', 'type': 'composer',
                           'direction': 'backward',
                           'artist': {'id': ARTISTA, 'name': 'Eco'}}],
            'tags': [{'name': 'no redistribuir'}]}


def wiki() -> dict:
    """Entidad ficticia vinculada a la obra por P435."""
    return {'id': 'Q123', 'labels': {'es': {'value': 'Luz'}},
            'descriptions': {'es': {'value': 'obra musical'}},
            'claims': {'P435': [{'rank': 'normal', 'mainsnak': {
                'snaktype': 'value', 'datavalue': {'value': OBRA}}}],
                'P136': [{'rank': 'normal', 'mainsnak': {'snaktype': 'value',
                    'datavalue': {'value': {'id': 'Q1234'}}}}]}}


def test_proyecciones_de_obra_y_wikidata() -> None:
    mb = entidades.proyectar_musicbrainz('obra', OBRA, obra())
    assert mb['relaciones'][0]['mbid'] == ARTISTA
    assert mb['iswc'] == ['T-123.456.789-0'] and 'tags' not in mb
    qid, wd = entidades.proyectar_wikidata('obra', OBRA, wiki())
    assert qid == 'Q123' and wd['generos'] == ['Q1234']
    with pytest.raises(ValueError):
        entidades.proyectar_wikidata('artista', OBRA, wiki())
    for fuente, identificador, datos in [('musicbrainz', OBRA, mb),
                                         ('wikidata', qid, wd)]:
        entidades.validar_registro(fuente, 'obra', {
            'mbid': OBRA, 'identificador': identificador, 'datos': datos})


@pytest.mark.parametrize('fuente', ['musicbrainz', 'wikidata'])
def test_modulo_portatil_verificable(fuente: str) -> None:
    original = obra() if fuente == 'musicbrainz' else {'mbid': OBRA, 'entidad': wiki()}
    contenido = paquetes.crear_entidades(fuente, 'obra', 'demo', 1, [original])
    datos = paquetes.verificar_paquete(contenido)
    assert datos['formato'] == 2 and datos['modulo'] == 'entidades-obra-demo'
    assert datos['registros'][0]['mbid'] == OBRA
    alterado = json.loads(contenido)
    alterado.pop('sha256')
    alterado['registros'][0]['datos']['campo_privado'] = 'no permitido'
    alterado['sha256'] = sha256(paquetes._codificar(alterado)).hexdigest()
    with pytest.raises(ValueError):
        paquetes.verificar_paquete(paquetes._codificar(alterado))


def test_cli_crea_modulo_de_ejemplo(tmp_path) -> None:
    origen = cli.settings.BASE_DIR / 'ejemplos/catalogo/obras_wikidata.jsonl'
    destino = tmp_path / 'obras.json'
    assert cli.main(['catalogo', 'crear-entidades', 'wikidata', 'obra',
                     str(origen), str(destino), '--modulo', 'demo',
                     '--version', '1']) == 0
    datos = paquetes.verificar_paquete(destino.read_bytes())
    assert datos['registros'][0]['identificador'] == 'Q123'


def test_entidad_remota_se_guarda_solo_proyectada() -> None:
    cursor = MagicMock()
    with patch.object(entidades, 'disponible', return_value=False), \
            patch.object(remoto, 'pedir_json', return_value={
                'estado': 'ok', 'datos': obra()}) as pedir, \
            patch.object(entidades, 'guardar') as guardar:
        assert remoto.obtener_proyeccion(cursor, 'musicbrainz', 'obra', OBRA, CONTACTO)[
            'estado'] == 'local'
    assert pedir.call_count == 1
    assert 'tags' not in guardar.call_args.args[-1]
    with patch.object(entidades, 'disponible', return_value=True), \
            patch.object(remoto, 'pedir_json') as pedir:
        assert remoto.obtener_proyeccion(cursor, 'musicbrainz', 'obra', OBRA, CONTACTO)[
            'estado'] == 'local'
        pedir.assert_not_called()


def test_paginacion_ediciones_reanuda_desplazamiento() -> None:
    url = entidades.url_ediciones(GRABACION, 2)
    assert parse_qs(urlsplit(url).query)['offset'] == ['2']
    fila = {'id': EDICION, 'title': 'Sol', 'date': '2024-02'}
    datos = {'releases': [fila], 'release-count': 3, 'release-offset': 0}
    assert entidades.proyectar_pagina(datos, 0)[1:] == (1, 3)
    with pytest.raises(ValueError):
        entidades.proyectar_pagina({**datos, 'releases': []}, 0)
    cursor = MagicMock()
    with patch.object(remoto, 'pedir_json', return_value={
            'estado': 'ok', 'datos': datos}), \
            patch.object(remoto, 'execute_values') as guardar:
        resultado = remoto.obtener_ediciones(cursor, GRABACION, 0, CONTACTO)
    assert resultado == {'estado': 'continuar', 'offset': 1}
    guardar.assert_called_once()
    with patch.object(remoto, 'pedir_json', return_value={
            'estado': 'ok', 'datos': {'releases': [fila], 'release-count': 3,
                                      'release-offset': 2}}), \
            patch.object(remoto, 'execute_values'):
        assert remoto.obtener_ediciones(cursor, GRABACION, 2, CONTACTO)[
            'estado'] == 'ok'


def test_edicion_y_artist_estructuras_musicbrainz() -> None:
    edicion = {'id': EDICION, 'title': 'Sol', 'date': '2024', 'country': 'ES',
               'release-group': {'id': OBRA, 'title': 'Sol'},
               'label-info': [{'label': {'id': ARTISTA, 'name': 'Sello'},
                               'catalog-number': 'ABC'}],
               'media': [{'format': 'CD', 'track-count': 10}]}
    datos = entidades.proyectar_musicbrainz('edicion', EDICION, edicion)
    assert datos['medios'][0]['pistas'] == 10 and datos['sellos'][0]['nombre'] == 'Sello'
    entidades.validar_registro('musicbrainz', 'edicion', {
        'mbid': EDICION, 'identificador': EDICION, 'datos': datos})
    artista = {'id': ARTISTA, 'name': 'Eco', 'life-span': {'begin': '1980'},
               'aliases': [{'name': 'Eco alternativo'}]}
    datos = entidades.proyectar_musicbrainz('artista', ARTISTA, artista)
    assert datos['vida']['begin'] == '1980'
    entidades.validar_registro('musicbrainz', 'artista', {
        'mbid': ARTISTA, 'identificador': ARTISTA, 'datos': datos})


def test_idioma_principal_solo_si_no_hay_lista():
    datos = dict(obra(), language='spa')
    assert entidades.proyectar_musicbrainz('obra', OBRA, datos)['idiomas'] == ['spa']
    datos['languages'] = ['eng', 'ita']
    assert entidades.proyectar_musicbrainz('obra', OBRA, datos)['idiomas'] == ['eng', 'ita']
