"""Tendencias y rankings de afinidad por periodo."""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from datetime import date, timedelta
from sys import maxsize
from typing import Any
from zoneinfo import ZoneInfo

#--| Mis imports
from config.settings import settings
from src.backend.conexdb import gestionar_conexion
from src.backend.analisis.albumes import (
    ALBUM_NOMBRE_SQL, ALBUM_SPOTIFY_JOIN_SQL, ALBUM_SPOTIFY_SQL, albumes_agrupados,
)
from src.backend.analisis.metricas import (
    ORDEN_REPRODUCCIONES, ORDEN_TIEMPO, RANGO_SQL, grupos_ranking,
)
from src.backend.analisis.datos_personales import describir_canciones, obtener_datos_personales
from src.backend.analisis.resumen_personal import obtener_rankings
from src.backend.analisis.sesiones_personales import preparar, seleccionar

## -- ## -- ## -- ## --| CONSULTAS DE TENDENCIAS POR INTERVALO |-- ## -- ## -- ## -- ##
DURACIONES = frozenset({7, 30, 90, 365})
CATEGORIAS = frozenset({'artistas', 'canciones', 'albumes'})
METRICAS = frozenset({'reproducciones', 'tiempo'})

_EVENTOS_VALIDOS = """
    WITH unicos AS MATERIALIZED (
        SELECT DISTINCT ON (r.hash_evento)
               r.id_reproduccion, r.hash_evento, r.id_cancion, r.ms_played, r.ms_tramo, r.ts,
               ctx.platform AS plataforma, ctx.skipped AS saltada, ctx.reason_end AS fin
        FROM analisis.v_reproduccion_efectiva r
        JOIN analisis.dim_cancion c ON c.id_cancion = r.id_cancion
        LEFT JOIN analisis.dim_contexto ctx ON ctx.id_contexto = r.id_contexto
        ORDER BY r.hash_evento, r.ts, r.id_reproduccion
    ), validas AS MATERIALIZED (
        SELECT u.id_reproduccion, u.id_cancion, u.ms_played, u.ts::DATE AS fecha
        FROM unicos u
        JOIN analisis.dim_cancion c ON c.id_cancion = u.id_cancion
        LEFT JOIN analisis.catalogo_cancion cat ON cat.spotify_uri = c.uri_original
        WHERE u.ms_played > 0
          AND NOT (u.ms_tramo < 30000 AND LOWER(COALESCE(u.plataforma, 'unknown')) = 'unknown')
          AND (u.ms_tramo >= 30000 OR (
                cat.duracion_ms > 0 AND cat.duracion_ms < 30000
                AND u.ms_tramo >= cat.duracion_ms * 0.9
                AND u.fin = 'trackdone' AND u.saltada IS NOT TRUE
          ))
    )
"""


def _rango_valido(cursor) -> tuple[date | None, date | None]:
    """Busca los extremos del historial tras deduplicar y validar las escuchas."""
    cursor.execute(_EVENTOS_VALIDOS + """
        SELECT MIN(fecha), MAX(fecha) FROM validas
    """)
    return cursor.fetchone() or (None, None)


def _filas_comparadas(cursor, desde_anterior: date, hasta: date,
                      desde_actual: date, metrica: str, categoria: str) -> list[tuple[Any, ...]]:
    """Compara dos ventanas contiguas para una sola categoría.

    La fecha de inicio de la ventana actual pertenece a esa ventana. Cada fila
    contiene ID, nombre, valor actual y valor anterior en escuchas o milisegundos.
    """
    if metrica == 'tiempo':
        agregado = """
            COALESCE(SUM(ms_played) FILTER (WHERE fecha >= %s::DATE), 0)::BIGINT AS despues,
            COALESCE(SUM(ms_played) FILTER (WHERE fecha < %s::DATE), 0)::BIGINT AS antes
        """
    else:
        agregado = """
            COUNT(*) FILTER (WHERE fecha >= %s::DATE)::BIGINT AS despues,
            COUNT(*) FILTER (WHERE fecha < %s::DATE)::BIGINT AS antes
        """
    entidades = {
        'artistas': """
            SELECT a.id_artista AS id,
                   a.nombre, v.ms_played, v.fecha
            FROM validas v
            JOIN analisis.artista_cancion ac ON ac.id_cancion = v.id_cancion
            JOIN analisis.dim_artista a ON a.id_artista = ac.id_artista
            WHERE v.fecha >= %s::DATE AND v.fecha <= %s::DATE
        """,
        'canciones': """
            SELECT vi.id_cancion_identidad AS id,
                   c.nombre, v.ms_played, v.fecha
            FROM validas v
            JOIN analisis.v_cancion_identidad vi ON vi.id_cancion = v.id_cancion
            JOIN analisis.dim_cancion c ON c.id_cancion = vi.id_cancion_identidad
            WHERE v.fecha >= %s::DATE AND v.fecha <= %s::DATE
        """,
        'albumes': """
            SELECT al.id_album AS id,
                   MAX(""" + ALBUM_NOMBRE_SQL + """) AS nombre,
                   MAX(v.ms_played) AS ms_played, v.fecha
            FROM validas v
            JOIN analisis.dim_cancion c ON c.id_cancion = v.id_cancion
            """ + ALBUM_SPOTIFY_JOIN_SQL + """
            WHERE v.fecha >= %s::DATE AND v.fecha <= %s::DATE
              AND """ + ALBUM_SPOTIFY_SQL + """
            GROUP BY al.id_album, v.id_reproduccion, v.fecha
        """,
    }
    cursor.execute(_EVENTOS_VALIDOS + """
        , entidades AS (""" + entidades[categoria] + """
        )
        SELECT id, nombre,
               """ + agregado + """
        FROM entidades
        GROUP BY id, nombre
    """, (desde_anterior, hasta, desde_actual, desde_actual))
    return cursor.fetchall()


