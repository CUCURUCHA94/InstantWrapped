"""Consultas paginadas para explorar artistas y canciones del esquema analisis"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from typing import Any, Dict, Optional
#--| Mis imports
from src.backend.conexdb import gestionar_conexion
from src.backend.analisis.album_spotify import (
    ALBUM_FECHA_SQL, ALBUM_NOMBRE_SQL, ALBUM_SPOTIFY_JOIN_SQL, ALBUM_SPOTIFY_SQL,
)


#----| Lista artistas disponibles para consultar sus estadisticas
def listar_artistas(busqueda: Optional[str] = None,
                    limite: int = 50,
                    desplazamiento: int = 0) -> Dict[str, Any]:
    """Devuelve una pagina de artistas y el total que coincide con la busqueda."""
    if limite < 1 or desplazamiento < 0:
        raise ValueError('La paginación no es válida.')
    patron = f'%{(busqueda or "").strip()}%'
    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            cursor.execute(
                """
                SELECT COUNT(*)::BIGINT
                FROM analisis.dim_artista
                WHERE nombre ILIKE %s
                """, (patron, ))
            total = cursor.fetchone()[0]
            cursor.execute(
                """
                SELECT id_artista, nombre
                FROM analisis.dim_artista
                WHERE nombre ILIKE %s
                ORDER BY nombre ASC, id_artista ASC
                LIMIT %s OFFSET %s
                """, (patron, limite, desplazamiento))
            filas = cursor.fetchall()

    return {
        'items': [{
            'id': id_artista,
            'nombre': nombre,
        } for id_artista, nombre in filas],
        'total': total,
        'limite': limite,
        'desplazamiento': desplazamiento,
    }


#----| Lista canciones disponibles para consultar sus estadisticas
def listar_canciones(busqueda: Optional[str] = None,
                     limite: int = 50,
                     desplazamiento: int = 0) -> Dict[str, Any]:
    """Devuelve una pagina de canciones y el total que coincide con la busqueda."""
    if limite < 1 or desplazamiento < 0:
        raise ValueError('La paginación no es válida.')
    patron = f'%{(busqueda or "").strip()}%'
    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            # La vista tiene una fila por publicación. Cuenta y pagina solo
            # la pista representativa que devuelve la ficha de cada grabación.
            catalogo = """
                FROM analisis.v_cancion_identidad vi
                JOIN analisis.dim_cancion c ON c.id_cancion = vi.id_cancion_identidad
                WHERE vi.id_cancion = vi.id_cancion_identidad
                  AND (c.nombre ILIKE %s OR c.artista_principal ILIKE %s)
            """
            cursor.execute("SELECT COUNT(*)::BIGINT " + catalogo, (patron, patron))
            total = cursor.fetchone()[0]
            cursor.execute(
                "SELECT c.id_cancion, c.nombre, c.artista_principal " + catalogo + """
                ORDER BY c.nombre ASC, c.id_cancion ASC
                LIMIT %s OFFSET %s
                """, (patron, patron, limite, desplazamiento))
            filas = cursor.fetchall()

    return {
        'items': [{
            'id': id_cancion,
            'nombre': nombre,
            'artista_principal': artista_principal,
        } for id_cancion, nombre, artista_principal in filas],
        'total': total,
        'limite': limite,
        'desplazamiento': desplazamiento,
    }


def listar_albumes(busqueda: Optional[str] = None, limite: int = 50,
                   desplazamiento: int = 0) -> Dict[str, Any]:
    """Lista solo álbumes confirmados por una respuesta de Spotify aplicada."""
    if limite < 1 or desplazamiento < 0:
        raise ValueError('La paginación no es válida.')
    patron = f'%{(busqueda or "").strip()}%'
    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            base = """
                FROM analisis.dim_cancion c
                """ + ALBUM_SPOTIFY_JOIN_SQL + """
                LEFT JOIN analisis.album_artista aa ON aa.id_album = al.id_album
                LEFT JOIN analisis.dim_artista a ON a.id_artista = aa.id_artista
                WHERE """ + ALBUM_SPOTIFY_SQL + """
                  AND """ + ALBUM_NOMBRE_SQL + " ILIKE %s"
            cursor.execute(
                "SELECT COUNT(DISTINCT al.id_album)::BIGINT " + base,
                (patron,))
            total = cursor.fetchone()[0]
            cursor.execute(
                """
                SELECT al.id_album, MAX(""" + ALBUM_NOMBRE_SQL + """) AS nombre,
                       MAX(al.tipo_album) AS tipo_album,
                       MAX(""" + ALBUM_FECHA_SQL + """) AS fecha_lanzamiento,
                       COALESCE(ARRAY_AGG(DISTINCT a.nombre ORDER BY a.nombre)
                           FILTER (WHERE a.nombre IS NOT NULL), ARRAY[]::TEXT[]) AS artistas
                """ + base + """
                GROUP BY al.id_album
                ORDER BY nombre ASC, al.id_album ASC
                LIMIT %s OFFSET %s
                """, (patron, limite, desplazamiento))
            filas = cursor.fetchall()

    items = []
    for id_album, nombre, tipo, fecha, artistas in filas:
        artistas = artistas or []
        pistas = ' · '.join(x for x in (', '.join(artistas), tipo, fecha) if x)
        items.append({'id': id_album, 'nombre': nombre, 'tipo': tipo,
                      'fecha_lanzamiento': fecha, 'artistas': artistas,
                      'desambiguacion': pistas})
    return {'items': items, 'total': total, 'limite': limite,
            'desplazamiento': desplazamiento}
