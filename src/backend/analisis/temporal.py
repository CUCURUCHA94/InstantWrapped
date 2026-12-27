"""Consultas de tendencias de escucha por fecha y franja horaria"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from datetime import date
from typing import Any, Dict, List, Optional, Tuple
#--| Mis imports
from src.backend.conexdb import gestionar_conexion
from src.backend.analisis.album_spotify import (
    ALBUM_NOMBRE_SQL, ALBUM_SPOTIFY_JOIN_SQL, ALBUM_SPOTIFY_SQL,
)
from src.backend.analisis.metricas import (
    AGRUPAR_PLATAFORMAS_SQL, PATRONES_SQL, PLATAFORMAS_SQL, SECUENCIA_SQL,
    actividad_diaria, porcentaje, porcentaje_repeticion, ratio,
)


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


def _filtro_reproducciones(
        filtros: Tuple[Optional[int], ...]
        ) -> Tuple[str, Tuple[int, ...]]:
    """Construye el único filtro opcional por artista, canción o álbum."""
    id_artista, id_cancion = filtros[:2]
    id_album = filtros[2] if len(filtros) > 2 else None
    if sum(value is not None for value in (id_artista, id_cancion, id_album)) > 1:
        raise ValueError('Indica un artista, canción o álbum, no más de uno.')
    if id_cancion is not None:
        return ''' AND r.id_cancion IN (
            SELECT vi.id_cancion FROM analisis.v_cancion_identidad vi
            WHERE vi.id_cancion_identidad = (
                SELECT id_cancion_identidad
                FROM analisis.v_cancion_identidad WHERE id_cancion = %s
            )
        ) ''', (id_cancion,)
    if id_artista is not None:
        return """
            AND EXISTS (
                SELECT 1
                FROM analisis.artista_cancion ac
                WHERE ac.id_cancion = r.id_cancion
                  AND ac.id_artista = %s
            )
        """, (id_artista,)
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
def _obtener_totales(cursor, desde: date, hasta: date,
                     filtros: Tuple[Optional[int], ...]
                     ) -> Tuple[int, int, int, int, int, float, int, int]:
    """Calcula totales de reproducciones y tiempo dentro del intervalo."""
    filtro, parametros_filtro = _filtro_reproducciones(filtros)
    cursor.execute(
        """
        WITH filtradas AS (
            SELECT r.id_cancion, vi.id_cancion_identidad,
                   r.ms_played, r.ts
            FROM analisis.reproduccion r
            JOIN analisis.v_cancion_identidad vi ON vi.id_cancion = r.id_cancion
            WHERE r.ts >= %s::DATE
              AND r.ts < %s::DATE + INTERVAL '1 day'
        """ + filtro + """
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
                FROM filtradas fa
                JOIN analisis.dim_cancion c ON c.id_cancion = fa.id_cancion
                """ + ALBUM_SPOTIFY_JOIN_SQL + """
                WHERE """ + ALBUM_SPOTIFY_SQL + """
            ) AS albumes_distintos,
            COALESCE(SUM(f.ms_played), 0)::BIGINT AS tiempo_total_ms,
            COALESCE(AVG(f.ms_played), 0)::DOUBLE PRECISION AS promedio_ms,
            COALESCE(MAX(f.ms_played), 0)::BIGINT AS maximo_ms,
            COALESCE(MIN(f.ms_played), 0)::BIGINT AS minimo_ms,
            COUNT(DISTINCT f.ts::DATE)::BIGINT AS dias_activos
        FROM filtradas f
        """, (desde, hasta, *parametros_filtro))
    fila = cursor.fetchone()
    return fila if fila else (0, 0, 0, 0, 0, 0.0, 0, 0)


#----| Convierte la fila agregada en los grupos de metricas de la API
def _formatear_totales_temporales(
        valores: Tuple[int, int, int, int, int, float, int, int]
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


#----| Momentos de escucha durante el intervalo
def _obtener_momentos(cursor, desde: date, hasta: date,
                      filtros: Tuple[Optional[int], ...]
                      ) -> Dict[str, Any]:
    """Calcula horas, días y meses con más reproducciones en el intervalo."""
    filtro, parametros_filtro = _filtro_reproducciones(filtros)
    parametros = (desde, hasta, *parametros_filtro)
    cursor.execute(
        """
        SELECT EXTRACT(HOUR FROM r.ts)::INT AS hora, COUNT(*)::BIGINT AS total
        FROM analisis.reproduccion r
        WHERE r.ts >= %s::DATE
          AND r.ts < %s::DATE + INTERVAL '1 day'
        """ + filtro + """
        GROUP BY hora
        ORDER BY total DESC, hora ASC
        LIMIT 1
        """, parametros)
    fila_hora = cursor.fetchone()

    cursor.execute(
        """
        SELECT TO_CHAR(r.ts, 'TMDay'), COUNT(*)::BIGINT AS total
        FROM analisis.reproduccion r

        WHERE r.ts >= %s::DATE
          AND r.ts < %s::DATE + INTERVAL '1 day'
        """ + filtro + """
        GROUP BY TO_CHAR(r.ts, 'TMDay')
        ORDER BY total DESC, MIN(EXTRACT(ISODOW FROM r.ts)) ASC
        LIMIT 1
        """, parametros)
    fila_dia = cursor.fetchone()

    cursor.execute(
        """
        SELECT TO_CHAR(r.ts, 'TMMonth'), COUNT(*)::BIGINT AS total
        FROM analisis.reproduccion r

        WHERE r.ts >= %s::DATE
          AND r.ts < %s::DATE + INTERVAL '1 day'
        """ + filtro + """
        GROUP BY TO_CHAR(r.ts, 'TMMonth')
        ORDER BY total DESC, MIN(EXTRACT(MONTH FROM r.ts)) ASC
        LIMIT 1
        """, parametros)
    fila_mes = cursor.fetchone()

    cursor.execute(
        """
        SELECT
            COUNT(*) FILTER (WHERE EXTRACT(ISODOW FROM r.ts) IN (6, 7))::BIGINT AS finde,
            COUNT(*) FILTER (WHERE EXTRACT(ISODOW FROM r.ts) NOT IN (6, 7))::BIGINT AS entre_semana
        FROM analisis.reproduccion r

        WHERE r.ts >= %s::DATE
          AND r.ts < %s::DATE + INTERVAL '1 day'
        """ + filtro,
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
                      filtros: Tuple[Optional[int], ...]
                      ) -> Dict[str, Any]:
    """Cuenta shuffle, saltos, incógnito y plataformas."""
    filtro, parametros_filtro = _filtro_reproducciones(filtros)
    parametros = (desde, hasta, *parametros_filtro)
    rango_sql = " AND r.ts >= %s::DATE AND r.ts < %s::DATE + INTERVAL '1 day' "
    cursor.execute(PATRONES_SQL + rango_sql + filtro, parametros)
    fila_patrones = cursor.fetchone()
    cursor.execute(PLATAFORMAS_SQL + rango_sql + filtro +
                   AGRUPAR_PLATAFORMAS_SQL, parametros)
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
        limite: int) -> List[Tuple[str, int, int, int, int]]:
    """Calcula reproducciones, bucles y saltos por canción en el intervalo."""
    cursor.execute(
        """
        WITH secuencia AS (
        """ + SECUENCIA_SQL + """
        ),
        filtradas AS (
            SELECT s.*
            FROM secuencia s
            WHERE s.ts >= %s::DATE
              AND s.ts < %s::DATE + INTERVAL '1 day'
              AND EXISTS (
                  SELECT 1
                  FROM analisis.artista_cancion ac
                  WHERE ac.id_cancion = s.id_cancion_original
                    AND ac.id_artista = %s
              )
        )
        SELECT
            c.nombre,
            COUNT(*)::BIGINT AS reproducciones,
            COALESCE(SUM(f.ms_played), 0)::BIGINT AS tiempo_ms,
            COUNT(*) FILTER (
                WHERE f.id_cancion = f.cancion_anterior
            )::BIGINT AS bucles,
            COUNT(*) FILTER (WHERE ctx.skipped IS TRUE)::BIGINT AS saltos
        FROM filtradas f
        JOIN analisis.dim_cancion c ON c.id_cancion = f.id_cancion
        LEFT JOIN analisis.dim_contexto ctx ON ctx.id_contexto = f.id_contexto
        GROUP BY f.id_cancion, c.nombre
        ORDER BY reproducciones DESC, tiempo_ms DESC, c.nombre ASC, f.id_cancion ASC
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
            MAX(""" + ALBUM_NOMBRE_SQL + """) AS nombre,
            COUNT(*)::BIGINT AS reproducciones,
            COALESCE(SUM(r.ms_played), 0)::BIGINT AS tiempo_ms
        FROM analisis.reproduccion r
        JOIN analisis.dim_cancion c ON c.id_cancion = r.id_cancion
        """ + ALBUM_SPOTIFY_JOIN_SQL + """
        WHERE r.ts >= %s::DATE
          AND r.ts < %s::DATE + INTERVAL '1 day'
          AND """ + ALBUM_SPOTIFY_SQL + """
          AND EXISTS (
              SELECT 1
              FROM analisis.artista_cancion ac
              WHERE ac.id_cancion = r.id_cancion
                AND ac.id_artista = %s
          )
        GROUP BY al.id_album, al.nombre
        ORDER BY reproducciones DESC, tiempo_ms DESC, nombre ASC, al.id_album ASC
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
            WHERE r.ts >= %s::DATE
              AND r.ts < %s::DATE + INTERVAL '1 day'
              AND ac.id_artista = %s
        )
        SELECT COUNT(*)::BIGINT,
               COUNT(*) FILTER (WHERE c.principal IS TRUE)::BIGINT,
               COUNT(e.id_cancion_identidad)::BIGINT,
               COUNT(e.id_cancion_identidad) FILTER
                   (WHERE c.principal IS TRUE)::BIGINT
        FROM catalogo c LEFT JOIN escuchadas e USING (id_cancion_identidad)
        """, (id_artista, desde, hasta, id_artista))
    fila = cursor.fetchone()
    return fila if fila else (0, 0, 0, 0)


#----| Porcentajes del artista frente al total del mismo intervalo
def _obtener_metricas_artista_periodo(
        cursor, desde: date, hasta: date,
        totales: Dict[str, Any], tiempos: Dict[str, Any],
        id_artista: int) -> Dict[str, Any]:
    """Calcula repetición y porcentajes globales del artista."""
    globales = _obtener_totales_globales_periodo(cursor, desde, hasta)
    global_reproducciones, global_ms = globales
    reproducciones = totales['reproducciones']
    canciones = totales['canciones_distintas']
    cursor.execute(
        """
        WITH por_grabacion AS (
            SELECT vi.id_cancion_identidad,
                   BOOL_OR(ac.orden_credito = 0) AS principal
            FROM analisis.reproduccion r
            JOIN analisis.v_cancion_identidad vi ON vi.id_cancion = r.id_cancion
            JOIN analisis.artista_cancion ac ON ac.id_cancion = r.id_cancion
            WHERE r.ts >= %s::DATE
              AND r.ts < %s::DATE + INTERVAL '1 day'
              AND ac.id_artista = %s
            GROUP BY vi.id_cancion_identidad
        )
        SELECT COUNT(*) FILTER (WHERE principal IS TRUE)::BIGINT,
               COUNT(*) FILTER (WHERE principal IS NOT TRUE)::BIGINT
        FROM por_grabacion
        """, (desde, hasta, id_artista))
    principales, colaboraciones = cursor.fetchone() or (0, 0)
    return {
        'ratio_repeticion': ratio(reproducciones, canciones),
        'porcentaje_escucha_reproducciones': porcentaje(reproducciones, global_reproducciones),
        'porcentaje_escucha_tiempo': porcentaje(tiempos['total'], global_ms),
        'canciones_principales': principales,
        'colaboraciones': colaboraciones,
    }


#----| Tops del artista dentro del mismo intervalo
def _obtener_tops_artista_periodo(
        cursor, desde: date, hasta: date, id_artista: int,
        limite_top: int) -> Dict[str, Any]:
    """Combina canción y álbum más escuchados con el ranking del artista."""
    ranking = _obtener_ranking_canciones_artista(
        cursor, desde, hasta, id_artista, limite_top)
    top_cancion = ranking[0] if ranking else (None, 0, 0, 0, 0)
    album_top = _obtener_album_top_artista_periodo(
        cursor, desde, hasta, id_artista)
    return {
        'cancion_mas_escuchada': {
            'nombre': top_cancion[0],
            'reproducciones': top_cancion[1],
            'tiempo_ms': top_cancion[2],
            'bucles': top_cancion[3],
            'saltos': top_cancion[4],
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
            cursor, desde, hasta, totales, tiempos, id_artista),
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


def _obtener_resumen_cancion_periodo(
        cursor, rango: Tuple[date, date], id_cancion: int
        ) -> Dict[str, Any]:
    """Calcula métricas de una canción usando solo reproducciones del rango."""
    desde, hasta = rango
    cursor.execute(
        """
        SELECT
            COUNT(*)::BIGINT,
            COUNT(DISTINCT r.ts::DATE)::BIGINT,
            COALESCE(SUM(r.ms_played), 0)::BIGINT,
            COALESCE(AVG(r.ms_played), 0)::DOUBLE PRECISION,
            COALESCE(MAX(r.ms_played), 0)::BIGINT,
            COALESCE(MIN(r.ms_played), 0)::BIGINT,
            MIN(r.ts),
            MAX(r.ts),
            COUNT(*) FILTER (WHERE ctx.skipped IS TRUE)::BIGINT,
            COUNT(*) FILTER (WHERE ctx.reason_end = 'trackdone')::BIGINT,
            COUNT(*) FILTER (WHERE ctx.incognito IS TRUE)::BIGINT
        FROM analisis.reproduccion r
        LEFT JOIN analisis.dim_contexto ctx ON ctx.id_contexto = r.id_contexto
        WHERE r.id_cancion IN (
            SELECT id_cancion FROM analisis.v_cancion_identidad
            WHERE id_cancion_identidad = (
                SELECT id_cancion_identidad
                FROM analisis.v_cancion_identidad WHERE id_cancion = %s
            )
        )
          AND r.ts >= %s::DATE
          AND r.ts < %s::DATE + INTERVAL '1 day'
        """, (id_cancion, desde, hasta))
    valores = cursor.fetchone() or (
        0, 0, 0, 0.0, 0, 0, None, None, 0, 0, 0)

    cursor.execute(
        """
        WITH dias AS (
            SELECT DISTINCT r.ts::DATE AS fecha
            FROM analisis.reproduccion r
            WHERE r.id_cancion IN (
                SELECT id_cancion FROM analisis.v_cancion_identidad
                WHERE id_cancion_identidad = (
                    SELECT id_cancion_identidad
                    FROM analisis.v_cancion_identidad WHERE id_cancion = %s
                )
            )
              AND r.ts >= %s::DATE
              AND r.ts < %s::DATE + INTERVAL '1 day'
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
        ) rachas
        """, (id_cancion, desde, hasta))
    racha = cursor.fetchone()
    racha = int(racha[0]) if racha and racha[0] else 0

    cursor.execute(
        """
        WITH secuencia AS (
        """ + SECUENCIA_SQL + """
        )
        SELECT COUNT(*)::BIGINT
        FROM secuencia
        WHERE id_cancion = (
                SELECT id_cancion_identidad FROM analisis.v_cancion_identidad
                WHERE id_cancion = %s
              )
          AND cancion_anterior = (
                SELECT id_cancion_identidad FROM analisis.v_cancion_identidad
                WHERE id_cancion = %s
              )
          AND ts >= %s::DATE
          AND ts < %s::DATE + INTERVAL '1 day'
        """, (id_cancion, id_cancion, desde, hasta))
    bucles = cursor.fetchone()
    bucles = int(bucles[0]) if bucles and bucles[0] else 0

    cursor.execute(
        """
        SELECT
            EXTRACT(YEAR FROM r.ts)::INT,
            TO_CHAR(r.ts, 'TMMonth'),
            COUNT(*)::BIGINT,
            COALESCE(SUM(r.ms_played), 0)::BIGINT
        FROM analisis.reproduccion r

        WHERE r.id_cancion IN (
            SELECT id_cancion FROM analisis.v_cancion_identidad
            WHERE id_cancion_identidad = (
                SELECT id_cancion_identidad
                FROM analisis.v_cancion_identidad WHERE id_cancion = %s
            )
        )
          AND r.ts >= %s::DATE
          AND r.ts < %s::DATE + INTERVAL '1 day'
        GROUP BY EXTRACT(YEAR FROM r.ts)::INT,
                 EXTRACT(MONTH FROM r.ts)::INT,
                 TO_CHAR(r.ts, 'TMMonth')
        ORDER BY COUNT(*) DESC, SUM(r.ms_played) DESC,
                 EXTRACT(YEAR FROM r.ts)::INT ASC,
                 EXTRACT(MONTH FROM r.ts)::INT ASC
        LIMIT 1
        """, (id_cancion, desde, hasta))
    mes_top = cursor.fetchone() or (None, None, 0, 0)

    return {
        'totales': {
            'reproducciones': valores[0],
            'dias_distintos': valores[1],
            'media_diaria_reproducciones': round(
                valores[0] / valores[1], 2) if valores[1] else 0.0,
            'racha_maxima_dias': racha,
            'veces_en_bucle': bucles,
            'primera_escucha': valores[6],
            'ultima_escucha': valores[7],
        },
        'tiempos_ms': {
            'total': valores[2],
            'promedio': round(valores[3], 2),
            'maximo': valores[4],
            'minimo': valores[5],
            'media_diaria': round(
                valores[2] / valores[1], 2) if valores[1] else 0.0,
        },
        'mes_mas_escuchado': {
            'anio': mes_top[0],
            'nombre_mes': mes_top[1],
            'reproducciones': mes_top[2],
            'tiempo_ms': mes_top[3],
        },
        'patrones': {
            'saltos': valores[8],
            'tasa_saltos': round(valores[8] / valores[0] * 100, 2)
            if valores[0] else 0.0,
            'finalizadas': valores[9],
            'tasa_finalizacion': round(
                valores[9] / valores[0] * 100, 2)
            if valores[0] else 0.0,
            'modo_incognito': valores[10],
        },
    }


#----| Serie con reproducciones y tiempo por dia o mes
def _obtener_serie(
        cursor, desde: date, hasta: date, granularidad: str,
        filtros: Tuple[Optional[int], ...]
        ) -> List[Tuple[str, int, int]]:
    """Agrupa el historial y conserva periodos sin reproducciones."""
    campo_fecha = 'day' if granularidad == 'dia' else 'month'
    unidad = '1 day' if granularidad == 'dia' else '1 month'
    formato = 'YYYY-MM-DD' if granularidad == 'dia' else 'YYYY-MM'
    filtro, parametros_filtro = _filtro_reproducciones(filtros)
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
        """ + filtro + """
        GROUP BY p.periodo
        ORDER BY p.periodo
        """, (campo_fecha, desde, campo_fecha, hasta, unidad, formato,
              unidad, desde, hasta, *parametros_filtro))
    return cursor.fetchall()


