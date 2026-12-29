"""Orquesta el enriquecimiento de datos mediante la API de Spotify."""
#----| IMPORTS
import argparse
import os
import subprocess
import signal
import sys
import threading
from typing import Dict, List, Optional, Tuple

from config.settings import settings
from src.backend.conexdb import gestionar_conexion
from src.backend.logs import logger_personalizado
from src.backend.spotify.spotify import (
    ClienteSpotify,
    CuotaExcedida,
    EsperaExcesiva,
    PermisoSpotify,
    _comprobar_espera_cache,
    consultar_y_cachear,
    encolar,
    extraer_id_spotify,
    reintentar_errores,
    siguientes_pendientes,
)
from src.backend.spotify.spotify_guardado import aplicar_cache
from src.backend.spotify.estado import LOCK_ENRIQUECIMIENTO, guardar_pausa, obtener_pausa
from src.backend.supervision import esperar_reanudacion


#----| Variables importantes
enriquecimiento_logger = logger_personalizado(
    'ENRIQUECIMIENTO', 'spotify.log')
_LOCK_ADVISORY_ID: int = LOCK_ENRIQUECIMIENTO
_TAMANO_LOTE: int = 50
_TIPOS: Tuple[str, ...] = (
    'track',
    'artist',
    'artist_albums',
    'album_tracks',
)


class _ParadaSolicitada(Exception):
    """Indica que se solicitó terminar después de la operación en curso."""


class _MaximoErrores(Exception):
    """Indica que se alcanzó el límite de errores consecutivos."""


class _SinCredenciales(Exception):
    """Indica que quedan peticiones y falta configurar el cliente."""


def _comprobar_parada(evento_parada: threading.Event) -> None:
    """Interrumpe el flujo cuando se recibió una señal.

    Args:
        evento_parada (threading.Event): Señal de parada recibida.

    Returns:
        None: No devuelve valor; lanza una excepción si se solicitó parar.
    """
    if evento_parada.is_set():
        raise _ParadaSolicitada()


def _encolar_canciones(limite_canciones: Optional[int],
                       evento_parada: threading.Event) -> None:
    """Encola canciones Spotify aún no enriquecidas, priorizando reproducciones.

    Args:
        limite_canciones (Optional[int]): Máximo de canciones a encolar.
        evento_parada (threading.Event): Señal de parada recibida.

    Returns:
        None: Encola las canciones elegibles.
    """
    consulta = """
        SELECT dc.uri_original, COUNT(r.id_reproduccion)::BIGINT AS prioridad
        FROM analisis.dim_cancion AS dc
        LEFT JOIN analisis.reproduccion AS r
            ON r.id_cancion = dc.id_cancion
        WHERE dc.uri_original LIKE 'spotify:track:%%'
            AND dc.enriquecida_api = FALSE
            AND EXISTS (SELECT 1 FROM analisis.reproduccion AS r2
                        WHERE r2.id_cancion = dc.id_cancion)
            AND NOT EXISTS (
                SELECT 1 FROM cache_spotify.peticion AS p
                WHERE p.clave = 'track:' || split_part(dc.uri_original, ':', 3)
            )
        GROUP BY dc.id_cancion, dc.uri_original
        ORDER BY prioridad DESC, dc.uri_original
    """
    parametros: Tuple[int, ...] = ()
    if limite_canciones is not None:
        consulta += ' LIMIT %s'
        parametros = (limite_canciones,)

    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            cursor.execute(consulta, parametros)
            filas = cursor.fetchall()

    for uri, prioridad in filas:
        _comprobar_parada(evento_parada)
        spotify_id = extraer_id_spotify(uri, 'spotify:track:')
        if spotify_id:
            encolar('track', spotify_id, int(prioridad or 0))


