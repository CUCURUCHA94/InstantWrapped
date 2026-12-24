"""Realiza las consultas de análisis por canción en el esquema analisis"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from typing import Any, Dict, List, Optional, Tuple
#--| Mis imports
from src.backend.conexdb import gestionar_conexion
from src.backend.analisis.album_spotify import (
    ALBUM_FECHA_SQL, ALBUM_NOMBRE_SQL, ALBUM_SPOTIFY_JOIN_SQL, ALBUM_SPOTIFY_SQL,
)
from src.backend.analisis.metricas import SECUENCIA_SQL, porcentaje, ratio
from src.backend.logs import logger_personalizado
#----| Variables importantes
canciones_logger = logger_personalizado('CANCIONES', 'canciones.log')


## -- ## -- ## -- ## --| CONSULTAS PRIVADAS |-- ## -- ## -- ## -- ##
def _obtener_datos_cancion(
    cursor,
    id_cancion: int,
) -> Optional[Tuple[int, str, Optional[int], Optional[bool], Optional[int],
                    Optional[str], Optional[str], int, bool]]:
    """Obtiene los metadatos base de la canción en dim_cancion."""
    cursor.execute(
        """
        SELECT
            vi.id_cancion_identidad,
            c.nombre,
            c.duracion_ms,
            c.explicita,
            c.numero_pista,
            c.artista_principal,
            c.nombre_album,
            vi.pistas_equivalentes,
            vi.agrupada_por_isrc
        FROM analisis.v_cancion_identidad vi
        JOIN analisis.dim_cancion c
          ON c.id_cancion = vi.id_cancion_identidad
        WHERE vi.id_cancion = %s
        """, (id_cancion, ))
    return cursor.fetchone()


def _obtener_totales_cancion(
    cursor,
    id_cancion: int,
) -> Tuple[int, int, float, int, int, int, Optional[Any], Optional[Any]]:
    """Calcula reproducciones, tiempos, días distintos y fechas límite."""
    cursor.execute(
        """
        SELECT
            COUNT(*)::BIGINT AS total_reproducciones,
            COALESCE(SUM(r.ms_played), 0)::BIGINT AS tiempo_total_ms,
            COALESCE(AVG(r.ms_played), 0)::DOUBLE PRECISION AS promedio_ms,
            COALESCE(MAX(r.ms_played), 0)::BIGINT AS max_ms,
            COALESCE(MIN(r.ms_played), 0)::BIGINT AS min_ms,
            COUNT(DISTINCT r.ts::DATE)::BIGINT AS dias_distintos,
            MIN(r.ts) AS primera_escucha,
            MAX(r.ts) AS ultima_escucha
        FROM analisis.reproduccion r

        WHERE r.id_cancion IN (
            SELECT id_cancion FROM analisis.v_cancion_identidad
            WHERE id_cancion_identidad = %s
        )
        """, (id_cancion, ))
    fila = cursor.fetchone()
    return fila if fila else (0, 0, 0.0, 0, 0, 0, None, None)


def _obtener_artistas_cancion(
    cursor,
    id_cancion: int,
) -> List[Tuple[int, str, Optional[int]]]:
    """Obtiene los artistas asociados a la canción."""
    cursor.execute(
        """
        SELECT a.id_artista, a.nombre, MIN(ac.orden_credito)
        FROM analisis.artista_cancion ac
        JOIN analisis.dim_artista a ON a.id_artista = ac.id_artista
        WHERE ac.id_cancion IN (
            SELECT id_cancion FROM analisis.v_cancion_identidad
            WHERE id_cancion_identidad = %s
        )
        GROUP BY a.id_artista, a.nombre
        ORDER BY MIN(ac.orden_credito) NULLS LAST, a.nombre ASC, a.id_artista ASC
        """, (id_cancion, ))
    return cursor.fetchall()


def _obtener_albumes_cancion(
    cursor,
    id_cancion: int,
) -> List[Tuple[int, str, Optional[str], Optional[str]]]:
    """Obtiene los álbumes asociados a la canción."""
    cursor.execute(
        """
        SELECT al.id_album, """ + ALBUM_NOMBRE_SQL + """, 'album', """ + ALBUM_FECHA_SQL + """
        FROM analisis.dim_cancion c
        """ + ALBUM_SPOTIFY_JOIN_SQL + """
        WHERE c.id_cancion IN (
            SELECT id_cancion FROM analisis.v_cancion_identidad
            WHERE id_cancion_identidad = %s
        ) AND """ + ALBUM_SPOTIFY_SQL + """
        ORDER BY 2 ASC, al.id_album ASC
        """, (id_cancion, ))
    return cursor.fetchall()


def _obtener_mes_mas_escuchado(
    cursor,
    id_cancion: int,
) -> Tuple[Optional[int], Optional[int], Optional[str], int, int]:
    """Obtiene el mes con más reproducciones de la canción."""
    cursor.execute(
        """
        SELECT
            EXTRACT(YEAR FROM r.ts)::INT,
            EXTRACT(MONTH FROM r.ts)::INT,
            TO_CHAR(r.ts, 'TMMonth'),
            COUNT(*)::BIGINT AS total_rep,
            COALESCE(SUM(r.ms_played), 0)::BIGINT AS total_ms
        FROM analisis.reproduccion r

        WHERE r.id_cancion IN (
            SELECT id_cancion FROM analisis.v_cancion_identidad
            WHERE id_cancion_identidad = %s
        )
        GROUP BY EXTRACT(YEAR FROM r.ts)::INT,
                 EXTRACT(MONTH FROM r.ts)::INT,
                 TO_CHAR(r.ts, 'TMMonth')
        ORDER BY total_rep DESC, total_ms DESC,
                 EXTRACT(YEAR FROM r.ts)::INT ASC,
                 EXTRACT(MONTH FROM r.ts)::INT ASC
        LIMIT 1
        """, (id_cancion, ))
    fila = cursor.fetchone()
    return fila if fila else (None, None, None, 0, 0)


def _obtener_racha_dias(cursor, id_cancion: int) -> int:
    """Calcula la racha máxima de días consecutivos escuchando la canción."""
    cursor.execute(
        """
        WITH dias AS (
            SELECT DISTINCT r.ts::DATE AS fecha
            FROM analisis.reproduccion r
            WHERE r.id_cancion IN (
                SELECT id_cancion FROM analisis.v_cancion_identidad
                WHERE id_cancion_identidad = %s
            )
        ),
        grupos AS (
            SELECT
                fecha,
                fecha - (ROW_NUMBER() OVER (ORDER BY fecha))::INT AS grupo
            FROM dias
        )
        SELECT COALESCE(MAX(tamano), 0)::BIGINT
        FROM (
            SELECT COUNT(*) AS tamano
            FROM grupos
            GROUP BY grupo
        ) sub
        """, (id_cancion, ))
    fila = cursor.fetchone()
    return int(fila[0]) if fila and fila[0] is not None else 0


def _obtener_reproducciones_en_bucle(cursor, id_cancion: int) -> int:
    """Cuenta cuántas veces se reprodujo la canción de forma consecutiva."""
    cursor.execute(
        """
        WITH secuencia AS (
        """ + SECUENCIA_SQL + """
        )
        SELECT COUNT(*)::BIGINT
        FROM secuencia
        WHERE id_cancion = %s AND cancion_anterior = %s
        """, (id_cancion, id_cancion))
    fila = cursor.fetchone()
    return int(fila[0]) if fila and fila[0] is not None else 0


def _obtener_comportamiento_escucha(
    cursor,
    id_cancion: int,
) -> Tuple[int, int, int]:
    """Obtiene saltos, reproducciones finalizadas y modo incógnito."""
    cursor.execute(
        """
        SELECT
            COALESCE(SUM(CASE WHEN ctx.skipped THEN 1 ELSE 0 END), 0)::BIGINT,
            COALESCE(
                SUM(CASE WHEN ctx.reason_end = 'trackdone' THEN 1 ELSE 0 END),
                0
            )::BIGINT,
            COALESCE(SUM(CASE WHEN ctx.incognito THEN 1 ELSE 0 END), 0)::BIGINT
        FROM analisis.reproduccion r
        LEFT JOIN analisis.dim_contexto ctx ON ctx.id_contexto = r.id_contexto
        WHERE r.id_cancion IN (
            SELECT id_cancion FROM analisis.v_cancion_identidad
            WHERE id_cancion_identidad = %s
        )
        """, (id_cancion, ))
    fila = cursor.fetchone()
    return fila if fila else (0, 0, 0)


## -- ## -- ## -- ## --| FUNCIÓN PÚBLICA |-- ## -- ## -- ## -- ##
def obtener_estadisticas_cancion(id_cancion: int) -> Dict[str, Any]:
    """Obtiene un resumen completo de estadísticas para una canción.

    Args:
        id_cancion: Identificador único de la canción en dim_cancion.
    Returns:
        Diccionario anidado con métricas de la canción, o {} si no existe.
    """
    if id_cancion < 1:
        raise ValueError('El identificador debe ser positivo.')
    canciones_logger.info(
        '[CANCIONES] --> consultando estadisticas para id_cancion: %s',
        id_cancion)

    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            datos = _obtener_datos_cancion(cursor, id_cancion)
            if not datos:
                canciones_logger.warning(
                    '[CANCIONES] --> cancion no encontrada: %s', id_cancion)
                return {}

            totales = _obtener_totales_cancion(cursor, datos[0])
            artistas = _obtener_artistas_cancion(cursor, datos[0])
            albumes = _obtener_albumes_cancion(cursor, datos[0])
            mes_top = _obtener_mes_mas_escuchado(cursor, datos[0])
            racha_dias = _obtener_racha_dias(cursor, datos[0])
            veces_en_bucle = _obtener_reproducciones_en_bucle(
                cursor, datos[0])
            patrones = _obtener_comportamiento_escucha(cursor, datos[0])

    #Desempaquetado y calculos derivados fuera de la conexion
    (cid, nombre, duracion_ms, explicita, numero_pista, artista_principal,
        nombre_album) = datos[:7]
    (total_rep, tiempo_total_ms, promedio_ms, max_ms, min_ms, dias_distintos,
        primera_escucha, ultima_escucha) = totales
    anio_top, mes_num_top, nombre_mes_top, rep_mes_top, ms_mes_top = mes_top
    saltos, finalizadas, incognito = patrones

    media_diaria_rep = ratio(total_rep, dias_distintos)
    media_diaria_ms = ratio(tiempo_total_ms, dias_distintos)
    tasa_saltos = porcentaje(saltos, total_rep)
    tasa_finalizacion = porcentaje(finalizadas, total_rep)
    pertenece_a_album = bool(albumes)
    album_principal = next((nom for _, nom, _, _ in albumes if nom == nombre_album),
                           albumes[0][1] if albumes else None)

    return {
        'cancion': {
            'id': cid,
            'nombre': nombre,
            'duracion_ms': duracion_ms,
            'explicita': explicita,
            'numero_pista': numero_pista,
            'artista_principal': artista_principal,
            'identidad': {
                'publicaciones_equivalentes': datos[7],
                'criterio': ('ISRC y metadatos compatibles' if datos[8]
                             else 'pista individual'),
            },
        },
        'artistas': {
            'total_artistas': len(artistas),
            'lista': [{
                'id': aid,
                'nombre': anom,
                'principal': orden == 0,
            } for aid, anom, orden in artistas],
        },
        'album': {
            'pertenece_a_album': pertenece_a_album,
            'nombre_album_principal': album_principal,
            'albumes': [{
                'id': al_id,
                'nombre': al_nom,
                'tipo': al_tipo,
                'fecha_lanzamiento': al_fecha,
            } for al_id, al_nom, al_tipo, al_fecha in albumes],
        },
        'totales': {
            'reproducciones': total_rep,
            'dias_distintos': dias_distintos,
            'media_diaria_reproducciones': media_diaria_rep,
            'racha_maxima_dias': racha_dias,
            'veces_en_bucle': veces_en_bucle,
            'primera_escucha': primera_escucha,
            'ultima_escucha': ultima_escucha,
        },
        'tiempos_ms': {
            'total': tiempo_total_ms,
            'promedio': round(promedio_ms, 2),
            'maximo': max_ms,
            'minimo': min_ms,
            'media_diaria': media_diaria_ms,
        },
        'mes_mas_escuchado': {
            'anio': anio_top,
            'mes': mes_num_top,
            'nombre_mes': nombre_mes_top,
            'reproducciones': rep_mes_top,
            'tiempo_ms': ms_mes_top,
        },
        'patrones': {
            'saltos': saltos,
            'tasa_saltos': tasa_saltos,
            'finalizadas': finalizadas,
            'tasa_finalizacion': tasa_finalizacion,
            'modo_incognito': incognito,
        },
    }
