"""Realiza las consultas de análisis por artista en el esquema analisis."""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from datetime import date
from typing import Any, Dict, Optional, Tuple
#--| Mis imports
from src.backend.conexdb import gestionar_conexion
from src.backend.analisis.albumes import album_favorito
from src.backend.analisis.canciones import ranking_canciones_artista
from src.backend.analisis.metricas import (
    COMPORTAMIENTO_SQL, RANGO_SQL, Rango, actividad_diaria, porcentaje, ratio,
)
from src.backend.logs import logger_personalizado
#----| Variables importantes
artistas_logger = logger_personalizado('ARTISTAS', 'artistas.log')



## -- ## -- ## -- ## --| FUNCIONES PRIVADAS |-- ## -- ## -- ## -- ##
#----| ID y Nombre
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

#----| Reproducciones y tiempo TOTAL
def _obtener_totales_globales(cursor, rango: Rango) -> Tuple[int, int]:
    """Obtiene el total de reproducciones y tiempo global en ms para porcentajes."""
    cursor.execute("""
        SELECT
            COUNT(*)::BIGINT AS total_reproducciones,
            COALESCE(SUM(ms_played), 0)::BIGINT AS tiempo_total_ms
        FROM analisis.v_reproduccion_efectiva r WHERE TRUE
    """ + (RANGO_SQL if rango else ''), rango or ())
    fila = cursor.fetchone()
    return fila if fila else (0, 0)

#----| Estadísticas TOTALES
def _obtener_totales_artista(
        cursor, id_artista: int) -> tuple:
    """Calcula totales, tiempo acumulado, promedio, maximo y minimo del artista."""
    cursor.execute(
        """
        SELECT
            COUNT(*)::BIGINT AS total_reproducciones,
            COALESCE(SUM(r.ms_played), 0)::BIGINT AS tiempo_total_ms,
            COALESCE(AVG(r.ms_played), 0)::DOUBLE PRECISION AS promedio_ms,
            COALESCE(MAX(r.ms_played), 0)::BIGINT AS max_ms,
            COALESCE(MIN(r.ms_played), 0)::BIGINT AS min_ms,
            COUNT(DISTINCT r.ts::DATE)::BIGINT AS dias_activos, """ + COMPORTAMIENTO_SQL + """
        FROM analisis.v_reproduccion_efectiva r
        JOIN analisis.artista_cancion ac ON ac.id_cancion = r.id_cancion
        LEFT JOIN analisis.dim_contexto ctx ON ctx.id_contexto = r.id_contexto
        WHERE ac.id_artista = %s
        """, (id_artista, ))
    return cursor.fetchone()

#----| Numero canciones distintas - principales + colaboraciones
def _obtener_metricas_canciones(cursor,
                                id_artista: int,
                                rango: tuple[date, date] | None = None) -> Tuple[int, int, int]:
    """Cuenta grabaciones distintas y las separa por tipo de crédito.

    Si el artista es principal en alguna publicación escuchada de la grabación,
    esta cuenta una vez como principal. El resto se clasifica como colaboración.
    """
    fechas = RANGO_SQL if rango else ''
    cursor.execute(
        """
        WITH por_grabacion AS (
            SELECT vi.id_cancion_identidad,
                   BOOL_OR(ac.orden_credito = 0) AS principal
            FROM analisis.v_reproduccion_efectiva r
            JOIN analisis.v_cancion_identidad vi ON vi.id_cancion = r.id_cancion
            JOIN analisis.artista_cancion ac ON ac.id_cancion = r.id_cancion
            WHERE ac.id_artista = %s """ + fechas + """
            GROUP BY vi.id_cancion_identidad
        )
        SELECT
            COUNT(*)::BIGINT AS canciones_distintas,
            COUNT(*) FILTER (WHERE principal IS TRUE)::BIGINT AS canciones_principales,
            COUNT(*) FILTER (WHERE principal IS NOT TRUE)::BIGINT AS colaboraciones
        FROM por_grabacion
        """, (id_artista, *(rango or ())))
    fila = cursor.fetchone()
    return fila if fila else (0, 0, 0)