def _obtener_prioridades_artistas(
        evento_parada: threading.Event) -> List[Tuple[str, int]]:
    """Calcula el tiempo escuchado por artista y lo encola para consulta.

    Args:
        evento_parada (threading.Event): Señal de parada recibida.

    Returns:
        List[Tuple[str, int]]: URI y prioridad de cada artista válido.
    """
    consulta = """
        SELECT da.spotify_uri,
              COALESCE(SUM(r.ms_played), 0)::BIGINT AS prioridad
        FROM analisis.dim_artista AS da
        LEFT JOIN analisis.artista_cancion AS ac
            ON ac.id_artista = da.id_artista
        LEFT JOIN analisis.reproduccion AS r
            ON r.id_cancion = ac.id_cancion
        WHERE da.spotify_uri IS NOT NULL
            AND EXISTS (SELECT 1 FROM analisis.reproduccion AS r2
                        WHERE r2.id_cancion = ac.id_cancion)
        GROUP BY da.id_artista, da.spotify_uri
        ORDER BY prioridad DESC, da.spotify_uri
    """
    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            cursor.execute(consulta)
            filas = cursor.fetchall()

    artistas: List[Tuple[str, int]] = []
    for uri, prioridad in filas:
        _comprobar_parada(evento_parada)
        spotify_id = extraer_id_spotify(uri, 'spotify:artist:')
        if not spotify_id:
            continue
        prioridad_artista = int(prioridad or 0)
        #La identidad ya está disponible en el historial o en la pista aplicada
        artistas.append((str(uri), prioridad_artista))
    return artistas


def _encolar_albumes_artista(
        artistas: List[Tuple[str, int]],
        evento_parada: threading.Event) -> None:
    """Encola las consultas de álbumes de los artistas priorizados.

    Args:
        artistas (List[Tuple[str, int]]): URI y prioridad de cada artista.
        evento_parada (threading.Event): Señal de parada recibida.

    Returns:
        None: Encola las consultas de álbumes de artista.
    """
    for uri, prioridad in artistas:
        _comprobar_parada(evento_parada)
        spotify_id = extraer_id_spotify(uri, 'spotify:artist:')
        if spotify_id:
            encolar('artist_albums', spotify_id, prioridad)


def _encolar_canciones_albumes(
        artistas: List[Tuple[str, int]],
        evento_parada: threading.Event) -> None:
    """Encola álbumes únicos del catálogo heredando prioridad del artista.

    Args:
        artistas (List[Tuple[str, int]]): URI y prioridad de cada artista.
        evento_parada (threading.Event): Señal de parada recibida.

    Returns:
        None: Encola las consultas de canciones de álbum.
    """
    uris_artistas = [uri for uri, _ in artistas]
    if not uris_artistas:
        return

    consulta = """
        WITH prioridades AS (
            SELECT da.spotify_uri,
                   COALESCE(SUM(r.ms_played), 0)::BIGINT AS prioridad
            FROM analisis.dim_artista AS da
            LEFT JOIN analisis.artista_cancion AS ac
                ON ac.id_artista = da.id_artista
            LEFT JOIN analisis.reproduccion AS r
                ON r.id_cancion = ac.id_cancion
            WHERE da.spotify_uri = ANY(%s)
            GROUP BY da.id_artista, da.spotify_uri
        )
        SELECT ca.spotify_uri, MAX(prioridades.prioridad) AS prioridad
        FROM analisis.catalogo_album AS ca
        JOIN prioridades ON prioridades.spotify_uri = ca.uri_artista
        GROUP BY ca.spotify_uri
        ORDER BY prioridad DESC, ca.spotify_uri
    """
    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            cursor.execute(consulta, (uris_artistas,))
            filas = cursor.fetchall()

    for uri_album, prioridad in filas:
        _comprobar_parada(evento_parada)
        spotify_id = extraer_id_spotify(uri_album, 'spotify:album:')
        if spotify_id:
            encolar('album_tracks', spotify_id, int(prioridad or 0))


def _registrar_progreso(hechas: Dict[str, int], total: int) -> None:
    """Registra peticiones procesadas y elementos todavía pendientes por tipo.

    Args:
        hechas (Dict[str, int]): Peticiones procesadas en esta ejecución.
        total (int): Número total de peticiones procesadas en esta ejecución.
    """
    consulta = """
        SELECT tipo, COUNT(*)
        FROM cache_spotify.peticion
        WHERE estado = 'pendiente'
        GROUP BY tipo
    """
    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            cursor.execute(consulta)
            pendientes = dict(cursor.fetchall())

    for tipo in _TIPOS:
        enriquecimiento_logger.info(
            '[PROGRESO] --> tipo=%s hechas=%s pendientes=%s total=%s',
            tipo, hechas[tipo], pendientes.get(tipo, 0), total)


