"""Tendencias y rankings de afinidad por periodo."""
from datetime import date, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from config.settings import settings
from src.backend.conexdb import gestionar_conexion
from src.backend.analisis.albumes import (
    ALBUM_NOMBRE_SQL, ALBUM_SPOTIFY_JOIN_SQL, ALBUM_SPOTIFY_SQL,
)
from src.backend.analisis.datos_personales import describir_canciones, obtener_datos_personales
from src.backend.analisis.resumen_personal import obtener_rankings
from src.backend.analisis.sesiones_personales import preparar, seleccionar

## -- ## -- ## -- ## --| CONSULTAS DE TENDENCIAS POR INTERVALO |-- ## -- ## -- ## -- ##
DURACIONES = frozenset({7, 30, 90, 365})
CATEGORIAS = frozenset({'artistas', 'canciones', 'albumes'})
METRICAS = frozenset({'reproducciones', 'tiempo'})

_EVENTOS_VALIDOS = """
    WITH unicos AS MATERIALIZED (
        SELECT DISTINCT ON (r.hash_evento)
               r.id_reproduccion, r.hash_evento, r.id_cancion, r.ms_played, r.ts,
               COALESCE(NULLIF(raw.platform, ''), ctx.platform) AS plataforma,
               COALESCE(raw.skipped, ctx.skipped) AS saltada,
               COALESCE(raw.reason_end, ctx.reason_end) AS fin
        FROM analisis.reproduccion r
        JOIN analisis.dim_cancion c ON c.id_cancion = r.id_cancion
        LEFT JOIN raw.reproducciones raw ON raw.hash_evento = r.hash_evento
        LEFT JOIN analisis.dim_contexto ctx ON ctx.id_contexto = r.id_contexto
        ORDER BY r.hash_evento, r.ts, r.id_reproduccion
    ), validas AS MATERIALIZED (
        SELECT u.id_reproduccion, u.id_cancion, u.ms_played, u.ts::DATE AS fecha
        FROM unicos u
        JOIN analisis.dim_cancion c ON c.id_cancion = u.id_cancion
        LEFT JOIN analisis.catalogo_cancion cat ON cat.spotify_uri = c.uri_original
        WHERE u.ms_played > 0
          AND NOT (u.ms_played < 30000 AND LOWER(COALESCE(u.plataforma, 'unknown')) = 'unknown')
          AND (u.ms_played >= 30000 OR (
                cat.duracion_ms > 0 AND cat.duracion_ms < 30000
                AND u.ms_played >= cat.duracion_ms * 0.9
                AND u.fin = 'trackdone' AND u.saltada IS NOT TRUE
          ))
    )
"""


def _rango_valido(cursor) -> tuple[date | None, date | None]:
    cursor.execute(_EVENTOS_VALIDOS + """
        SELECT MIN(fecha), MAX(fecha) FROM validas
    """)
    return cursor.fetchone() or (None, None)


def _filas_comparadas(cursor, desde_anterior: date, hasta: date,
                      desde_actual: date, metrica: str) -> list[tuple[Any, ...]]:
    if metrica == 'tiempo':
        agregado = """
            COALESCE(SUM(ms_played) FILTER (WHERE fecha >= %s::DATE), 0)::BIGINT AS despues,
            COALESCE(SUM(ms_played) FILTER (WHERE fecha < %s::DATE), 0)::BIGINT AS antes
        """
    else:
        agregado = """
            COUNT(*) FILTER (WHERE fecha >= %s::DATE)::BIGINT AS despues,
            COUNT(*) FILTER (WHERE fecha < %s::DATE)::BIGINT AS antes
        """
    cursor.execute(_EVENTOS_VALIDOS + """
        , entidades AS (
            SELECT 'artistas'::TEXT AS categoria, a.id_artista AS id,
                   a.nombre, v.ms_played, v.fecha
            FROM validas v
            JOIN analisis.artista_cancion ac ON ac.id_cancion = v.id_cancion
            JOIN analisis.dim_artista a ON a.id_artista = ac.id_artista
            WHERE v.fecha >= %s::DATE AND v.fecha <= %s::DATE
            UNION ALL
            SELECT 'canciones'::TEXT, vi.id_cancion_identidad,
                   c.nombre, v.ms_played, v.fecha
            FROM validas v
            JOIN analisis.v_cancion_identidad vi ON vi.id_cancion = v.id_cancion
            JOIN analisis.dim_cancion c ON c.id_cancion = vi.id_cancion_identidad
            WHERE v.fecha >= %s::DATE AND v.fecha <= %s::DATE
            UNION ALL
            SELECT 'albumes'::TEXT, al.id_album,
                   MAX(""" + ALBUM_NOMBRE_SQL + """) AS nombre,
                   MAX(v.ms_played) AS ms_played, v.fecha
            FROM validas v
            JOIN analisis.dim_cancion c ON c.id_cancion = v.id_cancion
            """ + ALBUM_SPOTIFY_JOIN_SQL + """
            WHERE v.fecha >= %s::DATE AND v.fecha <= %s::DATE
              AND """ + ALBUM_SPOTIFY_SQL + """
            GROUP BY al.id_album, v.id_reproduccion, v.fecha
        )
        SELECT categoria, id, nombre,
               """ + agregado + """
        FROM entidades
        GROUP BY categoria, id, nombre
        ORDER BY categoria, id
    """, (desde_anterior, hasta, desde_anterior, hasta,
          desde_anterior, hasta, desde_actual, desde_actual))
    return cursor.fetchall()


