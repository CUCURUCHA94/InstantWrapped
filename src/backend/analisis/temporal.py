"""Consultas de tendencias de escucha por fecha y franja horaria"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from datetime import date
from typing import Any, Dict, List, Optional, Tuple
#--| Mis imports
from src.backend.conexdb import gestionar_conexion


#----| Rango de fechas realmente disponible en el historial
def _obtener_rango_disponible(
        cursor) -> Tuple[Optional[date], Optional[date]]:
    """Obtiene el primer y ultimo dia con reproducciones."""
    cursor.execute("""
        SELECT MIN(ts)::DATE, MAX(ts)::DATE
        FROM analisis.reproduccion
    """)
    fila = cursor.fetchone()
    return fila if fila else (None, None)


#----| Totales de reproducciones y tiempo para el periodo seleccionado
def _obtener_totales(cursor, desde: date, hasta: date,
                     id_artista: Optional[int]
                     ) -> Tuple[int, int, int, int, int, float, int, int]:
    """Calcula totales de reproducciones y tiempo dentro del intervalo."""
    cursor.execute(
        """
        WITH filtradas AS (
            SELECT r.id_cancion, r.ms_played
            FROM analisis.reproduccion r
            WHERE r.ts >= %s::DATE
              AND r.ts < %s::DATE + INTERVAL '1 day'
              AND (
                  %s::BIGINT IS NULL
                  OR EXISTS (
                      SELECT 1
                      FROM analisis.artista_cancion ac
                      WHERE ac.id_cancion = r.id_cancion
                        AND ac.id_artista = %s
                  )
              )
        )
        SELECT
            COUNT(*)::BIGINT AS reproducciones,
            COUNT(DISTINCT f.id_cancion)::BIGINT AS canciones_distintas,
            (
                SELECT COUNT(DISTINCT ac.id_artista)::BIGINT
                FROM filtradas fa
                JOIN analisis.artista_cancion ac ON ac.id_cancion = fa.id_cancion
            ) AS artistas_distintos,
            (
                SELECT COUNT(DISTINCT ca.id_album)::BIGINT
                FROM filtradas fa
                JOIN analisis.cancion_album ca ON ca.id_cancion = fa.id_cancion
            ) AS albumes_distintos,
            COALESCE(SUM(f.ms_played), 0)::BIGINT AS tiempo_total_ms,
            COALESCE(AVG(f.ms_played), 0)::DOUBLE PRECISION AS promedio_ms,
            COALESCE(MAX(f.ms_played), 0)::BIGINT AS maximo_ms,
            COALESCE(MIN(f.ms_played), 0)::BIGINT AS minimo_ms
        FROM filtradas f
        """, (desde, hasta, id_artista, id_artista))
    fila = cursor.fetchone()
    return fila if fila else (0, 0, 0, 0, 0, 0.0, 0, 0)


#----| Convierte la fila agregada en los grupos de metricas de la API
def _formatear_totales_temporales(
        valores: Tuple[int, int, int, int, int, float, int, int]
        ) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Separa conteos y duraciones y calcula el porcentaje de repetición."""
    (reproducciones, canciones, artistas, albumes, tiempo_total_ms,
     promedio_ms, maximo_ms, minimo_ms) = valores
    porcentaje_bucle = (
        round(100.0 - (canciones / reproducciones * 100.0), 2)
        if reproducciones > 0 else 0.0
    )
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


