"""Calcula rankings de afinidad para una ventana temporal concreta."""
from datetime import date
from zoneinfo import ZoneInfo

from config.settings import settings
from src.backend.analisis.datos_personales import obtener_datos_personales
from src.backend.analisis.identidades_personales import describir_canciones
from src.backend.analisis.resumen_personal import obtener_rankings
from src.backend.analisis.sesiones_personales import preparar, seleccionar

CATEGORIAS = frozenset({'artistas', 'canciones', 'albumes'})


def obtener_afinidad_periodo(categoria: str, desde: date, hasta: date,
                             limite: int = 15) -> list[list[str | float]]:
    """Devuelve nombres y puntuaciones con la misma fórmula de Favoritos."""
    if categoria not in CATEGORIAS or desde > hasta or not 1 <= limite <= 100:
        raise ValueError('La categoría, el intervalo o el límite no son válidos.')
    zona = ZoneInfo(settings.ZONA_HORARIA)
    eventos, fichas = obtener_datos_personales(
        hasta, settings.ZONA_HORARIA, settings.ZONA_ORIGEN, desde)
    preparar(eventos, fichas)
    descripciones = describir_canciones(fichas)
    seleccion = seleccionar(eventos, desde, zona)
    dias = (hasta - desde).days + 1
    rankings = obtener_rankings(seleccion, descripciones, zona, dias, limite)
    return [[fila['nombre'], fila['estimacion']]
            for fila in rankings['rankings'][categoria]['favoritos_estimados']]
