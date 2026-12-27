"""Describe las respuestas de lectura v1 sin modificar sus valores históricos"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel
from src.backend.panel_web import PanelMusical


class EstadoPanel(BaseModel):
    """Estado público mínimo para indicar por qué el informe no aparece."""

    estado: Literal['desactivado', 'ausente', 'demasiado_grande',
                    'contrato_invalido', 'desactualizado']
    motivo: str


class ResumenGeneral(BaseModel):
    """Contrato del resumen general."""

    rango_disponible: dict[str, date | None] | None = None
    totales: dict[str, Any]
    tiempos_ms: dict[str, Any]
    actividad: dict[str, Any]
    tops: dict[str, Any]
    momentos: dict[str, Any]
    patrones: dict[str, Any]
    panel: PanelMusical | None = None
    panel_estado: EstadoPanel | None = None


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


class AfinidadPeriodo(BaseModel):
    """Puntuación de afinidad agregada dentro del intervalo solicitado."""

    categoria: Literal['artistas', 'canciones', 'albumes']
    rango: RangoDisponible
    tops: dict[str, list[tuple[str, float]]]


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


class AlbumCatalogo(BaseModel):
    """Álbum confirmado, con etiquetas suficientes para distinguir homónimos."""

    id: int
    nombre: str
    tipo: str | None
    fecha_lanzamiento: str | None
    artistas: list[str]
    desambiguacion: str


class PaginaAlbumes(BaseModel):
    """Página de álbumes Spotify confirmados."""

    items: list[AlbumCatalogo]
    total: int
    limite: int
    desplazamiento: int


class AlbumDetalle(BaseModel):
    """Metadatos confirmados del álbum."""

    id: int
    nombre: str
    tipo: str | None
    fecha_lanzamiento: str | None
    artistas: list[str]


class EstadisticasAlbum(BaseModel):
    """Contrato de la ficha histórica de álbum."""

    album: AlbumDetalle
    totales: dict[str, Any]
    tiempos_ms: dict[str, Any]
    mes_mas_escuchado: dict[str, Any]
    tops: dict[str, Any]
    patrones: dict[str, Any]


class CambioTendencia(BaseModel):
    """Cambio agregado de una entidad, sin IDs ni eventos."""

    nombre: str
    antes: int
    despues: int
    variacion: int


class PeriodoTendencias(BaseModel):
    """Ventana inclusiva de una comparación."""

    desde: date
    hasta: date


class TendenciasHistoricas(BaseModel):
    """Dos ventanas de escucha agregadas y el alcance disponible."""

    categoria: Literal['artistas', 'canciones', 'albumes']
    dias: Literal[7, 30, 90, 365]
    hasta: date
    periodo_actual: PeriodoTendencias
    periodo_anterior: PeriodoTendencias
    cobertura: dict[str, Any]
    subidas: list[CambioTendencia]
    bajadas: list[CambioTendencia]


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
