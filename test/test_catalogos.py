"""Se encarga de los test de catalogos para la API web"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from unittest.mock import MagicMock, patch
#--| Utilidades de pruebas
from test.helpers import crear_conexion_mock
import pytest

#--| Mis imports
from src.backend.analisis.catalogos import listar_albumes, listar_artistas, listar_canciones


#----| Comprueba busqueda y paginacion de artistas
@patch('src.backend.analisis.catalogos.gestionar_conexion')
def test_listar_artistas_paginados(mock_conexion: MagicMock) -> None:
    """Devuelve la pagina y su total sin consultar datos ajenos al catalogo."""
    mock_conexion.return_value = crear_conexion_mock(
        fetchone_resultados=[(3,)],
        fetchall_resultados=[[(7, 'Artista A')]],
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
    mock_conexion.return_value = crear_conexion_mock(
        fetchone_resultados=[(0,)],
        fetchall_resultados=[[]],
    )

    resultado = listar_canciones(busqueda='no existe')

    assert resultado['items'] == []
    assert resultado['total'] == 0
    assert resultado['limite'] == 50


@pytest.mark.parametrize('listar', [listar_artistas, listar_canciones, listar_albumes])
@pytest.mark.parametrize('limite, desplazamiento', [(0, 0), (1, -1)])
def test_paginacion_invalida_no_consulta_la_base(listar, limite, desplazamiento):
    with patch('src.backend.analisis.catalogos.gestionar_conexion') as conectar:
        with pytest.raises(ValueError, match='La paginación no es válida'):
            listar(limite=limite, desplazamiento=desplazamiento)
        conectar.assert_not_called()
