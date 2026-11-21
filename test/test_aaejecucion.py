"""Test de ejecucion completo con prints"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from pathlib import Path
import time
#--| Terceros
import pytest
#--| Mis imports
from src.backend import cli
from src.backend.analisis.general import obtener_estadisticas_generales
from src.backend.conexdb import gestionar_conexion
from config.settings import settings


#----| Test integral real midiendo tiempos de importación y consulta
#pytest test/test_aaejecucion.py -m ejecucion_real -s
@pytest.mark.ejecucion_real
def test_ejecucion_completa_real() -> None:
    """Comprueba conexión real, mide tiempos del flujo y valida consulta general."""
    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            cursor.execute('SELECT 1;')
            assert cursor.fetchone() == (1, )

    #Medición del tiempo de importación a raw
    inicio_importar = time.perf_counter()
    assert cli.main(['importar', '--sin-mover']) == 0
    tiempo_importar = time.perf_counter() - inicio_importar

    #Transformación hacia el esquema analisis
    assert cli.main(['transformar']) == 0
    assert cli.main(['general', '--top', '5']) == 0

    #Medición del tiempo de la consulta en el módulo de análisis
    inicio_analisis = time.perf_counter()
    datos = obtener_estadisticas_generales(limite_top=5)
    tiempo_analisis = time.perf_counter() - inicio_analisis
    print(
        '\n[TIEMPOS] Importación: %.4fs | Análisis general: %.4fs',
        tiempo_importar, tiempo_analisis
    )

    assert isinstance(datos, dict)
    assert 'totales' in datos
    assert datos['totales']['reproducciones'] >= 0
    assert Path(settings.PROC_DIR).exists()
