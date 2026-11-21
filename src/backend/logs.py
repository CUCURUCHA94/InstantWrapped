"""Se encarga de guardar los logs tanto en archivo local como en la base de datos"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from logging.handlers import QueueHandler, QueueListener
from typing import List, Optional, Tuple
from pathlib import Path
import logging
import atexit
import queue
#--| Terceros
from psycopg2.extensions import connection as PgConnection
import psycopg2
#--| Mis imports
from config.settings import settings
log_queue: queue.Queue = queue.Queue(-1)


#----| Handler para persistencia en PostgreSQL
class PostgresHandler(logging.Handler):
    """Handler personalizado para guardar registros de log en PostgreSQL.

    Se ejecuta en el hilo de QueueListener para evitar bloquear la ejecución
    principal o el bot de Telegram.
    """

    def __init__(self) -> None:
        """Inicializa el handler sin conexión abierta hasta el primer uso."""
        super().__init__()
        self.conn: Optional[PgConnection] = None

    #----| Obtener conexión
    def _obtener_conexion(self) -> PgConnection:
        """Devuelve una conexión activa a PostgreSQL o crea una nueva.

        Comprueba si la conexión existe o está cerrada y aplica un timeout
        de conexión para evitar bloqueos prolongados.

        Returns:
            PgConnection: Conexión abierta a PostgreSQL con autocommit activado.
        """
        #Abrimos o reabrimos la conexión solo si no existe o está cerrada
        if self.conn is None or self.conn.closed != 0:
            self.conn = psycopg2.connect(
                host=settings.DB_HOST,
                port=settings.DB_PORT,
                dbname=settings.DB_NAME,
                user=settings.DB_USER,
                password=settings.DB_PASSWORD,
                connect_timeout=3,
            )
            self.conn.autocommit = True
        return self.conn

    #----| Insertar registro en PostgreSQL
    def emit(self, record: logging.LogRecord) -> None:
        """Inserta un registro de log en la tabla logs.logs de PostgreSQL.

        Si ocurre un error de base de datos, resetea la conexión para reintentar
        en el siguiente registro.

        Args: 
            record (logging.LogRecord): Registro generado por el sistema de logging.
        """
        try:
            conn: PgConnection = self._obtener_conexion()  #Obtiene la conexion
            datos: List[Tuple[str, str,
                              str]] = [(record.levelname, record.name,
                                        record.getMessage())]  #Formatea datos
            with conn.cursor() as cursor:
                query: str = ('INSERT INTO logs.logs (nivel, modulo, mensaje) '
                              'VALUES (%s, %s, %s);')
                cursor.executemany(query, datos)  #Ejecuta la insercion
        except Exception as e:  #Forzamos cierre y limpieza si la conexión quedó en mal estado
            if self.conn is not None and self.conn.closed == 0:
                try:
                    self.conn.close()
                except Exception:
                    pass
            self.conn = None
            print(f'[FALLO_LOG] --> Error escribiendo en PostgreSQL: {e}')

    #----| Cerrar conexión
    def close(self) -> None:
        """Cierra la conexión de base de datos asociada al handler."""
        if self.conn is not None and self.conn.closed == 0:
            try:
                self.conn.close()
            except Exception:
                pass
        super().close()


## -- ## -- ## -- ## --| LISTENER Y CIERRE |-- ## -- ## -- ## -- ##
#----| Instancia única del handler y del listener en segundo plano
_pg_handler: PostgresHandler = PostgresHandler()
_listener: QueueListener = QueueListener(log_queue, _pg_handler)
_listener.start()


#----| Cierre ordenado al finalizar el proceso
def _cerrar_sistema_logs() -> None:
    """Detiene el listener de la cola y cierra el handler al salir del proceso."""
    _listener.stop()
    _pg_handler.close()


atexit.register(_cerrar_sistema_logs)


## -- ## -- ## -- ## --| LOGGER |-- ## -- ## -- ## -- ##
#----| Loggers híbridos
def logger_personalizado(nombre_logger: str,
                         archivo_log: str) -> logging.Logger:
    """Crea o recupera un logger con salida a archivo local y cola a PostgreSQL.
    Evita duplicar handlers si el logger ya fue configurado previamente.

    Args:
        nombre_logger (str): Nombre identificador del módulo o componente.
        archivo_log (str): Nombre del archivo .log dentro de la carpeta de logs.
    Returns:
        logging.Logger: Instancia de logger lista para usar.
    """
    logger: logging.Logger = logging.getLogger(nombre_logger)  #Obtiene el log

    if not logger.handlers:  #Sino lo grea
        logger.setLevel(logging.DEBUG)  #TODO: Cambiar mas adelante por WARNING
        settings.LOGS_DIR.mkdir(parents=True, exist_ok=True)  #Crea la carpeta
        ruta_archivo: Path = settings.LOGS_DIR / archivo_log  #Crea la ruta

        formatter: logging.Formatter = logging.Formatter(
            '%(asctime)s:%(levelname)s:%(name)s: %(message)s'
        )  #Formato del log
        file_handler: logging.FileHandler = logging.FileHandler(
            ruta_archivo, encoding='utf-8')  #Codificacion y archivo
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)

        queue_handler: QueueHandler = QueueHandler(log_queue)
        logger.addHandler(queue_handler)  #Lo añade a la cola

    return logger
