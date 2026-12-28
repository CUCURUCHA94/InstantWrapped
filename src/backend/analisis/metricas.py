"""Cálculos compartidos para los análisis de escucha
Funciones de métricas reutilizables entre distintos archivos"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from typing import Dict

#----| Secuencia global antes de aplicar filtros de entidad o fecha
#ts es el final. El inicio estimado de la segunda escucha determina la pausa.
SECUENCIA_SQL = """
    SELECT r.id_reproduccion, r.ts,
           COALESCE(vi.id_cancion_identidad, r.id_cancion) AS id_cancion,
           r.id_cancion AS id_cancion_original, r.ms_played,
           r.id_contexto,
           CASE WHEN r.ms_played IS NOT NULL AND LAG(r.ms_played) OVER orden IS NOT NULL
                 AND r.ts - LAG(r.ts) OVER orden
                     <= INTERVAL '60 seconds' + r.ms_played * INTERVAL '1 millisecond'
                THEN LAG(COALESCE(vi.id_cancion_identidad, r.id_cancion)) OVER orden
           END AS cancion_anterior
    FROM analisis.reproduccion r
    LEFT JOIN analisis.v_cancion_identidad vi
      ON vi.id_cancion = r.id_cancion
    WINDOW orden AS (ORDER BY r.ts, r.id_reproduccion)
"""

#En el contexto, saltadas, fininalizadas y en incognito
FINALIZADA_SQL = "ctx.reason_end = 'trackdone' AND ctx.skipped IS NOT TRUE"
COMPORTAMIENTO_SQL = f"""
    COUNT(*) FILTER (WHERE ctx.skipped IS TRUE)::BIGINT AS saltos,
    COUNT(*) FILTER (WHERE {FINALIZADA_SQL})::BIGINT AS finalizadas,
    COUNT(*) FILTER (WHERE ctx.incognito IS TRUE)::BIGINT AS incognito
"""

PATRONES_SQL = f"""
    SELECT
        COUNT(*) FILTER (WHERE ctx.shuffle IS TRUE)::BIGINT AS shuffle,
        COUNT(*) FILTER (WHERE ctx.skipped IS TRUE)::BIGINT AS skipped,
        COUNT(*) FILTER (WHERE ctx.incognito IS TRUE)::BIGINT AS incognito,
        COUNT(*) FILTER (WHERE {FINALIZADA_SQL})::BIGINT AS finalizadas
    FROM analisis.reproduccion r
    LEFT JOIN analisis.dim_contexto ctx ON ctx.id_contexto = r.id_contexto
    WHERE TRUE
"""

PLATAFORMAS_SQL = """
    SELECT COALESCE(ctx.platform, 'desconocida') AS plataforma,
           COUNT(*)::BIGINT AS total
    FROM analisis.reproduccion r
    LEFT JOIN analisis.dim_contexto ctx ON ctx.id_contexto = r.id_contexto
    WHERE TRUE
"""

AGRUPAR_PLATAFORMAS_SQL = """
    GROUP BY plataforma
    ORDER BY total DESC, plataforma ASC
"""


#----| Tasas y tiempos derivados
def porcentaje(parte: int | float, total: int | float) -> float:
    """Calcula un porcentaje con dos decimales y admite un total vacío."""
    return round(parte / total * 100, 2) if total > 0 else 0.0


def ratio(parte: int | float, total: int | float) -> float:
    """Calcula una razón con dos decimales y admite un total vacío."""
    return round(parte / total, 2) if total > 0 else 0.0


def porcentaje_repeticion(reproducciones: int, distintas: int) -> float:
    """Conserva la fórmula histórica de porcentaje_bucle."""
    return round(100.0 - distintas / reproducciones * 100, 2) if reproducciones else 0.0


def actividad_diaria(tiempo_ms: int, dias: int) -> Dict:
    """Resume el tiempo medio de los días con reproducciones."""
    return {'dias_activos': dias, 'media_diaria_ms': ratio(tiempo_ms, dias)}


#Fragmentos internos fijos. Fechas, identificadores y límites viajan como parámetros.
_RANKINGS = {
    'canciones': ('c.nombre', 'vi.id_cancion_identidad', """
        JOIN analisis.v_cancion_identidad vi ON vi.id_cancion = r.id_cancion
        JOIN analisis.dim_cancion c ON c.id_cancion = vi.id_cancion_identidad
    """),
    'artistas': ('a.nombre', 'a.id_artista', """
        JOIN analisis.artista_cancion ac ON ac.id_cancion = r.id_cancion
        JOIN analisis.dim_artista a ON a.id_artista = ac.id_artista
    """),
}


def ranking(cursor, entidad: str, medida: str, limite: int, condicion: str = '',
            parametros: tuple = ()) -> list:
    """Ordena canciones o artistas y conserva los desempates del historial."""
    nombre, clave, union = _RANKINGS[entidad]
    tiempo = 'COALESCE(SUM(r.ms_played), 0)'
    total, desempate = {
        'reproducciones': ('COUNT(*)', tiempo + ' DESC, '),
        'tiempo_ms': (tiempo, ''),
    }[medida]
    cursor.execute(f"""
        SELECT {nombre}, {total}::BIGINT AS total
        FROM analisis.reproduccion r
        {union} {condicion}
        GROUP BY {clave}, {nombre}
        ORDER BY total DESC, {desempate}{nombre} ASC, {clave} ASC
        LIMIT %s
    """, (*parametros, limite))
    return cursor.fetchall()


def momentos_escucha(cursor, condicion: str = '', parametros: tuple = ()) -> dict:
    """Busca la primera hora, día y mes entre los que empatan en reproducciones."""
    resultado = {}
    for clave, valor, orden in (
            ('hora_mas_escuchada', 'EXTRACT(HOUR FROM r.ts)::INT', '1'),
            ('dia_semana_mas_escuchado', "TO_CHAR(r.ts, 'TMDay')", 'MIN(EXTRACT(ISODOW FROM r.ts))'),
            ('mes_mas_activo', "TO_CHAR(r.ts, 'TMMonth')", 'MIN(EXTRACT(MONTH FROM r.ts))')):
        cursor.execute(f"""
            SELECT {valor}, COUNT(*)::BIGINT AS total
            FROM analisis.reproduccion r {condicion}
            GROUP BY 1
            ORDER BY total DESC, {orden} ASC
            LIMIT 1
        """, parametros)
        fila = cursor.fetchone()
        resultado[clave] = fila[0] if fila else None
    cursor.execute("""
        SELECT COUNT(*) FILTER (WHERE EXTRACT(ISODOW FROM r.ts) IN (6, 7))::BIGINT,
               COUNT(*) FILTER (WHERE EXTRACT(ISODOW FROM r.ts) NOT IN (6, 7))::BIGINT
        FROM analisis.reproduccion r
    """ + condicion, parametros)
    resultado['finde'], resultado['entre_semana'] = cursor.fetchone() or (0, 0)
    return resultado
