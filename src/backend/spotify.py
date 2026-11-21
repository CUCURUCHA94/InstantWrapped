"""Se encarga de pedir los datos a la api de spotify para enriquecer las tablas dim"""
# pylint: disable=too-few-public-methods
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from typing import Any, Dict, List, Optional, Set
import urllib.request
import urllib.parse
import urllib.error
import base64
import json
import time
#--| Mis imports
from src.backend.conexdb import gestionar_conexion
from src.backend.logs import logger_personalizado
from config.settings import settings
#----| Variables importantes
api_logger = logger_personalizado('SPOTIFY_API', 'spotify.log')

#TODO: probar y meterle test


#----| Cliente HTTP mínimo con Client Credentials y reintentos
class ClienteSpotify:
    """Cliente sencillo para consultar la API Web de Spotify con reintentos.

    Gestiona la obtención y renovación del token mediante Client Credentials
    y aplica esperas ante respuestas 429 o errores temporales del servidor.
    """

    #----| Constructor de la clase
    def __init__(self, client_id: str, client_secret: str) -> None:
        """Inicializa el cliente con las credenciales de Spotify.

        Args:
            client_id (str): Client ID de la aplicación en Spotify.
            client_secret (str): Client Secret de la aplicación en Spotify.
        Returns:
            None: Inicializa los atributos internos del cliente.
        """
        self.client_id: str = client_id
        self.client_secret: str = client_secret
        self.token: Optional[str] = None
        self.token_expires: float = 0.0
        self.requests_made: int = 0

    #----| Renovar el token de Spotify
    def _renovar_token(self) -> None:
        """Solicita un nuevo token de acceso mediante Client Credentials."""
        cuerpo = urllib.parse.urlencode({
            'grant_type': 'client_credentials'
        }).encode('utf-8')
        peticion = urllib.request.Request(settings.SPOTIFY_TOKEN_URL,
                                          data=cuerpo,
                                          method='POST')
        credenciales = base64.b64encode(
            f'{self.client_id}:{self.client_secret}'.encode('utf-8')).decode(
                'utf-8')
        peticion.add_header('Authorization', f'Basic {credenciales}')
        peticion.add_header('Content-Type',
                            'application/x-www-form-urlencoded')

        with urllib.request.urlopen(peticion, timeout=30) as respuesta:
            datos = json.loads(respuesta.read().decode('utf-8'))

        self.token = datos['access_token']
        #Margen de 60 segundos para evitar usar un token justo al expirar
        self.token_expires = time.time() + int(datos.get('expires_in',
                                                         3600)) - 60

    #----| Obtiene el JSON recibido por la API
    def obtener_json(self, ruta: str) -> Optional[Dict[str, Any]]:
        """Ejecuta un GET contra la API de Spotify y devuelve el JSON parseado.

        Args:
            ruta (str): Ruta relativa del endpoint, por ejemplo '/tracks/<id>'.
        Returns:
            Optional[Dict[str, Any]]: Diccionario con la respuesta o None si devuelve 404.
        """
        url: str = f'{settings.SPOTIFY_API_BASE}{ruta}'
        espera: int = 2

        for _ in range(8):
            if not self.token or time.time() >= self.token_expires:
                self._renovar_token()
            peticion = urllib.request.Request(url)
            peticion.add_header('Authorization', f'Bearer {self.token}')
            try:
                with urllib.request.urlopen(peticion, timeout=30) as respuesta:
                    self.requests_made += 1
                    return json.loads(respuesta.read().decode('utf-8'))
            except urllib.error.HTTPError as e:
                if e.code == 404:  #Ruta no encontrada
                    self.requests_made += 1
                    api_logger.warning('[404] --> Ruta no encontrada: %s',
                                       ruta)
                    return None
                if e.code == 429:  #Limite de peticiones
                    retry_after = int(e.headers.get('Retry-After', espera))
                    api_logger.warning(
                        '[RATE_LIMIT_429] --> Esperando %ss en %s',
                        retry_after, ruta)
                    time.sleep(retry_after)
                    espera = min(espera * 2, 60)
                    continue
                if e.code == 401:  #Forzamos renovación de token si fue rechazado
                    self.token = None
                    api_logger.warning('[TOKEN_401] --> Renovando token')
                    continue
                if e.code in (500, 502, 503, 504):  #Errores de servidor
                    api_logger.warning(
                        '[ERROR_SERVIDOR_%s] --> Reintentando en %ss', e.code,
                        espera)
                    time.sleep(espera)
                    espera = min(espera * 2, 60)
                    continue
                raise
        raise RuntimeError(f'Demasiados reintentos al consultar {ruta}')