#----| Ranking de canciones dentro del periodo
def _obtener_tops_canciones(
        cursor, desde: date, hasta: date,
        filtros: Tuple[Optional[int], ...], limite: int
        ) -> Dict[str, List[Tuple[str, int]]]:
    """Calcula tops de canciones por reproducciones y tiempo."""
    filtro, parametros_filtro = _filtro_reproducciones(filtros)
    parametros = (desde, hasta, *parametros_filtro, limite)
    cursor.execute(
        """
        SELECT c.nombre, COUNT(*)::BIGINT AS total
        FROM analisis.reproduccion r
        JOIN analisis.v_cancion_identidad vi ON vi.id_cancion = r.id_cancion
        JOIN analisis.dim_cancion c ON c.id_cancion = vi.id_cancion_identidad
        WHERE r.ts >= %s::DATE
          AND r.ts < %s::DATE + INTERVAL '1 day'
        """ + filtro + """
        GROUP BY vi.id_cancion_identidad, c.nombre
        ORDER BY total DESC, COALESCE(SUM(r.ms_played), 0) DESC,
                 c.nombre ASC, vi.id_cancion_identidad ASC
        LIMIT %s
        """, parametros)
    por_reproducciones = cursor.fetchall()

    cursor.execute(
        """
        SELECT c.nombre, COALESCE(SUM(r.ms_played), 0)::BIGINT AS total
        FROM analisis.reproduccion r
        JOIN analisis.v_cancion_identidad vi ON vi.id_cancion = r.id_cancion
        JOIN analisis.dim_cancion c ON c.id_cancion = vi.id_cancion_identidad
        WHERE r.ts >= %s::DATE
          AND r.ts < %s::DATE + INTERVAL '1 day'
        """ + filtro + """
        GROUP BY vi.id_cancion_identidad, c.nombre
        ORDER BY total DESC, c.nombre ASC, vi.id_cancion_identidad ASC
        LIMIT %s
        """, parametros)
    por_tiempo = cursor.fetchall()
    return {
        'reproducciones': por_reproducciones,
        'tiempo_ms': por_tiempo,
    }


