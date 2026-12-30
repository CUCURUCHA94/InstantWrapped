"""Contrato y lectura acotada del informe que el propietario prepara para la web."""
import hashlib
import json
from calendar import isleap
from datetime import date, datetime
from functools import lru_cache
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from config.settings import settings
from src.backend.conexdb import gestionar_conexion

## -- ## -- ## -- ## --| CONTRATOS DEL INFORME WEB |-- ## -- ## -- ## -- ##
MAX_BYTES = 1_500_000
MAX_DETALLE = 32_000_000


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
    icono: Literal['nota', 'disco', 'disco_abierto', 'microfono', 'calendario', 'auriculares',
                   'llama', 'estrella', 'onda', 'globo', 'duo', 'grupo', 'sesion', 'luna',
                   'sol', 'candado', 'album', 'artista', 'reloj', 'coleccion', 'secreto'] | None = None
    nivel: int | Literal['bronce', 'plata', 'oro', 'secreto'] | None = None
    familia: Literal['Canciones', 'Artistas', 'Álbumes', 'Géneros', 'Décadas', 'Orígenes',
                     'Colaboraciones', 'Álbumes completos', 'Reencuentros', 'Extras',
                     'Estrenos', 'Días escuchados', 'Meses escuchados',
                     'Años escuchados', 'Rachas',
                     'Tiempo', 'Una canción', 'Un artista', 'Artistas en un día',
                     'Canciones por sesión', 'Sesiones escuchadas', 'Reproducciones', 'Noches', 'Madrugadas', 'Fines de semana',
                     'Otros hitos'] | None = None
    clase: Literal['normal', 'secreto', 'ultrasecreto'] | None = None
    figura: Literal['especial_a', 'especial_b', 'especial_c', 'especial_d', 'especial_e',
                    'especial_f', 'especial_g', 'especial_h', 'extra_a', 'extra_b'] | None = None
    estado: Literal['conseguido', 'pendiente'] | None = None

    @field_validator('nivel')
    @classmethod
    def nivel_en_rango(cls, valor):
        """Conserva etiquetas v1 antiguas y limita los nuevos ocho niveles."""
        if isinstance(valor, int) and not 1 <= valor <= 8:
            raise ValueError('nivel fuera del rango permitido')
        return valor


class Serie(Modelo):
    """Grupo de filas que comparte un resumen y una nota de lectura."""
    titulo: str
    nota: str = ''
    filas: list[Fila] = Field(max_length=250)
    resumen: list[Dato] = Field(default_factory=list, max_length=20)


class Seccion(Modelo):
    """Sección del menú del informe."""
    titulo: str
    series: list[Serie] = Field(min_length=1, max_length=48)


class SesionDia(Modelo):
    """Tramo diario de una sesión sin pistas, dispositivos ni identificadores."""
    inicio: str = Field(pattern=r'^(?:[01]\d|2[0-3]):[0-5]\d$')
    fin: str = Field(pattern=r'^(?:[01]\d|2[0-3]):[0-5]\d$')
    inicio_anterior: bool | None = None
    tiempo_ms: int = Field(gt=0)
    escuchas_validas: int = Field(ge=0)
    pausas_ms: int = Field(ge=0)
    bucles: int = Field(ge=0)


class RecuerdoDia(Modelo):
    """Un hito agregado, sin identificadores ni horas de escucha."""
    clase: Literal['cancion', 'artista', 'album', 'racha', 'regreso', 'record']
    nombre: str
    valor: int = Field(gt=0)


class Dia(Modelo):
    """Actividad diaria agregada para el calendario."""
    fecha: date
    tiempo_ms: int
    escuchas_validas: int
    artistas_nuevos: int
    record_tiempo_observado: bool
    regresos: int
    sesiones: list[SesionDia] | None = Field(default=None, max_length=300)
    recuerdos: list[RecuerdoDia] | None = Field(default=None, max_length=6)


IndicadorAnual = Literal['exploracion', 'fidelidad', 'diversidad', 'nostalgia',
                         'constancia', 'repeticion']


class EvidenciaAnual(Modelo):
    """Cobertura agregada necesaria para leer los indicadores anuales."""

    escuchas_validas: int
    dias_activos: int
    dias_observables: int
    escuchas_previas: int
    dias_previos: int
    historial_previo_90_dias: bool
    historial_anterior_365_dias: bool
    artistas_recurrentes: int | None = Field(default=None, ge=0)
    artistas_descubiertos: int | None = Field(default=None, ge=0)
    artistas: int | None = Field(default=None, ge=0)
    bucles: int | None = Field(default=None, ge=0)
    regresos_adicionales: int | None = Field(default=None, ge=0)
    escuchas_de_canciones_antiguas: int | None = Field(default=None, ge=0)


