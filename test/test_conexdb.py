"""Test de conexion de bd"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Terceros
from unittest.mock import MagicMock, patch
import pytest
#--| Mis imports
from src.backend.conexdb import crear_conexion, gestionar_conexion, verificar_conexion


## -- ## -- ## -- ## --| TEST|-- ## -- ## -- ## -- ##

#----| Test de creación de conexión
def test_crear_conexion_ok() -> None:
    """Verifica que crear_conexion abra una conexión usando psycopg2.

    Simula psycopg2.connect para comprobar que devuelve el objeto de conexión
    sin conectarse a una base de datos real.
    """
    conexion_mock: MagicMock = MagicMock()
    with patch('src.backend.conexdb.psycopg2.connect', return_value=conexion_mock) as mock_connect:
        resultado = crear_conexion()
    assert resultado is conexion_mock
    mock_connect.assert_called_once()


#----| Test de error al crear conexión
def test_crear_conexion_error() -> None:
    """Comprueba que crear_conexion propague la excepción si falla psycopg2."""
    with patch('src.backend.conexdb.psycopg2.connect', side_effect=RuntimeError('Sin red')):
        with pytest.raises(RuntimeError):
            crear_conexion()


#----| Test de transacción correcta y cierre
def test_gestionar_conexion_commit_y_cierre() -> None:
    """Verifica que gestionar_conexion haga commit y cierre la conexión."""
    conexion_mock: MagicMock = MagicMock()
    conexion_mock.closed = 0
    with patch('src.backend.conexdb.crear_conexion', return_value=conexion_mock):
        with gestionar_conexion() as conn:
            assert conn is conexion_mock
    conexion_mock.commit.assert_called_once()
    conexion_mock.close.assert_called_once()


#----| Test de rollback ante error
def test_gestionar_conexion_rollback_ante_error() -> None:
    """Comprueba que gestionar_conexion haga rollback y cierre si hay fallo."""
    conexion_mock: MagicMock = MagicMock()
    conexion_mock.closed = 0
    with patch('src.backend.conexdb.crear_conexion', return_value=conexion_mock):
        with pytest.raises(ValueError):
            with gestionar_conexion():
                raise ValueError('Fallo en consulta')
    conexion_mock.rollback.assert_called_once()
    conexion_mock.close.assert_called_once()


#----| Test de verificación de conexión
def test_verificar_conexion_ok() -> None:
    """Verifica que verificar_conexion devuelva True cuando SELECT 1 responde 1."""
    cursor_mock: MagicMock = MagicMock()
    cursor_mock.fetchone.return_value = (1,)
    conexion_mock: MagicMock = MagicMock()
    conexion_mock.closed = 0
    conexion_mock.cursor.return_value.__enter__.return_value = cursor_mock
    with patch('src.backend.conexdb.crear_conexion', return_value=conexion_mock):
        assert verificar_conexion() is True


#----| Test de verificación de conexión fallida
def test_verificar_conexion_fallo() -> None:
    """Comprueba que verificar_conexion devuelva False ante un error de BD."""
    with patch('src.backend.conexdb.crear_conexion', side_effect=RuntimeError('BD caída')):
        assert verificar_conexion() is False