#----| Momentos de escucha durante el intervalo
def _obtener_momentos(cursor, desde: date, hasta: date,
                      id_artista: Optional[int]) -> Dict[str, Any]:
    """Calcula horas, días y meses con más reproducciones en el intervalo."""
    filtro_artista = """
        AND (
            %s::BIGINT IS NULL
            OR EXISTS (
                SELECT 1
                FROM analisis.artista_cancion ac
                WHERE ac.id_cancion = r.id_cancion
                  AND ac.id_artista = %s
            )
        )
    """
    parametros = (desde, hasta, id_artista, id_artista)
    cursor.execute(
        """
        SELECT EXTRACT(HOUR FROM r.ts)::INT AS hora, COUNT(*)::BIGINT AS total
        FROM analisis.reproduccion r
        WHERE r.ts >= %s::DATE
          AND r.ts < %s::DATE + INTERVAL '1 day'
        """ + filtro_artista + """
        GROUP BY hora
        ORDER BY total DESC, hora ASC
        LIMIT 1
        """, parametros)
    fila_hora = cursor.fetchone()

    cursor.execute(
        """
        SELECT f.nombre_dia_semana, COUNT(*)::BIGINT AS total
        FROM analisis.reproduccion r
        JOIN analisis.dim_fecha f ON f.id_fecha = r.id_fecha
        WHERE r.ts >= %s::DATE
          AND r.ts < %s::DATE + INTERVAL '1 day'
        """ + filtro_artista + """
        GROUP BY f.nombre_dia_semana
        ORDER BY total DESC, f.nombre_dia_semana ASC
        LIMIT 1
        """, parametros)
    fila_dia = cursor.fetchone()

    cursor.execute(
        """
        SELECT f.nombre_mes, COUNT(*)::BIGINT AS total
        FROM analisis.reproduccion r
        JOIN analisis.dim_fecha f ON f.id_fecha = r.id_fecha
        WHERE r.ts >= %s::DATE
          AND r.ts < %s::DATE + INTERVAL '1 day'
        """ + filtro_artista + """
        GROUP BY f.nombre_mes
        ORDER BY total DESC, f.nombre_mes ASC
        LIMIT 1
        """, parametros)
    fila_mes = cursor.fetchone()

    cursor.execute(
        """
        SELECT
            COUNT(*) FILTER (WHERE f.finde IS TRUE)::BIGINT AS finde,
            COUNT(*) FILTER (WHERE f.finde IS FALSE)::BIGINT AS entre_semana
        FROM analisis.reproduccion r
        JOIN analisis.dim_fecha f ON f.id_fecha = r.id_fecha
        WHERE r.ts >= %s::DATE
          AND r.ts < %s::DATE + INTERVAL '1 day'
        """ + filtro_artista,
        parametros)
    fila_finde = cursor.fetchone()
    finde, entre_semana = fila_finde if fila_finde else (0, 0)

    return {
        'hora_mas_escuchada': fila_hora[0] if fila_hora else None,
        'dia_semana_mas_escuchado': fila_dia[0] if fila_dia else None,
        'mes_mas_activo': fila_mes[0] if fila_mes else None,
        'finde': finde,
        'entre_semana': entre_semana,
    }