class PuntuacionPersonalidad(Modelo):
    """Solo se publican la descripción del perfil y su similitud agregada."""
    nombre: str
    puntos: float = Field(ge=0, le=100)
    color: str = Field(pattern=r'^#[a-fA-F0-9]{6}$')
    descripcion: str


class PerfilAnual(Modelo):
    """Resumen agregado de un año, sin eventos ni identificadores de escucha."""

    anio: int
    desde: date
    hasta: date
    perfil: str
    secundario: str | None = None
    personalidades: list[PuntuacionPersonalidad] | None = Field(default=None, max_length=12)
    constancia_ponderada: float | None = Field(default=None, ge=0, le=1)
    indicadores: dict[IndicadorAnual, float | None]
    intensidades: dict[IndicadorAnual, float | None] | None = None
    disponibles: list[IndicadorAnual] = Field(max_length=6)
    evidencia: EvidenciaAnual
    avisos: list[str] = Field(default_factory=list, max_length=8)
    hechos: list[str] = Field(default_factory=list, max_length=2)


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
    perfiles_anuales: list[PerfilAnual] | None = Field(default=None, max_length=100)
    tiempo_ms_total: int | None = None
    resumen_desde: date | None = None
    resumen_hasta: date | None = None
    origen_hash: str | None = Field(default=None, pattern=r'^[a-f0-9]{64}$')
    catalogo_hash: str | None = Field(default=None, pattern=r'^[a-f0-9]{64}$')


def ruta_panel():
    """Ubicación privada del informe que comparten la CLI y la API."""
    return settings.DATA_DIR / 'panel' / 'musica-v1.json'


def origen_hash() -> str:
    """Identifica la base local sin almacenar ni publicar credenciales."""
    origen = '|'.join(str(valor) for valor in (
        settings.DB_HOST, settings.DB_PORT, settings.DB_NAME))
    return hashlib.sha256(origen.encode('utf-8')).hexdigest()


def huella_catalogo_actual() -> str:
    """Resume las dimensiones y vínculos que afectan a los paneles."""
    consultas = (
        ('canciones', 'SELECT id_cancion, uri_original, nombre, nombre_album, '
         'numero_pista, enriquecida_api, artista_principal '
         'FROM analisis.dim_cancion ORDER BY id_cancion'),
        ('artistas', 'SELECT id_artista, nombre FROM analisis.dim_artista ORDER BY id_artista'),
        ('creditos', 'SELECT id_cancion, id_artista FROM analisis.artista_cancion '
         'ORDER BY id_cancion, id_artista'),
        ('albumes', 'SELECT id_album, nombre, spotify_uri, tipo_album, fecha_lanzamiento, total_tracks '
         'FROM analisis.dim_album ORDER BY id_album'),
        ('album_artista', 'SELECT id_album, id_artista FROM analisis.album_artista '
         'ORDER BY id_album, id_artista'),
        ('spotify', "SELECT clave, estado, aplicada, respuesta #>> '{album,name}', "
         "respuesta #>> '{album,uri}', respuesta #>> '{album,id}', spotify_id, "
         "respuesta #>> '{album,total_tracks}', respuesta ->> 'disc_number', "
         "respuesta ->> 'track_number', respuesta #>> '{album,release_date}', "
         "respuesta #>> '{album,album_type}' "
         "FROM cache_spotify.peticion WHERE tipo = 'track' ORDER BY clave"),
    )
    # Invalida también el panel al cambiar las reglas, aunque el historial sea idéntico.
    from src.backend.analisis.identidad_logros import METAS
    huella = hashlib.sha256(json.dumps(METAS, sort_keys=True).encode())
    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            for tabla, consulta in consultas:
                cursor.execute(consulta)
                huella.update(tabla.encode('utf-8') + b'\0')
                for fila in cursor:
                    huella.update(json.dumps(fila, ensure_ascii=False, default=str,
                                             separators=(',', ':')).encode('utf-8') + b'\n')
    return huella.hexdigest()


@lru_cache(maxsize=2)
def _validar(contenido: bytes) -> PanelMusical:
    """Reutiliza solo la validación del mismo contenido, nunca su vigencia."""
    return PanelMusical.model_validate_json(contenido)


