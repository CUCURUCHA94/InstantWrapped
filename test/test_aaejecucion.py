"""Test de ejecucion completo con prints"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from pathlib import Path
import time
#--| Terceros
import pytest
#--| Mis imports
from src.backend import cli
from src.backend.analisis.artistas import obtener_estadisticas_artistas
from src.backend.analisis.canciones import obtener_estadisticas_cancion
from src.backend.analisis.general import obtener_estadisticas_generales
from src.backend.conexdb import gestionar_conexion
from config.settings import settings


#----| Test integral real midiendo tiempos de importación y consulta
#pytest test/test_aaejecucion.py -m ejecucion_real -s
@pytest.mark.ejecucion_real
def test_ejecucion_completa_real() -> None:
    """Comprueba conexión real, mide tiempos del flujo y valida consultas."""
    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            cursor.execute('SELECT 1;')
            assert cursor.fetchone() == (1, )

    #Medición del tiempo de importación a raw
    inicio_importar = time.perf_counter()
    #assert cli.main(['importar', '--sin-mover']) == 0
    tiempo_importar = time.perf_counter() - inicio_importar

    #Transformación hacia el esquema analisis
    #assert cli.main(['transformar']) == 0
    assert cli.main(['general', '--top', '5']) == 0

    #Medición del tiempo de la consulta general
    inicio_general = time.perf_counter()
    datos_general = obtener_estadisticas_generales(limite_top=5)
    tiempo_general = time.perf_counter() - inicio_general

    #Consulta de un artista real si existe en analisis.dim_artista
    id_artista_prueba: int | None = None
    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            cursor.execute(
                'SELECT id_artista FROM analisis.dim_artista WHERE id_artista = 4;'
            )
            fila = cursor.fetchone()
            if fila and fila[0] is not None:
                id_artista_prueba = int(fila[0])

    datos_artista: dict = {}
    tiempo_artista: float = 0.0
    if id_artista_prueba is not None:
        args_artista: list[str] = [
            'artista', '--id', str(id_artista_prueba), '--top', '5'
        ]
        assert cli.main(args_artista) == 0
        inicio_artista = time.perf_counter()
        datos_artista = obtener_estadisticas_artistas(
            id_artista_prueba, limite_top=5
        )
        tiempo_artista = time.perf_counter() - inicio_artista

    #Consulta de una cancion real si existe en analisis.dim_cancion
    id_cancion_prueba: int | None = None
    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            cursor.execute(
                'SELECT id_cancion FROM analisis.dim_cancion LIMIT 1;'
            )
            fila = cursor.fetchone()
            if fila and fila[0] is not None:
                id_cancion_prueba = int(fila[0])

    datos_cancion: dict = {}
    tiempo_cancion: float = 0.0
    if id_cancion_prueba is not None:
        args_cancion: list[str] = ['cancion', '--id', str(id_cancion_prueba)]
        assert cli.main(args_cancion) == 0
        inicio_cancion = time.perf_counter()
        datos_cancion = obtener_estadisticas_cancion(id_cancion_prueba)
        tiempo_cancion = time.perf_counter() - inicio_cancion

    print(
        f'\n[TIEMPOS] Importación: {tiempo_importar:.4f}s | '
        f'General: {tiempo_general:.4f}s | Artista: {tiempo_artista:.4f}s | '
        f'Cancion: {tiempo_cancion:.4f}s'
    )

    assert isinstance(datos_general, dict)
    assert 'totales' in datos_general
    assert datos_general['totales']['reproducciones'] >= 0
    if id_artista_prueba is not None:
        assert isinstance(datos_artista, dict)
        assert datos_artista['artista']['id'] == id_artista_prueba
    if id_cancion_prueba is not None:
        assert isinstance(datos_cancion, dict)
        assert datos_cancion['cancion']['id'] == id_cancion_prueba
    assert Path(settings.PROC_DIR).exists()
