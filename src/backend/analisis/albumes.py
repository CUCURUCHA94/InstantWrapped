"""Estadísticas y rankings de álbumes confirmados por Spotify."""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from typing import Any, Dict
#--| Mis imports
from src.backend.conexdb import gestionar_conexion
from src.backend.analisis.metricas import (
    COMPORTAMIENTO_SQL, FILTRO_ARTISTA_SQL, RANGO_SQL, Rango, ratio,
)

#----| Consultas limitadas a lanzamientos confirmados por Spotify
ALBUM_URI_SQL = """COALESCE(
    NULLIF(ps_album.respuesta #>> '{album,uri}', ''),
    'spotify:album:' || NULLIF(ps_album.respuesta #>> '{album,id}', ''))"""
ALBUM_NOMBRE_SQL = "COALESCE(NULLIF(ps_album.respuesta #>> '{album,name}', ''), al.nombre)"
ALBUM_FECHA_SQL = """COALESCE(
    NULLIF(ps_album.respuesta #>> '{album,release_date}', ''), al.fecha_lanzamiento)"""

ALBUM_SPOTIFY_JOIN_SQL = """
    JOIN cache_spotify.peticion ps_album
      ON ps_album.clave = 'track:' || split_part(c.uri_original, ':', 3)
    JOIN analisis.dim_album al ON al.spotify_uri = """ + ALBUM_URI_SQL

ALBUM_SPOTIFY_SQL = """
    c.enriquecida_api IS TRUE
    AND ps_album.tipo = 'track' AND ps_album.estado = 'ok' AND ps_album.aplicada IS TRUE
    AND c.uri_original = 'spotify:track:' || ps_album.spotify_id
    AND LOWER(BTRIM(ps_album.respuesta #>> '{album,album_type}')) = 'album'
"""


_ORDEN_FAVORITO = 'rep DESC, COALESCE(ms, 0) DESC, nombre, id_album'


## -- ## -- ## -- ## --| CONSULTAS DE ÁLBUMES |-- ## -- ## -- ## -- ##
def _albumes_agrupados(rango: Rango, filtro: str) -> str:
    """Agrupa las escuchas por el ID del álbum asociado a la pista original.

    Se conserva la suma nula hasta ordenar. El favorito del artista la trata
    como cero y los rankings del periodo usan el orden de PostgreSQL.
    """
    return """
        SELECT al.id_album, MAX(""" + ALBUM_NOMBRE_SQL + """) AS nombre,
               COUNT(*) AS rep, SUM(r.ms_played) AS ms
        FROM analisis.v_reproduccion_efectiva r
        JOIN analisis.dim_cancion c ON c.id_cancion = r.id_cancion
        """ + ALBUM_SPOTIFY_JOIN_SQL + """
        WHERE """ + ALBUM_SPOTIFY_SQL + (RANGO_SQL if rango else '') + filtro + """
        GROUP BY al.id_album
    """


def album_favorito(cursor, id_artista: int, rango: Rango = None) -> tuple:
    """Obtiene el álbum con más reproducciones del artista en el rango o historial.

    Devuelve ID, nombre, reproducciones y milisegundos. Los empates se resuelven
    por tiempo, nombre e ID. Sin álbum confirmado devuelve (None, None, 0, 0).
    """
    cursor.execute("""
        SELECT id_album, nombre, rep, COALESCE(ms, 0)
        FROM (""" + _albumes_agrupados(rango, FILTRO_ARTISTA_SQL) + """) albumes
        ORDER BY """ + _ORDEN_FAVORITO + " LIMIT 1", (*(rango or ()), id_artista))
    return cursor.fetchone() or (None, None, 0, 0)


