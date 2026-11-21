"""Test de los ajustes"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
from pathlib import Path  
from config.settings import settings



## -- ## -- ## -- ## --| TEST|-- ## -- ## -- ## -- ##
 
#----| Test de directorios
def test_settings_rutas_existen() -> None:
    """Verifica que los directorios configurados existan en disco."""
    assert settings.DATA_DIR.exists()
    assert settings.LOGS_DIR.exists()
    assert settings.ENTR_DIR.exists()
    assert settings.PROC_DIR.exists()
    assert settings.GRAF_DIR.exists()

#----| Test de tipos
def test_settings_tipos_datos() -> None:
    """Comprueba que los tipos de datos de settings sean los esperados."""
    assert isinstance(settings.DB_PORT, int)
    assert isinstance(settings.TELEGRAM_USER_ID, int)
    assert isinstance(settings.BASE_DIR, Path)
    assert isinstance(settings.LOGS_DIR, Path)
    