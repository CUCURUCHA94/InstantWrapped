"""Consulta opcional por identificador público con reanudación independiente"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from datetime import datetime, timedelta, timezone
import json
import re
from urllib.parse import urlencode
#--| Terceros
import httpx
from psycopg2.extras import Json, execute_values
#--| Mis imports
from src.backend.catalogo import entidades
from src.backend.catalogo.almacen import _instalar
from src.backend.catalogo.fuentes import validar_id
from src.backend.catalogo.paquetes import (
    crear_paquete, obtener_json, verificar_paquete,
)
from src.backend.conexdb import gestionar_conexion
from src.backend.logs import logger_personalizado
from src.backend.supervision import esperar_reanudacion, obtener_espera

remoto_logger = logger_personalizado('CATALOGO', 'catalogo.log')
_BLOQUEOS = {'musicbrainz': 187946213, 'wikidata': 187946214}


#----| Identificación compartida por las consultas de lectura
def validar_contacto(contacto: str) -> str:
    """Valida la URL pública usada en el agente de usuario."""
    if not isinstance(contacto, str) or not re.fullmatch(
            r'https://[A-Za-z0-9.-]+(?:/[\w./-]*)?', contacto, re.ASCII):
        raise ValueError('Indica una URL HTTPS pública de contacto')
    return contacto


def _agente(contacto: str) -> str:
    return f'InstantWrapped/1.3.0 ({validar_contacto(contacto)})'


def _reservar_turno(conexion, cursor, fuente: str) -> dict | None:
    """Persiste el turno antes de contactar al proveedor, incluso si se interrumpe."""
    cursor.execute('SELECT pg_try_advisory_lock(%s)',
                   (_BLOQUEOS[fuente], ))
    if not cursor.fetchone()[0]:
        return {'estado': 'ocupado'}
    cursor.execute("""
        SELECT t.reanudar_desde FROM catalogo.pausa t
        WHERE t.fuente = %s AND t.reanudar_desde > clock_timestamp()
    """, (fuente, ))
    pausa = cursor.fetchone()
    if pausa:
        return {'estado': 'pausa', 'reanudar_desde': pausa[0]}
    _guardar_espera(cursor, fuente, 1.1)
    conexion.commit()
    return None


def _error_proveedor(cursor, fuente: str, respuesta: httpx.Response) -> dict:
    """Conserva las pausas y comunica únicamente el estado HTTP."""
    codigo = respuesta.status_code
    if codigo in (429, 503):
        plazo = obtener_espera(respuesta.headers.get('Retry-After'))
        hasta = _guardar_espera(cursor, fuente, plazo or 60)
        return {'estado': 'pausa', 'reanudar_desde': hasta}
    if codigo == 404:
        return {'estado': 'no_existe'}
    return {'estado': 'error', 'codigo': codigo, 'reintentar': codigo >= 500}


def pedir_json(fuente: str, url: str, contacto: str) -> dict:
    """Consulta un servicio con turnos persistentes y errores saneados."""
    from urllib.parse import urlsplit
    destino = urlsplit(url)
    permitidos = {'musicbrainz': 'musicbrainz.org',
                  'wikidata': ('query.wikidata.org', 'www.wikidata.org')}
    hosts = permitidos.get(fuente, ())
    if isinstance(hosts, str):
        hosts = (hosts,)
    if (destino.scheme != 'https' or destino.netloc not in hosts
            or destino.fragment):
        raise ValueError('Destino de proveedor no permitido')
    agente = _agente(contacto)
    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            espera = _reservar_turno(conexion, cursor, fuente)
            if espera:
                return espera
            try:
                datos = json.loads(obtener_json(url, agente, 4 * 1024 * 1024))
                if not isinstance(datos, dict):
                    raise ValueError('Respuesta inválida')
                return {'estado': 'ok', 'datos': datos}
            except httpx.HTTPStatusError as error:
                return _error_proveedor(cursor, fuente, error.response)
            except httpx.HTTPError:
                return {'estado': 'error', 'reintentar': True}
            except (ValueError, UnicodeError):
                return {'estado': 'error', 'reintentar': False}


#----| Una entidad por petición, nunca búsquedas derivadas del historial
def _solicitar(fuente: str, identidad: str, contacto: str) -> dict:
    """Limita la consulta a los destinos públicos y comprueba la respuesta."""
    agente = _agente(contacto)
    if fuente == 'musicbrainz':
        url = (f'https://musicbrainz.org/ws/2/recording/{identidad}'
               '?fmt=json&inc=artist-credits+isrcs+releases+work-rels')
    else:
        url = f'https://www.wikidata.org/wiki/Special:EntityData/{identidad}.json'
    respuesta = json.loads(obtener_json(url, agente, 4 * 1024 * 1024))
    if fuente == 'wikidata':
        respuesta = respuesta['entities'][identidad]
    if respuesta['id'] != identidad:
        raise ValueError('El proveedor devolvió otra identidad')
    modulo = 'consulta-' + identidad.lower()
    return verificar_paquete(crear_paquete(fuente, modulo, 1, [respuesta]))


def _obtener_local(cursor, fuente: str, identidad: str) -> dict:
    """Da preferencia al catálogo instalado incluso durante una pausa."""
    cursor.execute("""
        SELECT r.datos, p.modulo, p.version, p.fecha, p.licencia
        FROM catalogo.registro r JOIN catalogo.paquete p USING (id_paquete)
        WHERE p.activo AND p.fuente = %s AND r.identificador = %s
        ORDER BY p.fecha DESC, p.id_paquete DESC LIMIT 1
    """, (fuente, identidad))
    fila = cursor.fetchone()
    if not fila:
        return {}
    return {'estado': 'local', 'fuente': fuente, 'datos': fila[0],
            'modulo': fila[1], 'version': fila[2], 'fecha': fila[3],
            'licencia': fila[4]}


def _guardar_espera(cursor, fuente: str, segundos: float) -> datetime:
    """Conserva el plazo incluso cuando el proceso termina tras la petición."""
    ahora = datetime.now(timezone.utc)
    maximo = datetime.max.replace(tzinfo=timezone.utc)
    try:
        hasta = ahora + timedelta(seconds=max(1.1, segundos))
    except OverflowError:
        hasta = maximo
    cursor.execute("""
        INSERT INTO catalogo.pausa AS t (fuente, reanudar_desde)
        VALUES (%s, %s)
        ON CONFLICT (fuente) DO UPDATE SET
            reanudar_desde = GREATEST(t.reanudar_desde, EXCLUDED.reanudar_desde)
    """, (fuente, hasta))
    return hasta


#----| Exclusión por proveedor y pausas persistentes
def _intentar(fuente: str, identidad: str, contacto: str,
              diferir_invalidacion: bool = False) -> dict:
    """Libera el bloqueo de sesión al cerrar la conexión, incluso ante error."""
    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            local = _obtener_local(cursor, fuente, identidad)
            if local:
                return local
            espera = _reservar_turno(conexion, cursor, fuente)
            if espera:
                return espera
            try:
                paquete = _solicitar(fuente, identidad, contacto)
            except httpx.HTTPStatusError as error:
                return _error_proveedor(cursor, fuente, error.response)
            except httpx.HTTPError:
                return {'estado': 'error', 'reintentar': True}
            except (ValueError, KeyError, TypeError):
                return {'estado': 'error', 'reintentar': False}
            if diferir_invalidacion and fuente == 'musicbrainz':
                cursor.execute("""
                    UPDATE catalogo.trabajo SET parametros =
                        parametros || '{"vinculos_pendientes": true}'::JSONB
                    WHERE tipo = 'grabacion' AND clave = %s
                """, (identidad, ))
                _instalar(cursor, paquete, invalidar=cursor.rowcount == 0)
            else:
                _instalar(cursor, paquete)
            return _obtener_local(cursor, fuente, identidad)


def obtener_entidad(fuente: str, identidad: str, contacto: str,
                    supervisar: bool = False,
                    diferir_invalidacion: bool = False) -> dict:
    """Consulta primero los módulos locales y permite una reanudación."""
    validar_id(fuente, identidad)
    datos = _intentar(fuente, identidad, contacto, diferir_invalidacion)
    if supervisar and datos.get('estado') == 'pausa':
        hasta = datos['reanudar_desde']
        if (hasta - datetime.now(timezone.utc)).total_seconds() <= 900:
            if esperar_reanudacion(hasta, remoto_logger):
                return _intentar(fuente, identidad, contacto, diferir_invalidacion)
            return {'estado': 'interrumpido'}
    return datos


def obtener_ediciones(cursor, mbid: str, desplazamiento: int, contacto: str) -> dict:
    """Guarda cada página confirmada y conserva el desplazamiento de reanudación."""
    respuesta = pedir_json(
        'musicbrainz', entidades.url_ediciones(mbid, desplazamiento), contacto)
    if respuesta['estado'] != 'ok':
        return respuesta
    filas, siguiente, total = entidades.proyectar_pagina(respuesta['datos'], desplazamiento)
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


def obtener_proyeccion(cursor, fuente: str, tipo: str, mbid: str, contacto: str,
                       qid: str | None = None) -> dict:
    """Guarda una proyección validada tras una sola petición de lectura."""
    if entidades.disponible(cursor, fuente, tipo, mbid):
        return {'estado': 'local'}
    if fuente == 'musicbrainz':
        url = entidades.url_musicbrainz(tipo, mbid)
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
        proyeccion = entidades.proyectar_musicbrainz(tipo, mbid, datos)
        identificador = mbid
    else:
        entidad = datos['entities'][qid]
        identificador, proyeccion = entidades.proyectar_wikidata(tipo, mbid, entidad)
        if identificador != qid:
            raise ValueError('Wikidata devolvió otra entidad')
    entidades.validar_registro(fuente, tipo, {
        'mbid': mbid, 'identificador': identificador, 'datos': proyeccion,
    })
    entidades.guardar(cursor, fuente, tipo, mbid, identificador, proyeccion)
    return {'estado': 'local'}


#----| Atributos públicos que no forman parte del catálogo portable
def sincronizar(cursor, artista: int | None) -> None:
    """Deduplica consultas por identidad pública y suma su actividad."""
    cursor.execute("""
        WITH pistas AS (
            SELECT id_cancion, COUNT(*) n FROM analisis.reproduccion
            GROUP BY id_cancion
        ), referencias AS (
            SELECT DISTINCT p.id_cancion, p.n, 'spotify:' || split_part(a.spotify_uri, ':', 3) clave
            FROM pistas p JOIN analisis.artista_cancion ac USING (id_cancion)
            JOIN analisis.dim_artista a USING (id_artista)
            WHERE a.spotify_uri ~ '^spotify:artist:[A-Za-z0-9]{22}$'
              AND (%s::bigint IS NULL OR a.id_artista = %s)
            UNION
            SELECT p.id_cancion, p.n,
                   'nombre:' || a.id_artista::text || ':' || md5(a.nombre)
            FROM pistas p JOIN analisis.artista_cancion ac USING (id_cancion)
            JOIN analisis.dim_artista a USING (id_artista)
            WHERE NULLIF(TRIM(a.nombre), '') IS NOT NULL
              AND (%s::bigint IS NULL OR a.id_artista = %s)
            UNION
            SELECT p.id_cancion, p.n, x.clave FROM pistas p
            JOIN catalogo.vinculo v USING (id_cancion)
            JOIN catalogo.registro r ON r.mbid = v.grabacion
            JOIN catalogo.paquete b USING (id_paquete)
            CROSS JOIN LATERAL (
                SELECT 'recording:' || v.grabacion::text AS clave
                UNION SELECT 'release:' || v.edicion::text
                UNION SELECT 'artist:' || (a->>'mbid')
                      FROM jsonb_array_elements(r.datos->'creditos') a
            ) x
            WHERE v.vigente AND v.estado IN ('manual','probable')
              AND b.activo AND b.fuente='musicbrainz' AND x.clave IS NOT NULL
              AND (%s::bigint IS NULL OR EXISTS (
                  SELECT 1 FROM analisis.artista_cancion ac
                  WHERE ac.id_cancion=p.id_cancion AND ac.id_artista=%s))
        )
        INSERT INTO catalogo.trabajo AS t (tipo,clave,firma,prioridad)
        SELECT 'buscar', clave, clave, SUM(n) FROM referencias GROUP BY clave
        ON CONFLICT (tipo,clave) DO UPDATE SET prioridad=EXCLUDED.prioridad
    """, (artista, artista) * 3)


def _qid(valor: str) -> str:
    codigo = re.sub(r'^https?://www\.wikidata\.org/entity/', '', valor)
    return validar_id('wikidata', codigo)


def _artista(filas: list[dict]) -> dict:
    if not filas:
        return {'estado': 'sin_datos'}
    ids = {_qid(f['item']['value']) for f in filas}
    mbids = {validar_id('musicbrainz', f['mb']['value']) for f in filas if 'mb' in f}
    if len(ids) != 1 or len(mbids) > 1:
        return {'estado': 'ambiguo'}
    datos = {'qid': ids.pop()}
    for campo, destino in [('genre', 'generos'), ('country', 'paises_origen')]:
        datos[destino] = sorted({_qid(f[campo]['value']) for f in filas if campo in f})
    if mbids:
        datos['mbid'] = mbids.pop()
    return {'estado': 'ok', 'atributos': datos}


def por_nombre(cursor, clave: str, contacto: str, literal) -> dict:
    """Solo acepta una identidad exacta y una respuesta completa."""
    cursor.execute("""
        SELECT a.nombre, s.parametros->>'mbid' FROM analisis.dim_artista a
        LEFT JOIN catalogo.trabajo s ON s.tipo='buscar' AND s.estado='ok'
            AND s.clave='spotify:' || split_part(a.spotify_uri, ':', 3)
        WHERE a.id_artista=%s AND md5(a.nombre)=%s
    """, tuple(clave.split(':')[1:]))
    fila = cursor.fetchone()
    if not fila:
        return {'estado': 'sin_datos'}
    nombre, confirmado = fila
    if confirmado:
        return {'estado': 'ok', 'atributos': {'mbid': confirmado}}
    url = 'https://musicbrainz.org/ws/2/artist/?' + urlencode({
        'query': 'artist:' + literal(nombre), 'fmt': 'json', 'limit': 25})
    respuesta = pedir_json('musicbrainz', url, contacto)
    if respuesta['estado'] != 'ok':
        return respuesta
    datos = respuesta['datos']
    artistas = datos['artists']

    def normalizar(texto: str) -> str:
        return ' '.join(texto.casefold().split())

    ids = {validar_id('musicbrainz', a['id']) for a in artistas
           if normalizar(a['name']) == normalizar(nombre)}
    if datos['count'] != len(artistas) or len(ids) > 1:
        return {'estado': 'ambiguo'}
    if not ids:
        return {'estado': 'sin_datos'}
    return {'estado': 'ok', 'atributos': {'mbid': ids.pop(), 'por_nombre': True}}


def consultar(clave: str, contacto: str) -> dict:
    tipo, codigo = clave.split(':', 1)
    if tipo in ('spotify', 'wikigenero'):
        if tipo == 'spotify':
            if not re.fullmatch('[A-Za-z0-9]{22}', codigo):
                raise ValueError('Artista inválido')
            propiedad = 'P1902'
        else:
            validar_id('musicbrainz', codigo)
            propiedad = 'P434'
        consulta_sparql = ('SELECT DISTINCT ?item ?mb ?genre ?country WHERE { '
                           f'?item wdt:{propiedad} "{codigo}" . '
                           'OPTIONAL { ?item wdt:P434 ?mb } OPTIONAL { ?item wdt:P136 ?genre } '
                           'OPTIONAL { ?item wdt:P495 ?country } }')
        url = 'https://query.wikidata.org/sparql?' + urlencode(
            {'query': consulta_sparql, 'format': 'json'})
        respuesta = pedir_json('wikidata', url, contacto)
        if respuesta['estado'] != 'ok':
            return respuesta
        return _artista(respuesta['datos']['results']['bindings'])
    if tipo not in ('artist', 'recording', 'release'):
        raise ValueError('Tipo inválido')
    validar_id('musicbrainz', codigo)
    url = f'https://musicbrainz.org/ws/2/{tipo}/{codigo}?fmt=json&inc=genres'
    respuesta = pedir_json('musicbrainz', url, contacto)
    if respuesta['estado'] != 'ok':
        return respuesta
    datos = respuesta['datos']
    if datos['id'] != codigo:
        raise ValueError('Entidad incorrecta')
    generos = sorted({'mb:' + g['name'].strip().casefold() for g in datos.get('genres', [])
                      if g.get('count', 0) > 0 and g['name'].strip()})
    ficha = {'generos': generos}
    if tipo == 'artist' and re.fullmatch('[A-Z]{2}', datos.get('country') or ''):
        ficha['pais'] = datos['country']
    return {'estado': 'ok' if generos or 'pais' in ficha else 'sin_datos',
            'atributos': ficha}
