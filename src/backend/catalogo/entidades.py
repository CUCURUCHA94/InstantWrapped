"""Proyecta y conserva evidencias abiertas de entidades musicales relacionadas"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from urllib.parse import urlencode
#--| Terceros
from psycopg2.extras import Json, execute_values
#--| Mis imports
from src.backend.catalogo.fuentes import (
    _credito, _edicion, _fecha_wiki, _lista, _texto, _validar_fecha, _valores_wiki,
    validar_id,
)
from src.backend.catalogo.remoto import pedir_json

_TIPOS = {'artista': ('artist', 434), 'grabacion': ('recording', 4404),
          'obra': ('work', 435), 'edicion': ('release', 5813)}
_CAMPOS_WIKI = {'tipos': 'P31', 'generos': 'P136', 'idiomas': 'P407',
                'compositores': 'P86', 'interpretes': 'P175',
                'discograficas': 'P264', 'paises_origen': 'P495'}
_FECHAS_WIKI = {'publicacion': 'P577', 'nacimiento': 'P569',
                'fundacion': 'P571', 'fallecimiento': 'P570'}


#----| Identidades y proyecciones públicas
def propiedad(tipo: str) -> int:
    """Devuelve la propiedad de Wikidata correspondiente al tipo."""
    if tipo not in _TIPOS:
        raise ValueError('Tipo de entidad inválido')
    return _TIPOS[tipo][1]


def url_musicbrainz(tipo: str, mbid: str) -> str:
    """Construye una consulta de lectura para una entidad relacionada."""
    propiedad(tipo)
    validar_id('musicbrainz', mbid)
    recursos = {'artista': 'aliases+artist-rels', 'obra': 'aliases+artist-rels+work-rels',
                'edicion': 'artist-credits+labels+release-groups+media'}
    if tipo not in recursos:
        raise ValueError('La grabación usa el catálogo principal')
    recurso = _TIPOS[tipo][0]
    return (f'https://musicbrainz.org/ws/2/{recurso}/{mbid}?' +
            urlencode({'fmt': 'json', 'inc': recursos[tipo]}))


def url_wikidata(tipo: str, mbid: str) -> str:
    """Busca la identidad explícita de MusicBrainz en Wikidata."""
    validar_id('musicbrainz', mbid)
    consulta = (f'SELECT DISTINCT ?item WHERE {{ ?item wdt:P{propiedad(tipo)} '
                f'"{mbid}" . }} LIMIT 2')
    return 'https://query.wikidata.org/sparql?' + urlencode(
        {'query': consulta, 'format': 'json'})


def url_ediciones(mbid: str, desplazamiento: int) -> str:
    """Construye una página de ediciones de una grabación."""
    validar_id('musicbrainz', mbid)
    if type(desplazamiento) is not int or desplazamiento < 0:
        raise ValueError('Desplazamiento inválido')
    return 'https://musicbrainz.org/ws/2/release?' + urlencode({
        'recording': mbid, 'fmt': 'json', 'limit': 100, 'offset': desplazamiento})


def proyectar_pagina(datos: dict, desplazamiento: int) -> tuple[list, int, int]:
    """Avanza según el número real de resultados devueltos."""
    filas = datos['releases']
    total = datos['release-count']
    if (not isinstance(filas, list) or type(total) is not int or total < 0
            or datos.get('release-offset', desplazamiento) != desplazamiento
            or (not filas and desplazamiento < total)):
        raise ValueError('Página de ediciones incompleta')
    ediciones = [_edicion(fila) for fila in filas]
    for edicion in ediciones:
        if 'fecha' in edicion:
            _validar_fecha(edicion['fecha'])
    siguiente = desplazamiento + len(filas)
    return ediciones, siguiente, total


def obtener_ediciones(cursor, mbid: str, desplazamiento: int, contacto: str) -> dict:
    """Guarda cada página confirmada y conserva el desplazamiento de reanudación."""
    respuesta = pedir_json('musicbrainz', url_ediciones(mbid, desplazamiento),
                          contacto)
    if respuesta['estado'] != 'ok':
        return respuesta
    filas, siguiente, total = proyectar_pagina(respuesta['datos'], desplazamiento)
    if desplazamiento == 0:
        cursor.execute("""
            UPDATE catalogo.edicion_grabacion SET vigente = FALSE
            WHERE grabacion = %s::UUID AND vigente
        """, (mbid, ))
    if filas:
        execute_values(cursor, """
            INSERT INTO catalogo.edicion_grabacion (grabacion, edicion, datos)
            VALUES %s
            ON CONFLICT (grabacion, edicion) DO UPDATE SET
                datos = EXCLUDED.datos, fecha = CURRENT_TIMESTAMP, vigente = TRUE
        """, [(mbid, e['mbid'], Json(e))
              for e in {f['mbid']: f for f in filas}.values()], page_size=100)
    if siguiente < total:
        return {'estado': 'continuar', 'offset': siguiente}
    cursor.execute("""
        UPDATE catalogo.trabajo SET parametros =
            parametros || '{"vinculos_pendientes": true}'::JSONB
        WHERE tipo = 'ediciones' AND clave = %s
    """, (mbid, ))
    if cursor.rowcount == 0:
        cursor.execute("""
            UPDATE catalogo.vinculo SET vigente = FALSE
            WHERE vigente AND (grabacion = %s::UUID OR
                (cardinality(candidatos) = 1 AND candidatos[1] = %s::UUID))
        """, (mbid, mbid))
    return {'estado': 'ok'}


def _area(datos: dict) -> dict:
    """Conserva el identificador y nombre de un área."""
    return {'mbid': validar_id('musicbrainz', datos['id']),
            'nombre': _texto(datos['name'])}


def _texto_opcional(salida: dict, datos: dict, campos: dict) -> None:
    for origen, destino in campos.items():
        valor = datos.get(origen)
        if isinstance(valor, str) and valor.strip():
            salida[destino] = _texto(valor)


def _relaciones(datos: dict) -> list:
    """Excluye URL y conserva relaciones con entidades identificables."""
    resultado = []
    for relacion in _lista(datos, 'relations'):
        tipo = relacion.get('target-type')
        if tipo not in ('artist', 'work', 'recording', 'release', 'label'):
            continue
        destino = relacion.get(tipo)
        if not isinstance(destino, dict):
            continue
        entidad = {'tipo': tipo, 'mbid': validar_id('musicbrainz', destino['id'])}
        nombre = destino.get('name') or destino.get('title')
        if nombre:
            entidad['nombre'] = _texto(nombre)
        _texto_opcional(entidad, relacion, {'type': 'relacion', 'direction': 'direccion'})
        atributos = [_texto(a) for a in _lista(relacion, 'attributes')]
        if atributos:
            entidad['atributos'] = atributos
        fechas = {}
        for campo in ('begin', 'end'):
            if relacion.get(campo):
                _validar_fecha(relacion[campo])
                fechas[campo] = relacion[campo]
        if fechas:
            entidad['fechas'] = fechas
        resultado.append(entidad)
    return resultado


def proyectar_musicbrainz(tipo: str, mbid: str, datos: dict) -> dict:
    """Selecciona campos del núcleo CC0 sin guardar respuestas completas."""
    validar_id('musicbrainz', mbid)
    if tipo not in ('artista', 'obra', 'edicion') or datos.get('id') != mbid:
        raise ValueError('Identidad MusicBrainz incorrecta')
    nombre = 'nombre' if tipo == 'artista' else 'titulo'
    salida = {'mbid': mbid, nombre: _texto(datos[
        'name' if tipo == 'artista' else 'title'])}
    _texto_opcional(salida, datos, {'disambiguation': 'desambiguacion',
        'type': 'tipo', 'country': 'pais', 'status': 'estado',
        'language': 'idioma', 'script': 'escritura', 'barcode': 'codigo_barras'})
    if tipo == 'artista':
        _texto_opcional(salida, datos, {'sort-name': 'nombre_orden', 'gender': 'genero'})
        for origen in ('area', 'begin-area', 'end-area'):
            if datos.get(origen):
                salida[origen.replace('-', '_')] = _area(datos[origen])
        vida = datos.get('life-span') or {}
        fechas = {}
        for campo in ('begin', 'end'):
            if vida.get(campo):
                _validar_fecha(vida[campo])
                fechas[campo] = vida[campo]
        if fechas:
            salida['vida'] = fechas
        if type(vida.get('ended')) is bool:
            salida['vida_terminada'] = vida['ended']
        alias = [_texto(a['name']) for a in _lista(datos, 'aliases') if a.get('name')]
        if alias:
            salida['alias'] = sorted(set(alias))
    if tipo == 'obra':
        codigos = [_texto(c) for c in _lista(datos, 'iswcs')]
        if codigos:
            salida['iswc'] = codigos
        idiomas = [_texto(c) for c in _lista(datos, 'languages')]
        if idiomas:
            salida['idiomas'] = idiomas
        atributos = []
        for fila in _lista(datos, 'attributes'):
            atributo = {}
            _texto_opcional(atributo, fila, {'type': 'tipo', 'value': 'valor'})
            if atributo:
                atributos.append(atributo)
        if atributos:
            salida['atributos'] = atributos
    if tipo == 'edicion':
        if datos.get('date'):
            _validar_fecha(datos['date'])
            salida['fecha_publicacion'] = datos['date']
        representacion = datos.get('text-representation') or {}
        _texto_opcional(salida, representacion,
                        {'language': 'idioma', 'script': 'escritura'})
        creditos = [_credito(c) for c in _lista(datos, 'artist-credit')]
        if creditos:
            salida['creditos'] = creditos
        grupo = datos.get('release-group')
        if grupo:
            salida['grupo'] = {'mbid': validar_id('musicbrainz', grupo['id']),
                              'titulo': _texto(grupo['title'])}
            _texto_opcional(salida['grupo'], grupo, {'primary-type': 'tipo'})
        sellos = []
        for fila in _lista(datos, 'label-info'):
            sello = {}
            if fila.get('label'):
                sello = _area(fila['label'])
            _texto_opcional(sello, fila, {'catalog-number': 'numero_catalogo'})
            if sello:
                sellos.append(sello)
        if sellos:
            salida['sellos'] = sellos
        medios = []
        for medio in _lista(datos, 'media'):
            detalle = {}
            _texto_opcional(detalle, medio, {'format': 'formato', 'title': 'titulo'})
            cantidad = medio.get('track-count')
            if type(cantidad) is int and cantidad >= 0:
                detalle['pistas'] = cantidad
            if detalle:
                medios.append(detalle)
        if medios:
            salida['medios'] = medios
    relaciones = _relaciones(datos)
    if relaciones:
        salida['relaciones'] = relaciones
    return salida


def proyectar_wikidata(tipo: str, mbid: str, datos: dict) -> tuple[str, dict]:
    """Acepta únicamente una correspondencia explícita con el MBID solicitado."""
    validar_id('musicbrainz', mbid)
    qid = validar_id('wikidata', datos['id'])
    claims = datos['claims']
    ids = {validar_id('musicbrainz', v)
           for v in _valores_wiki(claims, f'P{propiedad(tipo)}')}
    if ids != {mbid}:
        raise ValueError('Correspondencia de Wikidata ambigua o incorrecta')
    salida = {'qid': qid, 'mbid': mbid}
    for campo, coleccion in [('etiqueta', 'labels'), ('descripcion', 'descriptions')]:
        valores = datos.get(coleccion) or {}
        idiomas = [i for i in ('es', 'en') if i in valores]
        idiomas.extend(i for i in sorted(valores) if i not in idiomas)
        if idiomas:
            idioma = idiomas[0]
            salida[campo] = {'texto': _texto(valores[idioma]['value']),
                             'idioma': _texto(idioma)}
    for campo, p in _CAMPOS_WIKI.items():
        valores = _valores_wiki(claims, p)
        if valores:
            salida[campo] = sorted({validar_id('wikidata', v['id']) for v in valores})
    for campo, p in _FECHAS_WIKI.items():
        valores = _valores_wiki(claims, p)
        if valores:
            salida[campo] = [_fecha_wiki(v) for v in valores]
    return qid, salida


#----| Versiones de evidencia y consultas de proveedor
def disponible(cursor, fuente: str, tipo: str, mbid: str) -> bool:
    """Comprueba una evidencia instalada sin solicitar la red."""
    cursor.execute("""
        SELECT 1 FROM catalogo.entidad
        WHERE fuente = %s AND tipo = %s AND mbid = %s::UUID AND vigente
    """, (fuente, tipo, mbid))
    return cursor.fetchone() is not None


def qids_artista_local(cursor, mbid: str) -> list[str]:
    """Reutiliza identificadores de los módulos Wikidata anteriores."""
    cursor.execute("""
        SELECT DISTINCT r.identificador FROM catalogo.registro r
        JOIN catalogo.paquete p USING (id_paquete)
        WHERE p.activo AND p.fuente = 'wikidata' AND r.mbid = %s::UUID
        ORDER BY r.identificador
    """, (mbid, ))
    return [fila[0] for fila in cursor.fetchall()]


def guardar(cursor, fuente: str, tipo: str, mbid: str,
            identificador: str, datos: dict) -> None:
    """Conserva las versiones anteriores de la evidencia."""
    cursor.execute("""
        SELECT version, datos FROM catalogo.entidad
        WHERE fuente = %s AND tipo = %s AND mbid = %s::UUID
          AND modulo = 'consulta' AND vigente
        FOR UPDATE
    """, (fuente, tipo, mbid))
    anterior = cursor.fetchone()
    if anterior and anterior[1] == datos:
        return
    version = anterior[0] + 1 if anterior else 1
    if anterior:
        cursor.execute("""
            UPDATE catalogo.entidad SET vigente = FALSE
            WHERE fuente = %s AND tipo = %s AND mbid = %s::UUID
              AND modulo = 'consulta' AND vigente
        """, (fuente, tipo, mbid))
    cursor.execute("""
        INSERT INTO catalogo.entidad
            (fuente, tipo, mbid, modulo, version, identificador, datos, licencia)
        VALUES (%s, %s, %s::UUID, 'consulta', %s, %s, %s, 'CC0-1.0')
    """, (fuente, tipo, mbid, version, identificador, Json(datos)))


def obtener(cursor, fuente: str, tipo: str, mbid: str, contacto: str,
            qid: str | None = None) -> dict:
    """Guarda una proyección validada tras una sola petición de lectura."""
    if disponible(cursor, fuente, tipo, mbid):
        return {'estado': 'local'}
    if fuente == 'musicbrainz':
        url = url_musicbrainz(tipo, mbid)
    elif fuente == 'wikidata':
        validar_id('wikidata', qid)
        url = f'https://www.wikidata.org/wiki/Special:EntityData/{qid}.json'
    else:
        raise ValueError('Proveedor inválido')
    respuesta = pedir_json(fuente, url, contacto)
    if respuesta['estado'] != 'ok':
        return respuesta
    datos = respuesta['datos']
    if fuente == 'musicbrainz':
        proyeccion = proyectar_musicbrainz(tipo, mbid, datos)
        identificador = mbid
    else:
        entidad = datos['entities'][qid]
        identificador, proyeccion = proyectar_wikidata(tipo, mbid, entidad)
        if identificador != qid:
            raise ValueError('Wikidata devolvió otra entidad')
    from src.backend.catalogo.paquetes_entidades import validar_registro
    validar_registro(fuente, tipo, {'mbid': mbid, 'identificador': identificador,
                                   'datos': proyeccion})
    guardar(cursor, fuente, tipo, mbid, identificador, proyeccion)
    return {'estado': 'local'}
