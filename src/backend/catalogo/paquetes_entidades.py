"""Construye módulos portátiles de entidades musicales relacionadas"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from datetime import date, datetime, timezone
from hashlib import sha256
import re
#--| Mis imports
from src.backend.catalogo import entidades
from src.backend.catalogo.fuentes import _texto, _validar_fecha, validar_id
from src.backend.catalogo.paquetes import MAX_BYTES, _codificar

_CAMPOS = {'formato', 'fuente', 'licencia', 'fecha', 'modulo', 'version',
           'cantidad', 'tipo', 'registros'}


def _objeto(datos: dict, obligatorios: set, opcionales: set) -> None:
    if (not isinstance(datos, dict) or not obligatorios <= set(datos)
            or set(datos) - obligatorios - opcionales):
        raise ValueError('Campos de entidad inválidos')


def _lista_texto(valores: list) -> None:
    if not isinstance(valores, list):
        raise ValueError('Colección inválida')
    for valor in valores:
        _texto(valor)


def _identidad_mb(datos: dict, nombre: str, extras: set = frozenset()) -> None:
    _objeto(datos, {'mbid', nombre}, extras)
    validar_id('musicbrainz', datos['mbid'])
    _texto(datos[nombre])


def _validar_mb(tipo: str, datos: dict) -> None:
    comunes = {'tipo', 'pais', 'estado', 'idioma', 'escritura', 'desambiguacion'}
    extras = {'artista': {'area', 'begin_area', 'end_area', 'vida', 'alias',
                           'vida_terminada', 'nombre_orden', 'genero'},
              'obra': {'iswc', 'idiomas', 'atributos'},
              'edicion': {'fecha_publicacion', 'grupo', 'sellos', 'medios',
                          'codigo_barras', 'creditos'}}
    if tipo not in extras:
        raise ValueError('Tipo MusicBrainz inválido')
    nombre = 'nombre' if tipo == 'artista' else 'titulo'
    _objeto(datos, {'mbid', nombre}, comunes | extras[tipo] | {'relaciones'})
    validar_id('musicbrainz', datos['mbid'])
    for campo in (comunes | {nombre, 'codigo_barras', 'nombre_orden',
                              'genero'}) & set(datos):
        _texto(datos[campo])
    if 'vida_terminada' in datos and type(datos['vida_terminada']) is not bool:
        raise ValueError('Estado de vida inválido')
    for campo in ('area', 'begin_area', 'end_area'):
        if campo in datos:
            _identidad_mb(datos[campo], 'nombre')
    if 'vida' in datos:
        _objeto(datos['vida'], set(), {'begin', 'end'})
        for fecha in datos['vida'].values():
            _validar_fecha(fecha)
    for campo in ('alias', 'iswc', 'idiomas'):
        if campo in datos:
            _lista_texto(datos[campo])
    if 'fecha_publicacion' in datos:
        _validar_fecha(datos['fecha_publicacion'])
    if 'grupo' in datos:
        _identidad_mb(datos['grupo'], 'titulo', {'tipo'})
        if 'tipo' in datos['grupo']:
            _texto(datos['grupo']['tipo'])
    if 'creditos' in datos:
        if not isinstance(datos['creditos'], list):
            raise ValueError('Créditos inválidos')
        for credito in datos['creditos']:
            _identidad_mb(credito, 'nombre', {'acreditado_como', 'union'})
            for campo in {'acreditado_como', 'union'} & set(credito):
                _texto(credito[campo])
    for atributo in datos.get('atributos', []):
        _objeto(atributo, set(), {'tipo', 'valor'})
        for valor in atributo.values():
            _texto(valor)
    for sello in datos.get('sellos', []):
        _objeto(sello, set(), {'mbid', 'nombre', 'numero_catalogo'})
        if 'mbid' in sello or 'nombre' in sello:
            _identidad_mb({k: v for k, v in sello.items()
                           if k != 'numero_catalogo'}, 'nombre')
        if 'numero_catalogo' in sello:
            _texto(sello['numero_catalogo'])
    for medio in datos.get('medios', []):
        _objeto(medio, set(), {'formato', 'titulo', 'pistas'})
        for campo in {'formato', 'titulo'} & set(medio):
            _texto(medio[campo])
        if 'pistas' in medio and (type(medio['pistas']) is not int
                                   or medio['pistas'] < 0):
            raise ValueError('Número de pistas inválido')
    for relacion in datos.get('relaciones', []):
        _objeto(relacion, {'tipo', 'mbid'},
                {'nombre', 'relacion', 'direccion', 'atributos', 'fechas'})
        if relacion['tipo'] not in ('artist', 'work', 'recording', 'release', 'label'):
            raise ValueError('Relación inválida')
        validar_id('musicbrainz', relacion['mbid'])
        for campo in {'nombre', 'relacion', 'direccion'} & set(relacion):
            _texto(relacion[campo])
        if 'atributos' in relacion:
            _lista_texto(relacion['atributos'])
        if 'fechas' in relacion:
            _objeto(relacion['fechas'], set(), {'begin', 'end'})
            for fecha in relacion['fechas'].values():
                _validar_fecha(fecha)
    for campo in ('sellos', 'medios', 'relaciones', 'atributos'):
        if campo in datos and not isinstance(datos[campo], list):
            raise ValueError('Colección inválida')


def _validar_wiki(datos: dict) -> None:
    qids = {'tipos', 'generos', 'idiomas', 'compositores', 'interpretes',
            'discograficas', 'paises_origen'}
    fechas = {'publicacion', 'nacimiento', 'fundacion', 'fallecimiento'}
    _objeto(datos, {'mbid', 'qid'}, qids | fechas | {'etiqueta', 'descripcion'})
    validar_id('wikidata', datos['qid'])
    for campo in ('etiqueta', 'descripcion'):
        if campo in datos:
            _objeto(datos[campo], {'texto', 'idioma'}, set())
            _texto(datos[campo]['texto'])
            _texto(datos[campo]['idioma'])
    for campo in qids & set(datos):
        if not isinstance(datos[campo], list):
            raise ValueError('Colección inválida')
        for qid in datos[campo]:
            validar_id('wikidata', qid)
    for campo in fechas & set(datos):
        if not isinstance(datos[campo], list):
            raise ValueError('Colección inválida')
        for fecha in datos[campo]:
            _objeto(fecha, {'tiempo', 'precision', 'calendario'}, set())
            if (not isinstance(fecha['tiempo'], str) or not re.fullmatch(
                    r'[+-][0-9]{4,16}-[0-9]{2}-[0-9]{2}T'
                    r'[0-9]{2}:[0-9]{2}:[0-9]{2}Z', fecha['tiempo'])
                    or type(fecha['precision']) is not int
                    or not 0 <= fecha['precision'] <= 14):
                raise ValueError('Fecha inválida')
            validar_id('wikidata', fecha['calendario'])


def validar_registro(fuente: str, tipo: str, registro: dict) -> None:
    """Valida la misma selección cerrada que usan las consultas en línea."""
    entidades.propiedad(tipo)
    _objeto(registro, {'mbid', 'identificador', 'datos'}, set())
    mbid, identificador, datos = (registro[c] for c in
                                   ('mbid', 'identificador', 'datos'))
    validar_id('musicbrainz', mbid)
    if not isinstance(datos, dict) or datos.get('mbid') != mbid:
        raise ValueError('Identidad inválida')
    if fuente == 'musicbrainz':
        if identificador != mbid:
            raise ValueError('Identificador inválido')
        _validar_mb(tipo, datos)
    elif fuente == 'wikidata':
        validar_id('wikidata', identificador)
        if datos.get('qid') != identificador:
            raise ValueError('Identificador inválido')
        _validar_wiki(datos)
    else:
        raise ValueError('Fuente inválida')


def validar_paquete(datos: dict) -> None:
    """Comprueba el manifiesto y evita identidades repetidas."""
    if (set(datos) != _CAMPOS or type(datos['formato']) is not int
            or datos['formato'] != 2 or datos['licencia'] != 'CC0-1.0'
            or datos['fuente'] not in ('musicbrainz', 'wikidata')
            or not isinstance(datos['modulo'], str)
            or not re.fullmatch(r'entidades-(artista|grabacion|obra|edicion)-'
                                r'[a-z0-9][a-z0-9_-]{0,34}', datos['modulo'])
            or not datos['modulo'].startswith('entidades-' + datos['tipo'] + '-')
            or type(datos['version']) is not int or datos['version'] < 1
            or datos['version'] > 2147483647
            or not isinstance(datos['fecha'], str)
            or date.fromisoformat(datos['fecha']).isoformat() != datos['fecha']
            or not isinstance(datos['registros'], list)
            or type(datos['cantidad']) is not int
            or not datos['cantidad'] == len(datos['registros']) > 0):
        raise ValueError('Manifiesto inválido')
    vistos = set()
    for registro in datos['registros']:
        validar_registro(datos['fuente'], datos['tipo'], registro)
        if registro['mbid'] in vistos:
            raise ValueError('Entidad repetida')
        vistos.add(registro['mbid'])


def crear_paquete(fuente: str, tipo: str, modulo: str, version: int,
                  entidades_originales) -> bytes:
    """Proyecta entidades públicas originales sin conservar la respuesta."""
    registros = []
    tamano = 0
    for original in entidades_originales:
        if fuente == 'musicbrainz':
            mbid = original['id']
            identificador = mbid
            datos = entidades.proyectar_musicbrainz(tipo, mbid, original)
        elif fuente == 'wikidata':
            mbid = original['mbid']
            identificador, datos = entidades.proyectar_wikidata(
                tipo, mbid, original['entidad'])
        else:
            raise ValueError('Fuente inválida')
        registro = {'mbid': mbid, 'identificador': identificador, 'datos': datos}
        validar_registro(fuente, tipo, registro)
        tamano += len(_codificar(registro)) + 1
        if tamano > MAX_BYTES:
            raise ValueError('Divide los datos en módulos más pequeños')
        registros.append(registro)
    datos = {'formato': 2, 'fuente': fuente, 'tipo': tipo,
             'licencia': 'CC0-1.0', 'fecha': datetime.now(timezone.utc).date().isoformat(),
             'modulo': f'entidades-{tipo}-{modulo}', 'version': version,
             'cantidad': len(registros), 'registros': registros}
    validar_paquete(datos)
    datos['sha256'] = sha256(_codificar(datos)).hexdigest()
    contenido = _codificar(datos)
    if len(contenido) > MAX_BYTES:
        raise ValueError('Paquete demasiado grande')
    return contenido
