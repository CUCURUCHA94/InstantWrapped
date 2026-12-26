"""Estadísticas históricas de álbumes Spotify confirmados."""
from typing import Any, Dict

from src.backend.conexdb import gestionar_conexion
from src.backend.analisis.album_spotify import (
    ALBUM_FECHA_SQL, ALBUM_NOMBRE_SQL, ALBUM_SPOTIFY_JOIN_SQL, ALBUM_SPOTIFY_SQL,
)


def _pistas_album_cte() -> str:
    """Materializa primero las pistas pequeñas del álbum y sus identidades."""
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
            JOIN analisis.reproduccion r ON r.id_cancion = p.id_cancion
        )
    """


def obtener_estadisticas_album(id_album: int, limite_canciones: int = 20,
                               desplazamiento_canciones: int = 0) -> Dict[str, Any]:
    """Resume un álbum confirmado con agregados por pista y páginas de canciones."""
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
                        JOIN analisis.artista_cancion ac ON ac.id_cancion = e.id_cancion)
                FROM escuchas r
                LEFT JOIN identidades i ON i.id_cancion = r.id_cancion
                """, (id_album,))
            valores = cursor.fetchone() or (0, 0, 0, 0, 0, 0, 0, None, None, 0)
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
            cursor.execute(_pistas_album_cte() + """
                SELECT COUNT(*) FILTER (WHERE ctx.skipped IS TRUE)::BIGINT,
                       COUNT(*) FILTER (WHERE ctx.reason_end = 'trackdone')::BIGINT,
                       COUNT(*) FILTER (WHERE ctx.incognito IS TRUE)::BIGINT
                FROM escuchas r
                LEFT JOIN analisis.dim_contexto ctx ON ctx.id_contexto = r.id_contexto
                """, (id_album,))
            patrones = cursor.fetchone() or (0, 0, 0)

    reproducciones, pistas, dias, tiempo, promedio, maximo, minimo, primera, ultima, artistas_escuchados = valores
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
                       'media_diaria': round(tiempo / dias, 2) if dias else 0.0},
        'mes_mas_escuchado': {'periodo': periodo, 'reproducciones': rep_mes,
                              'tiempo_ms': tiempo_mes},
        'tops': {'canciones': canciones, 'total_canciones': pistas,
                 'limite_canciones': limite_canciones,
                 'desplazamiento_canciones': desplazamiento_canciones},
        'patrones': {'saltos': patrones[0], 'finalizadas': patrones[1],
                     'incognito': patrones[2]},
    }
