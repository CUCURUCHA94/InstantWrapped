"""Describe las respuestas de lectura v1 sin modificar sus valores históricos"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel
from src.backend.panel_web import PanelMusical


class ResumenGeneral(BaseModel):
    """Contrato del resumen general."""

    totales: dict[str, Any]
    tiempos_ms: dict[str, Any]
    actividad: dict[str, Any]
    tops: dict[str, Any]
    momentos: dict[str, Any]
    patrones: dict[str, Any]
    panel: PanelMusical | None = None


class RangoDisponible(BaseModel):
    """Fechas inclusivas disponibles, o nulas cuando no hay datos."""

    desde: date | None
    hasta: date | None


class RangoTemporal(RangoDisponible):
    """Intervalo seleccionado con su granularidad."""

    granularidad: Literal['mes', 'dia']


class PuntoTemporal(BaseModel):
    """Agregado de un día o mes."""

    periodo: str
    reproducciones: int
    tiempo_ms: int


class CeldaCalor(BaseModel):
    """Reproducciones de una hora y día de semana."""

    dia_semana: int
    hora: int
    total: int


class ResumenTemporal(ResumenGeneral):
    """Contrato del análisis temporal, incluidos los intervalos vacíos."""

    rango_disponible: RangoDisponible
    rango: RangoTemporal
    serie_temporal: list[PuntoTemporal]
    mapa_calor: list[CeldaCalor]
    artista: dict[str, Any] | None
    cancion_periodo: dict[str, Any] | None


class Artista(BaseModel):
    """Identidad local de un artista."""

    id: int
    nombre: str


class Cancion(Artista):
    """Identidad de una canción en el catálogo local."""

    artista_principal: str | None


class PaginaArtistas(BaseModel):
    """Página de artistas."""

    items: list[Artista]
    total: int
    limite: int
    desplazamiento: int


class PaginaCanciones(BaseModel):
    """Página de canciones."""

    items: list[Cancion]
    total: int
    limite: int
    desplazamiento: int


class EstadisticasArtista(BaseModel):
    """Contrato de la ficha completa de artista."""

    artista: Artista
    totales: dict[str, Any]
    tiempos_ms: dict[str, Any]
    actividad: dict[str, Any]
    tops: dict[str, Any]
    patrones: dict[str, Any]
    cobertura_catalogo: dict[str, Any]


class EstadisticasCancion(BaseModel):
    """Contrato de la ficha completa de canción."""

    cancion: dict[str, Any]
    artistas: dict[str, Any]
    album: dict[str, Any]
    totales: dict[str, Any]
    tiempos_ms: dict[str, Any]
    mes_mas_escuchado: dict[str, Any]
    patrones: dict[str, Any]