## -- ## -- ## -- ## --| FUNCIÓN PÚBLICA |-- ## -- ## -- ## -- ##
def cobertura_artista(cursor, id_artista: int, rango: tuple[date, date] | None = None) -> dict:
    """Acota las escuchas al periodo sin reducir el catálogo de referencia.

    El catálogo agrupa todas las publicaciones de cada grabación. El rango
    solo limita las escuchas, por lo que ambos porcentajes conservan su base
    al comparar periodos.

    Diccionario:
        - canciones_historial_total: grabaciones del catálogo del artista.
        - canciones_historial_escuchadas: grabaciones escuchadas en la selección.
        - porcentaje_cobertura_total: parte del catálogo que se ha escuchado.
        - canciones_principal_total: grabaciones con crédito principal.
        - canciones_principal_escuchadas: grabaciones principales escuchadas.
        - porcentaje_cobertura_principal: parte escuchada del catálogo principal.
    """
    fechas = RANGO_SQL if rango else ''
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
            FROM analisis.v_reproduccion_efectiva r
            JOIN analisis.v_cancion_identidad vi ON vi.id_cancion = r.id_cancion
            JOIN analisis.artista_cancion ac ON ac.id_cancion = r.id_cancion
            WHERE ac.id_artista = %s """ + fechas + """
        )
        SELECT
            COUNT(*)::BIGINT AS total_catalogo,
            COUNT(*) FILTER (WHERE c.principal IS TRUE)::BIGINT AS catalogo_principal,
            COUNT(e.id_cancion_identidad)::BIGINT AS escuchadas,
            COUNT(e.id_cancion_identidad) FILTER (WHERE c.principal IS TRUE)::BIGINT
                AS escuchadas_principal
        FROM catalogo c
        LEFT JOIN escuchadas e USING (id_cancion_identidad)
        """, (id_artista, id_artista, *(rango or ())))
    total, principales, escuchadas, escuchadas_principales = cursor.fetchone() or (0, 0, 0, 0)
    return {
        'canciones_historial_total': total,
        'canciones_historial_escuchadas': escuchadas,
        'porcentaje_cobertura_total': porcentaje(escuchadas, total),
        'canciones_principal_total': principales,
        'canciones_principal_escuchadas': escuchadas_principales,
        'porcentaje_cobertura_principal': porcentaje(escuchadas_principales, principales),
    }


def resumen_artista(cursor, id_artista: int, total_rep: int, tiempo_ms: int,
                    patrones: tuple, canciones: list, album: tuple,
                    rango: Rango = None, distintas_periodo: int | None = None) -> dict:
    """Construye las métricas de artista a partir de los agregados ya consultados.

    Calcula el peso del artista respecto a todas las escuchas del mismo intervalo.
    La ficha histórica incluye los ID de los favoritos. El resumen temporal
    incluye los bucles y saltos de la canción favorita.
    """
    global_rep, global_ms = _obtener_totales_globales(cursor, rango)
    distintas, principales, colabs = _obtener_metricas_canciones(cursor, id_artista, rango)
    if distintas_periodo is not None:
        distintas = distintas_periodo
    saltos, finalizadas, incognito = patrones
    cid, nombre, rep, ms, bucles, saltos_top = (
        canciones[0] if canciones else (None, None, 0, 0, 0, 0))
    favorita = {'nombre': nombre, 'reproducciones': rep, 'tiempo_ms': ms,
                'dominacion_porcentaje': porcentaje(rep, total_rep)}
    nombre_album, rep_album, ms_album = album[-3:]
    favorito = {'nombre': nombre_album, 'reproducciones': rep_album, 'tiempo_ms': ms_album}
    totales = {
        'ratio_repeticion': ratio(total_rep, distintas),
        'porcentaje_escucha_reproducciones': porcentaje(total_rep, global_rep),
        'porcentaje_escucha_tiempo': porcentaje(tiempo_ms, global_ms),
        'canciones_principales': principales,
        'colaboraciones': colabs,
    }
    if rango is None:
        favorita['id'] = cid
        favorito['id'] = album[0]
        totales.update(reproducciones=total_rep, canciones_distintas=distintas)
    else:
        favorita.update(bucles=bucles, saltos=saltos_top)
    return {
        'totales': totales,
        'tops': {'cancion_mas_escuchada': favorita, 'album_mas_escuchado': favorito,
                 'ranking_canciones': [fila[1:] for fila in canciones]},
        'patrones': {
            'saltos_totales': saltos,
            'tasa_saltos': porcentaje(saltos, total_rep),
            'finalizaciones_totales': finalizadas,
            'tasa_finalizacion': porcentaje(finalizadas, total_rep),
            'incognito_totales': incognito,
        },
        'cobertura_catalogo': cobertura_artista(cursor, id_artista, rango),
    }


def obtener_estadisticas_artistas(id_artista: int, limite_top: int = 5) -> Dict[str, Any]:
    """Calcula la ficha del artista para todo el historial.

    Args:
        id_artista: Identificador del artista en dim_artista.
        limite_top: Máximo de canciones del ranking por reproducciones.
    Returns:
        Datos del artista, escuchas, tiempos, actividad, favoritos, patrones
        y cobertura. Si el artista no existe devuelve {}.
    """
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

            valores = _obtener_totales_artista(cursor, id_artista)
            rep, ms, promedio, maximo, minimo, dias = valores[:6]
            canciones, _ = ranking_canciones_artista(cursor, id_artista, limite_top)
            album = album_favorito(cursor, id_artista)
            resumen = resumen_artista(cursor, id_artista, rep, ms, valores[6:], canciones, album)

    artistas_logger.info(
        '[ESTADISTICAS_ARTISTA] --> Metricas calculadas para: %s (%s)',
        info_artista[1], id_artista)
    return {
        'artista': {'id': id_artista, 'nombre': info_artista[1]},
        'tiempos_ms': {'total': ms, 'promedio': promedio, 'maximo': maximo, 'minimo': minimo},
        'actividad': actividad_diaria(ms, dias),
        **resumen,
    }
