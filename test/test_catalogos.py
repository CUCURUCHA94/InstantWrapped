"""Se encarga de los test de catalogos para la API web"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from unittest.mock import MagicMock, patch
#--| Mis imports
from src.backend.analisis.catalogos import listar_artistas, listar_canciones


#----| Crea una conexion simulada para consultas de catalogo
def _crear_conexion_mock(fetchone_resultados: list[object],
                         fetchall_resultados: list[object]) -> MagicMock:
    """Crea un context manager con respuestas preparadas."""
    mock_cursor = MagicMock()
    mock_cursor.fetchone.side_effect = fetchone_resultados
    mock_cursor.fetchall.return_value = fetchall_resultados
    mock_conn = MagicMock()
    mock_conn.cursor.return_value.__enter__.return_value = mock_cursor
    mock_ctx = MagicMock()
    mock_ctx.__enter__.return_value = mock_conn
    return mock_ctx


#----| Comprueba busqueda y paginacion de artistas
@patch('src.backend.analisis.catalogos.gestionar_conexion')
def test_listar_artistas_paginados(mock_conexion: MagicMock) -> None:
    """Devuelve la pagina y su total sin consultar datos ajenos al catalogo."""
    mock_conexion.return_value = _crear_conexion_mock(
        fetchone_resultados=[(3,)],
        fetchall_resultados=[(7, 'Artista A')],
    )

    resultado = listar_artistas(busqueda='Artista', limite=1, desplazamiento=2)

    assert resultado == {
        'items': [{'id': 7, 'nombre': 'Artista A'}],
        'total': 3,
        'limite': 1,
        'desplazamiento': 2,
    }


#----| Comprueba la etiqueta de artista en la busqueda de canciones
@patch('src.backend.analisis.catalogos.gestionar_conexion')
def test_listar_canciones_vacias(mock_conexion: MagicMock) -> None:
    """Representa un catalogo vacio con una pagina valida."""
    mock_conexion.return_value = _crear_conexion_mock(
        fetchone_resultados=[(0,)],
        fetchall_resultados=[],
    )

    resultado = listar_canciones(busqueda='no existe')

    assert resultado['items'] == []
    assert resultado['total'] == 0
    assert resultado['limite'] == 50
