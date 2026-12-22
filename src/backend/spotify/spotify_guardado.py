"""Aplica las respuestas de Spotify almacenadas en caché a las tablas de análisis."""
# pylint: disable=too-many-return-statements
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
import json
from typing import Any, Dict, List, Optional, Sequence, Tuple

from src.backend.conexdb import gestionar_conexion
from src.backend.logs import logger_personalizado


#----| Variables importantes
spotify_logger = logger_personalizado('SPOTIFY_GUARDADO', 'spotify.log')

_ORDEN_TIPOS: Tuple[str, ...] = (
    'track',
    'artist',
    'artist_albums',
    'album_tracks',
)


#----| Construcción de URIs
def _extraer_id(valor: Optional[str], tipo: Optional[str] = None) -> Optional[str]:
    """Extrae el identificador de una URI o devuelve el texto recibido."""
    if not valor:
        return None
    texto: str = str(valor).strip()
    if texto.startswith('spotify:'):
        partes: List[str] = texto.split(':')
        if len(partes) >= 3:
            return partes[-1] or None
    if texto.startswith('/'):
        partes = [parte for parte in texto.split('/') if parte]
        if partes:
            return partes[-1] or None
    if tipo:
        prefijo: str = f'spotify:{tipo}:'
        if texto.startswith(prefijo):
            return texto[len(prefijo):] or None
    return texto or None


def _uri(valor: Optional[str], tipo: str) -> Optional[str]:
    """Construye una URI de Spotify a partir de un identificador."""
    identificador: Optional[str] = _extraer_id(valor, tipo)
    if not identificador:
        return None
    return f'spotify:{tipo}:{identificador}'


def _id_desde_clave(clave: str, tipo: str) -> Optional[str]:
    """Obtiene un identificador desde diferentes formatos de clave de caché."""
    texto: str = str(clave).strip()
    if texto.startswith('spotify:'):
        partes: List[str] = texto.split(':')
        if len(partes) >= 3:
            return partes[-1] or None

    partes_ruta: List[str] = [parte for parte in texto.replace('\\', '/').split('/') if parte]
    if partes_ruta:
        for indice, parte in enumerate(partes_ruta[:-1]):
            if parte in (tipo, f'{tipo}s'):
                return partes_ruta[indice + 1] or None

    partes: List[str] = texto.split(':')
    if len(partes) == 2 and partes[0] in (tipo, 'artist_albums', 'album_tracks'):
        return partes[1] or None
    if tipo in partes:
        indice: int = partes.index(tipo)
        if indice + 1 < len(partes):
            return partes[indice + 1] or None
    if texto:
        return _extraer_id(texto, tipo)
    return None


#----| Normalización de respuestas
def _decodificar_respuesta(respuesta: Any) -> Dict[str, Any]:
    """Convierte una respuesta JSONB o texto JSON en un diccionario."""
    if isinstance(respuesta, dict):
        return respuesta
    if isinstance(respuesta, str):
        try:
            datos = json.loads(respuesta)
            return datos if isinstance(datos, dict) else {}
        except (json.JSONDecodeError, TypeError):
            return {}
    return {}


def _nombre(nombre: Any) -> Optional[str]:
    """Devuelve un nombre sin espacios exteriores o None."""
    if nombre is None:
        return None
    texto: str = str(nombre).strip()
    return texto or None


