"""Realiza las consultas de análisis por artista en el esquema analisis."""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from typing import Any, Dict, List, Optional, Tuple
#--| Mis imports
from src.backend.conexdb import gestionar_conexion
from src.backend.analisis.album_spotify import (
    ALBUM_NOMBRE_SQL, ALBUM_SPOTIFY_JOIN_SQL, ALBUM_SPOTIFY_SQL,
)
from src.backend.analisis.metricas import (
    SECUENCIA_SQL, actividad_diaria, porcentaje, ratio,
)
from src.backend.logs import logger_personalizado
#----| Variables importantes
artistas_logger = logger_personalizado('ARTISTAS', 'artistas.log')


def _obtener_datos_artista(cursor,
                            id_artista: int) -> Optional[Tuple[int, str]]:
    """Obtiene el ID y nombre oficial del artista."""
    cursor.execute(
        """
        SELECT id_artista, nombre
        FROM analisis.dim_artista
        WHERE id_artista = %s
        """, (id_artista, ))
    return cursor.fetchone()


def _obtener_totales_globales(cursor) -> Tuple[int, int]:
    """Obtiene el total de reproducciones y tiempo global en ms para porcentajes."""
    cursor.execute("""
        SELECT
            COUNT(*)::BIGINT AS total_reproducciones,
            COALESCE(SUM(ms_played), 0)::BIGINT AS tiempo_total_ms
        FROM analisis.reproduccion
    """)
    fila = cursor.fetchone()
    return fila if fila else (0, 0)


def _obtener_totales_artista(
        cursor, id_artista: int) -> Tuple[int, int, float, int, int]:
    """Calcula totales, tiempo acumulado, promedio, maximo y minimo del artista."""
    cursor.execute(
        """
        SELECT
            COUNT(*)::BIGINT AS total_reproducciones,
            COALESCE(SUM(r.ms_played), 0)::BIGINT AS tiempo_total_ms,
            COALESCE(AVG(r.ms_played), 0)::DOUBLE PRECISION AS promedio_ms,
            COALESCE(MAX(r.ms_played), 0)::BIGINT AS max_ms,
            COALESCE(MIN(r.ms_played), 0)::BIGINT AS min_ms,
            COUNT(DISTINCT r.ts::DATE)::BIGINT AS dias_activos
        FROM analisis.reproduccion r
        JOIN analisis.artista_cancion ac ON ac.id_cancion = r.id_cancion
        WHERE ac.id_artista = %s
        """, (id_artista, ))
    fila = cursor.fetchone()
    return fila if fila else (0, 0, 0.0, 0, 0)


def _obtener_metricas_canciones(cursor,
                                id_artista: int) -> Tuple[int, int, int]:
    """Calcula canciones distintas escuchadas para el artista."""
    cursor.execute(
        """
        WITH por_grabacion AS (
            SELECT vi.id_cancion_identidad,
                   BOOL_OR(ac.orden_credito = 0) AS principal
            FROM analisis.reproduccion r
            JOIN analisis.v_cancion_identidad vi ON vi.id_cancion = r.id_cancion
            JOIN analisis.artista_cancion ac ON ac.id_cancion = r.id_cancion
            WHERE ac.id_artista = %s
            GROUP BY vi.id_cancion_identidad
        )
        SELECT
            COUNT(*)::BIGINT AS canciones_distintas,
            COUNT(*) FILTER (WHERE principal IS TRUE)::BIGINT AS canciones_principales,
            COUNT(*) FILTER (WHERE principal IS NOT TRUE)::BIGINT AS colaboraciones
        FROM por_grabacion
        """, (id_artista, ))
    fila = cursor.fetchone()
    return fila if fila else (0, 0, 0)


def _obtener_cancion_top(
        cursor,
        id_artista: int) -> Tuple[Optional[int], Optional[str], int, int]:
    """Obtiene la cancion mas escuchada del artista (por reproducciones y por tiempo)."""
    cursor.execute(
        """
        SELECT
            vi.id_cancion_identidad,
            c.nombre,
            COUNT(*)::BIGINT AS total_rep,
            COALESCE(SUM(r.ms_played), 0)::BIGINT AS total_ms
        FROM analisis.reproduccion r
        JOIN analisis.v_cancion_identidad vi ON vi.id_cancion = r.id_cancion
        JOIN analisis.dim_cancion c ON c.id_cancion = vi.id_cancion_identidad
        JOIN analisis.artista_cancion ac ON ac.id_cancion = r.id_cancion
        WHERE ac.id_artista = %s
        GROUP BY vi.id_cancion_identidad, c.nombre
        ORDER BY total_rep DESC, total_ms DESC, c.nombre ASC, vi.id_cancion_identidad ASC
        LIMIT 1
        """, (id_artista, ))
    fila = cursor.fetchone()
    return fila if fila else (None, None, 0, 0)