def _procesar_tipo(
        cliente: ClienteSpotify,
        tipo: str,
        evento_parada: threading.Event,
        hechas: Dict[str, int],
        peticiones: Dict[str, int],
        errores_seguidos: Dict[str, int],
) -> None:
    """Procesa los pendientes de un tipo en lotes reanudables.

    Args:
        cliente (ClienteSpotify): Cliente de la API de Spotify.
        tipo (str): Tipo de petición que se va a procesar.
        evento_parada (threading.Event): Señal de parada recibida.
        hechas (Dict[str, int]): Contador de peticiones por tipo.
        peticiones (Dict[str, int]): Contador global de peticiones.
        errores_seguidos (Dict[str, int]): Contador consecutivo mutable.

    Returns:
        None: Procesa los pendientes hasta agotarlos o recibir una parada.
    """
    while True:
        _comprobar_parada(evento_parada)
        ids = siguientes_pendientes(tipo, _TAMANO_LOTE)
        if not ids:
            return

        for spotify_id in ids:
            _comprobar_parada(evento_parada)
            estado = consultar_y_cachear(cliente, tipo, spotify_id)
            hechas[tipo] += 1
            peticiones['total'] += 1
            _comprobar_parada(evento_parada)

            if peticiones['total'] % 100 == 0:
                aplicar_cache()
                _registrar_progreso(hechas, peticiones['total'])
                _comprobar_parada(evento_parada)

            if estado == 'error':
                errores_seguidos['total'] += 1
                enriquecimiento_logger.warning(
                    '[ERROR_CONSECUTIVO] --> tipo=%s id=%s consecutivos=%s',
                    tipo, spotify_id, errores_seguidos['total'])
                if errores_seguidos['total'] >= settings.SPOTIFY_MAX_ERRORES_SEGUIDOS:
                    raise _MaximoErrores()
                if errores_seguidos['total'] % 5 == 0:
                    enriquecimiento_logger.warning(
                        '[PAUSA_ERRORES] --> 60 segundos tras %s errores',
                        errores_seguidos['total'])
                    if evento_parada.wait(60):
                        raise _ParadaSolicitada()
            else:
                errores_seguidos['total'] = 0

            _comprobar_parada(evento_parada)


def _limpiar_salida(catalogo: bool = False) -> None:
    """Aplica respuestas permitidas al terminar, registrando fallos.

    Returns:
        None: Intenta aplicar cada tipo una sola vez.
    """
    tipos = _TIPOS if catalogo else _TIPOS[:2]
    for tipo in tipos:
        try:
            aplicar_cache(tipo)
        except Exception as error:
            enriquecimiento_logger.error(
                '[LIMPIEZA_FALLIDA] --> operacion=%s error=%s',
                tipo, type(error).__name__)


