"""Verifica identidades y la selección cerrada de metadatos públicos"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Terceros
import pytest
#--| Mis imports
from src.backend.catalogo.fuentes import proyectar, validar_id

GRABACION = '10000000-0000-4000-8000-000000000001'
ARTISTA = '20000000-0000-4000-8000-000000000002'
EDICION = '30000000-0000-4000-8000-000000000003'
OBRA = '40000000-0000-4000-8000-000000000004'


#----| Entidades sintéticas independientes del historial
def grabacion() -> dict:
    """Incluye campos suplementarios que no deben salir del adaptador."""
    return {
        'id': GRABACION, 'title': 'Luz', 'length': 189000,
        'isrcs': ['ESABC2600001'], 'tags': ['privado'], 'genres': ['pop'],
        'artist-credit': [{'artist': {'id': ARTISTA, 'name': 'Eco'}}],
        'releases': [{'id': EDICION, 'title': 'Sol', 'date': '2024-02'}],
        'relations': [{'target-type': 'work', 'type': 'performance',
                       'work': {'id': OBRA, 'title': 'Luz'}},
                      {'target-type': 'url', 'type': 'streaming',
                       'url': 'spotify:track:privado'}],
    }


def artista() -> dict:
    """Usa una declaración de identidad explícita de Wikidata."""
    return {'id': 'Q123', 'labels': {'es': {'value': 'Eco'}},
            'claims': {'P434': [{'rank': 'normal', 'mainsnak': {
                'snaktype': 'value', 'datavalue': {'value': ARTISTA}}}]}}


def test_relaciones_y_ediciones() -> None:
    datos = grabacion()
    datos['releases'].append({'id': EDICION[:-1] + '8', 'title': 'Sol'})
    ficha = proyectar('musicbrainz', datos)
    assert ficha['obras'] == [{'mbid': OBRA, 'titulo': 'Luz'}]
    assert len(ficha['ediciones']) == 2
    assert ficha['creditos'][0]['mbid'] == ARTISTA
    assert ficha['duracion_ms'] == 189000
    assert 'privado' not in str(ficha) and 'genres' not in ficha


def test_wikidata_sin_fusion_por_nombre() -> None:
    datos = artista()
    assert proyectar('wikidata', datos)['mbid'] == ARTISTA
    datos['claims']['P434'].append({'rank': 'normal', 'mainsnak': {
        'snaktype': 'value', 'datavalue': {'value': GRABACION}}})
    with pytest.raises(ValueError):
        proyectar('wikidata', datos)


@pytest.mark.parametrize('campo, valor', [
    ('length', True), ('title', 'spotify:track:oculto'), ('isrcs', ['mal']),
    ('artist-credit', []), ('relations', [None]), ('id', 'no-es-mbid'),
    ('releases', [{'id': EDICION, 'title': 'Sol', 'date': '2025-02-29'}]),
])
def test_incompletos(campo: str, valor: object) -> None:
    with pytest.raises(ValueError):
        proyectar('musicbrainz', {**grabacion(), campo: valor})


def test_validar_destino() -> None:
    with pytest.raises(ValueError):
        validar_id('wikidata', 'Q1/../../privado')
