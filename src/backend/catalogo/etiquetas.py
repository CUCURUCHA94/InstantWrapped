"""Nombres CC0 de Wikidata y equivalencias de género entre fuentes."""
import json
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from urllib.parse import urlencode

from config.settings import settings

_BASE = json.loads(Path(__file__).with_name('generos.json').read_text(encoding='utf-8'))
_CACHE = settings.DATA_DIR / 'nombres-generos.json'
_ID = re.compile(r'Q[1-9][0-9]{0,17}')


def _leer():
    try:
        datos = json.loads(_CACHE.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    if not isinstance(datos, dict):
        return {}
    return {k: v for k, v in datos.items() if _ID.fullmatch(k)
            and isinstance(v, list) and v and all(
                isinstance(s, str) and 0 < len(s) <= 150 for s in v)}


def _clave(nombre):
    return ' '.join(nombre.casefold().replace('-', ' ').split())


def _indice():
    nombres = {**_leer(), **_BASE}
    alias = {}
    for qid, variantes in nombres.items():
        for nombre in variantes:
            clave = _clave(nombre)
            if alias.setdefault(clave, qid) != qid:
                alias[clave] = None
    return nombres, alias


_NOMBRES, _ALIAS = _indice()


def genero_comun(valor):
    """Mantiene los QID para la jerarquía y evita unir alias ambiguos."""
    if valor.startswith('mb:'):
        clave = _clave(valor[3:])
        return _ALIAS.get(clave) or 'mb:' + clave
    return valor.removeprefix('wikidata:')


def nombre_genero(valor):
    if valor.startswith('mb:'):
        return valor[3:4].upper() + valor[4:]
    return _NOMBRES.get(valor, ['Género pendiente de identificar'])[0]


_IDIOMAS = {'Q1321': 'spa', 'Q1860': 'eng', 'Q5287': 'jpn',
            'Q150': 'fra', 'Q652': 'ita', 'Q5146': 'por', 'Q188': 'deu',
            'Q7026': 'cat', 'Q9307': 'glg', 'Q8752': 'eus', 'Q7737': 'rus',
            'Q9176': 'kor', 'Q13955': 'ara', 'Q7850': 'zho'}
_NOMBRES_IDIOMA = {'spa': 'Español', 'eng': 'Inglés', 'jpn': 'Japonés',
                   'kor': 'Coreano', 'zxx': 'Sin contenido lingüístico',
                   'und': 'Idioma desconocido', 'mul': 'Varios idiomas',
                   'fra': 'Francés', 'ita': 'Italiano', 'por': 'Portugués',
                   'deu': 'Alemán', 'cat': 'Catalán', 'glg': 'Gallego',
                   'eus': 'Euskera', 'rus': 'Ruso', 'ara': 'Árabe', 'zho': 'Chino',
                   'nld': 'Neerlandés', 'pol': 'Polaco', 'ron': 'Rumano',
                   'swe': 'Sueco', 'tur': 'Turco', 'ukr': 'Ucraniano',
                   'dan': 'Danés', 'nor': 'Noruego', 'fin': 'Finés',
                   'hin': 'Hindi', 'ell': 'Griego', 'heb': 'Hebreo'}


def idioma_comun(valor):
    if valor in _IDIOMAS:
        return 'musicbrainz:' + _IDIOMAS[valor]
    return 'wikidata:' + valor


def nombre_idioma(valor):
    return _NOMBRES_IDIOMA.get(valor.partition(':')[2], 'Idioma pendiente de identificar')


def ampliar_generos(contacto, consultados=None):
    """Pide solo identificadores de género nuevos, respetando la pausa del proveedor."""
    from src.backend.catalogo.remoto import pedir_json
    from src.backend.conexdb import gestionar_conexion

    cache = _leer()
    with gestionar_conexion() as conexion, conexion.cursor() as cursor:
        cursor.execute("""
            SELECT DISTINCT jsonb_array_elements_text(datos->'generos')
            FROM catalogo.entidad WHERE vigente AND fuente='wikidata'
            UNION SELECT jsonb_array_elements_text(parametros->'generos')
            FROM catalogo.trabajo WHERE tipo='buscar' AND estado='ok'
            UNION SELECT jsonb_array_elements_text(datos->'generos')
            FROM catalogo.registro JOIN catalogo.paquete USING (id_paquete)
            WHERE activo AND fuente='wikidata'
        """)
        ids = sorted({v for v, in cursor if v and _ID.fullmatch(v)} - _BASE.keys() - cache.keys())
    if not ids:
        return False
    lote = [i for i in ids if not consultados or i not in consultados][:45]
    if not lote:
        return False
    url = 'https://www.wikidata.org/w/api.php?' + urlencode(dict(
        action='wbgetentities', ids='|'.join(lote), props='labels', languages='es|en', format='json'))
    respuesta = pedir_json('wikidata', url, contacto)
    if respuesta['estado'] != 'ok':
        return respuesta['estado'] != 'pausa'
    if consultados is not None:
        consultados.update(lote)
    nuevos = {}
    for qid in lote:
        etiquetas = respuesta['datos'].get('entities', {}).get(qid, {}).get('labels', {})
        nombres = [etiquetas.get(lang, {}).get('value') for lang in ('es', 'en')]
        nombres = [s.strip() for s in nombres if isinstance(s, str) and 0 < len(s.strip()) <= 150]
        if nombres:
            nuevos[qid] = nombres
    if nuevos:
        _CACHE.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile('w', encoding='utf-8', dir=_CACHE.parent, delete=False) as tmp:
            json.dump({**_leer(), **nuevos}, tmp, ensure_ascii=False)
        Path(tmp.name).replace(_CACHE)
        _NOMBRES.update(nuevos)
        _ALIAS.update(_indice()[1])
    return True
