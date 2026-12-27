"""Realiza las consultas para un análisis general de los datos"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
from datetime import date
from typing import Any, Dict, List, Tuple
from src.backend.conexdb import gestionar_conexion
from src.backend.analisis.album_spotify import ALBUM_SPOTIFY_JOIN_SQL, ALBUM_SPOTIFY_SQL
from src.backend.analisis.metricas import (
    AGRUPAR_PLATAFORMAS_SQL, PATRONES_SQL, PLATAFORMAS_SQL,
    actividad_diaria, momentos_escucha, porcentaje_repeticion, ranking,
)


#----| Subconsultas auxiliares para aislar variables locales
def _obtener_totales(cursor) -> Tuple[int, int, int, float, int, int, int, date | None, date | None]:
    """Calcula los totales y tiempos globales de reproducción."""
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
        FROM analisis.reproduccion r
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
        FROM analisis.reproduccion r
        JOIN analisis.artista_cancion ac ON ac.id_cancion = r.id_cancion
    """)
    fila = cursor.fetchone()
    return fila[0] if fila and fila[0] is not None else 0


def _obtener_albumes_distintos(cursor) -> int:
    """Calcula el número total de álbumes distintos reproducidos."""
    cursor.execute("""
        SELECT COUNT(DISTINCT al.id_album)::BIGINT
        FROM analisis.reproduccion r
        JOIN analisis.dim_cancion c ON c.id_cancion = r.id_cancion
        """ + ALBUM_SPOTIFY_JOIN_SQL + ' WHERE ' + ALBUM_SPOTIFY_SQL)
    fila = cursor.fetchone()
    return fila[0] if fila and fila[0] is not None else 0


def _obtener_tops(cursor, limite_top: int) -> Dict[str, List[Tuple[str, Any]]]:
    """Obtiene los rankings top de canciones y artistas."""
    return {
        'canciones_tiempo': ranking(cursor, 'canciones', 'tiempo_ms', limite_top),
        'canciones_reproducciones': ranking(cursor, 'canciones', 'reproducciones', limite_top),
        'artistas_tiempo': ranking(cursor, 'artistas', 'tiempo_ms', limite_top),
    }


def _obtener_patrones(cursor) -> Dict[str, Any]:
    """Calcula patrones técnicos como plataformas, shuffle, saltos e incógnito."""
    cursor.execute(PLATAFORMAS_SQL + AGRUPAR_PLATAFORMAS_SQL)
    plataformas = cursor.fetchall()
    cursor.execute(PATRONES_SQL)
    fila = cursor.fetchone()
    shuffle_total, skipped_total, incognito_total = fila[:3] if fila else (0, 0, 0)

    return {
        'plataformas': plataformas,
        'shuffle': shuffle_total,
        'skipped': skipped_total,
        'incognito': incognito_total,
    }


#----| Resumen global de reproducciones, tiempos, tops, momentos y contexto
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
            patrones = _obtener_patrones(cursor)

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
