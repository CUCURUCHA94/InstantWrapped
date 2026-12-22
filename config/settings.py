"""Configuracion de todos los ajustes cargados desde el entorno"""
# pylint: disable=too-few-public-methods
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from pathlib import Path
import os
#--| Terceros
from dotenv import load_dotenv

#----| Calculamos la ruta raíz del proyecto subiendo dos niveles
BASE_DIR: Path = Path(__file__).resolve().parent.parent

#----| Aislamiento explícito de las pruebas
directorio_pruebas: str | None = os.getenv('INSTANTWRAPPED_TEST_DIR')
MODO_PRUEBA: bool = bool(directorio_pruebas)


def _obtener_variable(nombre: str, defecto: str | None = None) -> str | None:
    """Devuelve el valor predeterminado durante las pruebas aisladas."""
    return defecto if MODO_PRUEBA else os.getenv(nombre, defecto)


#----| Cargamos las variables de entorno desde el archivo .env
env_path: Path = BASE_DIR / '.env'
if not MODO_PRUEBA and env_path.exists():
    load_dotenv(dotenv_path=env_path)


#----| Clase Settings
class Settings:
    """Clase para gestionar la configuración de la aplicación.

    Carga y valida las variables de entorno para la base de datos PostgreSQL,
    el bot de Telegram y las rutas del sistema de archivos.
    """

    #----| Rutas
    BASE_DIR: Path = BASE_DIR
    LOGS_DIR: Path = (Path(directorio_pruebas) / 'logs'
                      if directorio_pruebas else BASE_DIR / 'logs')
    SQL_DIR: Path = BASE_DIR / 'sql'
    DATA_DIR: Path = (Path(directorio_pruebas) / 'data'
                      if directorio_pruebas else BASE_DIR / 'data')
    ENTR_DIR: Path = DATA_DIR / 'entrante'
    PROC_DIR: Path = DATA_DIR / 'procesado'
    GRAF_DIR: Path = DATA_DIR / 'graficas'

    #----| Variables PostgresSQL
    DB_HOST: str = _obtener_variable('DB_HOST', 'localhost')
    DB_PORT: int = int(_obtener_variable('DB_PORT', '5432'))
    DB_NAME: str = _obtener_variable('DB_NAME', 'canciones_db')
    DB_USER: str = _obtener_variable('DB_USER', 'postgres')
    DB_PASSWORD: str = _obtener_variable('DB_PASSWORD', '')

    #----| API web
    API_HOST: str = _obtener_variable('API_HOST', '127.0.0.1')
    API_PORT: int = int(_obtener_variable('API_PORT', '8000'))
    API_CORS_ORIGINS: tuple[str, ...] = tuple(
        origen.strip()
        for origen in _obtener_variable(
            'API_CORS_ORIGINS',
            'http://localhost:4321,http://127.0.0.1:4321',
        ).split(',')
        if origen.strip()
    )

    #----| Telegram
    TELEGRAM_BOT_TOKEN: str = _obtener_variable('TELEGRAM_BOT_TOKEN', '')
    TELEGRAM_USER_ID: int = int(_obtener_variable('TELEGRAM_USER_ID', '0'))

    #----| Spotify
    SPOTIFY_CLIENT_ID: str | None = _obtener_variable('SPOTIFY_CLIENT_ID')
    SPOTIFY_CLIENT_SECRET: str | None = _obtener_variable('SPOTIFY_CLIENT_SECRET')
    SPOTIFY_API_BASE: str = _obtener_variable('SPOTIFY_API_BASE',
                                      'https://api.spotify.com/v1')
    SPOTIFY_TOKEN_URL: str = _obtener_variable(
        'SPOTIFY_TOKEN_URL', 'https://accounts.spotify.com/api/token')
    SPOTIFY_PAUSA_S: float = float(_obtener_variable('SPOTIFY_PAUSA_S', '0.25'))
    SPOTIFY_ESPERA_MAX_S: int = int(_obtener_variable('SPOTIFY_ESPERA_MAX_S', '900'))
    SPOTIFY_MAX_ERRORES_SEGUIDOS: int = int(
        _obtener_variable('SPOTIFY_MAX_ERRORES_SEGUIDOS', '20'))
    SPOTIFY_MAX_POR_HORA: int = int(_obtener_variable('SPOTIFY_MAX_POR_HORA', '60'))
    SPOTIFY_EXPORT_CADA: int = int(_obtener_variable('SPOTIFY_EXPORT_CADA', '2000'))
    SPOTIFY_EXPORT_DIR: Path = DATA_DIR / 'spotify'

    #----| Entorno
    ENVIRONMENT: str = _obtener_variable('ENVIRONMENT', 'development')

    #----| Método de clases
    @classmethod
    def ensure_directories(cls) -> None:
        """Crea las carpetas del sistema si no existen en el disco.

        Verifica e inicializa los directorios de todas las carpetas importantes
        necesarias para la ejecución del código como dentro de data, logs, etc.
        Se irán actualizando segun se vayan necesitando

        Args:
            cls (Settings): La propia clase Settings pasada automáticamente por el decorador.
        Returns:
            None: No devuelve ningún valor, solo realiza modificaciones en el sistema de archivos.
        """
        cls.LOGS_DIR.mkdir(parents=True, exist_ok=True)
        cls.ENTR_DIR.mkdir(parents=True, exist_ok=True)
        cls.PROC_DIR.mkdir(parents=True, exist_ok=True)
        cls.GRAF_DIR.mkdir(parents=True, exist_ok=True)
        cls.SPOTIFY_EXPORT_DIR.mkdir(parents=True, exist_ok=True)

## -- ## -- ## -- ## --| INICIALIZACIÓN |-- ## -- ## -- ## -- ##
settings: Settings = Settings()
settings.ensure_directories()
