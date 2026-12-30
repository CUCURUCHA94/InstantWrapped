"""Lee el historial y describe las canciones del catálogo para los análisis personales."""
from collections import defaultdict
from contextlib import nullcontext
from dataclasses import dataclass
from datetime import date, datetime
import json
from pathlib import Path
import re
from zoneinfo import ZoneInfo

from config.settings import settings
from src.backend.catalogo.fuentes import genero_comun, idioma_comun, validar_id
from src.backend.conexdb import gestionar_conexion
from src.backend.analisis.albumes import (
    ALBUM_FECHA_SQL, ALBUM_NOMBRE_SQL, ALBUM_SPOTIFY_JOIN_SQL, ALBUM_SPOTIFY_SQL,
)


@dataclass
class Escucha:
    """Evento ordenado por su instante real y su identificador."""

    id: int
    instante: datetime
    cancion: int
    ms: int | None
    plataforma: str | None
    salto: bool | None
    inicio: str | None
    fin: str | None
    shuffle: bool | None
    valido: bool = False
    completo: bool | None = None
    bucle: bool = False
    sesion: int = 0
    continua: int = 0
    maraton: int = 0
    pausa_ms: int | None = None
    orden: int = 0
    ms_original: int | None = None
    ms_tramo: int | None = None


#----| Listas de edición aportadas por el propietario
def leer_ediciones(ruta: Path | None) -> dict:
    """Lee un manifiesto CC0 con posiciones y grabaciones explícitas."""
    if ruta is None:
        return {}
    if ruta.stat().st_size > 16 * 1024 * 1024:
        raise ValueError('El manifiesto supera 16 MiB')
    datos = json.loads(ruta.read_text(encoding='utf-8'))
    if (datos.get('formato') != 1 or datos.get('fuente') != 'musicbrainz'
            or datos.get('licencia') != 'CC0-1.0'
            or not isinstance(datos.get('version'), str)
            or not datos['version'].strip()
            or not isinstance(datos.get('ediciones'), list)):
        raise ValueError('Manifiesto de ediciones inválido')
    resultado = {}
    for edicion in datos['ediciones']:
        mbid = validar_id('musicbrainz', edicion['mbid'])
        if (mbid in resultado or not isinstance(edicion.get('titulo'), str)
                or not edicion['titulo'].strip()
                or type(edicion.get('lista_completa')) is not bool
                or edicion.get('tipo') not in ('estandar', 'ampliada', 'desconocido')
                or not isinstance(edicion.get('pistas'), list)):
            raise ValueError('Edición inválida o repetida')
        posiciones = {}
        for pista in edicion['pistas']:
            disco, numero = pista['disco'], pista['numero']
            if (type(disco) is not int or type(numero) is not int
                    or disco < 1 or numero < 1 or (disco, numero) in posiciones):
                raise ValueError('Posición de pista inválida o repetida')
            posiciones[disco, numero] = validar_id('musicbrainz', pista['grabacion'])
        if edicion['lista_completa'] and not posiciones:
            raise ValueError('Una lista completa necesita pistas')
        resultado[mbid] = {**edicion, 'pistas': [posiciones[p] for p in
                            sorted(posiciones)], 'version': datos['version']}
    return resultado


