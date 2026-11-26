"""Realiza las consultas para un análisis general de los datos"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
from typing import Any, Dict, List, Tuple
from src.backend.conexdb import gestionar_conexion


#----| Subconsultas auxiliares para aislar variables locales
def _obtener_totales(cursor) -> Tuple[int, int, int, float, int, int]:
    """Calcula los totales y tiempos globales de reproducción."""
    cursor.execute("""
        SELECT
            COUNT(*)::BIGINT AS total_reproducciones,
            COUNT(DISTINCT r.id_cancion)::BIGINT AS canciones_distintas,
            COALESCE(SUM(r.ms_played), 0)::BIGINT AS tiempo_total_ms,
            COALESCE(AVG(r.ms_played), 0)::DOUBLE PRECISION AS promedio_ms,
            COALESCE(MAX(r.ms_played), 0)::BIGINT AS max_ms,
            COALESCE(MIN(r.ms_played), 0)::BIGINT AS min_ms
        FROM analisis.reproduccion r
    """)
    fila = cursor.fetchone()
    if fila:
        return fila
    return (0, 0, 0, 0.0, 0, 0)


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
        SELECT COUNT(DISTINCT ca.id_album)::BIGINT
        FROM analisis.reproduccion r
        JOIN analisis.cancion_album ca ON ca.id_cancion = r.id_cancion
    """)
    fila = cursor.fetchone()
    return fila[0] if fila and fila[0] is not None else 0


def _obtener_tops(cursor, limite_top: int) -> Dict[str, List[Tuple[str, Any]]]:
    """Obtiene los rankings top de canciones y artistas."""
    cursor.execute(
        """
        SELECT c.nombre, SUM(r.ms_played)::BIGINT AS total_ms
        FROM analisis.reproduccion r
        JOIN analisis.dim_cancion c ON c.id_cancion = r.id_cancion
        GROUP BY c.id_cancion, c.nombre
        ORDER BY total_ms DESC
        LIMIT %s
        """, (limite_top, ))
    top_canciones_tiempo = cursor.fetchall()

    cursor.execute(
        """
        SELECT c.nombre, COUNT(*)::BIGINT AS total_rep
        FROM analisis.reproduccion r
        JOIN analisis.dim_cancion c ON c.id_cancion = r.id_cancion
        GROUP BY c.id_cancion, c.nombre
        ORDER BY total_rep DESC
        LIMIT %s
        """, (limite_top, ))
    top_canciones_rep = cursor.fetchall()

    cursor.execute(
        """
        SELECT a.nombre, SUM(r.ms_played)::BIGINT AS total_ms
        FROM analisis.reproduccion r
        JOIN analisis.artista_cancion ac ON ac.id_cancion = r.id_cancion
        JOIN analisis.dim_artista a ON a.id_artista = ac.id_artista
        GROUP BY a.id_artista, a.nombre
        ORDER BY total_ms DESC
        LIMIT %s
        """, (limite_top, ))
    top_artistas_tiempo = cursor.fetchall()

    return {
        'canciones_tiempo': top_canciones_tiempo,
        'canciones_reproducciones': top_canciones_rep,
        'artistas_tiempo': top_artistas_tiempo,
    }


def _obtener_momentos(cursor) -> Dict[str, Any]:
    """Calcula los momentos preferidos de escucha (horas, días, meses y fines de semana)."""
    cursor.execute("""
        SELECT EXTRACT(HOUR FROM r.ts)::INT AS hora, COUNT(*)::BIGINT AS total
        FROM analisis.reproduccion r
        GROUP BY hora
        ORDER BY total DESC, hora ASC
        LIMIT 1
    """)
    fila_hora = cursor.fetchone()
    hora_top = fila_hora[0] if fila_hora else None

    cursor.execute("""
        SELECT f.nombre_dia_semana, COUNT(*)::BIGINT AS total
        FROM analisis.reproduccion r
        JOIN analisis.dim_fecha f ON f.id_fecha = r.id_fecha
        GROUP BY f.nombre_dia_semana
        ORDER BY total DESC, f.nombre_dia_semana ASC
        LIMIT 1
    """)
    fila_dia = cursor.fetchone()
    dia_top = fila_dia[0] if fila_dia else None

    cursor.execute("""
        SELECT f.nombre_mes, COUNT(*)::BIGINT AS total
        FROM analisis.reproduccion r
        JOIN analisis.dim_fecha f ON f.id_fecha = r.id_fecha
        GROUP BY f.nombre_mes
        ORDER BY total DESC
        LIMIT 1
    """)
    fila_mes = cursor.fetchone()
    mes_top = fila_mes[0] if fila_mes else None

    cursor.execute("""
        SELECT
            COUNT(*) FILTER (WHERE f.finde IS TRUE)::BIGINT AS finde,
            COUNT(*) FILTER (WHERE f.finde IS FALSE)::BIGINT AS entre_semana
        FROM analisis.reproduccion r
        JOIN analisis.dim_fecha f ON f.id_fecha = r.id_fecha
    """)
    fila_finde = cursor.fetchone()
    finde_total, semana_total = fila_finde if fila_finde else (0, 0)

    return {
        'hora_mas_escuchada': hora_top,
        'dia_semana_mas_escuchado': dia_top,
        'mes_mas_activo': mes_top,
        'finde': finde_total,
        'entre_semana': semana_total,
    }


def _obtener_patrones(cursor) -> Dict[str, Any]:
    """Calcula patrones técnicos como plataformas, shuffle, saltos e incógnito."""
    cursor.execute("""
        SELECT
            COALESCE(ctx.platform, 'desconocida') AS plataforma,
            COUNT(*)::BIGINT AS total
        FROM analisis.reproduccion r
        LEFT JOIN analisis.dim_contexto ctx ON ctx.id_contexto = r.id_contexto
        GROUP BY plataforma
        ORDER BY total DESC
    """)
    plataformas = cursor.fetchall()

    cursor.execute("""
        SELECT
            COUNT(*) FILTER (WHERE ctx.shuffle IS TRUE)::BIGINT AS shuffle_total,
            COUNT(*) FILTER (WHERE ctx.skipped IS TRUE)::BIGINT AS skipped_total,
            COUNT(*) FILTER (WHERE ctx.incognito IS TRUE)::BIGINT AS incognito_total
        FROM analisis.reproduccion r
        LEFT JOIN analisis.dim_contexto ctx ON ctx.id_contexto = r.id_contexto
    """)
    fila_patrones = cursor.fetchone()
    shuffle_total, skipped_total, incognito_total = fila_patrones if fila_patrones else (
        0, 0, 0)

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
    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            total_repro, canciones_dist, tiempo_total_ms,\
                prom_ms, max_ms, min_ms = _obtener_totales(cursor)
            artistas_dist = _obtener_artistas_distintos(cursor)
            albumes_dist = _obtener_albumes_distintos(cursor)
            tops = _obtener_tops(cursor, limite_top)
            momentos = _obtener_momentos(cursor)
            patrones = _obtener_patrones(cursor)

    porcentaje_bucle: float = (round(
        100.0 -
        (canciones_dist / total_repro * 100.0), 2) if total_repro > 0 else 0.0)

    return {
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
        'tops': tops,
        'momentos': momentos,
        'patrones': patrones,
    }