#----| Patrones y plataformas de reproduccion durante el intervalo
def _obtener_patrones(cursor, desde: date, hasta: date,
                      id_artista: Optional[int]) -> Dict[str, Any]:
    """Cuenta shuffle, saltos, incógnito y plataformas."""
    filtro_artista = """
        AND (
            %s::BIGINT IS NULL
            OR EXISTS (
                SELECT 1
                FROM analisis.artista_cancion ac
                WHERE ac.id_cancion = r.id_cancion
                  AND ac.id_artista = %s
            )
        )
    """
    parametros = (desde, hasta, id_artista, id_artista)
    cursor.execute(
        """
        SELECT
            COUNT(*) FILTER (WHERE ctx.shuffle IS TRUE)::BIGINT AS shuffle,
            COUNT(*) FILTER (WHERE ctx.skipped IS TRUE)::BIGINT AS skipped,
            COUNT(*) FILTER (WHERE ctx.incognito IS TRUE)::BIGINT AS incognito,
            COUNT(*) FILTER (
                WHERE ctx.reason_end IN ('trackdone', 'fwdbtn', 'endplay')
                  AND (ctx.skipped IS FALSE OR ctx.skipped IS NULL)
            )::BIGINT AS finalizadas
        FROM analisis.reproduccion r
        LEFT JOIN analisis.dim_contexto ctx ON ctx.id_contexto = r.id_contexto
        WHERE r.ts >= %s::DATE
          AND r.ts < %s::DATE + INTERVAL '1 day'
        """ + filtro_artista,
        parametros)
    fila_patrones = cursor.fetchone()

    cursor.execute(
        """
        SELECT
            COALESCE(ctx.platform, 'desconocida') AS plataforma,
            COUNT(*)::BIGINT AS total
        FROM analisis.reproduccion r
        LEFT JOIN analisis.dim_contexto ctx ON ctx.id_contexto = r.id_contexto
        WHERE r.ts >= %s::DATE
          AND r.ts < %s::DATE + INTERVAL '1 day'
        """ + filtro_artista + """
        GROUP BY plataforma
        ORDER BY total DESC, plataforma ASC
        """, parametros)
    plataformas = cursor.fetchall()
    shuffle, skipped, incognito, finalizadas = (
        fila_patrones if fila_patrones else (0, 0, 0, 0)
    )
    return {
        'plataformas': plataformas,
        'shuffle': shuffle,
        'skipped': skipped,
        'incognito': incognito,
        'finalizadas': finalizadas,
    }


#----| Totales generales usados como base para porcentajes de artista
def _obtener_totales_globales_periodo(
        cursor, desde: date, hasta: date) -> Tuple[int, int]:
    """Calcula reproducciones y tiempo globales en el intervalo."""
    cursor.execute(
        """
        SELECT COUNT(*)::BIGINT, COALESCE(SUM(r.ms_played), 0)::BIGINT
        FROM analisis.reproduccion r
        WHERE r.ts >= %s::DATE
          AND r.ts < %s::DATE + INTERVAL '1 day'
        """, (desde, hasta))
    fila = cursor.fetchone()
    return fila if fila else (0, 0)


#----| Ranking conjunto de canciones para el resumen del artista
def _obtener_ranking_canciones_artista(
        cursor, desde: date, hasta: date, id_artista: int,
        limite: int) -> List[Tuple[str, int, int]]:
    """Combina reproducciones y tiempo por canción dentro del intervalo."""
    cursor.execute(
        """
        SELECT
            c.nombre,
            COUNT(*)::BIGINT AS reproducciones,
            COALESCE(SUM(r.ms_played), 0)::BIGINT AS tiempo_ms
        FROM analisis.reproduccion r
        JOIN analisis.dim_cancion c ON c.id_cancion = r.id_cancion
        WHERE r.ts >= %s::DATE
          AND r.ts < %s::DATE + INTERVAL '1 day'
          AND EXISTS (
              SELECT 1
              FROM analisis.artista_cancion ac
              WHERE ac.id_cancion = r.id_cancion
                AND ac.id_artista = %s
          )
        GROUP BY c.id_cancion, c.nombre
        ORDER BY reproducciones DESC, tiempo_ms DESC, c.nombre ASC
        LIMIT %s
        """, (desde, hasta, id_artista, limite))
    return cursor.fetchall()


#----| Album mas escuchado por el artista dentro del intervalo
def _obtener_album_top_artista_periodo(
        cursor, desde: date, hasta: date,
        id_artista: int) -> Tuple[Optional[str], int, int]:
    """Obtiene el álbum con más reproducciones del artista en el intervalo."""
    cursor.execute(
        """
        SELECT
            al.nombre,
            COUNT(*)::BIGINT AS reproducciones,
            COALESCE(SUM(r.ms_played), 0)::BIGINT AS tiempo_ms
        FROM analisis.reproduccion r
        JOIN analisis.cancion_album ca ON ca.id_cancion = r.id_cancion
        JOIN analisis.dim_album al ON al.id_album = ca.id_album
        WHERE r.ts >= %s::DATE
          AND r.ts < %s::DATE + INTERVAL '1 day'
          AND EXISTS (
              SELECT 1
              FROM analisis.artista_cancion ac
              WHERE ac.id_cancion = r.id_cancion
                AND ac.id_artista = %s
          )
        GROUP BY al.id_album, al.nombre
        ORDER BY reproducciones DESC, tiempo_ms DESC, al.nombre ASC
        LIMIT 1
        """, (desde, hasta, id_artista))
    fila = cursor.fetchone()
    return fila if fila else (None, 0, 0)