def _obtener_album_top(
        cursor,
        id_artista: int) -> Tuple[Optional[int], Optional[str], int, int]:
    """Obtiene el album mas escuchado del artista por reproducciones y tiempo."""
    cursor.execute(
        """
        SELECT
            al.id_album,
            MAX(""" + ALBUM_NOMBRE_SQL + """) AS nombre,
            COUNT(*)::BIGINT AS total_rep,
            COALESCE(SUM(r.ms_played), 0)::BIGINT AS total_ms
        FROM analisis.reproduccion r
        JOIN analisis.dim_cancion c ON c.id_cancion = r.id_cancion
        """ + ALBUM_SPOTIFY_JOIN_SQL + """
        JOIN analisis.artista_cancion ac ON ac.id_cancion = r.id_cancion
        WHERE ac.id_artista = %s AND """ + ALBUM_SPOTIFY_SQL + """
        GROUP BY al.id_album, al.nombre
        ORDER BY total_rep DESC, total_ms DESC, nombre ASC, al.id_album ASC
        LIMIT 1
        """, (id_artista, ))
    fila = cursor.fetchone()
    return fila if fila else (None, None, 0, 0)


def _obtener_comportamiento_escucha(cursor,
                                    id_artista: int) -> Tuple[int, int, int]:
    """Calcula total de saltos, finalizaciones completas e incognito del artista."""
    cursor.execute(
        """
        SELECT
            COUNT(*) FILTER (WHERE ctx.skipped IS TRUE)::BIGINT AS saltos,
            COUNT(*) FILTER (
                WHERE ctx.reason_end IN ('trackdone', 'fwdbtn', 'endplay')
                AND (ctx.skipped IS FALSE OR ctx.skipped IS NULL)
            )::BIGINT AS finalizadas,
            COUNT(*) FILTER (WHERE ctx.incognito IS TRUE)::BIGINT AS incognito
        FROM analisis.reproduccion r
        JOIN analisis.artista_cancion ac ON ac.id_cancion = r.id_cancion
        LEFT JOIN analisis.dim_contexto ctx ON ctx.id_contexto = r.id_contexto
        WHERE ac.id_artista = %s
        """, (id_artista, ))
    fila = cursor.fetchone()
    return fila if fila else (0, 0, 0)


def _obtener_cobertura_catalogo(cursor,
                                id_artista: int) -> Tuple[int, int, int, int]:
    """Calcula la cobertura de canciones escuchadas frente al catalogo registrado."""
    cursor.execute(
        """
        WITH catalogo AS (
            SELECT vi.id_cancion_identidad,
                   BOOL_OR(ac.orden_credito = 0) AS principal
            FROM analisis.artista_cancion ac
            JOIN analisis.v_cancion_identidad vi ON vi.id_cancion = ac.id_cancion
            WHERE ac.id_artista = %s
            GROUP BY vi.id_cancion_identidad
        ), escuchadas AS (
            SELECT DISTINCT vi.id_cancion_identidad
            FROM analisis.reproduccion r
            JOIN analisis.v_cancion_identidad vi ON vi.id_cancion = r.id_cancion
            JOIN analisis.artista_cancion ac ON ac.id_cancion = r.id_cancion
            WHERE ac.id_artista = %s
        )
        SELECT
            COUNT(*)::BIGINT AS total_catalogo,
            COUNT(*) FILTER (WHERE c.principal IS TRUE)::BIGINT AS catalogo_principal,
            COUNT(e.id_cancion_identidad)::BIGINT AS escuchadas,
            COUNT(e.id_cancion_identidad) FILTER (WHERE c.principal IS TRUE)::BIGINT
                AS escuchadas_principal
        FROM catalogo c
        LEFT JOIN escuchadas e USING (id_cancion_identidad)
        """, (id_artista, id_artista))
    fila = cursor.fetchone()
    return fila if fila else (0, 0, 0, 0)


def _obtener_top_canciones_artista(cursor, id_artista: int,
                                    limite: int
                                    ) -> List[Tuple[str, int, int, int, int]]:
    """Obtiene reproducciones, tiempo, bucles y saltos por canción."""
    cursor.execute(
        """
        WITH secuencia AS (
        """ + SECUENCIA_SQL + """
        ),
        reproducciones_artista AS (
            SELECT
                r.id_reproduccion,
                s.id_cancion,
                s.id_cancion_original,
                r.ms_played,
                ctx.skipped,
                s.cancion_anterior
            FROM analisis.reproduccion r
            JOIN secuencia s ON s.id_reproduccion = r.id_reproduccion AND s.ts = r.ts
            LEFT JOIN analisis.dim_contexto ctx
                ON ctx.id_contexto = r.id_contexto
            WHERE EXISTS (
                SELECT 1
                FROM analisis.artista_cancion ac
                WHERE ac.id_cancion = s.id_cancion_original
                  AND ac.id_artista = %s
            )
        )
        SELECT
            c.nombre,
            COUNT(*)::BIGINT AS total_rep,
            COALESCE(SUM(ra.ms_played), 0)::BIGINT AS total_ms,
            COUNT(*) FILTER (
                WHERE ra.id_cancion = ra.cancion_anterior
            )::BIGINT AS veces_en_bucle,
            COUNT(*) FILTER (WHERE ra.skipped IS TRUE)::BIGINT AS saltos
        FROM reproducciones_artista ra
        JOIN analisis.dim_cancion c ON c.id_cancion = ra.id_cancion
        GROUP BY ra.id_cancion, c.nombre
        ORDER BY total_rep DESC, total_ms DESC, c.nombre ASC, ra.id_cancion ASC
        LIMIT %s
        """, (id_artista, limite))
    return cursor.fetchall()


