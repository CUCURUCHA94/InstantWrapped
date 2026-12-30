"""Criterios compartidos por las fichas, el resumen general y el análisis temporal."""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from datetime import date
from typing import Dict

#----| Fechas inclusivas y criterios de desempate
Rango = tuple[date, date] | None
RANGO_SQL = " AND r.ts >= %s::DATE AND r.ts < %s::DATE + INTERVAL '1 day' "
ORDEN_REPRODUCCIONES = 'reproducciones DESC, tiempo_ms DESC, nombre, identidad'
ORDEN_TIEMPO = 'tiempo_ms DESC, nombre, identidad'

FILTRO_ARTISTA_SQL = """
    AND EXISTS (
        SELECT 1 FROM analisis.artista_cancion ac
        WHERE ac.id_cancion = r.id_cancion AND ac.id_artista = %s
    )
"""

#----| Secuencia global antes de aplicar filtros de entidad o fecha
#ts es el final. El inicio estimado de la segunda escucha determina la pausa.
SECUENCIA_SQL = """
    SELECT r.id_reproduccion, r.ts,
           COALESCE(vi.id_cancion_identidad, r.id_cancion) AS id_cancion,
           r.id_cancion AS id_cancion_original, r.ms_played,
           r.id_contexto,
           CASE WHEN r.ms_played IS NOT NULL AND LAG(r.ms_played) OVER orden IS NOT NULL
                 AND r.ts - LAG(r.ts) OVER orden
                     <= INTERVAL '60 seconds' + r.ms_tramo * INTERVAL '1 millisecond'
                THEN LAG(COALESCE(vi.id_cancion_identidad, r.id_cancion)) OVER orden
           END AS cancion_anterior
    FROM analisis.v_reproduccion_efectiva r
    LEFT JOIN analisis.v_cancion_identidad vi
      ON vi.id_cancion = r.id_cancion
    WINDOW orden AS (ORDER BY r.ts, r.id_reproduccion)
"""

#----| Saltos, finalizaciones y escuchas en incógnito
FINALIZADA_SQL = "ctx.reason_end = 'trackdone' AND ctx.skipped IS NOT TRUE"
COMPORTAMIENTO_SQL = f"""
    COUNT(*) FILTER (WHERE ctx.skipped IS TRUE)::BIGINT AS saltos,
    COUNT(*) FILTER (WHERE {FINALIZADA_SQL})::BIGINT AS finalizadas,
    COUNT(*) FILTER (WHERE ctx.incognito IS TRUE)::BIGINT AS incognito
"""


def obtener_patrones(cursor, condicion: str = '', parametros: tuple = ()) -> dict:
    """Calcula los patrones y el reparto por plataforma en una sola consulta.

    Cada reproducción pertenece a una plataforma. Si falta el contexto se
    asigna a 'desconocida'. Los contadores se suman sobre todas las filas.
    """
    cursor.execute("""
        SELECT COALESCE(ctx.platform, 'desconocida') AS plataforma,
               COUNT(*) AS total, COUNT(*) FILTER (WHERE ctx.shuffle IS TRUE),
               """ + COMPORTAMIENTO_SQL + """
        FROM analisis.v_reproduccion_efectiva r
        LEFT JOIN analisis.dim_contexto ctx ON ctx.id_contexto = r.id_contexto
        """ + condicion + """
        GROUP BY plataforma ORDER BY total DESC, plataforma ASC
    """, parametros)
    filas = cursor.fetchall()
    return {
        'plataformas': [fila[:2] for fila in filas],
        'shuffle': sum(f[2] for f in filas),
        'skipped': sum(f[3] for f in filas),
        'incognito': sum(f[5] for f in filas),
        'finalizadas': sum(f[4] for f in filas),
    }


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


## -- ## -- ## -- ## --| RANKINGS |-- ## -- ## -- ## -- ##
#----| Fragmentos internos fijos. Fechas, identificadores y límites viajan como parámetros.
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