#----| Extracción de IDs desde URI
def extraer_id_spotify(uri: Optional[str], prefijo: str) -> Optional[str]:
    """Extrae el identificador alfanumérico final de una URI de Spotify.

    Args:
        uri (Optional[str]): URI completa, por ejemplo 'spotify:track:123abc'.
        prefijo (str): Prefijo esperado, por ejemplo 'spotify:track:'.
    Returns:
        Optional[str]: ID extraído o None si la URI no coincide con el prefijo.
    """
    if not uri or not uri.startswith(prefijo):
        return None
    return uri.rsplit(':', 1)[-1]


#----| Consultas de control en PostgreSQL
def obtener_uris_canciones_pendientes(
        limite: Optional[int] = None) -> List[str]:
    """Obtiene URIs de canciones ordenadas por reproducción pendiente de añadir.

    Args:
        limite (Optional[int]): Máximo de canciones a devolver, o None para todas.
    Returns:
        List[str]: Lista ordenada de URIs de canciones en analisis.dim_cancion.
    """
    consulta: str = """
        SELECT
            dc.uri_original,
            MIN(r.ts) AS primera_reproduccion
        FROM analisis.dim_cancion dc
        LEFT JOIN analisis.reproduccion r
            ON r.id_cancion = dc.id_cancion
        WHERE dc.uri_original IS NOT NULL
          AND dc.enriquecida_api IS NOT TRUE
        GROUP BY dc.uri_original
        ORDER BY primera_reproduccion ASC NULLS LAST
    """
    if limite is not None:
        consulta += ' LIMIT %s'
    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            if limite is not None:
                cursor.execute(consulta, (limite, ))
            else: cursor.execute(consulta)
            filas = cursor.fetchall()
    return [fila[0] for fila in filas if fila[0]]


#----| Comprobación del Álbum
def album_ya_enriquecido(album_uri: str) -> bool:
    """Comprueba si el álbum ya está registrado con su URI en analisis.dim_album.

    Args:
        album_uri (str): URI del álbum, por ejemplo 'spotify:album:abc123'.
    Returns:
        bool: True si ya existe en analisis.dim_album, False en caso contrario.
    """
    consulta: str = """
        SELECT 1
        FROM analisis.dim_album
        WHERE spotify_uri = %s
        LIMIT 1
    """
    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            cursor.execute(consulta, (album_uri, ))
            return cursor.fetchone() is not None


#----| Guardado en PostgreSQL
def guardar_cancion_api(datos_track: Dict[str, Any]) -> Optional[str]:
    """Actualiza o inserta una canción en analisis.dim_cancion con datos de la API.

    Args:
        datos_track (Dict[str, Any]): Respuesta JSON del endpoint /tracks/{id}.
    Returns:
        Optional[str]: URI del álbum asociado ('spotify:album:...'), si existe.
    """
    uri_cancion: Optional[str] = datos_track.get('uri')
    nombre_cancion: Optional[str] = datos_track.get('name')
    if not uri_cancion or not nombre_cancion:
        return None

    album_info: Dict[str, Any] = datos_track.get('album') or {}
    album_uri: Optional[str] = album_info.get('uri')
    nombre_album: Optional[str] = album_info.get('name')

    artistas: List[Dict[str, Any]] = datos_track.get('artists') or []
    artista_principal: Optional[str] = artistas[0].get(
        'name') if artistas else None

    consulta: str = """
        INSERT INTO analisis.dim_cancion (
            uri_original,
            nombre,
            duracion_ms,
            explicita,
            numero_pista,
            artista_principal,
            nombre_album,
            enriquecida_api
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (uri_original) DO UPDATE SET
            nombre = EXCLUDED.nombre,
            duracion_ms = COALESCE(EXCLUDED.duracion_ms, analisis.dim_cancion.duracion_ms),
            explicita = COALESCE(EXCLUDED.explicita, analisis.dim_cancion.explicita),
            numero_pista = COALESCE(EXCLUDED.numero_pista, analisis.dim_cancion.numero_pista),
            artista_principal = COALESCE(EXCLUDED.artista_principal, analisis.dim_cancion.artista_principal),
            nombre_album = COALESCE(EXCLUDED.nombre_album, analisis.dim_cancion.nombre_album),
            enriquecida_api = TRUE
    """
    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            cursor.execute(
                consulta,
                (
                    uri_cancion,
                    nombre_cancion,
                    datos_track.get('duration_ms'),
                    datos_track.get('explicit'),
                    datos_track.get('track_number'),
                    artista_principal,
                    nombre_album,
                ),
            )
    return album_uri


