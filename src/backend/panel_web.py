"""Contrato y lectura acotada del informe que el propietario prepara para la web."""
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from config.settings import settings

MAX_BYTES = 1_500_000


class Modelo(BaseModel):
    """Base cerrada para impedir que se cuelen campos del historial."""
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False, str_max_length=350)


class Dato(Modelo):
    """Valor legible y, cuando corresponda, su referencia anterior."""
    nombre: str
    valor: float | str
    unidad: Literal['numero', 'ms', 'porcentaje', 'fecha', 'mes', 'puntos'] = 'numero'
    anterior: float | None = None


class Fila(Dato):
    """Elemento de una clasificación con información desplegable."""
    detalles: list[Dato] = Field(default_factory=list, max_length=40)


class Serie(Modelo):
    """Grupo de filas que comparte un resumen y una nota de lectura."""
    titulo: str
    nota: str = ''
    filas: list[Fila] = Field(max_length=100)
    resumen: list[Dato] = Field(default_factory=list, max_length=20)


class Seccion(Modelo):
    """Sección del menú del informe."""
    titulo: str
    series: list[Serie] = Field(min_length=1, max_length=48)


class Dia(Modelo):
    """Actividad diaria agregada para el calendario."""
    fecha: date
    tiempo_ms: int
    escuchas_validas: int
    artistas_nuevos: int
    record_tiempo_observado: bool
    regresos: int


class PanelMusical(Modelo):
    """Versión publicada del informe de todo el historial."""
    version: Literal[1]
    generado: datetime
    desde: date
    hasta: date
    zona: str
    total: int
    perfil: str
    secundario: str | None = None
    destacados: list[Dato] = Field(max_length=6)
    secciones: list[Seccion] = Field(min_length=1, max_length=12)
    calendario: list[Dia] = Field(max_length=3660)


def ruta_panel():
    """Ubicación privada del informe que comparten la CLI y la API."""
    return settings.DATA_DIR / 'panel' / 'musica-v1.json'


def leer_panel(total: int) -> dict | None:
    """No servir un fichero incompleto, de otra versión o con otro total."""
    if not settings.IW_PANEL_WEB:
        return None
    try:
        with ruta_panel().open('rb') as archivo:
            contenido = archivo.read(MAX_BYTES + 1)
        if len(contenido) > MAX_BYTES:
            return None
        panel = PanelMusical.model_validate_json(contenido)
        if panel.total == total:
            return panel.model_dump(mode='json', exclude_none=True)
    except (OSError, ValueError):
        pass
    return None
