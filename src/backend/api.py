"""API HTTP de solo lectura para las estadisticas de InstantWrapped"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from datetime import date
from typing import Any, Callable, Dict, Literal
#--| Terceros
import psycopg2
import uvicorn
from fastapi import Depends, FastAPI, HTTPException, Path, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware
#--| Mis imports
from config.settings import settings
from src.backend.analisis.artistas import obtener_estadisticas_artistas
from src.backend.analisis.canciones import obtener_estadisticas_cancion
from src.backend.analisis.albumes import obtener_estadisticas_album
from src.backend.analisis.catalogos import listar_albumes, listar_artistas, listar_canciones
from src.backend.analisis.general import obtener_estadisticas_generales, resumen_para_validar_panel
from src.backend.analisis.temporal import obtener_estadisticas_temporales
from src.backend.analisis.tendencias import (
    obtener_afinidad_periodo, obtener_comparacion, obtener_tendencias_historicas,
)
from src.backend.conexdb import verificar_conexion
from src.backend.contratos_api import (
    AfinidadPeriodo, EstadisticasAlbum, EstadisticasArtista, EstadisticasCancion,
    PaginaAlbumes, PaginaArtistas, PaginaCanciones,
    ResumenGeneral, ResumenTemporal, TendenciasHistoricas,
)
from src.backend.logs import logger_personalizado
from src.backend.panel_web import (
    detalle_panel, leer_panel, panel_vigente, respuesta_panel, revision_panel,
)
from src.backend.portabilidad import generar_portatil
from src.backend.seguridad_api import CLIENTES_API, limites_api, requerir_permiso

api_logger = logger_personalizado('API', 'api.log')
MAX_ENTERO_BD = 2**63 - 1
PANEL_CAMBIADO = 'El informe ha cambiado o no se pudo comprobar. Actualiza el panel.'
DOCUMENTACION_LOCAL = (
    settings.API_DOCUMENTACION_LOCAL and settings.ENVIRONMENT == 'development' and not CLIENTES_API
)

app = FastAPI(
    title='InstantWrapped API',
    description='API de solo lectura para las estadisticas musicales.',
    version='1.0.0',
    docs_url='/docs' if DOCUMENTACION_LOCAL else None,
    redoc_url='/redoc' if DOCUMENTACION_LOCAL else None,
    openapi_url='/openapi.json' if DOCUMENTACION_LOCAL else None,
)
if settings.IW_MINIWEB_LOCAL:
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=['127.0.0.1', 'localhost'],
                       www_redirect=False)
else:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.API_CORS_ORIGINS),
        allow_credentials=False,
        allow_methods=['GET'],
        allow_headers=['*'],
    )


@app.middleware('http')
async def privacidad_respuestas(request: Request, call_next):
    """Evita almacenar estadísticas privadas y aísla la interfaz local."""
    respuesta = await call_next(request)
    if request.url.path.startswith('/api/') or request.url.path == '/miniweb/exportar':
        respuesta.headers['Cache-Control'] = 'private, no-store'
    if settings.IW_MINIWEB_LOCAL:
        respuesta.headers.update({
            'Referrer-Policy': 'no-referrer',
            'X-Content-Type-Options': 'nosniff',
            'X-Frame-Options': 'DENY',
            'Cross-Origin-Resource-Policy': 'same-origin',
            'Content-Security-Policy': (
                "default-src 'self'; style-src 'self' 'unsafe-inline'; object-src 'none'; "
                "base-uri 'none'; frame-ancestors 'none'; form-action 'none'"
            ),
        })
    return respuesta


def _panel_web_disponible() -> bool:
    """Permite el panel a clientes autorizados o al perfil local explícito."""
    return settings.IW_PANEL_WEB and (bool(CLIENTES_API) or settings.IW_MINIWEB_LOCAL)


@app.post('/miniweb/exportar', include_in_schema=False)
def exportar_miniweb(request: Request) -> JSONResponse:
    """Genera una descarga privada solo desde la propia miniweb de la instancia local."""
    if not settings.IW_MINIWEB_LOCAL or CLIENTES_API:
        raise HTTPException(404, 'Exportación local no disponible.')
    if (request.url.hostname not in ('localhost', '127.0.0.1')
            or request.headers.get('origin') != f'{request.url.scheme}://{request.url.netloc}'
            or request.headers.get('sec-fetch-site', 'same-origin') != 'same-origin'
            or request.headers.get('x-instantwrapped') != 'miniweb'):
        raise HTTPException(403, 'Abre la miniweb desde su dirección local.')
    if request.query_params:
        raise HTTPException(422, 'Actualiza la miniweb para descargar Tu Wrapped.')

    def generar():
        try:
            return generar_portatil()
        except ValueError:
            return None

    informe = _consultar_bd(generar)
    if informe is None:
        raise HTTPException(409, 'Actualiza el historial antes de exportar.')
    respuesta = JSONResponse(informe, headers={
        'Content-Disposition': 'attachment; filename="tu-wrapped.json"',
        'Cache-Control': 'private, no-store',
        'X-Content-Type-Options': 'nosniff',
        'Cross-Origin-Resource-Policy': 'same-origin',
    })
    if len(respuesta.body) > 128 * 1024 * 1024:
        raise HTTPException(413, 'El archivo supera 128 MiB. Exporta un periodo más corto.')
    return respuesta


_MINIWEB_DIR = settings.BASE_DIR / 'src' / 'frontend' / 'miniweb' / 'dist'
app.mount('/miniweb', StaticFiles(directory=str(_MINIWEB_DIR), html=True,
                                 check_dir=False), name='miniweb')


#----| Traduce errores de PostgreSQL a respuestas seguras para el cliente
def _consultar_bd(consulta: Callable[[], Any], contar: bool = True) -> Any:
    """Ejecuta una consulta y no filtra detalles internos de PostgreSQL."""
    with limites_api.admitir(contar):
        try:
            return consulta()
        except psycopg2.Error:
            api_logger.error('[API_BD_ERROR] --> Fallo al consultar PostgreSQL')
            raise HTTPException(
                status_code=503,
                detail='La base de datos no esta disponible.',
            ) from None
        except Exception as error:
            api_logger.error('[API_ERROR] --> Tipo de error: %s',
                             type(error).__name__)
            raise HTTPException(
                status_code=500,
                detail='No se pudo completar la consulta.',
            ) from None


#----| Comprobacion de disponibilidad de la API y su base de datos
@app.get('/api/v1/health', dependencies=[Depends(requerir_permiso('health'))])
def health() -> Dict[str, str]:
    """Comprueba que PostgreSQL responde antes de servir analiticas."""
    if not _consultar_bd(verificar_conexion, contar=False):
        raise HTTPException(
            status_code=503,
            detail='La base de datos no esta disponible.',
        )
    return {'status': 'ok'}


#----| Analisis global
@app.get('/api/v1/analisis/general', responses={200: {'model': ResumenGeneral}}, dependencies=[
    Depends(requerir_permiso('analisis:general'))])
def analisis_general(
        limite_top: int = Query(default=5, ge=1, le=20),
        vista: Literal['completa', 'ligera'] = 'completa') -> Dict[str, Any]:
    """Devuelve el resumen general calculado por InstantWrapped."""
    def resumen():
        """Combina las métricas globales con el panel autorizado.

        Args:
            Esta función no recibe argumentos.

        Returns:
            Resumen general y datos del panel disponible.
        """
        datos = obtener_estadisticas_generales(limite_top=limite_top)
        if _panel_web_disponible():
            datos.update(respuesta_panel(datos, ligera=True) if vista == 'ligera'
                         else respuesta_panel(datos))
        return datos

    return _consultar_bd(resumen)


def _validar_peticion_panel(request: Request, permitidos: set[str]) -> None:
    """Aplica las mismas restricciones a todas las lecturas parciales."""
    claves = [clave for clave, _ in request.query_params.multi_items()]
    if set(claves) - permitidos or len(claves) != len(set(claves)):
        raise HTTPException(422, 'Parámetros desconocidos o repetidos.')
    if not _panel_web_disponible():
        raise HTTPException(404, 'Panel privado no disponible.')


@app.get('/api/v1/analisis/panel', dependencies=[Depends(requerir_permiso('analisis:general'))])
def analisis_panel(
        request: Request,
        bloque: Literal['dia', 'recuerdos', 'favoritos', 'tendencias', 'colaboraciones'],
        revision: str = Query(pattern='^[a-f0-9]{64}$'),
        fecha: date | None = None) -> Dict[str, Any]:
    """Consulta detalles sin permitir mezclar publicaciones."""
    _validar_peticion_panel(request, {'bloque', 'revision', 'fecha'})
    if (bloque in ('dia', 'recuerdos')) != (fecha is not None):
        raise HTTPException(422, 'Indica fecha solo para días y recuerdos.')
    panel = _consultar_bd(lambda: panel_vigente(resumen_para_validar_panel(), revision))
    if panel is None:
        raise HTTPException(409, PANEL_CAMBIADO)
    if fecha is not None and not panel.desde <= fecha <= panel.hasta:
        raise HTTPException(422, 'Fecha fuera del informe.')
    return {'panel': {'revision': revision, **detalle_panel(panel, bloque, fecha)}}


#----| Analisis por intervalo y tendencias temporales
@app.get('/api/v1/analisis/temporal', responses={200: {'model': ResumenTemporal}}, dependencies=[
    Depends(requerir_permiso('analisis:temporal'))])
# pylint: disable=too-many-arguments,too-many-positional-arguments
def analisis_temporal(
        desde: date | None = Query(default=None),
        hasta: date | None = Query(default=None),
        granularidad: Literal['mes', 'dia'] = Query(default='mes'),
        id_artista: int | None = Query(default=None, ge=1, le=MAX_ENTERO_BD),
        id_cancion: int | None = Query(default=None, ge=1, le=MAX_ENTERO_BD),
        id_album: int | None = Query(default=None, ge=1, le=MAX_ENTERO_BD),
        limite_top: int = Query(default=10, ge=1, le=20)) -> Dict[str, Any]:
    """Devuelve tendencias y rankings para un intervalo inclusivo."""
    if desde is not None and hasta is not None and desde > hasta:
        raise HTTPException(
            status_code=422,
            detail='La fecha inicial debe ser anterior o igual a la final.',
        )
    if (desde is None) != (hasta is None):
        raise HTTPException(
            status_code=422,
            detail='Indica ambas fechas o deja ambas sin especificar.',
        )
    if sum(value is not None for value in (id_artista, id_cancion, id_album)) > 1:
        raise HTTPException(
            status_code=422,
            detail='Filtra por un artista, canción o álbum, no por más de uno.',
        )
    if granularidad == 'dia':
        if desde is None or hasta is None:
            raise HTTPException(
                status_code=422,
                detail='El agrupamiento diario requiere ambas fechas.',
            )
        if (hasta - desde).days > 365:
            raise HTTPException(
                status_code=422,
                detail='El agrupamiento diario admite como maximo 366 dias.',
            )
    elif (desde is not None and hasta is not None
          and (hasta - desde).days > 366 * 20):
        raise HTTPException(
            status_code=422,
            detail='El agrupamiento mensual admite intervalos de hasta 20 anos.',
        )
    parametros = {'desde': desde, 'hasta': hasta, 'granularidad': granularidad,
                  'id_artista': id_artista, 'id_cancion': id_cancion,
                  'limite_top': limite_top}
    if id_album is not None:
        parametros['id_album'] = id_album
    return _consultar_bd(lambda: obtener_estadisticas_temporales(**parametros))


@app.get('/api/v1/analisis/afinidad', responses={200: {'model': AfinidadPeriodo}}, dependencies=[
    Depends(requerir_permiso('analisis:temporal'))])
def analisis_afinidad(
        categoria: Literal['artistas', 'canciones', 'albumes'] = Query(),
        desde: date = Query(),
        hasta: date = Query(),
        limite: int = Query(default=15, ge=1, le=100)) -> Dict[str, Any]:
    """Devuelve el ranking de afinidad del intervalo sin identificar eventos."""
    if desde > hasta:
        raise HTTPException(status_code=422,
                            detail='La fecha inicial debe ser anterior o igual a la final.')
    if (hasta - desde).days > 366 * 20:
        raise HTTPException(status_code=422,
                            detail='El intervalo admite hasta 20 años.')
    afinidad = _consultar_bd(lambda: obtener_afinidad_periodo(categoria, desde, hasta, limite))
    return {'categoria': categoria, 'rango': {'desde': desde, 'hasta': hasta},
            'tops': {categoria + '_afinidad': afinidad}}


@app.get('/api/v1/analisis/comparacion', dependencies=[
    Depends(requerir_permiso('analisis:general')), Depends(requerir_permiso('analisis:temporal'))])
def analisis_comparacion(
        request: Request,
        categoria: Literal['artistas', 'canciones', 'albumes'],
        dias: int, hasta: date,
        revision: str | None = Query(None, pattern='^[a-f0-9]{64}$'),
        limite: int = Query(15, ge=1, le=100)) -> Dict[str, Any]:
    """Compara dos periodos de la publicación vigente con los dos permisos."""
    _validar_peticion_panel(request, {'categoria', 'dias', 'hasta', 'revision', 'limite'})
    if dias not in (7, 30, 90, 365) or hasta.toordinal() < 2 * dias:
        raise HTTPException(422, 'Ventanas de comparación no válidas.')

    def consultar():
        """Descarta el resultado si cambia la publicación durante el cálculo."""
        panel = panel_vigente(resumen_para_validar_panel(), revision)
        if not panel:
            return None
        vigente = revision_panel(panel)
        resultado = obtener_comparacion(categoria, dias, hasta, limite)
        if not panel_vigente(resumen_para_validar_panel(), vigente):
            return None
        return {**resultado, 'revision': vigente}

    resultado = _consultar_bd(consultar)
    if resultado is None:
        raise HTTPException(409, PANEL_CAMBIADO)
    return resultado


@app.get('/api/v1/analisis/tendencias',
         responses={200: {'model': TendenciasHistoricas}}, dependencies=[
             Depends(requerir_permiso('analisis:general'))])
def analisis_tendencias(
        request: Request,
        categoria: Literal['artistas', 'canciones', 'albumes'] = Query(),
        dias: int = Query(),
        hasta: date = Query(),
        metrica: Literal['reproducciones', 'tiempo'] = Query(default='reproducciones')
        ) -> Dict[str, Any]:
    """Compara dos ventanas agregadas cuando Mi Wrapped está autorizado."""
    permitidos = {'categoria', 'dias', 'hasta', 'metrica'}
    recibidos = request.query_params.multi_items()
    claves = [clave for clave, _ in recibidos]
    if any(clave not in permitidos for clave in claves) or len(claves) != len(set(claves)):
        raise HTTPException(status_code=422,
                            detail='Parámetros desconocidos o repetidos.')
    if dias not in (7, 30, 90, 365):
        raise HTTPException(status_code=422, detail='La duración debe ser 7, 30, 90 o 365 días.')
    if not _panel_web_disponible():
        raise HTTPException(status_code=404, detail='Tendencias privadas no disponibles.')

    def consultar():
        """Carga tendencias privadas solo si hay un informe válido.

        Args:
            Esta función no recibe argumentos.

        Returns:
            Tendencias históricas o None si el panel no es válido.
        """
        resumen = resumen_para_validar_panel()
        if not leer_panel(resumen):
            return None
        return obtener_tendencias_historicas(categoria, dias, hasta, 5, metrica=metrica)

    resultado = _consultar_bd(consultar)
    if resultado is None:
        raise HTTPException(status_code=503,
                            detail='Mi Wrapped no está disponible o requiere actualizarse.')
    return resultado


#----| Catalogo paginado de artistas
@app.get('/api/v1/artistas', responses={200: {'model': PaginaArtistas}}, dependencies=[
    Depends(requerir_permiso('artistas:listar'))])
def artistas(
        buscar: str = Query(default='', max_length=100),
        limite: int = Query(default=50, ge=1, le=100),
        desplazamiento: int = Query(default=0, ge=0, le=MAX_ENTERO_BD)) -> Dict[str, Any]:
    """Busca artistas para seleccionar sus estadisticas."""
    return _consultar_bd(
        lambda: listar_artistas(busqueda=buscar,
                                limite=limite,
                                desplazamiento=desplazamiento))


#----| Catalogo paginado de canciones
@app.get('/api/v1/canciones', responses={200: {'model': PaginaCanciones}}, dependencies=[
    Depends(requerir_permiso('canciones:listar'))])
def canciones(
        buscar: str = Query(default='', max_length=100),
        limite: int = Query(default=50, ge=1, le=100),
        desplazamiento: int = Query(default=0, ge=0, le=MAX_ENTERO_BD)) -> Dict[str, Any]:
    """Busca canciones para seleccionar sus estadisticas."""
    return _consultar_bd(
        lambda: listar_canciones(busqueda=buscar,
                                 limite=limite,
                                 desplazamiento=desplazamiento))


@app.get('/api/v1/albumes', responses={200: {'model': PaginaAlbumes}}, dependencies=[
    Depends(requerir_permiso('albumes:listar'))])
def albumes(
        buscar: str = Query(default='', max_length=100),
        limite: int = Query(default=50, ge=1, le=100),
        desplazamiento: int = Query(default=0, ge=0, le=MAX_ENTERO_BD)) -> Dict[str, Any]:
    """Busca álbumes confirmados para abrir sus estadísticas."""
    return _consultar_bd(lambda: listar_albumes(busqueda=buscar, limite=limite,
                                                desplazamiento=desplazamiento))


#----| Analisis individual de artista
@app.get('/api/v1/artistas/{id_artista}/estadisticas',
         responses={200: {'model': EstadisticasArtista}},
         dependencies=[Depends(requerir_permiso('artistas:estadisticas'))])
def estadisticas_artista(
        id_artista: int = Path(ge=1, le=MAX_ENTERO_BD),
        limite_top: int = Query(default=10, ge=1, le=20)) -> Dict[str, Any]:
    """Devuelve las estadisticas de un artista existente."""
    datos = _consultar_bd(
        lambda: obtener_estadisticas_artistas(
            id_artista=id_artista,
            limite_top=limite_top,
        ))
    if not datos:
        raise HTTPException(status_code=404, detail='Artista no encontrado.')
    return datos


#----| Analisis individual de cancion
@app.get('/api/v1/canciones/{id_cancion}/estadisticas',
         responses={200: {'model': EstadisticasCancion}},
         dependencies=[Depends(requerir_permiso('canciones:estadisticas'))])
def estadisticas_cancion(
        id_cancion: int = Path(ge=1, le=MAX_ENTERO_BD)) -> Dict[str, Any]:
    """Devuelve las estadisticas de una cancion existente."""
    datos = _consultar_bd(
        lambda: obtener_estadisticas_cancion(id_cancion=id_cancion))
    if not datos:
        raise HTTPException(status_code=404, detail='Cancion no encontrada.')
    return datos


@app.get('/api/v1/albumes/{id_album}/estadisticas',
         responses={200: {'model': EstadisticasAlbum}},
         dependencies=[Depends(requerir_permiso('albumes:estadisticas'))])
def estadisticas_album(
        id_album: int = Path(ge=1, le=MAX_ENTERO_BD),
        limite_canciones: int = Query(default=20, ge=1, le=100),
        desplazamiento_canciones: int = Query(default=0, ge=0, le=MAX_ENTERO_BD)) -> Dict[str, Any]:
    """Devuelve estadísticas históricas de un álbum confirmado."""
    datos = _consultar_bd(lambda: obtener_estadisticas_album(
        id_album=id_album, limite_canciones=limite_canciones,
        desplazamiento_canciones=desplazamiento_canciones))
    if not datos:
        raise HTTPException(status_code=404, detail='Álbum no encontrado.')
    return datos


if __name__ == '__main__':
    uvicorn.run(
        'src.backend.api:app',
        host=settings.API_HOST,
        port=settings.API_PORT,
        reload=settings.ENVIRONMENT == 'development',
        access_log=False,
    )
