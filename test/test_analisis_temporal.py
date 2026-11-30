"""Se encarga de los test de analisis temporal"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from datetime import date
from unittest.mock import MagicMock, patch
#--| Mis imports
from test.helpers import crear_conexion_mock
from src.backend.analisis.temporal import obtener_estadisticas_temporales


#----| Devuelve series, rankings y mapa de calor dentro del rango
@patch('src.backend.analisis.temporal.gestionar_conexion')
def test_obtener_estadisticas_temporales_con_datos(
        mock_conexion: MagicMock) -> None:
    """Comprueba que el resultado temporal incluye todos los graficos."""
    mock_conexion.return_value = crear_conexion_mock(
        fetchone_resultados=[
            (date(2025, 1, 1), date(2025, 2, 28)),
            (20, 8, 2, 3, 900000, 45000, 120000, 1000),
            (19,),
            ('lunes',),
            ('enero',),
            (12, 8),
            (15, 2, 1, 16),
            (50, 2500000),
            ('Album A', 8, 500000),
            (10, 10, 5, 5),
        ],
        fetchall_resultados=[
            [('2025-01', 10, 450000), ('2025-02', 10, 450000)],
            [('Cancion A', 12)],
            [('Cancion A', 600000)],
            [('Artista A', 20)],
            [('Artista A', 900000)],
            [(1, 10, 5), (2, 11, 3)],
            [('móvil', 12), ('web', 8)],
            [('Cancion A', 12, 600000), ('Cancion B', 8, 300000)],
        ],
    )

    resultado = obtener_estadisticas_temporales(
        desde=date(2025, 1, 1),
        hasta=date(2025, 2, 28),
        granularidad='mes',
        id_artista=4,
        limite_top=3,
    )

    assert resultado['rango']['desde'] == date(2025, 1, 1)
    assert resultado['rango']['granularidad'] == 'mes'
    assert resultado['totales'] == {
        'reproducciones': 20,
        'canciones_distintas': 8,
        'artistas_distintos': 2,
        'albumes_distintos': 3,
        'porcentaje_bucle': 60.0,
    }
    assert resultado['tiempos_ms'] == {
        'total': 900000,
        'promedio': 45000,
        'maximo': 120000,
        'minimo': 1000,
    }
    assert resultado['serie_temporal'][0] == {
        'periodo': '2025-01',
        'reproducciones': 10,
        'tiempo_ms': 450000,
    }
    assert resultado['tops']['canciones_reproducciones'] == [('Cancion A', 12)]
    assert resultado['momentos'] == {
        'hora_mas_escuchada': 19,
        'dia_semana_mas_escuchado': 'lunes',
        'mes_mas_activo': 'enero',
        'finde': 12,
        'entre_semana': 8,
    }
    assert resultado['patrones'] == {
        'plataformas': [('móvil', 12), ('web', 8)],
        'shuffle': 15,
        'skipped': 2,
        'incognito': 1,
        'finalizadas': 16,
    }
    assert resultado['artista']['totales'] == {
        'ratio_repeticion': 2.5,
        'porcentaje_escucha_reproducciones': 40.0,
        'porcentaje_escucha_tiempo': 36.0,
        'canciones_principales': 8,
        'colaboraciones': 0,
    }
    assert resultado['artista']['tops']['cancion_mas_escuchada'] == {
        'nombre': 'Cancion A',
        'reproducciones': 12,
        'tiempo_ms': 600000,
        'dominacion_porcentaje': 60.0,
    }
    assert resultado['artista']['tops']['album_mas_escuchado']['nombre'] == 'Album A'
    assert resultado['artista']['tops']['ranking_canciones'][1] == (
        'Cancion B', 8, 300000)
    assert resultado['artista']['patrones'] == {
        'saltos_totales': 2,
        'tasa_saltos': 10.0,
        'finalizaciones_totales': 16,
        'tasa_finalizacion': 80.0,
        'incognito_totales': 1,
    }
    assert resultado['artista']['cobertura_catalogo']['porcentaje_cobertura_total'] == 50.0
    cursor = mock_conexion.return_value.__enter__.return_value.cursor.return_value
    cursor = cursor.__enter__.return_value
    assert cursor.execute.call_args_list[5].args[1] == (
        date(2025, 1, 1), date(2025, 2, 28), 4, 4, 3)
    assert resultado['mapa_calor'][0] == {
        'dia_semana': 1,
        'hora': 10,
        'total': 5,
    }


#----| Representa una base sin reproducciones sin ejecutar rankings
@patch('src.backend.analisis.temporal.gestionar_conexion')
def test_obtener_estadisticas_temporales_sin_datos(
        mock_conexion: MagicMock) -> None:
    """Devuelve colecciones vacias cuando no existe rango disponible."""
    mock_conexion.return_value = crear_conexion_mock(
        fetchone_resultados=[(None, None)],
        fetchall_resultados=[],
    )

    resultado = obtener_estadisticas_temporales()

    assert resultado['rango_disponible'] == {'desde': None, 'hasta': None}
    assert resultado['totales']['reproducciones'] == 0
    assert resultado['totales']['porcentaje_bucle'] == 0.0
    assert resultado['tiempos_ms']['total'] == 0
    assert resultado['tiempos_ms']['promedio'] == 0.0
    assert resultado['serie_temporal'] == []
    assert resultado['mapa_calor'] == []


#----| Comprueba el campo SQL correcto para una serie diaria
@patch('src.backend.analisis.temporal.gestionar_conexion')
def test_obtener_estadisticas_diarias_usa_date_trunc_day(
        mock_conexion: MagicMock) -> None:
    """Convierte la granularidad de interfaz al campo reconocido por PostgreSQL."""
    conexion_mock = crear_conexion_mock(
        fetchone_resultados=[
            (date(2025, 1, 1), date(2025, 1, 2)),
            (2, 2, 0, 0, 120000, 60000, 60000, 60000),
            (10,),
            ('miércoles',),
            ('enero',),
            (0, 2),
            (0, 0, 0, 0),
        ],
        fetchall_resultados=[
            [('2025-01-01', 1, 60000), ('2025-01-02', 1, 60000)],
            [],
            [],
            [],
            [],
            [],
            [],
        ],
    )
    mock_conexion.return_value = conexion_mock

    obtener_estadisticas_temporales(
        desde=date(2025, 1, 1),
        hasta=date(2025, 1, 2),
        granularidad='dia',
    )

    cursor = conexion_mock.__enter__.return_value.cursor.return_value.__enter__.return_value
    parametros_serie = cursor.execute.call_args_list[2].args[1]
    assert parametros_serie[0] == 'day'
    assert parametros_serie[2] == 'day'
