"""Se encarga de los test de analisis general"""
from datetime import date
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
from unittest.mock import MagicMock, patch
#--| Utilidades de pruebas
from test.helpers import crear_conexion_mock, cursor_mock
from src.backend.analisis.general import obtener_estadisticas_generales, resumen_para_validar_panel


#----| Test de estadísticas generales con datos poblados y cálculo de bucle
@patch('src.backend.analisis.general.gestionar_conexion')
def test_obtener_estadisticas_generales_con_datos(
        mock_conexion: MagicMock) -> None:
    """Verifica la estructura del diccionario, cálculos y rankings con datos de prueba."""
    mock_conexion.return_value = crear_conexion_mock(
        fetchone_resultados=[
            (10, 4, 2000000, 200000.0, 350000, 60000, 5,
             date(2024, 1, 2), date(2026, 11, 20)),
            (2, ),
            (3, ),
            (21, 'Lunes', 'Noviembre', 6, 4),
        ],
        fetchall_resultados=[
            [(1, 'Cancion A', 5, 900000, 1, 1), (2, 'Cancion B', 3, 600000, 2, 2)],
            [(1, 'Artista X', 7, 1400000), (2, 'Artista Y', 3, 600000)],
            [('android', 7, 5, 2, 4, 1), ('windows', 3, 2, 0, 3, 0)],
        ],
    )

    resultado = obtener_estadisticas_generales(limite_top=2)

    assert set(resultado.keys()) == {
        'rango_disponible', 'totales', 'tiempos_ms', 'tops', 'momentos',
        'patrones', 'actividad'
    }
    assert resultado['rango_disponible'] == {
        'desde': date(2024, 1, 2), 'hasta': date(2026, 11, 20)
    }
    assert resultado['totales'] == {
        'reproducciones': 10,
        'canciones_distintas': 4,
        'artistas_distintos': 2,
        'albumes_distintos': 3,
        'porcentaje_bucle': 60.0
    }
    assert resultado['actividad'] == {'dias_activos': 5, 'media_diaria_ms': 400000.0}
    assert resultado['tiempos_ms']['total'] == 2000000
    assert resultado['tops']['canciones_tiempo'][0] == ('Cancion A', 900000)
    assert resultado['momentos'] == {
        'hora_mas_escuchada': 21,
        'dia_semana_mas_escuchado': 'Lunes',
        'mes_mas_activo': 'Noviembre',
        'finde': 6,
        'entre_semana': 4
    }
    assert resultado['patrones'] == {
        'plataformas': [('android', 7), ('windows', 3)],
        'shuffle': 7,
        'skipped': 2,
        'incognito': 1
    }


#----| Test de tablas vacías evitando división por cero y errores con None
@patch('src.backend.analisis.general.gestionar_conexion')
def test_obtener_estadisticas_generales_vacio(
        mock_conexion: MagicMock) -> None:
    """Comprueba que con base vacía devuelve ceros/None sin fallar por división por cero."""
    mock_conexion.return_value = crear_conexion_mock(
        fetchone_resultados=[
            (0, 0, 0, 0.0, 0, 0),
            (0, ),
            (0, ),
            (None, None, None, 0, 0),
        ],
        fetchall_resultados=[[], [], []],
    )

    resultado = obtener_estadisticas_generales()

    assert resultado['totales']['reproducciones'] == 0
    assert resultado['totales']['porcentaje_bucle'] == 0.0
    assert resultado['momentos']['hora_mas_escuchada'] is None
    assert resultado['momentos']['dia_semana_mas_escuchado'] is None
    assert resultado['momentos']['mes_mas_activo'] is None
    assert resultado['patrones']['plataformas'] == []


@patch('src.backend.analisis.general.gestionar_conexion')
def test_validacion_panel_solo_lee_total_tiempo_y_fechas(mock_conexion):
    """Valida las cuatro cifras del panel con una sola consulta al historial."""
    inicio, fin = date(2025, 1, 1), date(2026, 1, 1)
    mock_conexion.return_value = crear_conexion_mock([(4, 300000, inicio, fin)], [])
    assert resumen_para_validar_panel() == {
        'totales': {'reproducciones': 4}, 'tiempos_ms': {'total': 300000},
        'rango_disponible': {'desde': inicio, 'hasta': fin},
    }
    cursor_mock(mock_conexion.return_value).execute.assert_called_once()
