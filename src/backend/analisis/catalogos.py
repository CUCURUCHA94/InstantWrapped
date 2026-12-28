"""Búsqueda paginada de artistas, canciones y álbumes."""
from typing import Any, Dict, Optional

from src.backend.conexdb import gestionar_conexion
from src.backend.analisis.albumes import (
    ALBUM_FECHA_SQL, ALBUM_NOMBRE_SQL, ALBUM_SPOTIFY_JOIN_SQL, ALBUM_SPOTIFY_SQL,
)

## -- ## -- ## -- ## --| CONSULTAS PAGINADAS DEL CATALOGO |-- ## -- ## -- ## -- ##

def _patron(busqueda, limite, desplazamiento):
    if limite < 1 or desplazamiento < 0:
        raise ValueError('La paginación no es válida.')
    return f'%{(busqueda or "").strip()}%'


def _pagina(conteo, consulta, parametros, limite, desplazamiento, convertir):
    """Usa los mismos filtros para el total y los elementos de la página."""
    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            cursor.execute(conteo, parametros)
            total = cursor.fetchone()[0]
            cursor.execute(consulta + ' LIMIT %s OFFSET %s',
                           (*parametros, limite, desplazamiento))
            filas = cursor.fetchall()
    return {'items': [convertir(*fila) for fila in filas], 'total': total,
            'limite': limite, 'desplazamiento': desplazamiento}


def listar_artistas(busqueda: Optional[str] = None, limite: int = 50,
                    desplazamiento: int = 0) -> Dict[str, Any]:
    """Busca artistas por nombre."""
    patron = _patron(busqueda, limite, desplazamiento)
    base = ' FROM analisis.dim_artista WHERE nombre ILIKE %s'
    return _pagina(
        'SELECT COUNT(*)::BIGINT' + base,
        'SELECT id_artista, nombre' + base + ' ORDER BY nombre ASC, id_artista ASC',
        (patron,), limite, desplazamiento,
        lambda identificador, nombre: {'id': identificador, 'nombre': nombre},
    )


def listar_canciones(busqueda: Optional[str] = None, limite: int = 50,
                     desplazamiento: int = 0) -> Dict[str, Any]:
    """Busca solo la pista representativa de cada grabación."""
    patron = _patron(busqueda, limite, desplazamiento)
    base = """
        FROM analisis.v_cancion_identidad vi
        JOIN analisis.dim_cancion c ON c.id_cancion = vi.id_cancion_identidad
        WHERE vi.id_cancion = vi.id_cancion_identidad
          AND (c.nombre ILIKE %s OR c.artista_principal ILIKE %s)
    """
    return _pagina(
        'SELECT COUNT(*)::BIGINT ' + base,
        'SELECT c.id_cancion, c.nombre, c.artista_principal ' + base
        + ' ORDER BY c.nombre ASC, c.id_cancion ASC',
        (patron, patron), limite, desplazamiento,
        lambda identificador, nombre, artista: {
            'id': identificador, 'nombre': nombre, 'artista_principal': artista,
        },
    )


def _album(id_album, nombre, tipo, fecha, artistas):
    artistas = artistas or []
    pistas = ' · '.join(x for x in (', '.join(artistas), tipo, fecha) if x)
    return {'id': id_album, 'nombre': nombre, 'tipo': tipo,
            'fecha_lanzamiento': fecha, 'artistas': artistas, 'desambiguacion': pistas}


def listar_albumes(busqueda: Optional[str] = None, limite: int = 50,
                   desplazamiento: int = 0) -> Dict[str, Any]:
    """Lista solo álbumes confirmados por una respuesta de Spotify aplicada."""
    patron = _patron(busqueda, limite, desplazamiento)
    base = f"""
        FROM analisis.dim_cancion c
        {ALBUM_SPOTIFY_JOIN_SQL}
        LEFT JOIN analisis.album_artista aa ON aa.id_album = al.id_album
        LEFT JOIN analisis.dim_artista a ON a.id_artista = aa.id_artista
        WHERE {ALBUM_SPOTIFY_SQL} AND {ALBUM_NOMBRE_SQL} ILIKE %s
    """
    consulta = f"""
        SELECT al.id_album, MAX({ALBUM_NOMBRE_SQL}) AS nombre,
               MAX(al.tipo_album) AS tipo_album,
               MAX({ALBUM_FECHA_SQL}) AS fecha_lanzamiento,
               COALESCE(ARRAY_AGG(DISTINCT a.nombre ORDER BY a.nombre)
                   FILTER (WHERE a.nombre IS NOT NULL), ARRAY[]::TEXT[]) AS artistas
        {base}
        GROUP BY al.id_album
        ORDER BY nombre ASC, al.id_album ASC
    """
    return _pagina('SELECT COUNT(DISTINCT al.id_album)::BIGINT ' + base,
                   consulta, (patron,), limite, desplazamiento, _album)
