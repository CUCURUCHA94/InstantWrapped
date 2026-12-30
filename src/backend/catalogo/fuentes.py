"""Selecciona metadatos abiertos de grabaciones y artistas"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from datetime import date
import json
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from urllib.parse import urlencode
from uuid import UUID

from config.settings import settings

FUENTES = ('musicbrainz', 'wikidata')
_CAMPOS_QID = {'tipos': 'P31', 'generos': 'P136',
               'paises_origen': 'P495', 'ciudadanias': 'P27'}
_CAMPOS_FECHA = {'nacimiento': 'P569', 'fundacion': 'P571',
                 'fallecimiento': 'P570'}


#----| Identificadores y valores permitidos
def validar_id(fuente: str, valor: str) -> str:
    """Valida un MBID canónico o un identificador de entidad de Wikidata."""
    if isinstance(valor, str):
        if fuente == 'musicbrainz' and str(UUID(valor)) == valor:
            return valor
        if fuente == 'wikidata' and re.fullmatch(r'Q[1-9][0-9]{0,17}', valor):
            return valor
    raise ValueError('Identificador de proveedor inválido')


def _texto(valor: str) -> str:
    """Descarta campos vacíos, caracteres de control y URI privadas."""
    if (not isinstance(valor, str) or not valor.strip() or len(valor) > 1024
            or re.search(r'[\x00-\x1f\x7f-\x9f]|spotify:|open\.spotify\.com',
                         valor, re.IGNORECASE)):
        raise ValueError('Texto de catálogo no permitido')
    return valor.strip()


def _lista(datos: dict, campo: str) -> list:
    """Comprueba que una colección opcional sea realmente una lista."""
    valores = datos.get(campo, [])
    if not isinstance(valores, list):
        raise ValueError('Colección de metadatos inválida')
    return valores


def _entidad(datos: dict, campo: str) -> dict:
    """Conserva únicamente el MBID y el nombre o título acreditado."""
    return {'mbid': validar_id('musicbrainz', datos['id']),
            campo: _texto(datos['name' if campo == 'nombre' else 'title'])}


def _validar_fecha(fecha: str) -> None:
    """Comprueba la fecha sin completar los meses o días en el catálogo."""
    if not re.fullmatch(r'[0-9]{4}(-[0-9]{2}){0,2}', _texto(fecha)):
        raise ValueError('Fecha de edición no válida')
    date.fromisoformat(fecha + '-01' * (2 - fecha.count('-')))


def _edicion(datos: dict) -> dict:
    """Respeta la precisión disponible de la fecha de edición."""
    edicion = _entidad(datos, 'titulo')
    fecha = datos.get('date')
    if fecha:
        edicion['fecha'] = fecha
    return edicion


#----| Proyección de los campos principales de MusicBrainz
def _credito(datos: dict) -> dict:
    """Distingue el nombre del artista del que figura en la grabación."""
    artista = _entidad(datos['artist'], 'nombre')
    if datos.get('name') and datos['name'] != artista['nombre']:
        artista['acreditado_como'] = _texto(datos['name'])
    if datos.get('joinphrase') and datos['joinphrase'].strip():
        artista['union'] = _texto(datos['joinphrase'])
    return artista


def _grabacion(datos: dict) -> dict:
    """Separa obras interpretadas, ediciones y créditos por sus MBID."""
    ficha = _entidad(datos, 'titulo')
    ficha['creditos'] = [_credito(c) for c in _lista(datos, 'artist-credit')]
    ficha['ediciones'] = [_edicion(e) for e in _lista(datos, 'releases')]
    ficha['obras'] = [
        _entidad(relacion['work'], 'titulo')
        for relacion in _lista(datos, 'relations')
        if relacion.get('type') == 'performance'
        and relacion.get('target-type') == 'work'
    ]
    ficha['isrc'] = _lista(datos, 'isrcs')
    duracion = datos.get('length')
    if duracion is not None:
        ficha['duracion_ms'] = duracion
    for origen, destino in [('first-release-date', 'primera_publicacion'),
                            ('disambiguation', 'desambiguacion')]:
        if datos.get(origen):
            ficha[destino] = datos[origen]
    return ficha


#----| Correspondencia explícita entre Wikidata y MusicBrainz
def _valores_wiki(claims: dict, propiedad: str) -> list:
    """Conserva valores vigentes con preferencia por el rango preferido."""
    filas = [f for f in _lista(claims, propiedad)
             if f.get('rank') in ('normal', 'preferred')
             and f['mainsnak'].get('snaktype') == 'value']
    if any(f['rank'] == 'preferred' for f in filas):
        filas = [f for f in filas if f['rank'] == 'preferred']
    return [f['mainsnak']['datavalue']['value'] for f in filas]


def _fecha_wiki(valor: dict) -> dict:
    """Conserva la precisión y el calendario de una fecha de Wikidata."""
    calendario = valor['calendarmodel']
    prefijo = 'http://www.wikidata.org/entity/'
    if not isinstance(calendario, str) or not calendario.startswith(prefijo):
        raise ValueError('Calendario de Wikidata inválido')
    return {'tiempo': valor['time'], 'precision': valor['precision'],
            'calendario': validar_id('wikidata', calendario[len(prefijo):])}


def _artista(datos: dict) -> dict:
    """Acepta un único MBID y conserva una etiqueta disponible."""
    mbids = {
        validar_id('musicbrainz', fila['mainsnak']['datavalue']['value'])
        for fila in _lista(datos['claims'], 'P434')
        if fila.get('rank') in ('normal', 'preferred')
        and fila['mainsnak']['snaktype'] == 'value'
    }
    if len(mbids) != 1:
        raise ValueError('Correspondencia de artista ambigua o ausente')
    etiquetas = datos.get('labels', {})
    idiomas = [i for i in ('es', 'en') if i in etiquetas]
    idiomas.extend(i for i in sorted(etiquetas) if i not in idiomas and
                   re.fullmatch(r'[a-z]{2,3}(-[A-Za-z0-9]{2,8})*', i))
    ficha = {'mbid': mbids.pop(), 'qid': validar_id('wikidata', datos['id'])}
    if idiomas:
        idioma = idiomas[0]
        ficha.update(etiqueta=_texto(etiquetas[idioma]['value']),
                     idioma_etiqueta=idioma)
    for campo, propiedad in _CAMPOS_QID.items():
        valores = _valores_wiki(datos['claims'], propiedad)
        if valores:
            ficha[campo] = sorted({validar_id('wikidata', v['id'])
                                   for v in valores})
    for campo, propiedad in _CAMPOS_FECHA.items():
        valores = _valores_wiki(datos['claims'], propiedad)
        if valores:
            ficha[campo] = [_fecha_wiki(v) for v in valores]
    return ficha


def proyectar(fuente: str, datos: dict) -> dict:
    """Convierte una entidad original en un registro público cerrado."""
    try:
        if fuente == 'musicbrainz':
            ficha = _grabacion(datos)
        elif fuente == 'wikidata':
            ficha = _artista(datos)
        else:
            raise ValueError('Proveedor desconocido')
        validar_registro(fuente, ficha)
        return ficha
    except (AttributeError, KeyError, TypeError) as error:
        raise ValueError('Entidad incompleta') from error


#----| Validación de los registros de terceros antes de instalarlos
def validar_registro(fuente: str, ficha: dict) -> None:
    """Exige la misma proyección cerrada al recibir un paquete externo."""
    if not isinstance(ficha, dict):
        raise ValueError('Registro inválido')
    validar_id('musicbrainz', ficha.get('mbid'))
    if fuente == 'wikidata':
        obligatorios = {'mbid', 'qid'}
        etiquetas = {'etiqueta', 'idioma_etiqueta'}
        if (not obligatorios <= set(ficha)
                or set(ficha) - obligatorios - etiquetas - set(_CAMPOS_QID)
                - set(_CAMPOS_FECHA)
                or (set(ficha) & etiquetas and not etiquetas <= set(ficha))):
            raise ValueError('Campos de artista no permitidos')
        validar_id(fuente, ficha['qid'])
        if etiquetas <= set(ficha):
            _texto(ficha['etiqueta'])
            if not isinstance(ficha['idioma_etiqueta'], str) or not re.fullmatch(
                    r'[a-z]{2,3}(-[A-Za-z0-9]{2,8})*', ficha['idioma_etiqueta']):
                raise ValueError('Idioma de etiqueta inválido')
        for campo in set(ficha) & set(_CAMPOS_QID):
            for qid in _lista(ficha, campo):
                validar_id('wikidata', qid)
        for campo in set(ficha) & set(_CAMPOS_FECHA):
            for fecha in _lista(ficha, campo):
                if (not isinstance(fecha, dict)
                        or set(fecha) != {'tiempo', 'precision', 'calendario'}
                        or not isinstance(fecha['tiempo'], str)
                        or not re.fullmatch(
                            r'[+-][0-9]{4,16}-[0-9]{2}-[0-9]{2}T'
                            r'[0-9]{2}:[0-9]{2}:[0-9]{2}Z', fecha['tiempo'])
                        or type(fecha['precision']) is not int
                        or not 0 <= fecha['precision'] <= 14):
                    raise ValueError('Fecha de Wikidata inválida')
                validar_id('wikidata', fecha['calendario'])
        return
    campos = {'mbid', 'titulo', 'creditos', 'ediciones', 'obras', 'isrc'}
    opcionales = {'duracion_ms', 'primera_publicacion', 'desambiguacion'}
    if (fuente != 'musicbrainz' or not campos <= set(ficha)
            or set(ficha) - campos - opcionales
            or not _lista(ficha, 'creditos')):
        raise ValueError('Campos de grabación no permitidos')
    for campo, nombre, extras in [('creditos', 'nombre', {'acreditado_como', 'union'}),
                                  ('ediciones', 'titulo', {'fecha'}),
                                  ('obras', 'titulo', set())]:
        for entidad in _lista(ficha, campo):
            if (not isinstance(entidad, dict)
                    or set(entidad) - extras != {'mbid', nombre}):
                raise ValueError('Entidad vinculada inválida')
            validar_id('musicbrainz', entidad['mbid'])
            _texto(entidad[nombre])
            if 'fecha' in entidad:
                _validar_fecha(entidad['fecha'])
            if 'acreditado_como' in entidad:
                _texto(entidad['acreditado_como'])
            if 'union' in entidad:
                _texto(entidad['union'])
    _texto(ficha['titulo'])
    if 'primera_publicacion' in ficha:
        _validar_fecha(ficha['primera_publicacion'])
    if 'desambiguacion' in ficha:
        _texto(ficha['desambiguacion'])
    for codigo in _lista(ficha, 'isrc'):
        if not re.fullmatch(r'[A-Z]{2}[A-Z0-9]{3}[0-9]{7}', _texto(codigo)):
            raise ValueError('ISRC inválido')
    if 'duracion_ms' in ficha:
        ms = ficha['duracion_ms']
        if type(ms) is not int or not 0 < ms <= 2147483647:
            raise ValueError('Duración inválida')


#----| Nombres legibles y equivalencias entre fuentes abiertas
_DICCIONARIO = json.loads(Path(__file__).with_name('generos.json').read_text(encoding='utf-8'))
# Solo las listas revisadas alimentan el índice de equivalencias por nombre.
_BASE = {k: v for k, v in _DICCIONARIO.items() if isinstance(v, list)}
_CACHE = settings.DATA_DIR / 'nombres-generos.json'
_ID = re.compile(r'Q[1-9][0-9]{0,17}')


def _leer_nombres() -> dict:
    """Lee etiquetas verificadas sin confiar en el contenido de la caché."""
    try:
        datos = json.loads(_CACHE.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    if not isinstance(datos, dict):
        return {}
    return {k: v for k, v in datos.items() if _ID.fullmatch(k)
            and isinstance(v, list) and v and all(
                isinstance(s, str) and 0 < len(s) <= 150 for s in v)}


def _clave_genero(nombre: str) -> str:
    return ' '.join(nombre.casefold().replace('-', ' ').split())


def _indice_generos() -> tuple[dict, dict]:
    nombres = {**_leer_nombres(), **_BASE}
    alias = {}
    for qid, variantes in nombres.items():
        for nombre in variantes:
            clave = _clave_genero(nombre)
            if alias.setdefault(clave, qid) != qid:
                alias[clave] = None
    return nombres, alias


_NOMBRES, _ALIAS = _indice_generos()


def genero_comun(valor: str) -> str:
    """Mantiene los QID y evita unir alias ambiguos de MusicBrainz."""
    if valor.startswith('mb:'):
        clave = _clave_genero(valor[3:])
        return _ALIAS.get(clave) or 'mb:' + clave
    return valor.removeprefix('wikidata:')


def nombre_genero(valor: str) -> str:
    if valor.startswith('mb:'):
        return valor[3:4].upper() + valor[4:]
    qid = valor.removeprefix('wikidata:')
    if qid in _NOMBRES:
        return _NOMBRES[qid][0]
    etiqueta = _DICCIONARIO.get(qid)
    return etiqueta if isinstance(etiqueta, str) else 'Género pendiente de identificar'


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


def idioma_comun(valor: str) -> str:
    if valor in _IDIOMAS:
        return 'musicbrainz:' + _IDIOMAS[valor]
    return 'wikidata:' + valor


def nombre_idioma(valor: str) -> str:
    return _NOMBRES_IDIOMA.get(valor.partition(':')[2], 'Idioma pendiente de identificar')


def ampliar_generos(contacto: str, consultados: set[str] | None = None) -> bool:
    """Descarga etiquetas de géneros nuevos respetando la pausa de Wikidata."""
    from src.backend.catalogo.remoto import pedir_json
    from src.backend.conexdb import gestionar_conexion

    cache = _leer_nombres()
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
            json.dump({**_leer_nombres(), **nuevos}, tmp, ensure_ascii=False)
        Path(tmp.name).replace(_CACHE)
        _NOMBRES.update(nuevos)
        _ALIAS.update(_indice_generos()[1])
    return True