#----| Ranking de artistas dentro del periodo
def _obtener_tops_artistas(
        cursor, desde: date, hasta: date, limite: int,
        filtros: Tuple[Optional[int], ...]
        ) -> Dict[str, List[Tuple[str, int]]]:
    """Calcula los tops de artistas respetando el filtro seleccionado."""
    filtro, parametros_filtro = _filtro_reproducciones(filtros)
    parametros = (desde, hasta, *parametros_filtro, limite)
    cursor.execute(
        """
        SELECT a.nombre, COUNT(*)::BIGINT AS total
        FROM analisis.reproduccion r
        JOIN analisis.artista_cancion ac ON ac.id_cancion = r.id_cancion
        JOIN analisis.dim_artista a ON a.id_artista = ac.id_artista
        WHERE r.ts >= %s::DATE
          AND r.ts < %s::DATE + INTERVAL '1 day'
        """ + filtro + """
        GROUP BY a.id_artista, a.nombre
        ORDER BY total DESC, COALESCE(SUM(r.ms_played), 0) DESC, a.nombre ASC, a.id_artista ASC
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
        """ + filtro + """
        GROUP BY a.id_artista, a.nombre
        ORDER BY total DESC, a.nombre ASC, a.id_artista ASC
        LIMIT %s
        """, parametros)
    por_tiempo = cursor.fetchall()
    return {
        'reproducciones': por_reproducciones,
        'tiempo_ms': por_tiempo,
    }