#----| Garantía de artistas
def _asegurar_artista(cursor: Any, datos_artista: Dict[str, Any]) -> Optional[int]:
    """Asegura un artista en dim_artista y devuelve su identificador."""
    nombre: Optional[str] = _nombre(datos_artista.get('name'))
    uri: Optional[str] = _uri(datos_artista.get('uri')
                              or datos_artista.get('id'), 'artist')
    if not nombre or not uri:
        return None

    cursor.execute("""
        SELECT id_artista, nombre, spotify_uri
        FROM analisis.dim_artista
        WHERE spotify_uri = %s
        LIMIT 1
    """, (uri,))
    fila = cursor.fetchone()
    if fila:
        return int(fila[0])

    cursor.execute("""
        SELECT id_artista, nombre, spotify_uri
        FROM analisis.dim_artista
        WHERE TRIM(nombre) = %s
        LIMIT 1
    """, (nombre,))
    fila = cursor.fetchone()
    if fila:
        id_artista: int = int(fila[0])
        uri_existente: Optional[str] = fila[2]
        if uri_existente and uri_existente != uri:
            spotify_logger.warning(
                '[ARTISTA_NOMBRE_DUPLICADO] --> nombre=%s uri_existente=%s uri_nueva=%s',
                nombre, uri_existente, uri)
            return None
        cursor.execute("""
            UPDATE analisis.dim_artista
            SET spotify_uri = %s
            WHERE id_artista = %s
        """, (uri, id_artista))
        return id_artista

    cursor.execute("""
        INSERT INTO analisis.dim_artista (spotify_uri, nombre)
        VALUES (%s, %s)
        ON CONFLICT (nombre) DO NOTHING
    """, (uri, nombre))
    cursor.execute("""
        SELECT id_artista, spotify_uri
        FROM analisis.dim_artista
        WHERE TRIM(nombre) = %s
        LIMIT 1
    """, (nombre,))
    fila = cursor.fetchone()
    if not fila:
        return None
    id_artista = int(fila[0])
    uri_existente = fila[1]
    if uri_existente and uri_existente != uri:
        spotify_logger.warning(
            '[ARTISTA_NOMBRE_DUPLICADO] --> nombre=%s uri_existente=%s uri_nueva=%s',
            nombre, uri_existente, uri)
        return None
    if uri_existente is None:
        cursor.execute("""
            UPDATE analisis.dim_artista
            SET spotify_uri = %s
            WHERE id_artista = %s
        """, (uri, id_artista))
    return id_artista