def _leer_eventos(conexion, hasta: date | None, zona: str,
                  zona_origen: str, desde: date | None = None) -> list[Escucha]:
    """Usa el instante importado. Las filas sin origen conservan la zona configurada."""
    consulta = """
        WITH unicos AS (
            SELECT DISTINCT ON (r.hash_evento) r.*
            FROM analisis.v_reproduccion_efectiva r
            WHERE (%s::date IS NULL OR r.ts >= %s::date - INTERVAL '1 day')
              AND (%s::date IS NULL OR r.ts < %s::date + INTERVAL '2 days')
            ORDER BY r.hash_evento, r.ts, r.id_reproduccion
        ), eventos AS (
            SELECT r.id_reproduccion, r.id_cancion, r.ms_played, r.ms_original, r.ms_tramo,
                   ctx.platform,
                   CASE WHEN r.instante_original IS NOT NULL THEN ctx.skipped
                        WHEN ctx.skipped IS TRUE THEN TRUE END AS skipped,
                   ctx.reason_start, ctx.reason_end, ctx.shuffle,
                   COALESCE(r.instante_original, r.ts AT TIME ZONE %s) AS instante
            FROM unicos r
            JOIN analisis.dim_cancion c ON c.id_cancion = r.id_cancion
            LEFT JOIN analisis.dim_contexto ctx ON ctx.id_contexto = r.id_contexto
            WHERE c.uri_original ~ '^spotify:track:[A-Za-z0-9]{22}$'
        )
        SELECT id_reproduccion, instante, id_cancion, ms_played, platform,
               skipped, reason_start, reason_end, shuffle, ms_original, ms_tramo
        FROM eventos
        WHERE (%s::date IS NULL OR instante <
              ((%s::date + 1)::timestamp AT TIME ZONE %s))
          AND (%s::date IS NULL OR instante >=
              (%s::date::timestamp AT TIME ZONE %s))
        ORDER BY instante, id_reproduccion
    """
    eventos = []
    with conexion.cursor(name='personales_eventos') as cursor:
        cursor.itersize = 2000
        cursor.execute(consulta, (desde, desde, hasta, hasta, zona_origen,
                                  hasta, hasta, zona, desde, desde, zona))
        for fila in cursor:
            evento = Escucha(*fila[:9], ms_original=fila[9], ms_tramo=fila[10])
            if (evento.ms_original is not None and evento.ms_original < 30000
                    and (evento.plataforma or '').strip().lower() == 'unknown'):
                continue
            eventos.append(evento)
    return eventos


def _correcciones(ruta: Path) -> dict:
    """Lee únicamente géneros musicales y países por URI de artista."""
    if not ruta.exists():
        return {}
    if ruta.stat().st_size > 1024 * 1024:
        raise ValueError('Archivo de artistas demasiado grande')
    datos = json.loads(ruta.read_text(encoding='utf-8-sig'))
    if not isinstance(datos, dict):
        raise ValueError('Se esperaba un objeto de artistas')
    for uri, ficha in datos.items():
        if (not re.fullmatch(r'(spotify:artist:[A-Za-z0-9]{22}|local:[1-9][0-9]*)', uri)
                or not isinstance(ficha, dict) or set(ficha) - {'pais', 'generos'}):
            raise ValueError('Ficha manual de artista inválida')
        if 'pais' in ficha and not re.fullmatch('[A-Z]{2}', str(ficha['pais'])):
            raise ValueError('País inválido')
        if 'generos' in ficha:
            lista = ficha['generos']
            if not isinstance(lista, list) or not lista:
                raise ValueError('Lista de géneros inválida')
            for codigo in lista:
                validar_id('wikidata', codigo)
    return datos