def _obtener_tops_albumes(
        cursor, desde: date, hasta: date,
        filtros: Tuple[Optional[int], ...], limite: int
        ) -> Dict[str, List[Tuple[str, int]]]:
    """Calcula rankings de álbumes usando solo relaciones Spotify confirmadas."""
    filtro, parametros_filtro = _filtro_reproducciones(filtros)
    parametros = (desde, hasta, *parametros_filtro, limite)
    consulta = """
        FROM analisis.reproduccion r
        JOIN analisis.dim_cancion c ON c.id_cancion = r.id_cancion
        """ + ALBUM_SPOTIFY_JOIN_SQL + """
        WHERE r.ts >= %s::DATE
          AND r.ts < %s::DATE + INTERVAL '1 day'
          AND """ + ALBUM_SPOTIFY_SQL + filtro
    cursor.execute(
        "SELECT MAX(" + ALBUM_NOMBRE_SQL + "), COUNT(*)::BIGINT " + consulta + """
        GROUP BY al.id_album
        ORDER BY COUNT(*) DESC, SUM(r.ms_played) DESC,
                 MAX(""" + ALBUM_NOMBRE_SQL + """) ASC, al.id_album ASC
        LIMIT %s
        """, parametros)
    por_reproducciones = cursor.fetchall()
    cursor.execute(
        "SELECT MAX(" + ALBUM_NOMBRE_SQL + "), COALESCE(SUM(r.ms_played), 0)::BIGINT " + consulta + """
        GROUP BY al.id_album
        ORDER BY SUM(r.ms_played) DESC,
                 MAX(""" + ALBUM_NOMBRE_SQL + """) ASC, al.id_album ASC
        LIMIT %s
        """, parametros)
    por_tiempo = cursor.fetchall()
    return {'reproducciones': por_reproducciones, 'tiempo_ms': por_tiempo}


