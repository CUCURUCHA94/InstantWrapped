"""Consultas de tendencias de escucha por fecha y franja horaria"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from datetime import date
from typing import Any, Dict, List, Optional, Tuple
#--| Mis imports
from src.backend.conexdb import gestionar_conexion
from src.backend.analisis.artistas import resumen_artista
from src.backend.analisis.canciones import (
    filtro_cancion, ranking_canciones_artista, resumen_cancion,
)
from src.backend.analisis.albumes import ALBUM_SPOTIFY_JOIN_SQL, ALBUM_SPOTIFY_SQL, rankings_albumes
from src.backend.analisis.metricas import (
    FILTRO_ARTISTA_SQL, RANGO_SQL, actividad_diaria, momentos_escucha,
    obtener_patrones, porcentaje_repeticion, rankings,
)


## -- ## -- ## -- ## --| CONSULTAS PRIVADAS |-- ## -- ## -- ## -- ##
#----| Rango de fechas realmente disponible en el historial
def _obtener_rango_disponible(
        cursor) -> Tuple[Optional[date], Optional[date]]:
    """Obtiene el primer y último día del historial antes de filtrar por entidad."""
    cursor.execute("""
        SELECT MIN(ts)::DATE, MAX(ts)::DATE
        FROM analisis.v_reproduccion_efectiva
    """)
    fila = cursor.fetchone()
    return fila if fila else (None, None)


def _filtro_reproducciones(
        filtros: Tuple[Optional[int], ...]
        ) -> Tuple[str, Tuple[int, ...]]:
    """Construye el único filtro opcional por artista, canción o álbum."""
    id_artista, id_cancion = filtros[:2]
    id_album = filtros[2] if len(filtros) > 2 else None
    if sum(value is not None for value in (id_artista, id_cancion, id_album)) > 1:
        raise ValueError('Indica un artista, canción o álbum, no más de uno.')
    if id_cancion is not None:
        return filtro_cancion(por_pista=True), (id_cancion,)
    if id_artista is not None:
        return FILTRO_ARTISTA_SQL, (id_artista,)
    if id_album is not None:
        return """
            AND EXISTS (
                SELECT 1
                FROM analisis.dim_cancion c
                """ + ALBUM_SPOTIFY_JOIN_SQL + """
                WHERE c.id_cancion = r.id_cancion
                  AND al.id_album = %s
                  AND """ + ALBUM_SPOTIFY_SQL + """
            )
        """, (id_album,)
    return '', ()


#----| Totales de reproducciones y tiempo para el periodo seleccionado
def _obtener_totales(cursor, condicion: str, parametros: tuple, *, incluir_fechas: bool) -> tuple:
    """Calcula los totales del periodo para las escuchas con identidad de canción.

    Los créditos y álbumes se cuentan por separado para que una colaboración
    no multiplique el tiempo. La ficha de canción utiliza además la primera
    y la última escucha del intervalo.
    """
    extremos = ', MIN(f.ts), MAX(f.ts)' if incluir_fechas else ''
    cursor.execute(
        """
        WITH albumes AS MATERIALIZED (
            SELECT c.id_cancion, al.id_album
            FROM analisis.dim_cancion c
            """ + ALBUM_SPOTIFY_JOIN_SQL + """
            WHERE """ + ALBUM_SPOTIFY_SQL + """
        ), filtradas AS MATERIALIZED (
            SELECT r.id_cancion, vi.id_cancion_identidad,
                   r.ms_played, r.ts
            FROM analisis.v_reproduccion_efectiva r
            JOIN analisis.v_cancion_identidad vi ON vi.id_cancion = r.id_cancion
            """ + condicion + """
        )
        SELECT
            COUNT(*)::BIGINT AS reproducciones,
            COUNT(DISTINCT f.id_cancion_identidad)::BIGINT AS canciones_distintas,
            (
                SELECT COUNT(DISTINCT ac.id_artista)::BIGINT
                FROM filtradas fa
                JOIN analisis.artista_cancion ac ON ac.id_cancion = fa.id_cancion
            ) AS artistas_distintos,
            (
                SELECT COUNT(DISTINCT al.id_album)::BIGINT
                FROM (SELECT DISTINCT id_cancion FROM filtradas) fa
                JOIN albumes al USING (id_cancion)
            ) AS albumes_distintos,
            COALESCE(SUM(f.ms_played), 0)::BIGINT AS tiempo_total_ms,
            COALESCE(AVG(f.ms_played), 0)::DOUBLE PRECISION AS promedio_ms,
            COALESCE(MAX(f.ms_played), 0)::BIGINT AS maximo_ms,
            COALESCE(MIN(f.ms_played), 0)::BIGINT AS minimo_ms,
            COUNT(DISTINCT f.ts::DATE)::BIGINT AS dias_activos """ + extremos + """
        FROM filtradas f
        """, parametros)
    return cursor.fetchone()


#----| Convierte la fila agregada en los grupos de metricas de la API
def _formatear_totales_temporales(
        valores: tuple
        ) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Separa conteos y duraciones y calcula el porcentaje de repetición."""
    (reproducciones, canciones, artistas, albumes, tiempo_total_ms,
     promedio_ms, maximo_ms, minimo_ms) = valores[:8]
    porcentaje_bucle = porcentaje_repeticion(reproducciones, canciones)

    return (
        {
            'reproducciones': reproducciones,
            'canciones_distintas': canciones,
            'artistas_distintos': artistas,
            'albumes_distintos': albumes,
            'porcentaje_bucle': porcentaje_bucle,
        },
        {
            'total': tiempo_total_ms,
            'promedio': promedio_ms,
            'maximo': maximo_ms,
            'minimo': minimo_ms,
        },
    )