def ordenar_ranking(cursor, consulta: str, parametros: tuple, limite: int) -> tuple[list, list]:
    """Limita cada clasificación en PostgreSQL, incluso si sus ganadores difieren.

    Las cuatro primeras columnas son identidad, nombre, reproducciones y tiempo.
    Las columnas adicionales pertenecen al detalle por canción.
    """
    cursor.execute(f"""
        WITH grupos AS ({consulta}), puestos AS (
            SELECT *,
                ROW_NUMBER() OVER (ORDER BY {ORDEN_REPRODUCCIONES}) AS por_rep,
                ROW_NUMBER() OVER (ORDER BY {ORDEN_TIEMPO}) AS por_ms
            FROM grupos
        )
        SELECT * FROM puestos WHERE por_rep <= %s OR por_ms <= %s ORDER BY por_rep
    """, (*parametros, limite, limite))
    filas = cursor.fetchall()
    detalle = [fila[:-2] for fila in filas if fila[-2] <= limite]
    tiempo = [(f[1], f[3]) for f in sorted(filas, key=lambda f: f[-1]) if f[-1] <= limite]
    return detalle, tiempo


def grupos_ranking(entidad: str, condicion: str) -> str:
    """Comparte identidades y tiempos entre Temporal y Comparación."""
    nombre, clave, union = _RANKINGS[entidad]
    return f"""
        SELECT {clave} AS identidad, {nombre} AS nombre, COUNT(*) AS reproducciones,
               COALESCE(SUM(r.ms_played), 0)::BIGINT AS tiempo_ms
        FROM analisis.v_reproduccion_efectiva r
        {union} {condicion}
        GROUP BY {clave}, {nombre}
    """


def rankings(cursor, entidad: str, limite: int, condicion: str = '',
             parametros: tuple = (), *, solo_tiempo: bool = False) -> tuple[list, list]:
    """Agrupa por grabación o artista y obtiene los tops por escuchas y tiempo.

    Cada top aplica su propio límite. Con solo_tiempo se omite la clasificación
    por escuchas y se devuelve una lista vacía en su lugar.
    """
    consulta = grupos_ranking(entidad, condicion)
    if solo_tiempo:
        cursor.execute(consulta + f' ORDER BY {ORDEN_TIEMPO} LIMIT %s',
                       (*parametros, limite))
        return [], [(fila[1], fila[3]) for fila in cursor.fetchall()]
    detalle, tiempo = ordenar_ranking(cursor, consulta, parametros, limite)
    return [fila[1:3] for fila in detalle], tiempo


#----| Preferencias de calendario y reparto semanal
def momentos_escucha(cursor, condicion: str = '', parametros: tuple = ()) -> dict:
    """Resume el calendario una vez y desempata por hora, día y mes más tempranos."""
    cursor.execute("""
        WITH calendario AS (
            SELECT EXTRACT(HOUR FROM r.ts)::INT AS hora,
                   EXTRACT(ISODOW FROM r.ts)::INT AS dia, TO_CHAR(r.ts, 'TMDay') AS dia_nombre,
                   EXTRACT(MONTH FROM r.ts)::INT AS mes, TO_CHAR(r.ts, 'TMMonth') AS mes_nombre,
                   COUNT(*) AS rep
            FROM analisis.v_reproduccion_efectiva r """ + condicion + """
            GROUP BY 1, 2, 3, 4, 5
        )
        SELECT (SELECT hora FROM calendario GROUP BY hora ORDER BY SUM(rep) DESC, hora LIMIT 1),
               (SELECT dia_nombre FROM calendario GROUP BY dia_nombre
                ORDER BY SUM(rep) DESC, MIN(dia) LIMIT 1),
               (SELECT mes_nombre FROM calendario GROUP BY mes_nombre
                ORDER BY SUM(rep) DESC, MIN(mes) LIMIT 1),
               COALESCE(SUM(rep) FILTER (WHERE dia IN (6, 7)), 0)::BIGINT,
               COALESCE(SUM(rep) FILTER (WHERE dia NOT IN (6, 7)), 0)::BIGINT
        FROM calendario
    """, parametros)
    hora, dia, mes, finde, semana = cursor.fetchone()
    return {'hora_mas_escuchada': hora, 'dia_semana_mas_escuchado': dia,
            'mes_mas_activo': mes, 'finde': finde, 'entre_semana': semana}