# pylint: disable=too-many-locals
def obtener_estadisticas_artistas(id_artista: int,
                                    limite_top: int = 5) -> Dict[str, Any]:
    """Calcula las estadisticas completas de escucha de un artista concreto."""
    if id_artista < 1 or limite_top < 1:
        raise ValueError('El identificador y el límite deben ser positivos.')
    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            info_artista = _obtener_datos_artista(cursor, id_artista)
            if not info_artista:
                artistas_logger.warning(
                    '[ARTISTA_NO_ENCONTRADO] --> No existe el artista: %s',
                    id_artista)
                return {}

            nombre_artista = info_artista[1]
            total_global_rep, total_global_ms = _obtener_totales_globales(
                cursor)
            valores = _obtener_totales_artista(cursor, id_artista)
            total_rep, tiempo_ms, prom_ms, max_ms, min_ms = valores[:5]
            dias = valores[5] if len(valores) > 5 else 0
            distintas, principales, colabs = _obtener_metricas_canciones(
                cursor, id_artista)
            top_cancion_id, top_cancion_nom, top_cancion_rep, top_cancion_ms = _obtener_cancion_top(
                cursor, id_artista)
            top_album_id, top_album_nom, top_album_rep, top_album_ms = _obtener_album_top(
                cursor, id_artista)
            saltos, finalizadas, incognito = _obtener_comportamiento_escucha(
                cursor, id_artista)
            cat_total, cat_principal, esc_total, esc_principal = _obtener_cobertura_catalogo(
                cursor, id_artista)
            ranking_canciones = _obtener_top_canciones_artista(
                cursor, id_artista, limite_top)

    pct_escucha_rep = porcentaje(total_rep, total_global_rep)
    pct_escucha_tiempo = porcentaje(tiempo_ms, total_global_ms)
    ratio_repeticion = ratio(total_rep, distintas)
    dominacion_top_cancion = porcentaje(top_cancion_rep, total_rep)
    tasa_saltos = porcentaje(saltos, total_rep)
    tasa_finalizacion = porcentaje(finalizadas, total_rep)
    pct_cobertura_total = porcentaje(esc_total, cat_total)
    pct_cobertura_principal = porcentaje(esc_principal, cat_principal)

    artistas_logger.info(
        '[ESTADISTICAS_ARTISTA] --> Metricas calculadas para: %s (%s)',
        nombre_artista, id_artista)

    return {
        'artista': {
            'id': id_artista,
            'nombre': nombre_artista,
        },
        'totales': {
            'reproducciones': total_rep,
            'porcentaje_escucha_reproducciones': pct_escucha_rep,
            'porcentaje_escucha_tiempo': pct_escucha_tiempo,
            'canciones_distintas': distintas,
            'canciones_principales': principales,
            'colaboraciones': colabs,
            'ratio_repeticion': ratio_repeticion,
        },
        'tiempos_ms': {
            'total': tiempo_ms,
            'promedio': prom_ms,
            'maximo': max_ms,
            'minimo': min_ms,
        },
        'actividad': actividad_diaria(tiempo_ms, dias),
        'tops': {
            'cancion_mas_escuchada': {
                'id': top_cancion_id,
                'nombre': top_cancion_nom,
                'reproducciones': top_cancion_rep,
                'tiempo_ms': top_cancion_ms,
                'dominacion_porcentaje': dominacion_top_cancion,
            },
            'album_mas_escuchado': {
                'id': top_album_id,
                'nombre': top_album_nom,
                'reproducciones': top_album_rep,
                'tiempo_ms': top_album_ms,
            },
            'ranking_canciones': ranking_canciones,
        },
        'patrones': {
            'saltos_totales': saltos,
            'tasa_saltos': tasa_saltos,
            'finalizaciones_totales': finalizadas,
            'tasa_finalizacion': tasa_finalizacion,
            'incognito_totales': incognito,
        },
        'cobertura_catalogo': {
            'canciones_historial_total': cat_total,
            'canciones_historial_escuchadas': esc_total,
            'porcentaje_cobertura_total': pct_cobertura_total,
            'canciones_principal_total': cat_principal,
            'canciones_principal_escuchadas': esc_principal,
            'porcentaje_cobertura_principal': pct_cobertura_principal,
        },
    }