#----| Serie con reproducciones y tiempo por dia o mes
def _obtener_serie(
        cursor, rango: tuple[date, date], granularidad: str,
        filtro: str, parametros: tuple
        ) -> List[Tuple[str, int, int]]:
    """Devuelve una fila por día o mes, incluidos los intervalos sin escuchas.

    La serie empieza al inicio de la unidad elegida. El filtro del LEFT JOIN
    recorta las escuchas de los meses parciales a las fechas solicitadas.
    """
    campo_fecha = 'day' if granularidad == 'dia' else 'month'
    unidad = '1 day' if granularidad == 'dia' else '1 month'
    formato = 'YYYY-MM-DD' if granularidad == 'dia' else 'YYYY-MM'
    cursor.execute(
        """
        WITH periodos AS (
            SELECT generate_series(
                date_trunc(%s, %s::TIMESTAMP),
                date_trunc(%s, %s::TIMESTAMP),
                %s::INTERVAL
            ) AS periodo
        )
        SELECT
            TO_CHAR(p.periodo, %s) AS periodo,
            COUNT(r.id_reproduccion)::BIGINT,
            COALESCE(SUM(r.ms_played), 0)::BIGINT
        FROM periodos p
        LEFT JOIN analisis.v_reproduccion_efectiva r
            ON r.ts >= p.periodo
           AND r.ts < p.periodo + %s::INTERVAL
        """ + filtro + """
        GROUP BY p.periodo
        ORDER BY p.periodo
        """, (campo_fecha, rango[0], campo_fecha, rango[1], unidad, formato,
              unidad, *parametros))
    return cursor.fetchall()


#----| Reproducciones agrupadas por dia de semana y hora
def _obtener_mapa_calor(cursor, condicion: str, parametros: tuple) -> list[tuple[int, int, int]]:
    """Cuenta las escuchas por día ISO y hora. Solo devuelve las franjas con datos."""
    cursor.execute(
        """
        SELECT
            EXTRACT(ISODOW FROM r.ts)::INT AS dia_semana,
            EXTRACT(HOUR FROM r.ts)::INT AS hora,
            COUNT(*)::BIGINT AS total
        FROM analisis.v_reproduccion_efectiva r
        """ + condicion + """
        GROUP BY dia_semana, hora
        ORDER BY dia_semana, hora
        """, parametros)
    return cursor.fetchall()