def guardar_album_api(datos_album: Dict[str, Any]) -> None:
    """Inserta o actualiza un álbum en analisis.dim_album con datos de la API.

    Args:
        datos_album (Dict[str, Any]): Respuesta JSON del endpoint /albums/{id}.
    Returns:
        None: Persiste los datos del álbum en PostgreSQL.
    """
    album_uri: Optional[str] = datos_album.get('uri')
    nombre_album: Optional[str] = datos_album.get('name')
    if not album_uri or not nombre_album:
        return

    consulta: str = """
        INSERT INTO analisis.dim_album (
            spotify_uri,
            nombre,
            tipo_album,
            fecha_lanzamiento,
            total_tracks
        )
        VALUES (%s, %s, %s, %s, %s)
        ON CONFLICT (spotify_uri) DO UPDATE SET
            nombre = EXCLUDED.nombre,
            tipo_album = COALESCE(EXCLUDED.tipo_album, analisis.dim_album.tipo_album),
            fecha_lanzamiento = COALESCE(EXCLUDED.fecha_lanzamiento, analisis.dim_album.fecha_lanzamiento),
            total_tracks = COALESCE(EXCLUDED.total_tracks, analisis.dim_album.total_tracks)
    """
    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            cursor.execute(
                consulta,
                (
                    album_uri,
                    nombre_album,
                    datos_album.get('album_type'),
                    datos_album.get('release_date'),
                    datos_album.get('total_tracks'),
                ),
            )


#----| Flujo principal canción -> álbum en orden
def enriquecer_canciones_y_albumes(limite: Optional[int] = None) -> None:
    """Recorre canciones pendientes en orden y pide su álbum justo después.

    Args:
        limite (Optional[int]): Cantidad máxima de canciones a procesar en la tanda.
    Returns:
        None: Registra el progreso y los totales consultados en los logs.
    """
    client_id: Optional[str] = getattr(settings, 'SPOTIFY_CLIENT_ID', None)
    client_secret: Optional[str] = getattr(settings, 'SPOTIFY_CLIENT_SECRET',
                                           None)
    if not client_id or not client_secret:
        raise ValueError(
            'Faltan SPOTIFY_CLIENT_ID o SPOTIFY_CLIENT_SECRET en settings')

    cliente = ClienteSpotify(client_id, client_secret)
    uris_canciones: List[str] = obtener_uris_canciones_pendientes(
        limite=limite)
    albumes_vistos_sesion: Set[str] = set()
    api_logger.info('[INICIO_LLENADO] --> Canciones pendientes: %s',
                    len(uris_canciones))

    for indice, uri_cancion in enumerate(uris_canciones, start=1):
        track_id: Optional[str] = extraer_id_spotify(uri_cancion,
                                                     'spotify:track:')
        if not track_id:
            continue
        datos_track = cliente.obtener_json(f'/tracks/{track_id}')
        if datos_track is None:
            api_logger.warning('[TRACK_404] --> [%s/%s] %s', indice,
                               len(uris_canciones), uri_cancion)
            continue
        album_uri: Optional[str] = guardar_cancion_api(datos_track)
        album_id: Optional[str] = extraer_id_spotify(album_uri,
                                                     'spotify:album:')

        #Pedimos el álbum inmediatamente si aún no lo hemos guardado ni consultado en esta sesión
        if album_uri and album_id:
            if album_uri not in albumes_vistos_sesion and not album_ya_enriquecido(
                    album_uri):
                albumes_vistos_sesion.add(album_uri)
                datos_album = cliente.obtener_json(f'/albums/{album_id}')
                if datos_album is not None:
                    guardar_album_api(datos_album)
        if indice % 25 == 0 or indice == len(uris_canciones):
            api_logger.info(
                '[PROGRESO_ENRIQUECIMIENTO] --> %s/%s (peticiones=%s)', indice,
                len(uris_canciones), cliente.requests_made)
    api_logger.info('[COMPLETADO] --> Total peticiones realizadas: %s',
                    cliente.requests_made)
