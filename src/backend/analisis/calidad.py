"""Diagnóstico local y de solo lectura de los datos de escucha"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from typing import Any, Dict
#--| Mis imports
from src.backend.conexdb import gestionar_conexion


#----| Revisión de duraciones sin modificar el historial
def obtener_diagnostico_calidad() -> Dict[str, Any]:
    """Cuenta anomalías y examina el máximo exacto sin excluir eventos."""
    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            cursor.execute("""
                SELECT COUNT(*)::BIGINT,
                       COUNT(*) FILTER (WHERE r.ms_played IS NULL)::BIGINT,
                       COUNT(*) FILTER (WHERE r.ms_played = 0)::BIGINT,
                       COUNT(*) FILTER (WHERE r.ms_played < 0)::BIGINT,
                       COUNT(*) FILTER (WHERE r.id_cancion IS NULL)::BIGINT,
                       COUNT(*) FILTER (
                           WHERE r.ms_played < 30000
                             AND LOWER(ctx.platform) = 'unknown'
                       )::BIGINT
                FROM analisis.reproduccion r
                LEFT JOIN analisis.dim_contexto ctx
                    ON ctx.id_contexto = r.id_contexto
            """)
            conteos = cursor.fetchone() or (0, 0, 0, 0, 0, 0)
            cursor.execute("""
                WITH maximo AS (
                    SELECT r.id_reproduccion, r.ts, r.id_cancion,
                           r.ms_played, r.id_contexto
                    FROM analisis.reproduccion r
                    WHERE r.ms_played > 0
                    ORDER BY r.ms_played DESC, r.ts ASC, r.id_reproduccion ASC
                    LIMIT 1
                )
                SELECT m.ms_played, c.id_cancion, c.nombre, c.uri_original,
                       c.nombre_album, cat.duracion_ms, cat.uri_album,
                       ctx.reason_end, ctx.skipped,
                       (SELECT COUNT(*)::BIGINT
                        FROM analisis.reproduccion r
                        LEFT JOIN analisis.dim_contexto x
                            ON x.id_contexto = r.id_contexto
                        WHERE r.id_cancion = m.id_cancion
                          AND ABS(r.ms_played::BIGINT - m.ms_played) <=
                              GREATEST(10000, m.ms_played * 0.1)
                          AND x.reason_end IS NOT DISTINCT FROM ctx.reason_end
                          AND (r.id_reproduccion, r.ts) <>
                              (m.id_reproduccion, m.ts))
                FROM maximo m
                LEFT JOIN analisis.dim_cancion c ON c.id_cancion = m.id_cancion
                LEFT JOIN analisis.catalogo_cancion cat
                    ON cat.spotify_uri = c.uri_original
                LEFT JOIN analisis.dim_contexto ctx
                    ON ctx.id_contexto = m.id_contexto
            """)
            fila = cursor.fetchone()

    maximo = None
    if fila:
        (ms, id_cancion, nombre, uri, album, duracion, uri_album,
         motivo, salto, similares) = fila
        #La duración de dim_cancion puede proceder del máximo del historial
        candidata = duracion if duracion and duracion > 0 else None
        revisar = (abs(ms - candidata) > max(10000, candidata * 0.1)
                   if candidata else None)
        maximo = {
            'tiempo_ms': ms, 'id_cancion': id_cancion, 'nombre': nombre,
            'uri': uri, 'album': album, 'uri_album_catalogo': uri_album,
            'duracion_catalogo_ms': candidata,
            'motivo_fin': motivo, 'saltada': salto,
            'similares_mismo_motivo': similares, 'revisar': revisar,
        }
    return {
        'conteos': dict(zip(('total', 'nulos', 'ceros', 'negativos',
                             'sin_cancion', 'breves_unknown'), conteos)),
        'maximo': maximo,
    }