def obtener_tendencias_historicas(categoria: str, dias: int, hasta: date,
                                  limite: int = 5,
                                  metrica: str = 'reproducciones') -> dict:
    """Compara [D−N+1,D] con [D−2N+1,D−N], con fechas inclusivas."""
    if (categoria not in CATEGORIAS or dias not in DURACIONES or limite < 1
            or metrica not in METRICAS):
        raise ValueError('Categoría, duración o límite de tendencias inválidos.')
    desde_actual = hasta - timedelta(days=dias - 1)
    hasta_anterior = desde_actual - timedelta(days=1)
    desde_anterior = hasta_anterior - timedelta(days=dias - 1)

    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            disponible_desde, disponible_hasta = _rango_valido(cursor)
            completa = bool(disponible_desde and disponible_hasta and
                            disponible_desde <= desde_anterior and disponible_hasta >= hasta)
            if not completa:
                filas = []
            else:
                filas = _filas_comparadas(cursor, desde_anterior, hasta, desde_actual, metrica)

    cambios = {tipo: [] for tipo in CATEGORIAS}
    if completa:
        for tipo, identidad, nombre, despues, antes in filas:
            despues, antes = int(despues or 0), int(antes or 0)
            variacion = despues - antes
            if variacion:
                cambios[tipo].append({
                    '_id': int(identidad), 'nombre': str(nombre),
                    'antes': antes, 'despues': despues, 'variacion': variacion,
                })

    mas = sorted((item for item in cambios[categoria] if item['variacion'] > 0),
                 key=lambda item: (-item['variacion'], item['_id']))[:limite]
    menos = sorted((item for item in cambios[categoria] if item['variacion'] < 0),
                   key=lambda item: (item['variacion'], item['_id']))[:limite]
    limpiar = lambda filas: [
        {clave: valor for clave, valor in fila.items() if clave != '_id'} for fila in filas]
    return {
        'categoria': categoria,
        'dias': dias,
        'hasta': hasta,
        'periodo_actual': {'desde': desde_actual, 'hasta': hasta},
        'periodo_anterior': {'desde': desde_anterior, 'hasta': hasta_anterior},
        'cobertura': {
            'completa': completa,
            'desde_disponible': disponible_desde,
            'hasta_disponible': disponible_hasta,
        },
        'subidas': limpiar(mas),
        'bajadas': limpiar(menos),
    }


def obtener_afinidad_periodo(categoria: str, desde: date, hasta: date,
                             limite: int = 15) -> list[list[str | float]]:
    """Devuelve nombres y puntuaciones con la misma fórmula de Favoritos."""
    if categoria not in CATEGORIAS or desde > hasta or not 1 <= limite <= 100:
        raise ValueError('La categoría, el intervalo o el límite no son válidos.')
    zona = ZoneInfo(settings.ZONA_HORARIA)
    eventos, fichas = obtener_datos_personales(
        hasta, settings.ZONA_HORARIA, settings.ZONA_ORIGEN, desde)
    preparar(eventos, fichas)
    descripciones = describir_canciones(fichas)
    seleccion = seleccionar(eventos, desde, zona)
    dias = (hasta - desde).days + 1
    rankings = obtener_rankings(seleccion, descripciones, zona, dias, limite)
    return [[fila['nombre'], fila['estimacion']]
            for fila in rankings['rankings'][categoria]['favoritos_estimados']]
