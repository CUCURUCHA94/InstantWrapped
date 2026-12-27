"""Lee una instantánea privada para los análisis personales"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
from dataclasses import dataclass
from datetime import date, datetime
import json
from pathlib import Path
from zoneinfo import ZoneInfo

from config.settings import settings
from src.backend.catalogo.fuentes import validar_id
from src.backend.conexdb import gestionar_conexion
from src.backend.analisis.album_spotify import (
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
    """Recupera el instante original cuando está disponible en raw."""
    consulta = """
        WITH unicos AS (
            SELECT DISTINCT ON (r.hash_evento) r.*
            FROM analisis.reproduccion r
            WHERE (%s::date IS NULL OR r.ts >= %s::date - INTERVAL '1 day')
              AND (%s::date IS NULL OR r.ts < %s::date + INTERVAL '2 days')
            ORDER BY r.hash_evento, r.ts, r.id_reproduccion
        ), eventos AS (
            SELECT r.id_reproduccion, r.id_cancion, r.ms_played,
                   CASE WHEN raw.id_raw IS NOT NULL THEN raw.platform
                        ELSE ctx.platform END AS platform,
                   CASE WHEN raw.id_raw IS NOT NULL THEN raw.skipped
                        WHEN ctx.skipped IS TRUE THEN TRUE END AS skipped,
                   CASE WHEN raw.id_raw IS NOT NULL THEN raw.reason_start
                        ELSE ctx.reason_start END AS reason_start,
                   CASE WHEN raw.id_raw IS NOT NULL THEN raw.reason_end
                        ELSE ctx.reason_end END AS reason_end,
                   CASE WHEN raw.id_raw IS NOT NULL THEN raw.shuffle
                        ELSE ctx.shuffle END AS shuffle,
                   CASE WHEN raw.ts ~ '(Z|[+-][0-9]{2}(:?[0-9]{2})?)$'
                        THEN raw.ts::TIMESTAMPTZ
                        WHEN raw.ts IS NOT NULL
                        THEN raw.ts::TIMESTAMP AT TIME ZONE %s
                        ELSE r.ts AT TIME ZONE %s END AS instante
            FROM unicos r
            JOIN analisis.dim_cancion c ON c.id_cancion = r.id_cancion
            LEFT JOIN raw.reproducciones raw ON raw.hash_evento = r.hash_evento
            LEFT JOIN analisis.dim_contexto ctx ON ctx.id_contexto = r.id_contexto
            WHERE c.uri_original ~ '^spotify:track:[A-Za-z0-9]{22}$'
        )
        SELECT id_reproduccion, instante, id_cancion, ms_played, platform,
               skipped, reason_start, reason_end, shuffle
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
        cursor.execute(consulta, (desde, desde, hasta, hasta, zona_origen, zona_origen,
                                  hasta, hasta, zona, desde, desde, zona))
        for fila in cursor:
            evento = Escucha(*fila)
            if (evento.ms is not None and evento.ms < 30000
                    and (evento.plataforma or '').strip().lower() == 'unknown'):
                continue
            eventos.append(evento)
    return eventos


def _leer_catalogo(cursor, ids: list[int]) -> dict:
    """Obtiene identidades locales y evidencia abierta vigente sin fusionar dudas."""
    if not ids:
        return {}
    cursor.execute("""
        SELECT c.id_cancion, c.nombre, c.enriquecida_api,
               c.artista_principal,
               COALESCE((SELECT jsonb_agg(jsonb_build_object(
                   'id', a.id_artista, 'nombre', a.nombre) ORDER BY a.id_artista)
                   FROM analisis.artista_cancion ac
                   JOIN analisis.dim_artista a USING (id_artista)
                   WHERE ac.id_cancion = c.id_cancion), '[]'::jsonb),
               COALESCE((SELECT jsonb_agg(jsonb_build_object(
                   'id', al.id_album, 'nombre', """ + ALBUM_NOMBRE_SQL + """,
                   'tipo_album', 'album', 'spotify_uri', al.spotify_uri,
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
                              desde: date | None = None) -> tuple[list, dict]:
    """Lee el historial privado hasta el día indicado y sus metadatos locales."""
    ZoneInfo(zona)
    ZoneInfo(zona_origen)
    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            cursor.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        eventos = _leer_eventos(conexion, hasta, zona, zona_origen, desde)
        with conexion.cursor() as cursor:
            canciones = _leer_catalogo(cursor, sorted({e.cancion for e in eventos}))
    return eventos, canciones
