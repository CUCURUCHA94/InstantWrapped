"""Test de los logs personalizados"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from pathlib import Path
import logging
#--| Terceros
from logging.handlers import QueueHandler
from unittest.mock import MagicMock, patch
import pytest
#--| Mis imports
from src.backend.logs import PostgresHandler, logger_personalizado
from config.settings import settings

## -- ## -- ## -- ## --| TEST|-- ## -- ## -- ## -- ##
#----| Test de creación del logger y archivo físico
def test_logger_personalizado(tmp_path: Path,
                              monkeypatch: pytest.MonkeyPatch) -> None:
    """Verifica que obtener_logger cree el archivo .log y configure los handlers.
    
    Redirige LOGS_DIR a una carpeta temporal y comprueba que se añadan un
    FileHandler y un QueueHandler, y que el mensaje se escriba en disco.

    Args:
        tmp_path (Path): Carpeta temporal proporcionada por pytest.
        monkeypatch (pytest.MonkeyPatch): Utilidad de pytest para parchear atributos.
    """
    ruta_logs_temp: Path = tmp_path / 'logs'  #Carpeta aislada para la prueba
    monkeypatch.setattr(settings, 'LOGS_DIR', ruta_logs_temp)
    logger: logging.Logger = logger_personalizado(
        'modulo_test_archivo', 'test_archivo.log')  #Crea logger de prueba
    mensaje_prueba: str = 'Mensaje de prueba en archivo'
    logger.info(mensaje_prueba)

    #Forzamos flush en los file handlers para leer el disco sin esperas
    for handler in logger.handlers:
        if isinstance(handler, logging.FileHandler):
            handler.flush()

    archivo_esperado: Path = ruta_logs_temp / 'test_archivo.log'
    assert archivo_esperado.exists()
    contenido: str = archivo_esperado.read_text(encoding='utf-8')
    assert mensaje_prueba in contenido
    assert any(isinstance(h, logging.FileHandler) for h in logger.handlers)
    assert any(isinstance(h, QueueHandler) for h in logger.handlers)


#----| Test de no duplicar handlers
def test_obtener_logger_duplicado(tmp_path: Path,
                                  monkeypatch: pytest.MonkeyPatch) -> None:
    """Comprueba que pedir el mismo logger dos veces no duplica sus handlers.

    Args:
        tmp_path (Path): Carpeta temporal proporcionada por pytest.
        monkeypatch (pytest.MonkeyPatch): Utilidad de pytest para parchear atributos.
    """
    monkeypatch.setattr(settings, 'LOGS_DIR', tmp_path / 'logs')
    logger_uno: logging.Logger = logger_personalizado('modulo_unico',
                                                      'unico.log')
    cantidad_inicial: int = len(logger_uno.handlers)
    logger_dos: logging.Logger = logger_personalizado(
        'modulo_unico', 'unico.log')  #Recupera el mismo logger

    assert logger_uno is logger_dos
    assert len(logger_dos.handlers) == cantidad_inicial


#----| Test de inserción en PostgreSQL
def test_postgres_insercion() -> None:
    """Verifica que PostgresHandler inserte el registro en logs.logs con mock.

    Simula la conexión y el cursor de psycopg2 para comprobar que se ejecuta
    el INSERT sin requerir una instancia real de PostgreSQL.
    """
    cursor_mock: MagicMock = MagicMock()
    conexion_mock: MagicMock = MagicMock()
    conexion_mock.closed = 0
    conexion_mock.cursor.return_value.__enter__.return_value = cursor_mock
    handler: PostgresHandler = PostgresHandler()
    handler.conn = conexion_mock

    registro: logging.LogRecord = logging.LogRecord(name='TEST_PG',
                                                    level=logging.INFO,
                                                    pathname='test_logs.py',
                                                    lineno=10,
                                                    msg='Log guardado en BD',
                                                    args=(),
                                                    exc_info=None)
    handler.emit(registro)

    cursor_mock.executemany.assert_called_once()
    query_enviada: str = cursor_mock.executemany.call_args[0][0]
    datos_enviados: list = cursor_mock.executemany.call_args[0][1]
    assert 'INSERT INTO logs.logs' in query_enviada
    assert datos_enviados == [('INFO', 'TEST_PG', 'Log guardado en BD')]
    handler.conn = None  #Evita que close() intente cerrar un mock con closed == 0


#----| Test de manejo de error en PostgreSQL
def test_postgres_errores(capsys: pytest.CaptureFixture[str]) -> None:
    """Comprueba que si falla la inserción se limpia la conexión y no revienta.

    Args:
        capsys (pytest.CaptureFixture[str]): Captura la salida estándar de consola.

    """
    conexion_rota: MagicMock = MagicMock()
    conexion_rota.closed = 0
    conexion_rota.cursor.side_effect = RuntimeError('Fallo simulado de BD')

    handler: PostgresHandler = PostgresHandler()
    handler.conn = conexion_rota

    registro: logging.LogRecord = logging.LogRecord(name='TEST_ERROR',
                                                    level=logging.ERROR,
                                                    pathname='test_logs.py',
                                                    lineno=25,
                                                    msg='Error al insertar',
                                                    args=(),
                                                    exc_info=None)
    handler.emit(registro)

    salida: str = capsys.readouterr().err
    assert '[FALLO_LOG]' in salida
    assert handler.conn is None


#----| Fallo al conectar sin volver a la cola
def test_postgres_conexion_fallida_no_encola(
        capsys: pytest.CaptureFixture[str]) -> None:
    """Evita recursión y detalles privados al fallar la conexión del handler."""
    handler = PostgresHandler()
    registro = logging.LogRecord('PRUEBA', logging.ERROR, __file__, 1,
                                 'Mensaje local', (), None)
    with patch('src.backend.conexdb.psycopg2.connect',
               side_effect=RuntimeError('detalle privado')):
        with patch('src.backend.logs.log_queue.put') as encolar:
            handler.emit(registro)
    encolar.assert_not_called()
    salida = capsys.readouterr().err
    assert '[FALLO_LOG]' in salida
    assert 'detalle privado' not in salida
