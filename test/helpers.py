"""Utilidades compartidas para los tests de consultas PostgreSQL"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from unittest.mock import MagicMock
#--| Terceros
import pytest


def crear_conexion_mock(fetchone_resultados: list[object],
                        fetchall_resultados: list[object]) -> MagicMock:
    """Simula la conexión y el cursor que abre el backend con dos bloques with.

    Args:
        fetchone_resultados: Una fila o None por cada llamada a fetchone.
        fetchall_resultados: Una lista de filas por cada llamada a fetchall.
    Returns:
        El contexto que sustituye a gestionar_conexion en la prueba.
    """
    mock_cursor = MagicMock()
    mock_cursor.fetchone.side_effect = fetchone_resultados
    mock_cursor.fetchall.side_effect = fetchall_resultados
    mock_conn = MagicMock()
    mock_conn.cursor.return_value.__enter__.return_value = mock_cursor
    mock_ctx = MagicMock()
    mock_ctx.__enter__.return_value = mock_conn
    return mock_ctx


#----| Consultas ejecutadas por el backend
def cursor_mock(conexion: MagicMock) -> MagicMock:
    """Recupera el cursor de crear_conexion_mock sin abrir otro contexto.

    Permite comprobar las sentencias y sus parámetros sin alterar el registro
    de entradas y salidas del cursor.
    """
    return conexion.__enter__.return_value.cursor.return_value.__enter__.return_value


#----| Resultado de consultas que deben devolver un valor
def valor_consulta(cursor):
    """Comprueba que PostgreSQL devolvió una fila y extrae su primera columna."""
    fila = cursor.fetchone()
    assert fila is not None, 'Se esperaba una fila de PostgreSQL'
    return fila[0]


#----| Protección de las bases de integración
def comprobar_esquemas_libres(cursor, *, procesamiento: bool = False) -> None:
    """Detiene la prueba si ya existe alguno de los esquemas que va a crear.

    Las pruebas de procesamiento también necesitan libre su esquema propio.
    La comprobación se realiza en la misma conexión que ejecuta los scripts SQL.
    """
    esquemas = ('raw', 'analisis', 'catalogo')
    if procesamiento:
        esquemas += ('procesamiento',)
    cursor.execute('SELECT nspname FROM pg_namespace WHERE nspname IN %s', (esquemas,))
    if cursor.fetchall():
        pytest.fail('La base de pruebas ya contiene esquemas del proyecto')