def _cargar_panel(resumen: dict | int | None) -> tuple[dict, PanelMusical | None]:
    """Valida la misma copia del informe que se usará para responder."""
    if not settings.IW_PANEL_WEB:
        return {'estado': 'desactivado', 'motivo': 'La lectura web del informe está desactivada.'}, None
    try:
        with ruta_panel().open('rb') as archivo:
            contenido = archivo.read(MAX_BYTES + 1)
    except FileNotFoundError:
        return {'estado': 'ausente', 'motivo': 'No existe un informe preparado.'}, None
    except OSError:
        return {'estado': 'ausente', 'motivo': 'No se pudo leer el informe.'}, None
    if len(contenido) > MAX_BYTES:
        return {'estado': 'demasiado_grande', 'motivo': 'El informe supera el límite local.'}, None
    try:
        panel = _validar(contenido)
    except ValueError:
        return {'estado': 'contrato_invalido', 'motivo': 'El informe no cumple el contrato v1.'}, None

    if isinstance(resumen, int):
        resumen = {'totales': {'reproducciones': resumen}}
    resumen = resumen or {}
    totales = resumen.get('totales') or {}
    tiempos = resumen.get('tiempos_ms') or {}
    rango = resumen.get('rango_disponible') or {}
    if 'reproducciones' in totales and panel.total != totales['reproducciones']:
        return {'estado': 'desactualizado', 'motivo': 'El total no coincide con el resumen actual.'}, None
    if panel.tiempo_ms_total is not None and 'total' in tiempos and panel.tiempo_ms_total != tiempos['total']:
        return {'estado': 'desactualizado', 'motivo': 'El tiempo total no coincide con el resumen actual.'}, None
    if panel.resumen_desde is not None and rango.get('desde') is not None and panel.resumen_desde != rango['desde']:
        return {'estado': 'desactualizado', 'motivo': 'El inicio del historial cambió.'}, None
    if panel.resumen_hasta is not None and rango.get('hasta') is not None and panel.resumen_hasta != rango['hasta']:
        return {'estado': 'desactualizado', 'motivo': 'El cierre del historial cambió.'}, None
    if panel.origen_hash and panel.origen_hash != origen_hash():
        return {'estado': 'desactualizado', 'motivo': 'El informe procede de otra base local.'}, None

    verificacion = ('comprobada' if (
        'reproducciones' in totales and 'total' in tiempos
        and rango.get('desde') is not None and rango.get('hasta') is not None
        and panel.catalogo_hash is not None) else 'sin verificar')
    if panel.catalogo_hash:
        try:
            if panel.catalogo_hash != huella_catalogo_actual():
                return {'estado': 'desactualizado', 'motivo': 'El catálogo cambió después de generar el informe.'}, None
        except Exception:  # pylint: disable=broad-exception-caught
            verificacion = 'sin verificar'
    return {
        'estado': 'listo', 'motivo': 'Informe válido y compatible con el origen local.',
        'verificacion': verificacion, 'generado': panel.generado.isoformat(),
        'desde': panel.desde.isoformat(), 'hasta': panel.hasta.isoformat(),
        'total': panel.total,
    }, panel


def inspeccionar_panel(resumen: dict | int | None = None) -> dict:
    """Describe el archivo y su vigencia sin devolver contenido personal."""
    return _cargar_panel(resumen)[0]


_PRIVADOS = {'tiempo_ms_total', 'resumen_desde', 'resumen_hasta', 'origen_hash', 'catalogo_hash'}


def revision_panel(panel: PanelMusical) -> str:
    """Identifica una publicación sin revelar las huellas privadas."""
    return hashlib.sha256(panel.model_dump_json(exclude_none=True).encode()).hexdigest()


def ruta_detalle(panel: PanelMusical):
    """Vincula el complemento privado a una única publicación atómica de v1."""
    return ruta_panel().with_name(f'detalle-{revision_panel(panel)}.json')


def _ampliar(panel: PanelMusical) -> PanelMusical:
    """Los informes antiguos siguen siendo autosuficientes."""
    try:
        with ruta_detalle(panel).open('rb') as archivo:
            contenido = archivo.read(MAX_DETALLE + 1)
    except FileNotFoundError:
        return panel
    if len(contenido) > MAX_DETALLE:
        raise ValueError('Detalle fuera de límite.')
    completo = _validar(contenido)
    if any(getattr(completo, campo) != getattr(panel, campo)
           for campo in _PRIVADOS | {'generado', 'desde', 'hasta', 'zona', 'total'}):
        raise ValueError('El complemento no corresponde a esta publicación.')
    return completo