## -- ## -- ## -- ## --| FUNCIONES PÚBLICAS |-- ## -- ## -- ## -- ##
def obtener_tendencias_historicas(categoria: str, dias: int, hasta: date,
                                  limite: int = 5,
                                  metrica: str = 'reproducciones') -> dict:
    """Compara las escuchas válidas de dos intervalos de igual duración.

    Args:
        categoria: Artistas, canciones o álbumes.
        dias: Duración de cada intervalo en días.
        hasta: Último día incluido en el intervalo actual.
        limite: Máximo de resultados por separado para subidas y bajadas.
        metrica: Reproducciones o tiempo acumulado en milisegundos.
    Returns:
        Fechas, cobertura y cambios ordenados por magnitud e ID. Si el historial
        no cubre ambos intervalos, las dos listas de cambios quedan vacías.
    """
    if (categoria not in CATEGORIAS or dias not in DURACIONES or limite < 1
            or metrica not in METRICAS):
        raise ValueError('Categoría, duración o límite de tendencias inválidos.')
    desde_actual = hasta - timedelta(days=dias - 1)
    hasta_anterior = desde_actual - timedelta(days=1)
    desde_anterior = hasta_anterior - timedelta(days=dias - 1)

    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            disponible_desde, disponible_hasta = _rango_valido(cursor)
            completa = bool(disponible_desde and disponible_hasta and
                            disponible_desde <= desde_anterior and disponible_hasta >= hasta)
            if not completa:
                filas = []
            else:
                filas = _filas_comparadas(
                    cursor, desde_anterior, hasta, desde_actual, metrica, categoria)

    subidas, bajadas = [], []
    for identidad, nombre, despues, antes in filas:
        variacion = despues - antes
        if variacion:
            lista = subidas if variacion > 0 else bajadas
            lista.append((-abs(variacion), identidad, {
                'nombre': str(nombre), 'antes': antes, 'despues': despues, 'variacion': variacion,
            }))

    def primeros(cambios):
        """Ordena por magnitud y después por ID sin exponerlo en la respuesta."""
        return [fila for _, _, fila in sorted(cambios, key=lambda par: par[:2])[:limite]]
    return {
        'categoria': categoria,
        'dias': dias,
        'hasta': hasta,
        'periodo_actual': {'desde': desde_actual, 'hasta': hasta},
        'periodo_anterior': {'desde': desde_anterior, 'hasta': hasta_anterior},
        'cobertura': {
            'completa': completa,
            'desde_disponible': disponible_desde,
            'hasta_disponible': disponible_hasta,
        },
        'subidas': primeros(subidas),
        'bajadas': primeros(bajadas),
    }


def obtener_afinidad_periodo(categoria: str, desde: date, hasta: date,
                             limite: int = 15) -> list[list[str | float]]:
    """Devuelve nombres y puntuaciones con la misma fórmula de Favoritos."""
    if categoria not in CATEGORIAS or desde > hasta or not 1 <= limite <= 100:
        raise ValueError('La categoría, el intervalo o el límite no son válidos.')
    return [[fila['nombre'], fila['estimacion']]
            for fila in _afinidad(categoria, desde, hasta, limite)]