#----| Cobertura del catalogo del artista durante el intervalo
def _obtener_cobertura_artista_periodo(
        cursor, desde: date, hasta: date,
        id_artista: int) -> Tuple[int, int, int, int]:
    """Compara las canciones del catálogo con las oídas en el intervalo."""
    cursor.execute(
        """
        SELECT
            COUNT(DISTINCT ac.id_cancion)::BIGINT,
            COUNT(DISTINCT ac.id_cancion)::BIGINT,
            COUNT(DISTINCT r.id_cancion)::BIGINT,
            COUNT(DISTINCT r.id_cancion)::BIGINT
        FROM analisis.artista_cancion ac
        LEFT JOIN analisis.reproduccion r
            ON r.id_cancion = ac.id_cancion
           AND r.ts >= %s::DATE
           AND r.ts < %s::DATE + INTERVAL '1 day'
        WHERE ac.id_artista = %s
        """, (desde, hasta, id_artista))
    fila = cursor.fetchone()
    return fila if fila else (0, 0, 0, 0)


#----| Porcentajes del artista frente al total del mismo intervalo
def _obtener_metricas_artista_periodo(
        cursor, desde: date, hasta: date,
        totales: Dict[str, Any], tiempos: Dict[str, Any]) -> Dict[str, Any]:
    """Calcula repetición y porcentajes globales del artista."""
    globales = _obtener_totales_globales_periodo(cursor, desde, hasta)
    global_reproducciones, global_ms = globales
    reproducciones = totales['reproducciones']
    canciones = totales['canciones_distintas']
    return {
        'ratio_repeticion': round(reproducciones / canciones, 2)
        if canciones else 0.0,
        'porcentaje_escucha_reproducciones': round(
            reproducciones / global_reproducciones * 100, 2)
        if global_reproducciones else 0.0,
        'porcentaje_escucha_tiempo': round(
            tiempos['total'] / global_ms * 100, 2) if global_ms else 0.0,
        'canciones_principales': canciones,
        'colaboraciones': 0,
    }


#----| Tops del artista dentro del mismo intervalo
def _obtener_tops_artista_periodo(
        cursor, desde: date, hasta: date, id_artista: int,
        limite_top: int) -> Dict[str, Any]:
    """Combina canción y álbum más escuchados con el ranking del artista."""
    ranking = _obtener_ranking_canciones_artista(
        cursor, desde, hasta, id_artista, limite_top)
    top_cancion = ranking[0] if ranking else (None, 0, 0)
    album_top = _obtener_album_top_artista_periodo(
        cursor, desde, hasta, id_artista)
    return {
        'cancion_mas_escuchada': {
            'nombre': top_cancion[0],
            'reproducciones': top_cancion[1],
            'tiempo_ms': top_cancion[2],
        },
        'album_mas_escuchado': {
            'nombre': album_top[0],
            'reproducciones': album_top[1],
            'tiempo_ms': album_top[2],
        },
        'ranking_canciones': ranking,
    }


#----| Patrones y cobertura del artista durante el intervalo
def _formatear_patrones_artista_periodo(
        patrones: Dict[str, Any], reproducciones: int) -> Dict[str, Any]:
    """Añade tasas a los conteos de comportamiento filtrados por fecha."""
    return {
        'saltos_totales': patrones['skipped'],
        'tasa_saltos': round(patrones['skipped'] / reproducciones * 100, 2)
        if reproducciones else 0.0,
        'finalizaciones_totales': patrones['finalizadas'],
        'tasa_finalizacion': round(
            patrones['finalizadas'] / reproducciones * 100, 2)
        if reproducciones else 0.0,
        'incognito_totales': patrones['incognito'],
    }


