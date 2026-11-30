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

#----| Cargamos las variables de entorno desde el archivo .env
env_path: Path = BASE_DIR / '.env'
if env_path.exists():
    load_dotenv(dotenv_path=env_path)


#----| Clase Settings
class Settings:
    """Clase para gestionar la configuración de la aplicación.

    Carga y valida las variables de entorno para la base de datos PostgreSQL,
    el bot de Telegram y las rutas del sistema de archivos.
    """

    #----| Rutas
    BASE_DIR: Path = BASE_DIR
    LOGS_DIR: Path = BASE_DIR / 'logs'
    SQL_DIR: Path = BASE_DIR / 'sql'
    DATA_DIR: Path = BASE_DIR / 'data'
    ENTR_DIR: Path = DATA_DIR / 'entrante'
    PROC_DIR: Path = DATA_DIR / 'procesado'
    GRAF_DIR: Path = DATA_DIR / 'graficas'

    #----| Variables PostgresSQL
    DB_HOST: str = os.getenv('DB_HOST', 'localhost')
    DB_PORT: int = int(os.getenv('DB_PORT', '5432'))
    DB_NAME: str = os.getenv('DB_NAME', 'canciones_db')
    DB_USER: str = os.getenv('DB_USER', 'postgres')
    DB_PASSWORD: str = os.getenv('DB_PASSWORD', '')

    #----| Telegram
    TELEGRAM_BOT_TOKEN: str = os.getenv('TELEGRAM_BOT_TOKEN', '')
    TELEGRAM_USER_ID: int = int(os.getenv('TELEGRAM_USER_ID', '0'))

    #----| Spotify
    SPOTIFY_CLIENT_ID: str | None = os.getenv('SPOTIFY_CLIENT_ID')
    SPOTIFY_CLIENT_SECRET: str | None = os.getenv('SPOTIFY_CLIENT_SECRET')
    SPOTIFY_API_BASE: str = os.getenv('SPOTIFY_API_BASE',
                                      'https://api.spotify.com/v1')
    SPOTIFY_TOKEN_URL: str = os.getenv(
        'SPOTIFY_TOKEN_URL', 'https://accounts.spotify.com/api/token')
    SPOTIFY_PAUSA_S: float = float(os.getenv('SPOTIFY_PAUSA_S', '0.25'))
    SPOTIFY_ESPERA_MAX_S: int = int(os.getenv('SPOTIFY_ESPERA_MAX_S', '900'))
    SPOTIFY_MAX_ERRORES_SEGUIDOS: int = int(
        os.getenv('SPOTIFY_MAX_ERRORES_SEGUIDOS', '20'))
    SPOTIFY_MAX_POR_HORA: int = int(os.getenv('SPOTIFY_MAX_POR_HORA', '60'))
    SPOTIFY_EXPORT_CADA: int = int(os.getenv('SPOTIFY_EXPORT_CADA', '2000'))
    SPOTIFY_EXPORT_DIR: Path = DATA_DIR / 'spotify'

    #----| Entorno
    ENVIRONMENT: str = os.getenv('ENVIRONMENT', 'development')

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

    #----| Validación (se ejecuta al importar settings)
    _obligatorias = {
        'DB_PASSWORD': DB_PASSWORD,
        'TELEGRAM_BOT_TOKEN': TELEGRAM_BOT_TOKEN,
        'TELEGRAM_USER_ID': TELEGRAM_USER_ID,
        'SPOTIFY_CLIENT_ID': SPOTIFY_CLIENT_ID,
        'SPOTIFY_CLIENT_SECRET': SPOTIFY_CLIENT_SECRET,
    }
    _faltantes = [n for n, v in _obligatorias.items()
                    if v is None or (isinstance(v, str) and not v.strip() and n != 'DB_PASSWORD')]
    if _faltantes:
        raise SystemExit('Faltan variables en el .env: ' +
                         ', '.join(_faltantes))
    del _obligatorias, _faltantes


## -- ## -- ## -- ## --| INICIALIZACIÓN |-- ## -- ## -- ## -- ##
settings: Settings = Settings()
settings.ensure_directories()