def ejecutar_enriquecimiento(
        limite_canciones: Optional[int] = None,
        catalogo: bool = False) -> int:
    """Ejecuta el enriquecimiento de Spotify por fases y conserva el progreso.

    Args:
        limite_canciones (Optional[int]): Límite de canciones a encolar; útil
            para pruebas o ejecuciones acotadas.
        catalogo (bool): Solicita discografías si el uso está permitido.

    Returns:
        int: 0 si terminó, 2 por errores consecutivos, 3 por cuota o espera
            excesiva y 130 si se solicitó parar.
    """
    if limite_canciones is not None and limite_canciones < 0:
        raise ValueError('limite_canciones no puede ser negativo')

    evento_parada = threading.Event()
    manejadores_anteriores = {}

    def solicitar_parada(_signum: int, _frame: object) -> None:
        """Solicita una parada ordenada al terminar la operación en curso."""
        evento_parada.set()

    if threading.current_thread() is threading.main_thread():
        for senal in (signal.SIGINT, signal.SIGTERM):
            manejadores_anteriores[senal] = signal.getsignal(senal)
            signal.signal(senal, solicitar_parada)

    codigo_salida = 0
    lock_adquirido = False
    consulta_iniciada = False
    hechas: Dict[str, int] = {tipo: 0 for tipo in _TIPOS}
    peticiones: Dict[str, int] = {'total': 0}
    errores_seguidos: Dict[str, int] = {'total': 0}
    enriquecimiento_logger.info(
        '[INICIO] --> limite_canciones=%s', limite_canciones)

    try:
        with gestionar_conexion() as conexion_lock:
            try:
                with conexion_lock.cursor() as cursor:
                    cursor.execute(
                        'SELECT pg_try_advisory_lock(%s)',
                        (_LOCK_ADVISORY_ID,))
                    lock_adquirido = bool(cursor.fetchone()[0])
                conexion_lock.commit()

                if not lock_adquirido:
                    enriquecimiento_logger.warning(
                        '[EJECUCION_EXISTENTE] --> Ya hay un enriquecimiento activo')
                    return 0

                try:
                    _comprobar_parada(evento_parada)
                    _limpiar_salida(catalogo)
                    _comprobar_espera_cache()
                    reintentar_errores()
                    _comprobar_parada(evento_parada)
                    cliente = None

                    def procesar_fase(tipo: str) -> None:
                        """Consulta solo si quedan pendientes de este tipo."""
                        nonlocal cliente, consulta_iniciada
                        if siguientes_pendientes(tipo, 1):
                            if cliente is None:
                                if (not settings.SPOTIFY_CLIENT_ID or
                                        not settings.SPOTIFY_CLIENT_SECRET):
                                    raise _SinCredenciales()
                                cliente = ClienteSpotify(
                                    settings.SPOTIFY_CLIENT_ID,
                                    settings.SPOTIFY_CLIENT_SECRET, evento_parada,
                                    lambda segundos: guardar_pausa('espera', segundos))
                            consulta_iniciada = True
                            _procesar_tipo(
                                cliente, tipo, evento_parada, hechas, peticiones,
                                errores_seguidos)
                            consulta_iniciada = False
                        aplicar_cache(tipo)

                    _encolar_canciones(limite_canciones, evento_parada)
                    procesar_fase('track')

                    artistas = _obtener_prioridades_artistas(evento_parada)
                    procesar_fase('artist')

                    if catalogo:
                        _encolar_albumes_artista(artistas, evento_parada)
                        procesar_fase('artist_albums')
                        _encolar_canciones_albumes(artistas, evento_parada)
                        procesar_fase('album_tracks')
                    _comprobar_parada(evento_parada)
                except CuotaExcedida as error:
                    codigo_salida = 3
                    if consulta_iniciada:
                        guardar_pausa('cuota' if error.segundos is not None
                                      else 'cuota_sin_espera', error.segundos)
                    enriquecimiento_logger.warning(
                        '[CUOTA_EXCEDIDA] --> motivo=%s '
                        'tiempo_restante=no_indicado '
                        'peticiones_ultima_hora=%s hora_429=%s',
                        error, error.peticiones_ultima_hora, error.hora_429)
                except EsperaExcesiva as error:
                    codigo_salida = 3
                    if consulta_iniciada:
                        guardar_pausa('espera', error.segundos)
                    enriquecimiento_logger.warning(
                        '[ESPERA_EXCESIVA] --> motivo=%s tiempo_restante=%s segundos',
                        error, error.segundos)
                except _MaximoErrores:
                    codigo_salida = 2
                    enriquecimiento_logger.error(
                        '[LIMITE_ERRORES] --> alcanzados %s errores consecutivos',
                        errores_seguidos['total'])
                except PermisoSpotify:
                    codigo_salida = 3
                    if consulta_iniciada:
                        guardar_pausa('acceso_denegado')
                    enriquecimiento_logger.error(
                        '[PERMISO_SPOTIFY] --> Permisos insuficientes')
                except _SinCredenciales:
                    codigo_salida = 3
                    enriquecimiento_logger.warning(
                        '[SIN_CREDENCIALES] --> Quedan peticiones pendientes')
                except (_ParadaSolicitada, InterruptedError, KeyboardInterrupt):
                    codigo_salida = 130
                    enriquecimiento_logger.info(
                        '[PARADA_SOLICITADA] --> se terminará limpiamente')
                finally:
                    if lock_adquirido:
                        _limpiar_salida(catalogo)
                        try:
                            with conexion_lock.cursor() as cursor:
                                cursor.execute(
                                    'SELECT pg_advisory_unlock(%s)',
                                    (_LOCK_ADVISORY_ID,))
                                liberado = bool(cursor.fetchone()[0])
                            conexion_lock.commit()
                            if not liberado:
                                enriquecimiento_logger.error(
                                    '[LOCK_NO_LIBERADO] --> id=%s',
                                    _LOCK_ADVISORY_ID)
                        except Exception as error:
                            enriquecimiento_logger.error(
                                '[ERROR_LIBERANDO_LOCK] --> %s',
                                type(error).__name__)
            except Exception as error:
                enriquecimiento_logger.error('[ERROR_INESPERADO] --> %s',
                                            type(error).__name__)
                raise
    finally:
        for senal, manejador in manejadores_anteriores.items():
            signal.signal(senal, manejador)
        enriquecimiento_logger.info(
            '[FIN] --> codigo=%s lock_adquirido=%s peticiones=%s hechas=%s errores_seguidos=%s',
            codigo_salida, lock_adquirido, peticiones['total'], hechas,
            errores_seguidos['total'])

    return codigo_salida


