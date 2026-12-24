"""Consultas paginadas para explorar artistas y canciones del esquema analisis"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from typing import Any, Dict, Optional
#--| Mis imports
from src.backend.conexdb import gestionar_conexion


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
            cursor.execute(
                """
                SELECT COUNT(*)::BIGINT
                FROM analisis.v_cancion_identidad vi
                JOIN analisis.dim_cancion c
                  ON c.id_cancion = vi.id_cancion_identidad
                WHERE c.nombre ILIKE %s OR c.artista_principal ILIKE %s
                """, (patron, patron))
            total = cursor.fetchone()[0]
            cursor.execute(
                """
                SELECT c.id_cancion, c.nombre, c.artista_principal
                FROM analisis.v_cancion_identidad vi
                JOIN analisis.dim_cancion c
                  ON c.id_cancion = vi.id_cancion_identidad
                WHERE c.nombre ILIKE %s OR c.artista_principal ILIKE %s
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
