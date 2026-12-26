"""Compara los resultados de análisis con un historial sintético"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from datetime import date
from unittest.mock import patch
from unittest.mock import MagicMock
#--| Mis imports
from src.backend.analisis.artistas import obtener_estadisticas_artistas
from src.backend.analisis.artistas import _obtener_top_canciones_artista
from src.backend.analisis.canciones import obtener_estadisticas_cancion
from src.backend.analisis.general import obtener_estadisticas_generales
from src.backend.analisis.temporal import obtener_estadisticas_temporales
from src.backend.analisis.temporal import _obtener_ranking_canciones_artista
from src.backend.analisis.canciones import _obtener_reproducciones_en_bucle
from test.helpers import crear_conexion_mock


def test_coherencia_resumenes_y_serie():
    """Compara totales y tiempos del mismo intervalo con una colaboración."""
    dia = date(2025, 3, 30)
    siguiente = date(2025, 3, 31)
    general = crear_conexion_mock(
        [(3, 2, 180000, 60000.0, 60000, 60000, 2), (2,), (1,),
         (1,), ('domingo',), ('marzo',), (1, 2), (0, 1, 0, 2)],
        [[('A', 120000), ('B', 60000)], [('A', 2), ('B', 1)],
         [('X', 180000), ('Y', 60000)], [('web', 3)]])
    temporal = crear_conexion_mock(
        [(dia, siguiente), (3, 2, 2, 1, 180000, 60000.0, 60000, 60000, 2),
         (1,), ('domingo',), ('marzo',), (1, 2), (0, 1, 0, 2)],
        [[('2025-03-30', 1, 60000), ('2025-03-31', 2, 120000)],
         [('A', 2), ('B', 1)], [('A', 120000), ('B', 60000)],
         [('X', 3), ('Y', 1)], [('X', 180000), ('Y', 60000)],
         [('Album', 3)], [('Album', 180000)],
         [(7, 1, 1), (1, 1, 2)], [('web', 3)]])
    artista = crear_conexion_mock(
        [(1, 'X'), (3, 180000), (3, 180000, 60000.0, 60000, 60000, 2),
         (2, 2, 0), (1, 'A', 2, 120000), (1, 'Álbum', 3, 180000),
         (1, 2, 0), (2, 2, 2, 2)],
        [[('A', 2, 120000, 1, 0), ('B', 1, 60000, 0, 1)]])
    cancion = crear_conexion_mock(
        [(1, 'A', 60000, False, 1, 'X', 'Álbum', 1, False),
         (2, 120000, 60000.0, 60000, 60000, 2, None, None),
         (2025, 3, 'marzo', 2, 120000), (2,), (1,), (0, 2, 0)],
        [[(1, 'X', 0)], [(1, 'Álbum', 'album', None)]])
    with patch('src.backend.analisis.general.gestionar_conexion',
               return_value=general), patch(
            'src.backend.analisis.temporal.gestionar_conexion',
            return_value=temporal), patch(
            'src.backend.analisis.artistas.gestionar_conexion',
            return_value=artista), patch(
            'src.backend.analisis.canciones.gestionar_conexion',
            return_value=cancion):
        resumen = obtener_estadisticas_generales()
        periodo = obtener_estadisticas_temporales(dia, siguiente, 'dia')
        detalle_artista = obtener_estadisticas_artistas(1)
        detalle_cancion = obtener_estadisticas_cancion(1)
    assert resumen['totales'] == periodo['totales']
    assert resumen['tiempos_ms'] == periodo['tiempos_ms']
    assert resumen['actividad'] == detalle_artista['actividad'] == {
        'dias_activos': 2, 'media_diaria_ms': 90000.0}
    assert periodo['actividad']['media_diaria_ms'] == 90000.0
    assert sum(f['tiempo_ms'] for f in periodo['serie_temporal']) == 180000
    assert sum(f['reproducciones'] for f in periodo['serie_temporal']) == 3
    assert detalle_artista['tops']['cancion_mas_escuchada']['nombre'] == 'A'
    assert detalle_artista['tops']['ranking_canciones'][0][0] == 'A'
    assert detalle_cancion['tiempos_ms']['total'] == 120000
    assert detalle_cancion['tiempos_ms']['media_diaria'] == 60000


def test_secuencia_y_desempates_compartidos():
    """Comprueba la ventana global y el desempate de los rankings."""
    cursor = MagicMock()
    cursor.fetchall.return_value = []
    cursor.fetchone.return_value = (0,)
    _obtener_top_canciones_artista(cursor, 1, 5)
    artista = cursor.execute.call_args.args[0]
    _obtener_ranking_canciones_artista(cursor, date(2025, 3, 30),
                                       date(2025, 3, 31), 1, 5)
    periodo = cursor.execute.call_args.args[0]
    _obtener_reproducciones_en_bucle(cursor, 1)
    cancion = cursor.execute.call_args.args[0]
    for consulta in (artista, periodo, cancion):
        assert 'LAG(COALESCE(vi.id_cancion_identidad, r.id_cancion))' in consulta
    assert 'total_rep DESC, total_ms DESC, c.nombre ASC, ra.id_cancion ASC' in artista
    assert 'reproducciones DESC, tiempo_ms DESC, c.nombre ASC, f.id_cancion ASC' in periodo
    assert "s.ts < %s::DATE + INTERVAL '1 day'" in periodo