def _actividad_periodo(tiempo_ms: int, dias: int, serie: List[Tuple]) -> Dict:
    """Agrupa la serie por mes y desempata por el mes más antiguo."""
    meses = {}
    for periodo, reproducciones, duracion in serie:
        if not reproducciones:
            continue
        mes = periodo[:7]
        meses[mes] = meses.get(mes, 0) + duracion
    mejor = min(meses, key=lambda mes: (-meses[mes], mes)) if meses and dias else None
    return {
        **actividad_diaria(tiempo_ms, dias),
        'mes_mayor_tiempo': (
            {'periodo': mejor, 'tiempo_ms': meses[mejor]} if mejor else None),
    }


#----| Agrega resultados de consultas para un mismo periodo
def _obtener_analisis_periodo(cursor, rango: Tuple[date, date],
                              granularidad: str,
                              filtros: Tuple[Optional[int], ...],
                              limite_top: int) -> Dict[str, Any]:
    """Reutiliza el intervalo y el filtro de entidad en todas las consultas.

    Las fichas reciben los totales y patrones del periodo. Para un artista,
    la tabla de canciones y el top por escuchas salen del mismo ranking.
    """
    id_artista, id_cancion = filtros[:2]
    filtro, ids = _filtro_reproducciones(filtros)
    intervalo = RANGO_SQL + filtro
    condicion = 'WHERE TRUE' + intervalo
    parametros = (*rango, *ids)
    valores = _obtener_totales(cursor, condicion, parametros, incluir_fechas=id_cancion is not None)
    totales, tiempos = _formatear_totales_temporales(valores)
    # En la serie el filtro va en el LEFT JOIN para conservar los días sin escuchas.
    serie = _obtener_serie(cursor, rango, granularidad, intervalo, parametros)
    canciones = []
    if id_artista is not None:
        canciones, tiempo = ranking_canciones_artista(cursor, id_artista, limite_top, rango)
        reproducciones = [fila[1:3] for fila in canciones]
    else:
        reproducciones, tiempo = rankings(cursor, 'canciones', limite_top, condicion, parametros)
    rep_artistas, ms_artistas = rankings(cursor, 'artistas', limite_top, condicion, parametros)
    tops = {
        'canciones_reproducciones': reproducciones,
        'canciones_tiempo_ms': tiempo,
        'artistas_reproducciones': rep_artistas,
        'artistas_tiempo_ms': ms_artistas,
    }
    # La vista de canción omite el JOIN de álbumes incluso en ventanas amplias.
    album_top = (None, 0, 0)
    if id_cancion is None:
        tops_albumes, album_top = rankings_albumes(
            cursor, rango, filtro, ids, limite_top, artista=id_artista is not None)
    else:
        tops_albumes = {'reproducciones': [], 'tiempo_ms': []}
    mapa_calor = _obtener_mapa_calor(cursor, condicion, parametros)
    momentos = momentos_escucha(cursor, condicion, parametros)
    patrones = obtener_patrones(cursor, condicion, parametros)
    comportamiento = (patrones['skipped'], patrones['finalizadas'], patrones['incognito'])
    resultado = {
        'totales': totales,
        'tiempos_ms': tiempos,
        'actividad': _actividad_periodo(tiempos['total'], valores[8], serie),
        'serie_temporal': [{
            'periodo': periodo,
            'reproducciones': reproducciones,
            'tiempo_ms': tiempo_ms,
        } for periodo, reproducciones, tiempo_ms in serie],
        'tops': {
            **tops,
            'albumes_reproducciones': tops_albumes['reproducciones'],
            'albumes_tiempo_ms': tops_albumes['tiempo_ms'],
        },
        'momentos': momentos,
        'patrones': patrones,
    }
    resultado['artista'] = (
        resumen_artista(cursor, id_artista, totales['reproducciones'], tiempos['total'],
                        comportamiento, canciones, album_top, rango, totales['canciones_distintas'])
        if id_artista is not None else None
    )
    resultado['mapa_calor'] = [{
            'dia_semana': dia_semana,
            'hora': hora,
            'total': total,
        } for dia_semana, hora, total in mapa_calor]
    resultado['cancion_periodo'] = (
        resumen_cancion(cursor, id_cancion, (valores[0], *valores[4:]), comportamiento, rango)
        if id_cancion is not None else None
    )
    return resultado


