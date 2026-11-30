"""Utilidades compartidas para los tests de consultas PostgreSQL"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from unittest.mock import MagicMock


def crear_conexion_mock(fetchone_resultados: list[object],
                        fetchall_resultados: list[object]) -> MagicMock:
    """Crea un context manager de conexion con filas preparadas."""
    mock_cursor = MagicMock()
    mock_cursor.fetchone.side_effect = fetchone_resultados
    mock_cursor.fetchall.side_effect = fetchall_resultados
    mock_conn = MagicMock()
    mock_conn.cursor.return_value.__enter__.return_value = mock_cursor
    mock_ctx = MagicMock()
    mock_ctx.__enter__.return_value = mock_conn
    return mock_ctx