#----| Reproducciones agrupadas por dia de semana y hora
def _obtener_mapa_calor(
        cursor, desde: date, hasta: date,
        filtros: Tuple[Optional[int], ...]
        ) -> List[Tuple[int, int, int]]:
    """Devuelve los conteos de las 168 combinaciones posibles."""
    filtro, parametros_filtro = _filtro_reproducciones(filtros)
    cursor.execute(
        """
        SELECT
            EXTRACT(ISODOW FROM r.ts)::INT AS dia_semana,
            EXTRACT(HOUR FROM r.ts)::INT AS hora,
            COUNT(*)::BIGINT AS total
        FROM analisis.reproduccion r
        WHERE r.ts >= %s::DATE
          AND r.ts < %s::DATE + INTERVAL '1 day'
        """ + filtro + """
        GROUP BY dia_semana, hora
        ORDER BY dia_semana, hora
        """, (desde, hasta, *parametros_filtro))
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
    """Calcula totales, series, rankings y mapa de calor."""
    valores = _obtener_totales(cursor, rango[0], rango[1], filtros)
    totales, tiempos = _formatear_totales_temporales(valores)
    dias = valores[8] if len(valores) > 8 else 0
    serie = _obtener_serie(
        cursor, rango[0], rango[1], granularidad, filtros)
    tops_canciones = _obtener_tops_canciones(
        cursor, rango[0], rango[1], filtros, limite_top)
    tops_artistas = _obtener_tops_artistas(
        cursor, rango[0], rango[1], limite_top, filtros)
    # La vista de una canción no muestra rankings de álbumes y este JOIN puede
    # agotar el tiempo de consulta para ventanas amplias.
    tops_albumes = (
        {'reproducciones': [], 'tiempo_ms': []}
        if filtros[1] is not None else _obtener_tops_albumes(
            cursor, rango[0], rango[1], filtros, limite_top)
    )
    mapa_calor = _obtener_mapa_calor(
        cursor, rango[0], rango[1], filtros)
    momentos = _obtener_momentos(
        cursor, rango[0], rango[1], filtros)
    patrones = _obtener_patrones(
        cursor, rango[0], rango[1], filtros)
    resultado = {
        'totales': totales,
        'tiempos_ms': tiempos,
        'actividad': _actividad_periodo(tiempos['total'], dias, serie),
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
            'albumes_reproducciones': tops_albumes['reproducciones'],
            'albumes_tiempo_ms': tops_albumes['tiempo_ms'],
        },
        'momentos': momentos,
        'patrones': patrones,
    }
    artista = (
        _obtener_resumen_artista_periodo(
            cursor, rango, filtros[0], resultado, limite_top)
        if filtros[0] is not None else None
    )
    resultado['artista'] = artista
    resultado['mapa_calor'] = [{
            'dia_semana': dia_semana,
            'hora': hora,
            'total': total,
        } for dia_semana, hora, total in mapa_calor]
    resultado['cancion_periodo'] = (
        _obtener_resumen_cancion_periodo(cursor, rango, filtros[1])
        if filtros[1] is not None else None
    )
    return resultado


#----| Analisis temporal global o filtrado por artista
# pylint: disable=too-many-arguments,too-many-positional-arguments
def obtener_estadisticas_temporales(
        desde: Optional[date] = None,
        hasta: Optional[date] = None,
        granularidad: str = 'mes',
        id_artista: Optional[int] = None,
        id_cancion: Optional[int] = None,
        id_album: Optional[int] = None,
        limite_top: int = 10) -> Dict[str, Any]:
    """Agrupa reproducciones por periodo, rankings y franjas horarias."""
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