def leer_catalogo(cursor, ids: list[int]) -> dict:
    """Obtiene identidades locales y evidencia abierta vigente sin fusionar dudas."""
    if not ids:
        return {}
    cursor.execute("""
        SELECT c.id_cancion, c.nombre, c.enriquecida_api,
               c.artista_principal,
               COALESCE((SELECT jsonb_agg(jsonb_build_object(
                   'id', a.id_artista, 'nombre', a.nombre, 'uri', a.spotify_uri,
                   'clave', 'nombre:' || a.id_artista::text || ':' || md5(a.nombre)) ORDER BY a.id_artista)
                   FROM analisis.artista_cancion ac
                   JOIN analisis.dim_artista a USING (id_artista)
                   WHERE ac.id_cancion = c.id_cancion), '[]'::jsonb),
               COALESCE((SELECT jsonb_agg(jsonb_build_object(
                   'id', al.id_album, 'nombre', """ + ALBUM_NOMBRE_SQL + """,
                   'tipo_album', 'album', 'spotify_uri', al.spotify_uri,
                   'total_pistas', COALESCE(ps_album.respuesta #> '{album,total_tracks}',
                                             to_jsonb(al.total_tracks)),
                   'disco', ps_album.respuesta -> 'disc_number',
                   'numero', COALESCE(ps_album.respuesta -> 'track_number',
                                      to_jsonb(c_spotify.numero_pista)),
                   'fecha_lanzamiento', """ + ALBUM_FECHA_SQL + """) ORDER BY al.id_album)
                   FROM analisis.dim_cancion c_spotify
                   """ + ALBUM_SPOTIFY_JOIN_SQL.replace('c.', 'c_spotify.') + """
                   WHERE c_spotify.id_cancion = c.id_cancion AND """ +
                   ALBUM_SPOTIFY_SQL.replace('c.', 'c_spotify.') + """),
                   '[]'::jsonb)
        FROM analisis.dim_cancion c WHERE c.id_cancion = ANY(%s::bigint[])
    """, (ids, ))
    canciones = {i: {'nombre': nombre, 'enriquecida_api': enriquecida,
                     'artista_principal': principal,
                     'artistas_locales': artistas,
                     'albumes_locales': albumes, 'grabacion': None,
                     'edicion': None, 'estado': None, 'datos': {}, 'entidades': {}}
                 for i, nombre, enriquecida, principal, artistas, albumes in cursor.fetchall()}
    cursor.execute("""
        SELECT to_regclass('catalogo.vinculo'), to_regclass('catalogo.registro'),
               to_regclass('catalogo.entidad'), to_regclass('catalogo.paquete')
    """)
    tablas = cursor.fetchone()
    if not all(tablas):
        return canciones
    cursor.execute("""
        SELECT id_cancion, grabacion::text, edicion::text, estado
        FROM catalogo.vinculo
        WHERE vigente AND estado IN ('manual', 'probable')
          AND id_cancion = ANY(%s::bigint[])
    """, (ids, ))
    for ident, grabacion, edicion, estado in cursor.fetchall():
        canciones[ident].update(grabacion=grabacion, edicion=edicion, estado=estado)
    manuales = _correcciones(settings.DATA_DIR / 'artistas-locales.json')
    for ficha in canciones.values():
        for artista in ficha['artistas_locales']:
            artista['manual'] = manuales.get(artista.get('uri'), manuales.get(
                'local:' + str(artista['id']), {}))
    cursor.execute("SELECT to_regclass('catalogo.trabajo')")
    if cursor.fetchone()[0]:
        cursor.execute("""
            SELECT clave, parametros FROM catalogo.trabajo
            WHERE tipo='buscar' AND estado='ok' AND strpos(clave, ':') > 0
        """)
        extras = dict(cursor.fetchall())
        for ficha in canciones.values():
            ficha['atributos'] = extras
    mbids = sorted({c['grabacion'] for c in canciones.values() if c['grabacion']})
    if not mbids:
        return canciones
    cursor.execute("""
        SELECT DISTINCT r.mbid::text, r.datos
        FROM catalogo.registro r JOIN catalogo.paquete p USING (id_paquete)
        WHERE p.activo AND p.fuente = 'musicbrainz' AND r.mbid = ANY(%s::uuid[])
    """, (mbids, ))
    fichas = {}
    for mbid, datos in cursor.fetchall():
        if mbid in fichas and fichas[mbid] != datos:
            fichas[mbid] = None
        elif mbid not in fichas:
            fichas[mbid] = datos
    relacionados = set(mbids)
    for c in canciones.values():
        c['datos'] = fichas.get(c['grabacion']) or {}
        if c['edicion']:
            relacionados.add(c['edicion'])
        for campo in ('creditos', 'obras'):
            relacionados.update(x['mbid'] for x in c['datos'].get(campo, []))
    cursor.execute("""
        SELECT fuente, tipo, mbid::text, datos
        FROM catalogo.entidad WHERE vigente AND mbid = ANY(%s::uuid[])
        ORDER BY fuente, tipo, mbid, modulo
    """, (sorted(relacionados), ))
    entidades = {}
    for fuente, tipo, mbid, datos in cursor.fetchall():
        clave = (fuente, tipo, mbid)
        if clave in entidades and entidades[clave] != datos:
            entidades[clave] = None
        elif clave not in entidades:
            entidades[clave] = datos
    por_mbid = {}
    for (fuente, tipo, mbid), datos in entidades.items():
        if datos:
            por_mbid.setdefault(mbid, {})[fuente, tipo, mbid] = datos
    for c in canciones.values():
        relacionados = {c['grabacion'], c['edicion']}
        for campo in ('creditos', 'obras'):
            relacionados.update(x['mbid'] for x in c['datos'].get(campo, []))
        c['entidades'] = {k: v for mbid in relacionados
                          for k, v in por_mbid.get(mbid, {}).items()}
    return canciones