#----| Aplicación por tipo
def _aplicar_track(cursor: Any, spotify_id: Optional[str],
                   datos: Dict[str, Any]) -> None:
    """Aplica una respuesta de tipo track."""
    if not isinstance(datos.get('name'), str) or not datos['name'].strip():
        raise ValueError('Respuesta de canción sin nombre')
    uri_cancion: Optional[str] = _uri(
        spotify_id or datos.get('uri') or datos.get('id'), 'track')
    uri_respuesta = _uri(datos.get('uri') or datos.get('id'), 'track')
    if not uri_cancion or not uri_respuesta or uri_respuesta != uri_cancion:
        raise ValueError('Respuesta de canción sin destino válido')

    external_ids: Dict[str, Any] = datos.get('external_ids') or {}
    cursor.execute("""
        UPDATE analisis.dim_cancion
        SET duracion_ms = COALESCE(
                CASE WHEN %s::INT > 0 THEN %s::INT END, duracion_ms),
            explicita = COALESCE(%s, explicita),
            numero_pista = COALESCE(%s, numero_pista),
            isrc = COALESCE(%s, isrc),
            enriquecida_api = TRUE
        WHERE uri_original = %s
    """, (
        datos.get('duration_ms'),
        datos.get('duration_ms'),
        datos.get('explicit'),
        datos.get('track_number'),
        external_ids.get('isrc'),
        uri_cancion,
    ))

    cursor.execute("""
        SELECT id_cancion
        FROM analisis.dim_cancion
        WHERE uri_original = %s
        LIMIT 1
    """, (uri_cancion,))
    fila_cancion = cursor.fetchone()
    if not fila_cancion:
        raise ValueError('No existe la canción de destino')
    id_cancion: int = int(fila_cancion[0])

    ids_artistas: List[int] = []
    datos_artistas: List[Dict[str, Any]] = datos.get('artists') or []
    pares_artista_cancion: List[Tuple[int, int]] = []
    for datos_artista in datos_artistas:
        if not isinstance(datos_artista, dict):
            continue
        id_artista: Optional[int] = _asegurar_artista(cursor, datos_artista)
        if id_artista is not None:
            ids_artistas.append(id_artista)
            pares_artista_cancion.append((id_cancion, id_artista))
    if pares_artista_cancion:
        cursor.executemany("""
            INSERT INTO analisis.artista_cancion (id_cancion, id_artista)
            VALUES (%s, %s)
            ON CONFLICT DO NOTHING
        """, pares_artista_cancion)

    datos_album: Dict[str, Any] = datos.get('album') or {}
    nombre_album: Optional[str] = _nombre(datos_album.get('name'))
    uri_album: Optional[str] = _uri(datos_album.get('uri')
                                    or datos_album.get('id'), 'album')
    if not uri_album:
        return

    cursor.execute("""
        SELECT da.id_album
        FROM analisis.cancion_album ca
        JOIN analisis.dim_album da ON da.id_album = ca.id_album
        JOIN analisis.dim_cancion dc ON dc.id_cancion = ca.id_cancion
        WHERE dc.id_cancion = %s
        LIMIT 1
    """, (id_cancion,))
    fila_album = cursor.fetchone()

    if fila_album:
        id_album: int = int(fila_album[0])
        cursor.execute("""
            SELECT 1
            FROM analisis.dim_album
            WHERE spotify_uri = %s AND id_album <> %s
            LIMIT 1
        """, (uri_album, id_album))
        if cursor.fetchone():
            spotify_logger.warning(
                '[ALBUM_URI_DUPLICADA] --> uri_album=%s id_album=%s',
                uri_album, id_album)
        else:
            cursor.execute("""
                UPDATE analisis.dim_album
                SET spotify_uri = %s,
                    tipo_album = %s,
                    fecha_lanzamiento = %s,
                    total_tracks = %s
                WHERE id_album = %s
            """, (
                uri_album,
                datos_album.get('album_type'),
                datos_album.get('release_date'),
                datos_album.get('total_tracks'),
                id_album,
            ))
    else:
        if not nombre_album:
            return
        cursor.execute("""
            INSERT INTO analisis.dim_album (
                spotify_uri,
                nombre,
                tipo_album,
                fecha_lanzamiento,
                total_tracks
            )
            VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT (spotify_uri) DO UPDATE SET
                tipo_album = COALESCE(EXCLUDED.tipo_album, analisis.dim_album.tipo_album),
                fecha_lanzamiento = COALESCE(EXCLUDED.fecha_lanzamiento,
                                             analisis.dim_album.fecha_lanzamiento),
                total_tracks = COALESCE(EXCLUDED.total_tracks,
                                        analisis.dim_album.total_tracks)
            RETURNING id_album
        """, (
            uri_album,
            nombre_album,
            datos_album.get('album_type'),
            datos_album.get('release_date'),
            datos_album.get('total_tracks'),
        ))
        fila_album = cursor.fetchone()
        if not fila_album:
            return
        id_album = int(fila_album[0])
        cursor.execute("""
            INSERT INTO analisis.cancion_album (id_cancion, id_album)
            VALUES (%s, %s)
            ON CONFLICT DO NOTHING
        """, (id_cancion, id_album))

    if ids_artistas:
        pares_album_artista: List[Tuple[int, int]] = [
            (id_album, id_artista) for id_artista in ids_artistas
        ]
        cursor.executemany("""
            INSERT INTO analisis.album_artista (id_album, id_artista)
            VALUES (%s, %s)
            ON CONFLICT DO NOTHING
        """, pares_album_artista)