def rankings_albumes(cursor, rango: tuple, filtro: str, ids: tuple, limite: int,
                     *, artista: bool) -> tuple[dict, tuple]:
    """Calcula los dos tops del periodo y el álbum favorito con una sola agrupación.

    Args:
        cursor: Cursor de la consulta temporal.
        rango: Primer y último día incluidos.
        filtro: Condición SQL interna para limitar las reproducciones.
        ids: Identificadores que completan los parámetros del filtro.
        limite: Máximo de álbumes en cada clasificación.
        artista: Indica si se necesita el favorito para la ficha del artista.
    Returns:
        Los tops por reproducciones y tiempo, y una tupla con nombre, escuchas
        y milisegundos del favorito, aunque quede fuera de ambos tops.
    """
    favorita = f"ROW_NUMBER() OVER (ORDER BY {_ORDEN_FAVORITO})" if artista else 'NULL::BIGINT'
    cursor.execute("""
        WITH albumes AS (""" + _albumes_agrupados(rango, filtro) + """
        ), puestos AS (
            SELECT nombre, rep, COALESCE(ms, 0) AS tiempo,
                   ROW_NUMBER() OVER (ORDER BY rep DESC, ms DESC, nombre, id_album) AS por_rep,
                   ROW_NUMBER() OVER (ORDER BY ms DESC, nombre, id_album) AS por_ms,
                   """ + favorita + """ AS por_artista
            FROM albumes
        )
        SELECT nombre, rep, tiempo, por_rep, por_ms, por_artista
        FROM puestos
        WHERE por_rep <= %s OR por_ms <= %s OR por_artista = 1
        ORDER BY por_rep
        """, (*rango, *ids, limite, limite))
    filas = cursor.fetchall()
    tops = {
        'reproducciones': [(f[0], f[1]) for f in filas if f[3] <= limite],
        'tiempo_ms': [(f[0], f[2]) for f in sorted(filas, key=lambda f: f[4]) if f[4] <= limite],
    }
    return tops, next((f[:3] for f in filas if f[5] == 1), (None, 0, 0))


def _pistas_album_cte() -> str:
    """Selecciona las pistas confirmadas antes de consultar sus escuchas.

    Los eventos se vinculan por pista original. La identidad compartida sirve
    para agrupar versiones dentro del álbum sin sumar escuchas de otros discos.
    """
    return """
        WITH pistas AS MATERIALIZED (
            SELECT DISTINCT c.id_cancion
            FROM analisis.dim_cancion c
            """ + ALBUM_SPOTIFY_JOIN_SQL + """
            WHERE al.id_album = %s AND """ + ALBUM_SPOTIFY_SQL + """
        ), identidades AS MATERIALIZED (
            SELECT DISTINCT p.id_cancion, vi.id_cancion_identidad
            FROM pistas p
            JOIN analisis.v_cancion_identidad vi ON vi.id_cancion = p.id_cancion
        ), escuchas AS MATERIALIZED (
            SELECT r.id_reproduccion, r.id_cancion, r.ts, r.ms_played, r.id_contexto
            FROM pistas p
            JOIN analisis.v_reproduccion_efectiva r ON r.id_cancion = p.id_cancion
        )
    """


