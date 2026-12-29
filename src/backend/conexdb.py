"""
Se encarga de realizar la conexion con la base de datos.
Realiza tanto la gestion como la ejecución de archivos sql.
"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Generator, Optional
from pathlib import Path
#--| Terceros
from psycopg2.extensions import connection as PgConnection
import psycopg2
#--| Mis imports
from config.settings import settings

_timeout_api = ContextVar('timeout_api', default=None)


@contextmanager
def consulta_api_solo_lectura(timeout_ms: int):
    """Limita las conexiones abiertas dentro de una consulta HTTP."""
    if timeout_ms < 1:
        raise ValueError('El tiempo SQL debe ser positivo.')
    token = _timeout_api.set(timeout_ms)
    try:
        yield
    finally:
        _timeout_api.reset(token)


#----| Obtener conexión directa a PostgreSQL
def crear_conexion(connect_timeout: int = 5,
                   registrar_error: bool = True) -> PgConnection:
    """Crea y devuelve una nueva conexión a PostgreSQL usando settings.

    Args:
        connect_timeout: Tiempo máximo de conexión en segundos.
        registrar_error: Permite omitir el log al conectar el handler.

    Returns:
        PgConnection: Conexión abierta hacia la base de datos configurada.
    """
    try:  #Abrimos conexión con timeout para evitar bloqueos prolongados
        conexion: PgConnection = psycopg2.connect(
            host=settings.DB_HOST,
            port=settings.DB_PORT,
            dbname=settings.DB_NAME,
            user=settings.DB_USER,
            password=settings.DB_PASSWORD,
            connect_timeout=connect_timeout,
        )
        return conexion
    except Exception as error:
        if registrar_error:
            # pylint: disable=import-outside-toplevel
            from src.backend.logs import logger_personalizado
            db_logger = logger_personalizado('BD_CONN', 'db.log')
            db_logger.error('[CONEXION_BD] --> No se pudo conectar: %s',
                            type(error).__name__)
        raise


#----| Context manager para manejar transacciones y cierre
@contextmanager
def gestionar_conexion(*, lectura_repetible: bool = False) -> Generator[PgConnection, None, None]:
    """Provee una conexión con commit automático o rollback ante error.

    Returns:
        Generator[PgConnection, None, None]: Generador que cede la conexión activa.
    """
    # pylint: disable=import-outside-toplevel
    from src.backend.logs import logger_personalizado
    db_logger = logger_personalizado('BD_CONN', 'db.log')
    conexion: Optional[PgConnection] = None
    try:
        conexion = crear_conexion()
        timeout = _timeout_api.get()
        if timeout is not None or lectura_repetible:
            with conexion.cursor() as cursor:
                cursor.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
                if timeout is not None:
                    cursor.execute("SELECT set_config('statement_timeout', %s, true)", (str(timeout),))
        yield conexion
        conexion.commit()
    except Exception as error:
        #Revertimos cambios pendientes si ocurrió algún fallo durante la operación
        if conexion is not None and conexion.closed == 0:
            try:
                conexion.rollback()
            except Exception:
                pass
        db_logger.error('[TRANSACCION_BD] --> Fallo en operación: %s',
                        type(error).__name__)
        raise
    finally:
        #Cerramos siempre la conexión si quedó abierta
        if conexion is not None and conexion.closed == 0:
            try:
                conexion.close()
            except Exception:
                pass


#----| Comprobación rápida de disponibilidad
def verificar_conexion() -> bool:
    """Comprueba si la base de datos responde a una consulta sencilla.

    Returns:
        bool: True si la consulta de prueba responde correctamente, False en caso contrario.
    """
    try:
        with gestionar_conexion() as conexion:
            with conexion.cursor() as cursor:
                cursor.execute('SELECT 1;')
                resultado = cursor.fetchone()
                return resultado is not None and resultado[0] == 1
    except Exception:
        return False


#----| Ejecución de archivos SQL desde ruta
def ejecutar_archivo_sql(ruta_sql: Path) -> None:
    """Lee y ejecuta el contenido de un archivo SQL en PostgreSQL.

    Args:
        ruta_sql (Path): Ruta al archivo .sql a ejecutar.
    """
    contenido_sql: str = ruta_sql.read_text(encoding='utf-8')
    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            cursor.execute(contenido_sql)