def _aplicar_artist(cursor: Any, spotify_id: Optional[str],
                    datos: Dict[str, Any]) -> None:
    """Aplica una respuesta de tipo artist."""
    datos_artista: Dict[str, Any] = dict(datos)
    if spotify_id and _extraer_id(
            datos_artista.get('uri') or datos_artista.get('id')) != spotify_id:
        raise ValueError('Respuesta de artista sin destino válido')
    if not datos_artista.get('id') and spotify_id:
        datos_artista['id'] = _extraer_id(spotify_id, 'artist')
    if _asegurar_artista(cursor, datos_artista) is None:
        raise ValueError('No se pudo identificar el artista de destino')


def _aplicar_artist_albums(cursor: Any, clave: str,
                           datos: Dict[str, Any]) -> None:
    """Inserta o actualiza el catálogo de álbumes de un artista."""
    uri_artista: Optional[str] = _uri(_id_desde_clave(clave, 'artist'), 'artist')
    items = datos.get('items')
    if not uri_artista or not isinstance(items, list):
        raise ValueError('Catálogo de artista incompleto')
    cursor.execute("""
        SELECT 1 FROM analisis.dim_artista WHERE spotify_uri = %s LIMIT 1
    """, (uri_artista,))
    if not cursor.fetchone():
        raise ValueError('No existe el artista de destino')
    filas: List[Tuple[Any, ...]] = []
    for item in items:
        if not isinstance(item, dict):
            raise ValueError('Álbum de catálogo inválido')
        uri_album: Optional[str] = _uri(item.get('uri') or item.get('id'), 'album')
        if not uri_album or not _nombre(item.get('name')):
            raise ValueError('Álbum de catálogo sin identificador o nombre')
        filas.append((
            uri_artista,
            uri_album,
            _nombre(item.get('name')),
            item.get('album_type'),
            item.get('release_date'),
            item.get('total_tracks'),
        ))
    if filas:
        cursor.executemany("""
            INSERT INTO analisis.catalogo_album (
                uri_artista,
                spotify_uri,
                nombre,
                tipo_album,
                fecha_lanzamiento,
                total_tracks
            )
            VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT (uri_artista, spotify_uri) DO UPDATE SET
                nombre = EXCLUDED.nombre,
                tipo_album = EXCLUDED.tipo_album,
                fecha_lanzamiento = EXCLUDED.fecha_lanzamiento,
                total_tracks = EXCLUDED.total_tracks
        """, filas)


def _aplicar_album_tracks(cursor: Any, clave: str,
                          datos: Dict[str, Any]) -> None:
    """Inserta o actualiza el catálogo de canciones de un álbum."""
    uri_album: Optional[str] = _uri(_id_desde_clave(clave, 'album'), 'album')
    items = datos.get('items')
    if not uri_album or not isinstance(items, list):
        raise ValueError('Catálogo de álbum incompleto')
    cursor.execute("""
        SELECT 1 FROM analisis.catalogo_album WHERE spotify_uri = %s LIMIT 1
    """, (uri_album,))
    if not cursor.fetchone():
        raise ValueError('No existe el álbum de destino')
    filas: List[Tuple[Any, ...]] = []
    for item in items:
        if not isinstance(item, dict):
            raise ValueError('Canción de catálogo inválida')
        uri_cancion: Optional[str] = _uri(item.get('uri') or item.get('id'), 'track')
        if not uri_cancion or not _nombre(item.get('name')):
            raise ValueError('Canción de catálogo sin identificador o nombre')
        uris_artistas: List[str] = []
        for datos_artista in item.get('artists') or []:
            if not isinstance(datos_artista, dict):
                continue
            uri_artista: Optional[str] = _uri(
                datos_artista.get('uri') or datos_artista.get('id'), 'artist')
            if uri_artista:
                uris_artistas.append(uri_artista)
        filas.append((
            uri_cancion,
            _nombre(item.get('name')),
            item.get('duration_ms'),
            item.get('explicit'),
            item.get('track_number'),
            uri_album,
            uris_artistas,
        ))
    if filas:
        cursor.executemany("""
            INSERT INTO analisis.catalogo_cancion (
                spotify_uri,
                nombre,
                duracion_ms,
                explicita,
                numero_pista,
                uri_album,
                uris_artistas
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (spotify_uri) DO UPDATE SET
                nombre = EXCLUDED.nombre,
                duracion_ms = COALESCE(
                    CASE WHEN EXCLUDED.duracion_ms > 0 THEN EXCLUDED.duracion_ms END,
                    analisis.catalogo_cancion.duracion_ms),
                explicita = EXCLUDED.explicita,
                numero_pista = EXCLUDED.numero_pista,
                uri_album = EXCLUDED.uri_album,
                uris_artistas = EXCLUDED.uris_artistas
        """, filas)