#----| Lectura única para los bloques personales
def obtener_datos_personales(hasta: date | None, zona: str = settings.ZONA_HORARIA,
                              zona_origen: str = settings.ZONA_ORIGEN,
                              desde: date | None = None, *, conexion=None) -> tuple[list, dict]:
    """Lee el historial privado hasta el día indicado y sus metadatos locales."""
    ZoneInfo(zona)
    ZoneInfo(zona_origen)
    contexto = nullcontext(conexion) if conexion is not None else gestionar_conexion(lectura_repetible=True)
    with contexto as conexion:
        eventos = _leer_eventos(conexion, hasta, zona, zona_origen, desde)
        with conexion.cursor() as cursor:
            canciones = leer_catalogo(cursor, sorted({e.cancion for e in eventos}))
    return eventos, canciones


def _entidad(cancion: dict, fuente: str, tipo: str, mbid: str | None) -> dict:
    """Devuelve solo la evidencia vigente sin resolver por nombre."""
    return cancion['entidades'].get((fuente, tipo, mbid), {})


def _artistas(cancion: dict) -> list[dict]:
    """Da crédito a cada participante; el orden no acredita su función."""
    creditos = cancion['datos'].get('creditos') or []
    if creditos:
        artistas = {}
        for i, a in enumerate(creditos):
            union = creditos[i - 1].get('union', '') if i else ''
            invitado = re.search(r'\b(feat\.?|ft\.?|featuring)\b', union, re.I)
            rol = ('invitado_indicado' if invitado else 'primer_credito'
                   if i == 0 else 'desconocido')
            artistas.setdefault(a['mbid'], {'id': 'mb:' + a['mbid'],
                'nombre': a['nombre'], 'rol': rol, 'mbid': a['mbid']})
        return list(artistas.values())
    nombre = (cancion.get('artista_principal') or '').strip()
    principal = nombre.casefold()
    if principal and not cancion['artistas_locales']:
        return [{'id': 'nombre:' + principal, 'nombre': nombre,
                 'rol': 'principal_local', 'mbid': None}]
    return [{'id': f"local:{a['id']}", 'nombre': a['nombre'],
             'rol': 'principal_local' if principal and
                    a['nombre'].strip().casefold() == principal else 'desconocido',
             'mbid': None}
            for a in cancion['artistas_locales']]


def _album(cancion: dict) -> dict | None:
    """Cuenta solo álbumes identificados por Spotify sin enlaces ambiguos."""
    if not cancion.get('enriquecida_api'):
        return None
    locales = [a for a in cancion['albumes_locales'] if a.get('spotify_uri')]
    if len(locales) != 1:
        return None
    album = locales[0]
    if (album.get('tipo_album') or '').strip().lower() != 'album':
        return None
    edicion = cancion['edicion']
    datos = _entidad(cancion, 'musicbrainz', 'edicion', edicion)
    referencia = next((e for e in cancion['datos'].get('ediciones', [])
                       if e['mbid'] == edicion), {})
    titulo = datos.get('titulo') or referencia.get('titulo')
    coincide = titulo and titulo.strip().casefold() == album['nombre'].strip().casefold()
    return {'id': album['spotify_uri'], 'nombre': album['nombre'],
            'edicion': edicion if coincide else None,
            'fecha_edicion': album.get('fecha_lanzamiento'), 'tipo_album': 'album',
            'fuente_tipo_album': 'spotify', 'total_pistas': album.get('total_pistas'),
            'disco': album.get('disco'), 'numero': album.get('numero')}


def _lista_spotify(pistas: list) -> dict | None:
    """Certifica la edición solo si se conocen todas sus posiciones, sin huecos."""
    posiciones = {}
    total = pistas[0][0].get('total_pistas')
    for album, clave in pistas:
        disco, numero = album.get('disco'), album.get('numero')
        if (any(type(n) is not int or n < 1 for n in (album.get('total_pistas'), disco, numero))
                or album['total_pistas'] != total
                or posiciones.setdefault((disco, numero), clave) != clave):
            return None
    if len(posiciones) != total:
        return None
    anterior, ultima = 0, 0
    lista = []
    for disco, numero in sorted(posiciones):
        if (disco, numero) not in ((anterior, ultima + 1), (anterior + 1, 1)):
            return None
        lista.append(posiciones[disco, numero])
        anterior, ultima = disco, numero
    return {'version': 'spotify', 'tipo': 'desconocido', 'lista_completa': True,
            'pistas': lista}