def _formatear_cobertura_artista_periodo(
        valores: Tuple[int, int, int, int]) -> Dict[str, Any]:
    """Calcula la cobertura del catálogo escuchada dentro del periodo."""
    cat_total, cat_principal, esc_total, esc_principal = valores
    return {
        'canciones_historial_total': cat_total,
        'canciones_historial_escuchadas': esc_total,
        'porcentaje_cobertura_total': round(
            esc_total / cat_total * 100, 2) if cat_total else 0.0,
        'canciones_principal_total': cat_principal,
        'canciones_principal_escuchadas': esc_principal,
        'porcentaje_cobertura_principal': round(
            esc_principal / cat_principal * 100, 2)
        if cat_principal else 0.0,
    }


#----| Estadisticas del artista con denominadores del mismo intervalo
def _obtener_resumen_artista_periodo(
        cursor, rango: Tuple[date, date], id_artista: int,
        resultados: Dict[str, Any], limite_top: int) -> Dict[str, Any]:
    """Devuelve métricas comparables con el resumen individual del artista."""
    desde, hasta = rango
    totales = resultados['totales']
    tiempos = resultados['tiempos_ms']
    patrones = resultados['patrones']
    artista = {
        'totales': _obtener_metricas_artista_periodo(
            cursor, desde, hasta, totales, tiempos),
        'tops': _obtener_tops_artista_periodo(
            cursor, desde, hasta, id_artista, limite_top),
        'patrones': _formatear_patrones_artista_periodo(
            patrones, totales['reproducciones']),
        'cobertura_catalogo': _formatear_cobertura_artista_periodo(
            _obtener_cobertura_artista_periodo(
                cursor, desde, hasta, id_artista)),
    }
    artist_tops = artista['tops']
    artist_tops['cancion_mas_escuchada']['dominacion_porcentaje'] = round(
        artist_tops['cancion_mas_escuchada']['reproducciones']
        / totales['reproducciones'] * 100, 2
    ) if totales['reproducciones'] else 0.0
    return artista