def _aplicar_fila(cursor: Any, fila: Tuple[Any, ...]) -> None:
    """Aplica una fila de caché y la marca como aplicada."""
    clave: str = str(fila[0])
    tipo: str = str(fila[1])
    spotify_id: Optional[str] = fila[2] if fila[2] is not None else None
    datos: Dict[str, Any] = _decodificar_respuesta(fila[3])
    if not datos:
        raise ValueError('Respuesta de caché vacía o inválida')

    if tipo == 'track':
        _aplicar_track(cursor, spotify_id, datos)
    elif tipo == 'artist':
        _aplicar_artist(cursor, spotify_id, datos)
    elif tipo == 'artist_albums':
        _aplicar_artist_albums(cursor, clave, datos)
    elif tipo == 'album_tracks':
        _aplicar_album_tracks(cursor, clave, datos)
    else:
        raise ValueError(f'Tipo de caché desconocido: {tipo}')

    cursor.execute("""
        UPDATE cache_spotify.peticion
        SET aplicada = TRUE
        WHERE clave = %s
          AND tipo = %s
          AND aplicada = FALSE
    """, (clave, tipo))


#----| Función pública
def aplicar_cache(tipo: Optional[str] = None,
                  limite: Optional[int] = None) -> int:
    """Aplica las respuestas pendientes de Spotify desde cache_spotify.peticion.

    Args:
        tipo (Optional[str]): Tipo único a aplicar. Si es None, aplica todos
            los tipos compatibles en su orden definido.
        limite (Optional[int]): Número máximo de filas que se pueden aplicar.

    Returns:
        int: Cantidad de filas aplicadas correctamente.
    """
    if limite is not None and limite <= 0:
        return 0
    if tipo is not None and tipo not in _ORDEN_TIPOS:
        spotify_logger.warning(
            '[TIPO_CACHE_INVALIDO] --> tipo=%s', tipo)
        return 0

    consulta: str = """
        SELECT clave, tipo, spotify_id, respuesta
        FROM cache_spotify.peticion
        WHERE estado = 'ok'
          AND aplicada = FALSE
    """
    parametros: List[Any] = []
    if tipo is not None:
        consulta += ' AND tipo = %s'
        parametros.append(tipo)
    else:
        consulta += """
          AND tipo IN ('track', 'artist', 'artist_albums', 'album_tracks')
        """

    consulta += """
        ORDER BY CASE tipo
            WHEN 'track' THEN 1
            WHEN 'artist' THEN 2
            WHEN 'artist_albums' THEN 3
            WHEN 'album_tracks' THEN 4
            ELSE 5
        END
    """
    if limite is not None:
        consulta += ' LIMIT %s'
        parametros.append(limite)

    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            if parametros:
                cursor.execute(consulta, tuple(parametros))
            else:
                cursor.execute(consulta)
            filas: Sequence[Tuple[Any, ...]] = cursor.fetchall()

    aplicadas: int = 0
    for fila in filas:
        try:
            with gestionar_conexion() as conexion:
                with conexion.cursor() as cursor:
                    _aplicar_fila(cursor, tuple(fila))
            aplicadas += 1
        except Exception as error:
            spotify_logger.error(
                '[FILA_CACHE_FALLIDA] --> clave=%s tipo=%s error=%s',
                fila[0], fila[1], type(error).__name__)

    return aplicadas