## -- ## -- ## -- ## --| FUNCIÓN PÚBLICA |-- ## -- ## -- ## -- ##
def obtener_estadisticas_album(id_album: int, limite_canciones: int = 20,
                               desplazamiento_canciones: int = 0) -> Dict[str, Any]:
    """Calcula la ficha histórica del álbum y una página de sus canciones.

    Args:
        id_album: Identificador del álbum en dim_album.
        limite_canciones: Tamaño de página entre 1 y 100.
        desplazamiento_canciones: Número de canciones que se omiten al inicio.
    Returns:
        Metadatos, totales, mejor mes, patrones y ranking paginado. Los totales
        abarcan el álbum completo. Si Spotify no confirma el álbum devuelve {}.
    """
    if id_album < 1 or not 1 <= limite_canciones <= 100 or desplazamiento_canciones < 0:
        raise ValueError('El identificador y la página del álbum deben ser válidos.')
    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            cursor.execute(
                """
                SELECT al.id_album, MAX(""" + ALBUM_NOMBRE_SQL + """) AS nombre,
                       MAX(al.tipo_album), MAX(""" + ALBUM_FECHA_SQL + """)
                FROM analisis.dim_cancion c
                """ + ALBUM_SPOTIFY_JOIN_SQL + """
                WHERE al.id_album = %s AND """ + ALBUM_SPOTIFY_SQL + """
                GROUP BY al.id_album
                """, (id_album,))
            album = cursor.fetchone()
            if not album:
                return {}
            cursor.execute(
                """
                SELECT DISTINCT a.nombre
                FROM analisis.album_artista aa
                JOIN analisis.dim_artista a ON a.id_artista = aa.id_artista
                WHERE aa.id_album = %s
                ORDER BY a.nombre
                """, (id_album,))
            artistas = [row[0] for row in cursor.fetchall()]
            cursor.execute(_pistas_album_cte() + """
                SELECT COUNT(*)::BIGINT,
                       COUNT(DISTINCT i.id_cancion_identidad)::BIGINT,
                       COUNT(DISTINCT r.ts::DATE)::BIGINT,
                       COALESCE(SUM(r.ms_played), 0)::BIGINT,
                       COALESCE(AVG(r.ms_played), 0)::DOUBLE PRECISION,
                       COALESCE(MAX(r.ms_played), 0)::BIGINT,
                       COALESCE(MIN(r.ms_played), 0)::BIGINT,
                       MIN(r.ts), MAX(r.ts),
                       (SELECT COUNT(DISTINCT ac.id_artista)::BIGINT
                        FROM (SELECT DISTINCT id_cancion FROM escuchas) e
                        JOIN analisis.artista_cancion ac ON ac.id_cancion = e.id_cancion),
                       """ + COMPORTAMIENTO_SQL + """
                FROM escuchas r
                LEFT JOIN identidades i ON i.id_cancion = r.id_cancion
                LEFT JOIN analisis.dim_contexto ctx ON ctx.id_contexto = r.id_contexto
                """, (id_album,))
            valores = cursor.fetchone()
            assert valores is not None, 'La consulta de totales del álbum debe devolver una fila'
            cursor.execute(_pistas_album_cte() + """
                SELECT TO_CHAR(r.ts, 'YYYY-MM'), COUNT(*)::BIGINT,
                       COALESCE(SUM(r.ms_played), 0)::BIGINT
                FROM escuchas r
                GROUP BY TO_CHAR(r.ts, 'YYYY-MM')
                ORDER BY COUNT(*) DESC, SUM(r.ms_played) DESC,
                         TO_CHAR(r.ts, 'YYYY-MM') ASC
                LIMIT 1
                """, (id_album,))
            mes = cursor.fetchone() or (None, 0, 0)
            cursor.execute(_pistas_album_cte() + """
                SELECT MAX(ci.nombre), COUNT(*)::BIGINT,
                       COALESCE(SUM(r.ms_played), 0)::BIGINT
                FROM escuchas r
                JOIN identidades i ON i.id_cancion = r.id_cancion
                JOIN analisis.dim_cancion ci ON ci.id_cancion = i.id_cancion_identidad
                GROUP BY i.id_cancion_identidad
                ORDER BY COUNT(*) DESC, SUM(r.ms_played) DESC,
                         MAX(ci.nombre) ASC, i.id_cancion_identidad ASC
                LIMIT %s OFFSET %s
                """, (id_album, limite_canciones, desplazamiento_canciones))
            canciones = cursor.fetchall()

    (reproducciones, pistas, dias, tiempo, promedio, maximo, minimo, primera, ultima,
     artistas_escuchados, saltos, finalizadas, incognito) = valores
    periodo, rep_mes, tiempo_mes = mes
    return {
        'album': {'id': album[0], 'nombre': album[1], 'tipo': album[2],
                  'fecha_lanzamiento': album[3], 'artistas': artistas},
        'totales': {'reproducciones': reproducciones, 'canciones_distintas': pistas,
                    'artistas_distintos': artistas_escuchados or 0,
                    'dias_distintos': dias, 'primera_escucha': primera,
                    'ultima_escucha': ultima},
        'tiempos_ms': {'total': tiempo, 'promedio': round(promedio, 2),
                       'maximo': maximo, 'minimo': minimo,
                       'media_diaria': ratio(tiempo, dias)},
        'mes_mas_escuchado': {'periodo': periodo, 'reproducciones': rep_mes,
                              'tiempo_ms': tiempo_mes},
        'tops': {'canciones': canciones, 'total_canciones': pistas,
                 'limite_canciones': limite_canciones,
                 'desplazamiento_canciones': desplazamiento_canciones},
        'patrones': {'saltos': saltos, 'finalizadas': finalizadas, 'incognito': incognito},
    }