def _fechas_recuerdo(panel: PanelMusical, fecha: date) -> set[date]:
    """Conserva aniversarios y el último día con recuerdos, como storyFor."""
    fechas = set()
    ultima = None
    aniversarios = {(fecha.month, fecha.day)}
    if (2, 28) in aniversarios and not isleap(fecha.year):
        aniversarios.add((2, 29))
    for dia in panel.calendario:
        if dia.fecha <= fecha and dia.recuerdos:
            if (dia.fecha.month, dia.fecha.day) in aniversarios:
                fechas.add(dia.fecha)
            if ultima is None or dia.fecha > ultima:
                ultima = dia.fecha
    if ultima:
        fechas.add(ultima)
    return fechas


def _etiquetar(panel: PanelMusical) -> PanelMusical:
    """Resuelve los QID antiguos sin modificar el modelo almacenado en caché."""
    from src.backend.catalogo.fuentes import nombre_genero
    for grupo in panel.secciones:
        for serie in grupo.series:
            if serie.titulo == 'Géneros':
                for fila in serie.filas:
                    codigo = fila.nombre.removeprefix('wikidata:')
                    if codigo.startswith('Q') and codigo[1:].isdigit():
                        fila.nombre = nombre_genero(codigo)
    return panel


def precarga(panel: PanelMusical) -> dict:
    """Proyecta el contrato v1 sin modificar el informe privado ni sus listas."""
    datos = panel.model_dump(mode='json', exclude_none=True,
                             exclude=_PRIVADOS | {'calendario', 'secciones'})
    recuerdos = _fechas_recuerdo(panel, panel.hasta)
    datos['revision'] = revision_panel(panel)
    panel = _etiquetar(panel.model_copy(deep=True))
    datos['calendario'] = [
        dia.model_dump(mode='json', exclude_none=True, exclude=(
            {'sesiones'} if dia.fecha in recuerdos else {'sesiones', 'recuerdos'}))
        for dia in panel.calendario]
    secciones = []
    for grupo in panel.secciones:
        if grupo.titulo in ('Tendencias', 'Álbumes'):
            continue
        if grupo.titulo == 'Favoritos':
            grupo = grupo.model_copy(update={'series': [
                serie.model_copy(update={'filas': serie.filas[:5]}) for serie in grupo.series]})
        secciones.append(grupo.model_dump(mode='json', exclude_none=True))
    datos['secciones'] = secciones
    return datos


def panel_vigente(resumen: dict, revision: str | None) -> PanelMusical | None:
    """Rechaza detalles de otras publicaciones o de procedencia incierta."""
    estado, panel = _cargar_panel(resumen)
    if panel and panel.origen_hash and estado.get('verificacion') == 'comprobada':
        completo = _ampliar(panel)
        if revision is None or revision_panel(completo) == revision:
            return completo
    return None


def detalle_panel(panel: PanelMusical, bloque: str, fecha: date | None) -> dict:
    """Devuelve únicamente el bloque solicitado de la misma publicación."""
    if fecha is not None:
        dias = {fecha} if bloque == 'dia' else _fechas_recuerdo(panel, fecha)
        excluir = {'recuerdos'} if bloque == 'dia' else {'sesiones'}
        return {'calendario': [dia.model_dump(mode='json', exclude_none=True, exclude=excluir)
                               for dia in panel.calendario if dia.fecha in dias]}
    titulo = {'favoritos': 'Favoritos', 'tendencias': 'Tendencias',
              'colaboraciones': 'Álbumes'}[bloque]
    return {'secciones': [grupo.model_dump(mode='json', exclude_none=True)
                          for grupo in panel.secciones if grupo.titulo == titulo]}


def respuesta_panel(resumen: dict | int | None, ligera: bool = False) -> dict:
    """Expone solo el contenido público o el motivo de indisponibilidad."""
    estado, panel = _cargar_panel(resumen)
    if panel is None:
        return {'panel_estado': estado}
    if ligera and panel.origen_hash and estado.get('verificacion') == 'comprobada':
        return {'panel': precarga(_ampliar(panel))}
    return {'panel': _etiquetar(panel.model_copy(deep=True)).model_dump(
        mode='json', exclude_none=True, exclude=_PRIVADOS)}


def leer_panel(resumen: dict | int | None = None) -> dict | None:
    """Devuelve el informe público solo si está vigente."""
    return respuesta_panel(resumen).get('panel')
