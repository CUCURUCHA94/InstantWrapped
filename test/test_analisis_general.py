"""Se encarga de los test de analisis general"""
from datetime import date
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
from unittest.mock import MagicMock, patch
from src.backend.analisis.general import obtener_estadisticas_generales


#----| Auxiliar para construir un cursor mockeado con secuencia de fetchone/fetchall
def _crear_conexion_mock(fetchone_resultados: list[object],
                         fetchall_resultados: list[object]) -> MagicMock:
    """Crea un mock de gestionar_conexion con respuestas predefinidas.

    Args:
        fetchone_resultados (list[object]): Valores que devolverá cursor.fetchone() en orden.
        fetchall_resultados (list[object]): Valores que devolverá cursor.fetchall() en orden.
    Returns:
        MagicMock: Context manager simulando gestionar_conexion().
    """
    mock_cursor = MagicMock()
    mock_cursor.fetchone.side_effect = fetchone_resultados
    mock_cursor.fetchall.side_effect = fetchall_resultados

    mock_conn = MagicMock()
    mock_conn.cursor.return_value.__enter__.return_value = mock_cursor

    mock_ctx = MagicMock()
    mock_ctx.__enter__.return_value = mock_conn
    return mock_ctx


#----| Test de estadísticas generales con datos poblados y cálculo de bucle
@patch('src.backend.analisis.general.gestionar_conexion')
def test_obtener_estadisticas_generales_con_datos(
        mock_conexion: MagicMock) -> None:
    """Verifica la estructura del diccionario, cálculos y rankings con datos de prueba."""
    mock_conexion.return_value = _crear_conexion_mock(
        fetchone_resultados=[
            (10, 4, 2000000, 200000.0, 350000, 60000, 5,
             date(2024, 1, 2), date(2026, 11, 20)),
            (2, ),
            (3, ),
            (21, ),
            ('Lunes', ),
            ('Noviembre', ),
            (6, 4),
            (7, 2, 1),
        ],
        fetchall_resultados=[
            [('Cancion A', 900000), ('Cancion B', 600000)],
            [('Cancion A', 5), ('Cancion B', 3)],
            [('Artista X', 1400000), ('Artista Y', 600000)],
            [('android', 7), ('windows', 3)],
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
    mock_conexion.return_value = _crear_conexion_mock(
        fetchone_resultados=[
            (0, 0, 0, 0.0, 0, 0),
            (0, ),
            (0, ),
            None,
            None,
            None,
            (0, 0),
            (0, 0, 0),
        ],
        fetchall_resultados=[
            [],
            [],
            [],
            [],
        ],
    )

    resultado = obtener_estadisticas_generales()

    assert resultado['totales']['reproducciones'] == 0
    assert resultado['totales']['porcentaje_bucle'] == 0.0
    assert resultado['momentos']['hora_mas_escuchada'] is None
    assert resultado['momentos']['dia_semana_mas_escuchado'] is None
    assert resultado['momentos']['mes_mas_activo'] is None
    assert resultado['patrones']['plataformas'] == []