def _afinidad(categoria: str, desde: date, hasta: date, limite: int, conexion=None) -> list:
    """Conserva las identidades internas para comparar aunque coincidan los nombres."""
    zona = ZoneInfo(settings.ZONA_HORARIA)
    opciones = {'conexion': conexion} if conexion is not None else {}
    eventos, fichas = obtener_datos_personales(
        hasta, settings.ZONA_HORARIA, settings.ZONA_ORIGEN, desde, **opciones)
    preparar(eventos, fichas)
    descripciones = describir_canciones(fichas)
    seleccion = seleccionar(eventos, desde, zona)
    dias = (hasta - desde).days + 1
    opciones = {'categoria': categoria} if conexion is not None else {}
    rankings = obtener_rankings(seleccion, descripciones, zona, dias, limite, **opciones)
    return rankings['rankings'][categoria]['favoritos_estimados']


def _periodo(conexion, categoria: str, desde: date, hasta: date) -> dict:
    """Ordena todas las filas igual que Temporal, sin cortar el conjunto."""
    if categoria == 'albumes':
        grupos = ('SELECT id_album AS identidad, nombre, rep AS reproducciones, ms AS tiempo_ms '
                  'FROM (' + albumes_agrupados((desde, hasta), '') + ') AS albumes')
    else:
        grupos = grupos_ranking(categoria, 'WHERE TRUE' + RANGO_SQL)
    with conexion.cursor() as cursor:
        cursor.execute('WITH grupos AS (' + grupos + ') '
                       'SELECT *, ROW_NUMBER() OVER (ORDER BY ' + ORDEN_TIEMPO + ') '
                       'FROM grupos ORDER BY ' + ORDEN_REPRODUCCIONES, (desde, hasta))
        filas = cursor.fetchall()
    favoritas = _afinidad(categoria, desde, hasta, maxsize, conexion)
    return {
        'escuchas': [(i, n, rep) for i, n, rep, _, _ in filas],
        'tiempo': [(f[0], f[1], f[3] or 0) for f in sorted(filas, key=lambda x: x[4])],
        'afinidad': [(f['id'], f['nombre'], f['estimacion']) for f in favoritas],
    }


def _cambios(actual: list, anterior: list, limite: int = 5) -> dict:
    """Compara la unión completa antes de limitar, manteniendo el orden de los empates."""
    despues = {i: (n, v) for i, n, v in actual}
    antes = {i: (n, v) for i, n, v in anterior}
    subidas, bajadas = [], []
    for identidad in dict.fromkeys([*despues, *antes]):
        nombre, nuevo = despues.get(identidad, (None, 0))
        previo, viejo = antes.get(identidad, (None, 0))
        delta = round(nuevo - viejo, 2)
        if delta:
            destino = subidas if delta > 0 else bajadas
            destino.append({'nombre': nombre or previo, 'antes': viejo, 'despues': nuevo,
                            'variacion': delta})
    return {clave: sorted(filas, key=lambda f: -abs(f['variacion']))[:limite]
            for clave, filas in (('subidas', subidas), ('bajadas', bajadas))}


def obtener_comparacion(categoria: str, dias: int, hasta: date, limite: int = 15) -> dict:
    """Lee ambos periodos y sus tres rankings en una sola instantánea PostgreSQL."""
    if categoria not in CATEGORIAS or dias not in DURACIONES or not 1 <= limite <= 100:
        raise ValueError('Comparación no admitida.')
    inicio = hasta - timedelta(days=dias - 1)
    anterior = inicio - timedelta(days=dias)
    fin = inicio - timedelta(days=1)
    with gestionar_conexion(lectura_repetible=True) as conexion:
        with conexion.cursor() as cursor:
            primero, ultimo = _rango_valido(cursor)
        actual = _periodo(conexion, categoria, inicio, hasta)
        previo = _periodo(conexion, categoria, anterior, fin)
    completa = bool(primero and ultimo and primero <= anterior and ultimo >= hasta)
    cambios = {k: _cambios(actual[k], previo[k]) if completa else {'subidas': [], 'bajadas': []}
               for k in actual}

    def top(datos: dict) -> dict:
        """Limita únicamente la representación pública."""
        return {k: [[n, v] for _, n, v in filas[:limite]] for k, filas in datos.items()}

    return {
        'categoria': categoria, 'dias': dias, 'hasta': hasta,
        'periodo_actual': {'desde': inicio, 'hasta': hasta},
        'periodo_anterior': {'desde': anterior, 'hasta': fin},
        'cobertura': {'completa': completa, 'desde_disponible': primero, 'hasta_disponible': ultimo},
        'actual': top(actual), 'anterior': top(previo), 'cambios': cambios,
        **cambios['escuchas'],
    }