## -- ## -- ## -- ## --| FUNCIÓN PÚBLICA |-- ## -- ## -- ## -- ##
#----| Análisis global o filtrado por artista, canción o álbum
# pylint: disable=too-many-arguments,too-many-positional-arguments
def obtener_estadisticas_temporales(
        desde: Optional[date] = None,
        hasta: Optional[date] = None,
        granularidad: str = 'mes',
        id_artista: Optional[int] = None,
        id_cancion: Optional[int] = None,
        id_album: Optional[int] = None,
        limite_top: int = 10) -> Dict[str, Any]:
    """Resume el historial entre dos fechas inclusivas con un único filtro opcional.

    Args:
        desde: Primer día incluido. Por defecto se usa el inicio del historial.
        hasta: Último día incluido. Por defecto se usa el cierre del historial.
        granularidad: Agrupación de la serie por 'dia' o 'mes'.
        id_artista: Incluye las pistas donde figura el artista, también colaboraciones.
        id_cancion: Incluye las publicaciones equivalentes de la grabación.
        id_album: Limita las escuchas a pistas del álbum confirmado por Spotify.
        limite_top: Máximo de filas de cada ranking.
    Returns:
        Rango disponible y consultado, métricas, serie, tops, mapa de calor y
        detalle de artista o canción cuando corresponda.
    """
    if limite_top < 1 or any(i is not None and i < 1 for i in (id_artista, id_cancion, id_album)):
        raise ValueError('Los identificadores y límites deben ser positivos.')
    if granularidad not in ('dia', 'mes'):
        raise ValueError('La granularidad debe ser dia o mes.')
    if desde is not None and hasta is not None and desde > hasta:
        raise ValueError('La fecha inicial debe ser anterior a la fecha final.')
    if sum(i is not None for i in (id_artista, id_cancion, id_album)) > 1:
        raise ValueError('Indica un artista, canción o álbum, no más de uno.')

    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            disponible_desde, disponible_hasta = _obtener_rango_disponible(
                cursor)
            if disponible_desde is None or disponible_hasta is None:
                return {
                    'rango_disponible': {'desde': None, 'hasta': None},
                    'rango': {
                        'desde': None,
                        'hasta': None,
                        'granularidad': granularidad,
                    },
                    'totales': {
                        'reproducciones': 0,
                        'canciones_distintas': 0,
                        'artistas_distintos': 0,
                        'albumes_distintos': 0,
                        'porcentaje_bucle': 0.0,
                    },
                    'tiempos_ms': {
                        'total': 0,
                        'promedio': 0.0,
                        'maximo': 0,
                        'minimo': 0,
                    },
                    'actividad': _actividad_periodo(0, 0, []),
                    'serie_temporal': [],
                    'tops': {
                        'canciones_reproducciones': [],
                        'canciones_tiempo_ms': [],
                        'artistas_reproducciones': [],
                        'artistas_tiempo_ms': [],
                        'albumes_reproducciones': [],
                        'albumes_tiempo_ms': [],
                    },
                    'momentos': {
                        'hora_mas_escuchada': None,
                        'dia_semana_mas_escuchado': None,
                        'mes_mas_activo': None,
                        'finde': 0,
                        'entre_semana': 0,
                    },
                    'patrones': {
                        'plataformas': [],
                        'shuffle': 0,
                        'skipped': 0,
                        'incognito': 0,
                        'finalizadas': 0,
                    },
                    'artista': None,
                    'cancion_periodo': None,
                    'mapa_calor': [],
                }

            fecha_desde = desde or disponible_desde
            fecha_hasta = hasta or disponible_hasta
            if fecha_desde > fecha_hasta:
                raise ValueError('El intervalo no contiene fechas disponibles.')
            resultados = _obtener_analisis_periodo(
                cursor,
                (fecha_desde, fecha_hasta),
                granularidad,
                (id_artista, id_cancion, id_album),
                limite_top,
            )

    return {
        'rango_disponible': {
            'desde': disponible_desde,
            'hasta': disponible_hasta,
        },
        'rango': {
            'desde': fecha_desde,
            'hasta': fecha_hasta,
            'granularidad': granularidad,
        },
        **resultados,
    }