def listas_albumes(descripciones: dict, ediciones: dict) -> dict:
    """Resuelve una lista por URI sin mezclar ediciones ni inferir el total escuchado."""
    grupos = defaultdict(list)
    for ficha in descripciones.values():
        if album := ficha.get('album'):
            grupos[album['id']].append((album, ficha['cancion']['id']))
    listas = {}
    for uri, pistas in grupos.items():
        manuales = {a.get('edicion') for a, _ in pistas if a.get('edicion') in ediciones}
        if manuales:
            if len(manuales) != 1:
                continue
            mbid = manuales.pop()
            datos = ediciones[mbid]
            lista = {**datos, 'edicion': mbid, 'pistas': ['mb:' + p for p in datos['pistas']]}
        else:
            lista = _lista_spotify(pistas)
        if lista:
            ids = lista['pistas']
            lista['verificable'] = bool(lista['lista_completa'] and ids and len(set(ids)) == len(ids))
            listas[uri] = lista
    return listas


def pertenece_a_lista(album: dict, lista: dict) -> bool:
    """La URI ya coincide. Un manifiesto exige además el vínculo a su edición."""
    return 'edicion' not in lista or lista['edicion'] == album.get('edicion')


def _atributos_artista(cancion, artista):
    extras = cancion.get('atributos', {})
    mbid = artista['mbid']
    wiki = _entidad(cancion, 'wikidata', 'artista', mbid)
    mb = _entidad(cancion, 'musicbrainz', 'artista', mbid)
    manual = {}
    for local in cancion.get('artistas_locales', []):
        uri = local.get('uri') or ''
        ficha = extras.get(uri.replace('spotify:artist:', 'spotify:'), {})
        if (mbid and ficha.get('mbid') == mbid) or (
                not mbid and artista['id'] == 'local:' + str(local['id'])):
            manual = local.get('manual', {})
            wiki = {**ficha, **wiki}
            mbid = mbid or ficha.get('mbid')
            if not mbid and not ficha:
                candidato = extras.get(local.get('clave'), {})
                if candidato.get('por_nombre'):
                    mbid = candidato.get('mbid')
                    if mbid:
                        wiki = extras.get('wikigenero:' + mbid, {})
                        manual = {**manual, '_por_nombre': True}
            break
    if mbid:
        mb = {**extras.get('artist:' + mbid, {}), **mb}
    return wiki, mb, manual


def _valores(cancion: dict, campo: str, artistas: list[dict]) -> tuple[list[str], str]:
    """Conserva el nivel de evidencia de los atributos múltiples."""
    extras = cancion.get('atributos', {})
    for tipo, prefijo in [('grabacion', 'recording:'), ('edicion', 'release:')]:
        mbid = cancion[tipo]
        if not mbid:
            continue
        wiki = _entidad(cancion, 'wikidata', tipo, mbid)
        if wiki.get(campo):
            return sorted(set(wiki[campo])), tipo + ':wikidata'
        valores = extras.get(prefijo + mbid, {}).get(campo)
        if valores:
            return sorted(set(valores)), tipo + ':musicbrainz'
    evidencias = [_atributos_artista(cancion, artista) for artista in artistas]
    valores, fuentes = set(), set()
    for wiki, mb, manual in evidencias:
        for fuente, datos in [('manual', manual), ('wikidata', wiki), ('musicbrainz', mb)]:
            if datos.get(campo):
                valores.update(datos[campo])
                fuentes.add(fuente + (':nombre' if manual.get('_por_nombre')
                                      and fuente != 'manual' else ''))
                break
    origen = 'artista:' + '+'.join(sorted(fuentes)) if fuentes else 'desconocido'
    return sorted(valores), origen


# Equivalencias de país. Los identificadores sin correspondencia conservan su fuente.
_PAISES_ISO = {
    'Q16': 'CA', 'Q17': 'JP', 'Q27': 'IE', 'Q29': 'ES', 'Q30': 'US',
    'Q31': 'BE', 'Q38': 'IT', 'Q39': 'CH', 'Q45': 'PT', 'Q55': 'NL',
    'Q96': 'MX', 'Q142': 'FR', 'Q145': 'GB', 'Q155': 'BR', 'Q183': 'DE',
    'Q241': 'CU', 'Q408': 'AU', 'Q414': 'AR', 'Q717': 'VE', 'Q739': 'CO', 'Q884': 'KR',
}


