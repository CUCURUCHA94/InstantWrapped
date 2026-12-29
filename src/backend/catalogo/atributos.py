"""Atributos locales de artistas y géneros, fuera de los paquetes portátiles."""
import re
from urllib.parse import urlencode

from src.backend.catalogo.fuentes import validar_id
from src.backend.catalogo.remoto import pedir_json


def sincronizar(cursor, artista):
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


def _qid(valor):
    codigo = re.sub(r'^https?://www\.wikidata\.org/entity/', '', valor)
    return validar_id('wikidata', codigo)


def _artista(filas):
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


def por_nombre(cursor, clave, contacto, literal):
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

    def normalizar(texto):
        return ' '.join(texto.casefold().split())

    ids = {validar_id('musicbrainz', a['id']) for a in artistas
           if normalizar(a['name']) == normalizar(nombre)}
    if datos['count'] != len(artistas) or len(ids) > 1:
        return {'estado': 'ambiguo'}
    if not ids:
        return {'estado': 'sin_datos'}
    return {'estado': 'ok', 'atributos': {'mbid': ids.pop(), 'por_nombre': True}}


def consultar(clave, contacto):
    tipo, codigo = clave.split(':', 1)
    if tipo in ('spotify', 'wikigenero'):
        if tipo == 'spotify':
            if not re.fullmatch('[A-Za-z0-9]{22}', codigo):
                raise ValueError('Artista inválido')
            propiedad = 'P1902'
        else:
            validar_id('musicbrainz', codigo)
            propiedad = 'P434'
        consulta = ('SELECT DISTINCT ?item ?mb ?genre ?country WHERE { '
                    f'?item wdt:{propiedad} "{codigo}" . '
                    'OPTIONAL { ?item wdt:P434 ?mb } OPTIONAL { ?item wdt:P136 ?genre } '
                    'OPTIONAL { ?item wdt:P495 ?country } }')
        url = 'https://query.wikidata.org/sparql?' + urlencode(
            {'query': consulta, 'format': 'json'})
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