#----| Serie con reproducciones y tiempo por dia o mes
def _obtener_serie(cursor, desde: date, hasta: date, granularidad: str,
                   id_artista: Optional[int]) -> List[Tuple[str, int, int]]:
    """Agrupa el historial y conserva periodos sin reproducciones."""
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
        LEFT JOIN analisis.reproduccion r
            ON r.ts >= p.periodo
           AND r.ts < p.periodo + %s::INTERVAL
           AND r.ts >= %s::DATE
           AND r.ts < %s::DATE + INTERVAL '1 day'
           AND (
               %s::BIGINT IS NULL
               OR EXISTS (
                   SELECT 1
                   FROM analisis.artista_cancion ac
                   WHERE ac.id_cancion = r.id_cancion
                     AND ac.id_artista = %s
               )
           )
        GROUP BY p.periodo
        ORDER BY p.periodo
        """, (campo_fecha, desde, campo_fecha, hasta, unidad, formato,
              unidad, desde, hasta, id_artista, id_artista))
    return cursor.fetchall()


#----| Ranking de canciones dentro del periodo
def _obtener_tops_canciones(cursor, desde: date, hasta: date,
                            id_artista: Optional[int], limite: int
                            ) -> Dict[str, List[Tuple[str, int]]]:
    """Calcula tops de canciones por reproducciones y tiempo."""
    filtro_artista = """
        AND (
            %s::BIGINT IS NULL
            OR EXISTS (
                SELECT 1
                FROM analisis.artista_cancion ac
                WHERE ac.id_cancion = r.id_cancion
                  AND ac.id_artista = %s
            )
        )
    """
    parametros = (desde, hasta, id_artista, id_artista, limite)
    cursor.execute(
        """
        SELECT c.nombre, COUNT(*)::BIGINT AS total
        FROM analisis.reproduccion r
        JOIN analisis.dim_cancion c ON c.id_cancion = r.id_cancion
        WHERE r.ts >= %s::DATE
          AND r.ts < %s::DATE + INTERVAL '1 day'
        """ + filtro_artista + """
        GROUP BY c.id_cancion, c.nombre
        ORDER BY total DESC, c.nombre ASC
        LIMIT %s
        """, parametros)
    por_reproducciones = cursor.fetchall()

    cursor.execute(
        """
        SELECT c.nombre, COALESCE(SUM(r.ms_played), 0)::BIGINT AS total
        FROM analisis.reproduccion r
        JOIN analisis.dim_cancion c ON c.id_cancion = r.id_cancion
        WHERE r.ts >= %s::DATE
          AND r.ts < %s::DATE + INTERVAL '1 day'
        """ + filtro_artista + """
        GROUP BY c.id_cancion, c.nombre
        ORDER BY total DESC, c.nombre ASC
        LIMIT %s
        """, parametros)
    por_tiempo = cursor.fetchall()
    return {
        'reproducciones': por_reproducciones,
        'tiempo_ms': por_tiempo,
    }


#----| Ranking de artistas dentro del periodo
def _obtener_tops_artistas(cursor, desde: date, hasta: date,
                           limite: int,
                           id_artista: Optional[int]
                           ) -> Dict[str, List[Tuple[str, int]]]:
    """Calcula los tops de artistas respetando el filtro seleccionado."""
    filtro_artista = """
        AND (
            %s::BIGINT IS NULL
            OR EXISTS (
                SELECT 1
                FROM analisis.artista_cancion artista_filtrado
                WHERE artista_filtrado.id_cancion = r.id_cancion
                  AND artista_filtrado.id_artista = %s
            )
        )
    """
    parametros = (desde, hasta, id_artista, id_artista, limite)
    cursor.execute(
        """
        SELECT a.nombre, COUNT(*)::BIGINT AS total
        FROM analisis.reproduccion r
        JOIN analisis.artista_cancion ac ON ac.id_cancion = r.id_cancion
        JOIN analisis.dim_artista a ON a.id_artista = ac.id_artista
        WHERE r.ts >= %s::DATE
          AND r.ts < %s::DATE + INTERVAL '1 day'
        """ + filtro_artista + """
        GROUP BY a.id_artista, a.nombre
        ORDER BY total DESC, a.nombre ASC
        LIMIT %s
        """, parametros)
    por_reproducciones = cursor.fetchall()

    cursor.execute(
        """
        SELECT a.nombre, COALESCE(SUM(r.ms_played), 0)::BIGINT AS total
        FROM analisis.reproduccion r
        JOIN analisis.artista_cancion ac ON ac.id_cancion = r.id_cancion
        JOIN analisis.dim_artista a ON a.id_artista = ac.id_artista
        WHERE r.ts >= %s::DATE
          AND r.ts < %s::DATE + INTERVAL '1 day'
        """ + filtro_artista + """
        GROUP BY a.id_artista, a.nombre
        ORDER BY total DESC, a.nombre ASC
        LIMIT %s
        """, parametros)
    por_tiempo = cursor.fetchall()
    return {
        'reproducciones': por_reproducciones,
        'tiempo_ms': por_tiempo,
    }


#----| Reproducciones agrupadas por dia de semana y hora
def _obtener_mapa_calor(cursor, desde: date, hasta: date,
                        id_artista: Optional[int]) -> List[Tuple[int, int, int]]:
    """Devuelve los conteos de las 168 combinaciones posibles."""
    cursor.execute(
        """
        SELECT
            EXTRACT(ISODOW FROM r.ts)::INT AS dia_semana,
            EXTRACT(HOUR FROM r.ts)::INT AS hora,
            COUNT(*)::BIGINT AS total
        FROM analisis.reproduccion r
        WHERE r.ts >= %s::DATE
          AND r.ts < %s::DATE + INTERVAL '1 day'
          AND (
              %s::BIGINT IS NULL
              OR EXISTS (
                  SELECT 1
                  FROM analisis.artista_cancion ac
                  WHERE ac.id_cancion = r.id_cancion
                    AND ac.id_artista = %s
              )
          )
        GROUP BY dia_semana, hora
        ORDER BY dia_semana, hora
        """, (desde, hasta, id_artista, id_artista))
    return cursor.fetchall()


#----| Agrega resultados de consultas para un mismo periodo
def _obtener_analisis_periodo(cursor, rango: Tuple[date, date],
                              granularidad: str,
                              id_artista: Optional[int],
                              limite_top: int) -> Dict[str, Any]:
    """Calcula totales, series, rankings y mapa de calor."""
    totales, tiempos = _formatear_totales_temporales(
        _obtener_totales(cursor, rango[0], rango[1], id_artista))
    serie = _obtener_serie(cursor, rango[0], rango[1], granularidad, id_artista)
    tops_canciones = _obtener_tops_canciones(
        cursor, rango[0], rango[1], id_artista, limite_top)
    tops_artistas = _obtener_tops_artistas(
        cursor, rango[0], rango[1], limite_top, id_artista)
    mapa_calor = _obtener_mapa_calor(
        cursor, rango[0], rango[1], id_artista)
    momentos = _obtener_momentos(
        cursor, rango[0], rango[1], id_artista)
    patrones = _obtener_patrones(
        cursor, rango[0], rango[1], id_artista)
    resultado = {
        'totales': totales,
        'tiempos_ms': tiempos,
        'serie_temporal': [{
            'periodo': periodo,
            'reproducciones': reproducciones,
            'tiempo_ms': tiempo_ms,
        } for periodo, reproducciones, tiempo_ms in serie],
        'tops': {
            'canciones_reproducciones': tops_canciones['reproducciones'],
            'canciones_tiempo_ms': tops_canciones['tiempo_ms'],
            'artistas_reproducciones': tops_artistas['reproducciones'],
            'artistas_tiempo_ms': tops_artistas['tiempo_ms'],
        },
        'momentos': momentos,
        'patrones': patrones,
    }
    artista = (
        _obtener_resumen_artista_periodo(
            cursor, rango, id_artista, resultado, limite_top)
        if id_artista is not None else None
    )
    resultado['artista'] = artista
    resultado['mapa_calor'] = [{
            'dia_semana': dia_semana,
            'hora': hora,
            'total': total,
        } for dia_semana, hora, total in mapa_calor]
    return resultado


#----| Analisis temporal global o filtrado por artista
def obtener_estadisticas_temporales(
        desde: Optional[date] = None,
        hasta: Optional[date] = None,
        granularidad: str = 'mes',
        id_artista: Optional[int] = None,
        limite_top: int = 10) -> Dict[str, Any]:
    """Agrupa reproducciones por periodo, rankings y franjas horarias."""
    if granularidad not in ('dia', 'mes'):
        raise ValueError('La granularidad debe ser dia o mes.')
    if desde is not None and hasta is not None and desde > hasta:
        raise ValueError('La fecha inicial debe ser anterior a la fecha final.')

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
                    'serie_temporal': [],
                    'tops': {
                        'canciones_reproducciones': [],
                        'canciones_tiempo_ms': [],
                        'artistas_reproducciones': [],
                        'artistas_tiempo_ms': [],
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
                    'mapa_calor': [],
                }

            fecha_desde = desde or disponible_desde
            fecha_hasta = hasta or disponible_hasta
            resultados = _obtener_analisis_periodo(
                cursor,
                (fecha_desde, fecha_hasta),
                granularidad,
                id_artista,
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
