"""Realiza las consultas para un análisis general de los datos"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
from typing import Any, Dict, List, Tuple, Optional
from src.backend.conexdb import gestionar_conexion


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
            #----| Filas totales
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
            fila_totales = cursor.fetchone()
            if fila_totales:
                total_repro, canciones_dist, tiempo_total_ms, prom_ms, max_ms, min_ms = fila_totales
            else:
                total_repro, canciones_dist, tiempo_total_ms, prom_ms, max_ms, min_ms = (
                    0, 0, 0, 0.0, 0, 0)

            #----| Filas artistas
            cursor.execute("""
                SELECT COUNT(DISTINCT ac.id_artista)::BIGINT
                FROM analisis.reproduccion r
                JOIN analisis.artista_cancion ac ON ac.id_cancion = r.id_cancion
            """)
            fila_artistas = cursor.fetchone()
            artistas_dist: int = fila_artistas[
                0] if fila_artistas and fila_artistas[0] is not None else 0

            #----| Fila albumes
            cursor.execute("""
                SELECT COUNT(DISTINCT ca.id_album)::BIGINT
                FROM analisis.reproduccion r
                JOIN analisis.cancion_album ca ON ca.id_cancion = r.id_cancion
            """)
            fila_albumes = cursor.fetchone()
            albumes_dist: int = fila_albumes[
                0] if fila_albumes and fila_albumes[0] is not None else 0

            #----| Top canciones por tiempo escuchado
            cursor.execute(
                """
                SELECT c.nombre, SUM(r.ms_played)::BIGINT AS total_ms
                FROM analisis.reproduccion r
                JOIN analisis.dim_cancion c ON c.id_cancion = r.id_cancion
                GROUP BY c.id_cancion, c.nombre
                ORDER BY total_ms DESC
                LIMIT %s
                """, (limite_top, ))
            top_canciones_tiempo: List[Tuple[str, int]] = cursor.fetchall()

            #----| Top canciones por nº rep
            cursor.execute(
                """
                SELECT c.nombre, COUNT(*)::BIGINT AS total_rep
                FROM analisis.reproduccion r
                JOIN analisis.dim_cancion c ON c.id_cancion = r.id_cancion
                GROUP BY c.id_cancion, c.nombre
                ORDER BY total_rep DESC
                LIMIT %s
                """, (limite_top, ))
            top_canciones_rep: List[Tuple[str, int]] = cursor.fetchall()

            #----| Top artistas por tiempo de escucha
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
            top_artistas_tiempo: List[Tuple[str, int]] = cursor.fetchall()

            #----| Hora top
            cursor.execute("""
                SELECT EXTRACT(HOUR FROM r.ts)::INT AS hora, COUNT(*)::BIGINT AS total
                FROM analisis.reproduccion r
                GROUP BY hora
                ORDER BY total DESC, hora ASC
                LIMIT 1
            """)
            fila_hora = cursor.fetchone()
            hora_top: Optional[int] = fila_hora[0] if fila_hora else None

            #----| Dia top
            cursor.execute("""
                SELECT f.nombre_dia_semana, COUNT(*)::BIGINT AS total
                FROM analisis.reproduccion r
                JOIN analisis.dim_fecha f ON f.id_fecha = r.id_fecha
                GROUP BY f.nombre_dia_semana
                ORDER BY total DESC, f.nombre_dia_semana ASC
                LIMIT 1
            """)
            fila_dia = cursor.fetchone()
            dia_top: Optional[str] = fila_dia[0] if fila_dia else None

            #----| Mes top
            cursor.execute("""
                SELECT f.nombre_mes, COUNT(*)::BIGINT AS total
                FROM analisis.reproduccion r
                JOIN analisis.dim_fecha f ON f.id_fecha = r.id_fecha
                GROUP BY f.nombre_mes
                ORDER BY total DESC
                LIMIT 1
            """)
            fila_mes = cursor.fetchone()
            mes_top: Optional[str] = fila_mes[0] if fila_mes else None

            #----| Semana vs Finde
            cursor.execute("""
                SELECT
                    COUNT(*) FILTER (WHERE f.finde IS TRUE)::BIGINT AS finde,
                    COUNT(*) FILTER (WHERE f.finde IS FALSE)::BIGINT AS entre_semana
                FROM analisis.reproduccion r
                JOIN analisis.dim_fecha f ON f.id_fecha = r.id_fecha
            """)
            fila_finde = cursor.fetchone()
            if fila_finde:
                finde_total: int = fila_finde[0]
                semana_total: int = fila_finde[1]
            else:
                finde_total, semana_total = (0, 0)

            #----| Plataformas
            cursor.execute("""
                SELECT
                    COALESCE(ctx.platform, 'desconocida') AS plataforma,
                    COUNT(*)::BIGINT AS total
                FROM analisis.reproduccion r
                LEFT JOIN analisis.dim_contexto ctx ON ctx.id_contexto = r.id_contexto
                GROUP BY plataforma
                ORDER BY total DESC
            """)
            plataformas: List[Tuple[str, int]] = cursor.fetchall()

            #----| Shufle, skiped o incognito
            cursor.execute("""
                SELECT
                    COUNT(*) FILTER (WHERE ctx.shuffle IS TRUE)::BIGINT AS shuffle_total,
                    COUNT(*) FILTER (WHERE ctx.skipped IS TRUE)::BIGINT AS skipped_total,
                    COUNT(*) FILTER (WHERE ctx.incognito IS TRUE)::BIGINT AS incognito_total
                FROM analisis.reproduccion r
                LEFT JOIN analisis.dim_contexto ctx ON ctx.id_contexto = r.id_contexto
            """)
            fila_patrones = cursor.fetchone()
            if fila_patrones:
                shuffle_total, skipped_total, incognito_total = fila_patrones
            else:
                shuffle_total, skipped_total, incognito_total = (0, 0, 0)

    #----| Porcentaje de bucle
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
        'tops': {
            'canciones_tiempo': top_canciones_tiempo,
            'canciones_reproducciones': top_canciones_rep,
            'artistas_tiempo': top_artistas_tiempo,
        },
        'momentos': {
            'hora_mas_escuchada': hora_top if hora_top is not None else None,
            'dia_semana_mas_escuchado': dia_top if dia_top else None,
            'mes_mas_activo': mes_top if mes_top else None,
            'finde': finde_total if finde_total else 0,
            'entre_semana': semana_total if semana_total else 0,
        },
        'patrones': {
            'plataformas': plataformas,
            'shuffle': shuffle_total,
            'skipped': skipped_total,
            'incognito': incognito_total,
        },
    }
