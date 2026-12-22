"""Selecciona metadatos abiertos de grabaciones y artistas"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from datetime import date
import re
from uuid import UUID

FUENTES = ('musicbrainz', 'wikidata')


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
    return ficha


#----| Correspondencia explícita entre Wikidata y MusicBrainz
def _artista(datos: dict) -> dict:
    """Acepta un único MBID de artista vigente y una etiqueta es o en."""
    mbids = {
        validar_id('musicbrainz', fila['mainsnak']['datavalue']['value'])
        for fila in _lista(datos['claims'], 'P434')
        if fila.get('rank') in ('normal', 'preferred')
        and fila['mainsnak']['snaktype'] == 'value'
    }
    if len(mbids) != 1:
        raise ValueError('Correspondencia de artista ambigua o ausente')
    etiquetas = datos['labels']
    idioma = 'es' if 'es' in etiquetas else 'en'
    return {'mbid': mbids.pop(), 'qid': validar_id('wikidata', datos['id']),
            'etiqueta': _texto(etiquetas[idioma]['value']),
            'idioma_etiqueta': idioma}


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
        if (set(ficha) != {'mbid', 'qid', 'etiqueta', 'idioma_etiqueta'}
                or ficha['idioma_etiqueta'] not in ('es', 'en')):
            raise ValueError('Campos de artista no permitidos')
        validar_id(fuente, ficha['qid'])
        _texto(ficha['etiqueta'])
        return
    campos = {'mbid', 'titulo', 'creditos', 'ediciones', 'obras', 'isrc'}
    if (fuente != 'musicbrainz' or set(ficha) - {'duracion_ms'} != campos
            or not _lista(ficha, 'creditos')):
        raise ValueError('Campos de grabación no permitidos')
    for campo, nombre, extras in [('creditos', 'nombre', {'acreditado_como'}),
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
    _texto(ficha['titulo'])
    for codigo in _lista(ficha, 'isrc'):
        if not re.fullmatch(r'[A-Z]{2}[A-Z0-9]{3}[0-9]{7}', _texto(codigo)):
            raise ValueError('ISRC inválido')
    if 'duracion_ms' in ficha:
        ms = ficha['duracion_ms']
        if type(ms) is not int or not 0 < ms <= 2147483647:
            raise ValueError('Duración inválida')