def supervisar(limite_canciones=None, catalogo=False, esperar=None,
               actualizar_panel=False) -> int:
    """Reanuda esperas con fecha y avisa por log si hace falta intervenir."""
    supervisor_logger = logger_personalizado('SPOTIFY_SUPERVISOR', 'spotify.log')
    from src.backend.catalogo.automatico import _con_reconexion
    while True:
        codigo = _con_reconexion(
            lambda: ejecutar_enriquecimiento(limite_canciones, catalogo),
            'lote de Spotify', supervisar=True)
        if actualizar_panel and codigo == 0:
            from src.backend.generar_panel import actualizar_tras_lote
            supervisor_logger.info('[PANEL] --> estado=%s', actualizar_tras_lote())
        if codigo != 3:
            if codigo not in (0, 130):
                supervisor_logger.error('[REVISION_NECESARIA] --> código=%s', codigo)
            return codigo
        pausa = _con_reconexion(obtener_pausa, 'pausa de Spotify', supervisar=True)
        if not pausa or pausa['reanudar_desde'] is None:
            supervisor_logger.error(
                '[REVISION_NECESARIA] --> acceso, credenciales o cuota sin fecha')
            return codigo
        if actualizar_panel:
            from src.backend.generar_panel import actualizar_tras_lote
            supervisor_logger.info('[PANEL] --> estado=%s', actualizar_tras_lote())
        if not esperar_reanudacion(pausa['reanudar_desde'], supervisor_logger,
                                   esperar):
            return 130


def main() -> None:
    """Procesa los argumentos y ejecuta el enriquecimiento.

    Returns:
        None: Finaliza el proceso con el código de salida del enriquecimiento.
    """
    parser = argparse.ArgumentParser(
        description='Enriquece las dimensiones con datos de Spotify.')
    parser.add_argument(
        '--limite-canciones',
        type=int,
        default=None,
        metavar='N',
        help='Máximo de canciones nuevas a encolar. No limita la cola ni las páginas.')
    parser.add_argument(
        '--catalogo', action='store_true',
        help='Consulta discografías y pistas de álbum si su uso está permitido.')
    parser.add_argument(
        '--segundo-plano', action='store_true',
        help='Inicia un supervisor independiente que reanuda las esperas.')
    parser.add_argument('--supervisar', action='store_true',
                        help=argparse.SUPPRESS)
    parser.add_argument('--actualizar-panel', action='store_true',
                        help='Actualiza Mi Wrapped al finalizar un lote.')
    argumentos = parser.parse_args()
    if argumentos.limite_canciones is not None and argumentos.limite_canciones < 0:
        parser.error('limite-canciones no puede ser negativo')
    if argumentos.segundo_plano:
        comando = [sys.executable, '-m', 'src.backend.spotify.enriquecimiento',
                   '--supervisar']
        if argumentos.limite_canciones is not None:
            comando.extend(['--limite-canciones', str(argumentos.limite_canciones)])
        if argumentos.catalogo:
            comando.append('--catalogo')
        if argumentos.actualizar_panel:
            comando.append('--actualizar-panel')
        opciones = ({'creationflags': subprocess.CREATE_NEW_PROCESS_GROUP |
                     subprocess.DETACHED_PROCESS} if os.name == 'nt'
                    else {'start_new_session': True})
        proceso = subprocess.Popen(
            comando, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, **opciones)
        print(f'Supervisor iniciado. PID: {proceso.pid}. Consulta logs/spotify.log.')
        return
    if argumentos.supervisar:
        sys.exit(supervisar(argumentos.limite_canciones, argumentos.catalogo,
                            actualizar_panel=argumentos.actualizar_panel))
    codigo = ejecutar_enriquecimiento(argumentos.limite_canciones, argumentos.catalogo)
    if argumentos.actualizar_panel and codigo in (0, 3):
        from src.backend.generar_panel import actualizar_tras_lote
        print('Estado de Mi Wrapped:', actualizar_tras_lote())
    sys.exit(codigo)


if __name__ == '__main__':
    main()
