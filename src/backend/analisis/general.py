"""Realiza las consultas para un análisis general de los datos"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from datetime import date
from typing import Any, Dict, Tuple
#--| Mis imports
from src.backend.conexdb import gestionar_conexion
from src.backend.analisis.albumes import ALBUM_SPOTIFY_JOIN_SQL, ALBUM_SPOTIFY_SQL
from src.backend.analisis.metricas import (
    actividad_diaria, momentos_escucha, obtener_patrones, porcentaje_repeticion, rankings,
)


#----| Subconsultas auxiliares para aislar variables locales
def _obtener_totales(
        cursor) -> Tuple[int, int, int, float, int, int, int, date | None, date | None]:
    """Calcula las escuchas, tiempos y días activos de todo el historial.

    El LEFT JOIN conserva las escuchas sin pista identificada. Estas aportan
    tiempo y reproducciones, pero no aumentan el número de canciones distintas.
    """
    cursor.execute("""
        SELECT
            COUNT(*)::BIGINT AS total_reproducciones,
            COUNT(DISTINCT vi.id_cancion_identidad)::BIGINT AS canciones_distintas,
            COALESCE(SUM(r.ms_played), 0)::BIGINT AS tiempo_total_ms,
            COALESCE(AVG(r.ms_played), 0)::DOUBLE PRECISION AS promedio_ms,
            COALESCE(MAX(r.ms_played), 0)::BIGINT AS max_ms,
            COALESCE(MIN(r.ms_played), 0)::BIGINT AS min_ms,
            COUNT(DISTINCT r.ts::DATE)::BIGINT AS dias_activos,
            MIN(r.ts)::DATE AS desde,
            MAX(r.ts)::DATE AS hasta
        FROM analisis.v_reproduccion_efectiva r
        LEFT JOIN analisis.v_cancion_identidad vi
          ON vi.id_cancion = r.id_cancion
    """)
    fila = cursor.fetchone()
    if fila:
        return fila
    return (0, 0, 0, 0.0, 0, 0, 0, None, None)


def _obtener_artistas_distintos(cursor) -> int:
    """Calcula el número total de artistas distintos reproducidos."""
    cursor.execute("""
        SELECT COUNT(DISTINCT ac.id_artista)::BIGINT
        FROM analisis.v_reproduccion_efectiva r
        JOIN analisis.artista_cancion ac ON ac.id_cancion = r.id_cancion
    """)
    fila = cursor.fetchone()
    return fila[0] if fila and fila[0] is not None else 0


def _obtener_albumes_distintos(cursor) -> int:
    """Calcula el número total de álbumes distintos reproducidos."""
    cursor.execute("""
        SELECT COUNT(DISTINCT al.id_album)::BIGINT
        FROM analisis.v_reproduccion_efectiva r
        JOIN analisis.dim_cancion c ON c.id_cancion = r.id_cancion
        """ + ALBUM_SPOTIFY_JOIN_SQL + ' WHERE ' + ALBUM_SPOTIFY_SQL)
    fila = cursor.fetchone()
    return fila[0] if fila and fila[0] is not None else 0


def _obtener_tops(cursor, limite_top: int) -> dict:
    """El resumen histórico solo publica el ranking de artistas por tiempo."""
    rep, tiempo = rankings(cursor, 'canciones', limite_top)
    _, artistas = rankings(cursor, 'artistas', limite_top, solo_tiempo=True)
    return {'canciones_tiempo': tiempo, 'canciones_reproducciones': rep,
            'artistas_tiempo': artistas}


## -- ## -- ## -- ## --| FUNCIONES PÚBLICAS |-- ## -- ## -- ## -- ##
def resumen_para_validar_panel() -> dict:
    """Obtiene los datos del historial que leer_panel compara con el informe.

    Mantiene las claves del resumen general para validar el número de escuchas,
    los milisegundos y las fechas extremas sin calcular rankings ni patrones.
    """
    with gestionar_conexion() as conexion, conexion.cursor() as cursor:
        cursor.execute("""
            SELECT COUNT(*), COALESCE(SUM(ms_played), 0)::BIGINT, MIN(ts)::DATE, MAX(ts)::DATE
            FROM analisis.v_reproduccion_efectiva
        """)
        fila = cursor.fetchone()
        assert fila is not None, 'La consulta de totales del historial debe devolver una fila'
        reproducciones, tiempo, desde, hasta = fila
    return {'totales': {'reproducciones': reproducciones}, 'tiempos_ms': {'total': tiempo},
            'rango_disponible': {'desde': desde, 'hasta': hasta}}


def obtener_estadisticas_generales(limite_top: int = 5) -> Dict[str, Any]:
    """Calcula métricas globales del historial de reproducciones en el esquema analisis.

    Args:
        limite_top (int): Número de elementos a devolver en los rankings top.

    Returns:
        Dict[str, Any]: Diccionario con totales, tiempos, rankings, momentos y patrones.
    """
    if limite_top < 1:
        raise ValueError('El límite debe ser positivo.')
    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            valores = _obtener_totales(cursor)
            total_repro, canciones_dist, tiempo_total_ms, prom_ms, max_ms, min_ms = valores[:6]
            dias = valores[6] if len(valores) > 6 else 0
            desde = valores[7] if len(valores) > 7 else None
            hasta = valores[8] if len(valores) > 8 else None
            artistas_dist = _obtener_artistas_distintos(cursor)
            albumes_dist = _obtener_albumes_distintos(cursor)
            tops = _obtener_tops(cursor, limite_top)
            momentos = momentos_escucha(cursor)
            patrones = obtener_patrones(cursor)
            del patrones['finalizadas']

    porcentaje_bucle = porcentaje_repeticion(total_repro, canciones_dist)

    return {
        'rango_disponible': {'desde': desde, 'hasta': hasta},
        'totales': {
            'reproducciones': total_repro,
            'canciones_distintas': canciones_dist,
            'artistas_distintos': artistas_dist,
            'albumes_distintos': albumes_dist,
            'porcentaje_bucle': porcentaje_bucle,
        },
        'tiempos_ms': {
            'total': tiempo_total_ms,
            'promedio': prom_ms,
            'maximo': max_ms,
            'minimo': min_ms,
        },
        'actividad': actividad_diaria(tiempo_total_ms, dias),
        'tops': tops,
        'momentos': momentos,
        'patrones': patrones,
    }


def obtener_diagnostico_calidad() -> Dict[str, Any]:
    """Cuenta anomalías y examina el máximo exacto sin excluir eventos."""
    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            cursor.execute("""
                SELECT COUNT(*)::BIGINT,
                       COUNT(*) FILTER (WHERE r.ms_played IS NULL)::BIGINT,
                       COUNT(*) FILTER (WHERE r.ms_played = 0)::BIGINT,
                       COUNT(*) FILTER (WHERE r.ms_played < 0)::BIGINT,
                       COUNT(*) FILTER (WHERE r.id_cancion IS NULL)::BIGINT,
                       COUNT(*) FILTER (
                           WHERE r.ms_played < 30000
                             AND LOWER(ctx.platform) = 'unknown'
                       )::BIGINT
                FROM analisis.reproduccion r
                LEFT JOIN analisis.dim_contexto ctx
                    ON ctx.id_contexto = r.id_contexto
            """)
            conteos = cursor.fetchone() or (0, 0, 0, 0, 0, 0)
            cursor.execute("""
                WITH maximo AS (
                    SELECT r.id_reproduccion, r.ts, r.id_cancion,
                           r.ms_played, r.id_contexto
                    FROM analisis.reproduccion r
                    WHERE r.ms_played > 0
                    ORDER BY r.ms_played DESC, r.ts ASC, r.id_reproduccion ASC
                    LIMIT 1
                )
                SELECT m.ms_played, c.id_cancion, c.nombre, c.uri_original,
                       c.nombre_album, cat.duracion_ms, cat.uri_album,
                       ctx.reason_end, ctx.skipped,
                       (SELECT COUNT(*)::BIGINT
                        FROM analisis.reproduccion r
                        LEFT JOIN analisis.dim_contexto x
                            ON x.id_contexto = r.id_contexto
                        WHERE r.id_cancion = m.id_cancion
                          AND ABS(r.ms_played::BIGINT - m.ms_played) <=
                              GREATEST(10000, m.ms_played * 0.1)
                          AND x.reason_end IS NOT DISTINCT FROM ctx.reason_end
                          AND (r.id_reproduccion, r.ts) <>
                              (m.id_reproduccion, m.ts))
                FROM maximo m
                LEFT JOIN analisis.dim_cancion c ON c.id_cancion = m.id_cancion
                LEFT JOIN analisis.catalogo_cancion cat
                    ON cat.spotify_uri = c.uri_original
                LEFT JOIN analisis.dim_contexto ctx
                    ON ctx.id_contexto = m.id_contexto
            """)
            fila = cursor.fetchone()

    maximo = None
    if fila:
        (ms, id_cancion, nombre, uri, album, duracion, uri_album,
         motivo, salto, similares) = fila
        #La duración de dim_cancion puede proceder del máximo del historial
        candidata = duracion if duracion and duracion > 0 else None
        revisar = (abs(ms - candidata) > max(10000, candidata * 0.1)
                   if candidata else None)
        maximo = {
            'tiempo_ms': ms, 'id_cancion': id_cancion, 'nombre': nombre,
            'uri': uri, 'album': album, 'uri_album_catalogo': uri_album,
            'duracion_catalogo_ms': candidata,
            'motivo_fin': motivo, 'saltada': salto,
            'similares_mismo_motivo': similares, 'revisar': revisar,
        }
    return {
        'conteos': dict(zip(('total', 'nulos', 'ceros', 'negativos',
                             'sin_cancion', 'breves_unknown'), conteos)),
        'maximo': maximo,
    }