def origen_comun(valor: str) -> str:
    """Agrupa un país aunque los artistas usen fuentes distintas."""
    fuente, _, codigo = valor.partition(':')
    if fuente == 'musicbrainz' and re.fullmatch('[A-Z]{2}', codigo):
        return 'iso:' + codigo
    if fuente == 'wikidata' and codigo in _PAISES_ISO:
        return 'iso:' + _PAISES_ISO[codigo]
    return valor


def describir(cancion: dict, id_cancion: int) -> dict:
    """Reúne identidades y atributos sin equiparar obras, ediciones y pistas."""
    artistas = _artistas(cancion)
    album = _album(cancion)
    generos, origen_genero = _valores(cancion, 'generos', artistas)
    generos = sorted({genero_comun(g) for g in generos})
    paises, origen_pais, areas = set(), set(), set()
    origenes_artistas = defaultdict(set)
    for artista in artistas:
        wiki, mb, manual = _atributos_artista(cancion, artista)
        sufijo = ':nombre' if manual.get('_por_nombre') else ''
        if manual.get('pais'):
            origenes = ['iso:' + manual['pais']]
            origen_pais.add('artista:manual')
        elif wiki.get('paises_origen'):
            origenes = ['wikidata:' + p for p in wiki['paises_origen']]
            origen_pais.add('artista:wikidata' + sufijo)
        elif mb.get('pais'):
            origenes = ['musicbrainz:' + mb['pais']]
            origen_pais.add('artista:musicbrainz' + sufijo)
        else:
            origenes = []
        for origen in origenes:
            paises.add(origen)
            origenes_artistas[origen].add(artista['id'])
        if mb.get('begin_area'):
            areas.add('musicbrainz:' + mb['begin_area']['mbid'])
    idiomas = set()
    for obra in cancion['datos'].get('obras', []):
        mb = _entidad(cancion, 'musicbrainz', 'obra', obra['mbid'])
        wiki = _entidad(cancion, 'wikidata', 'obra', obra['mbid'])
        idiomas.update('musicbrainz:' + i for i in mb.get('idiomas', []))
        idiomas.update(idioma_comun(i) for i in wiki.get('idiomas', []))
    fecha = cancion['datos'].get('primera_publicacion', '')
    anio = int(fecha[:4]) if isinstance(fecha, str) and re.match(
        r'^[0-9]{4}', fecha) else None
    clave = ('mb:' + cancion['grabacion'] if cancion['grabacion']
             else f'local:{id_cancion}')
    return {'cancion': {'id': clave, 'nombre': cancion['nombre'],
                        'duracion_ms': cancion['datos'].get('duracion_ms'),
                        'primera_publicacion': fecha or None},
            'artistas': artistas, 'album': album, 'generos': generos,
            'origen_genero': origen_genero, 'paises': sorted(paises),
            'origenes_artistas': dict(origenes_artistas),
            'origen_pais': sorted(origen_pais), 'areas_inicio': sorted(areas),
            'idiomas_obra': sorted(idiomas), 'anio_primera_publicacion': anio,
            'estado_vinculo': cancion['estado'] or 'local'}


def describir_canciones(canciones: dict) -> dict:
    """Prepara una sola descripción por pista local."""
    return {i: describir(c, i) for i, c in canciones.items()}


def incorporar_primeras_escuchas(eventos: list, descripciones: dict, zona) -> None:
    """Añade la primera escucha válida observada hasta el corte."""
    primeras = {}

    def objetos(d: dict):
        """Itera las entidades incluidas en una descripción.

        Args:
            d: Descripción de una pista, con sus créditos y álbum.

        Returns:
            Pares de tipo de entidad y sus datos.
        """
        yield 'cancion', d['cancion']
        for artista in d['artistas']:
            yield 'artista', artista
        if d['album']:
            yield 'album', d['album']

    for e in eventos:
        if not e.valido:
            continue
        d = descripciones[e.cancion]
        dia = e.instante.astimezone(zona).date()
        for tipo, obj in objetos(d):
            primeras.setdefault((tipo, obj['id']), dia)
    for d in descripciones.values():
        for tipo, obj in objetos(d):
            obj['primera_escucha_personal'] = primeras.get((tipo, obj['id']))
