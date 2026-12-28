"""Se encarga de los test de analisis temporal"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from datetime import date
from unittest.mock import MagicMock, patch
#--| Utilidades de pruebas
from test.helpers import crear_conexion_mock, cursor_mock
#--| Mis imports
from src.backend.analisis.albumes import rankings_albumes
from src.backend.analisis.metricas import FILTRO_ARTISTA_SQL
from src.backend.analisis.temporal import obtener_estadisticas_temporales


def test_album_favorito_fuera_del_limite_por_tiempo_nulo():
    """En un empate PostgreSQL antepone SUM nula en los tops, pero el resumen usa cero."""
    cursor = MagicMock()
    dia = date(2025, 1, 1)
    cursor.fetchall.return_value = [('Sin tiempo', 2, 0, 1, 1, 2), ('Con tiempo', 2, 10, 2, 2, 1)]
    tops, favorito = rankings_albumes(cursor, (dia, dia), FILTRO_ARTISTA_SQL, (4,), 1, artista=True)
    assert tops == {'reproducciones': [('Sin tiempo', 2)], 'tiempo_ms': [('Sin tiempo', 0)]}
    assert favorito == ('Con tiempo', 2, 10)
    cursor.execute.assert_called_once()
    consulta, parametros = cursor.execute.call_args.args
    assert parametros == (dia, dia, 4, 1, 1)
    assert 'ac.id_artista = %s' in consulta and 'ps_album.aplicada IS TRUE' in consulta
    assert 'rep DESC, ms DESC, nombre, id_album' in consulta
    assert 'rep DESC, COALESCE(ms, 0) DESC, nombre, id_album' in consulta
    cursor.fetchall.return_value = []
    assert rankings_albumes(cursor, (dia, dia), FILTRO_ARTISTA_SQL, (4,), 1, artista=True) == (
        {'reproducciones': [], 'tiempo_ms': []}, (None, 0, 0))


#----| Devuelve series, rankings y mapa de calor dentro del rango
@patch('src.backend.analisis.temporal.gestionar_conexion')
def test_obtener_estadisticas_temporales_con_datos(
        mock_conexion: MagicMock) -> None:
    """Comprueba que el resultado temporal incluye todos los graficos."""
    mock_conexion.return_value = crear_conexion_mock(
        fetchone_resultados=[
            (date(2025, 1, 1), date(2025, 2, 28)),
            (20, 8, 2, 3, 900000, 45000, 120000, 1000, 7),
            (19, 'lunes', 'enero', 12, 8),
            (50, 2500000),
            (8, 8, 0),
            (10, 10, 5, 5),
        ],
        fetchall_resultados=[
            [('2025-01', 10, 450000), ('2025-02', 10, 450000)],
            [(1, 'Cancion A', 12, 600000, 3, 1, 1, 1),
             (2, 'Cancion B', 8, 300000, 2, 0, 2, 2)],
            [(4, 'Artista A', 20, 900000, 1, 1)],
            [('Album A', 8, 500000, 1, 2, 1), ('Album B', 5, 600000, 2, 1, 2)],
            [(1, 10, 5), (2, 11, 3)],
            [('móvil', 12, 9, 2, 10, 0), ('web', 8, 6, 0, 6, 1)],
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
    assert resultado['tops']['canciones_reproducciones'] == [('Cancion A', 12), ('Cancion B', 8)]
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
        'bucles': 3,
        'saltos': 1,
        'dominacion_porcentaje': 60.0,
    }
    assert resultado['artista']['tops']['album_mas_escuchado'] == {
        'nombre': 'Album A', 'reproducciones': 8, 'tiempo_ms': 500000}
    assert resultado['tops']['albumes_reproducciones'] == [('Album A', 8), ('Album B', 5)]
    assert resultado['tops']['albumes_tiempo_ms'] == [('Album B', 600000), ('Album A', 500000)]
    assert resultado['artista']['tops']['ranking_canciones'][1] == (
        'Cancion B', 8, 300000, 2, 0)
    assert resultado['artista']['patrones'] == {
        'saltos_totales': 2,
        'tasa_saltos': 10.0,
        'finalizaciones_totales': 16,
        'tasa_finalizacion': 80.0,
        'incognito_totales': 1,
    }
    assert resultado['artista']['cobertura_catalogo']['porcentaje_cobertura_total'] == 50.0
    cursor = cursor_mock(mock_conexion.return_value)
    assert cursor.execute.call_args_list[5].args[1] == (
        date(2025, 1, 1), date(2025, 2, 28), 4, 3, 3)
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
            (2, 2, 0, 0, 120000, 60000, 60000, 60000, 2),
            (10, 'miércoles', 'enero', 0, 2),
        ],
        fetchall_resultados=[
            [('2025-01-01', 1, 60000), ('2025-01-02', 1, 60000)],
            [], [], [], [], [],
        ],
    )
    mock_conexion.return_value = conexion_mock

    obtener_estadisticas_temporales(
        desde=date(2025, 1, 1),
        hasta=date(2025, 1, 2),
        granularidad='dia',
    )

    cursor = cursor_mock(conexion_mock)
    parametros_serie = cursor.execute.call_args_list[2].args[1]
    assert parametros_serie[0] == 'day'
    assert parametros_serie[2] == 'day'


@patch('src.backend.analisis.temporal.gestionar_conexion')
def test_obtener_estadisticas_temporales_filtra_cancion_y_devuelve_su_resumen(
        mock_conexion: MagicMock) -> None:
    """Aplica el filtro de canción a las tendencias y métricas del intervalo."""
    desde = date(2025, 1, 1)
    hasta = date(2025, 1, 31)
    conexion_mock = crear_conexion_mock(
        fetchone_resultados=[
            (desde, hasta),
            (2, 1, 1, 0, 120000, 60000, 60000, 60000, 1, desde, hasta),
            (10, 'lunes', 'enero', 0, 2),
            (2025, 1, 'enero', 2, 120000),
            (1,),
            (1,),
        ],
        fetchall_resultados=[
            [('2025-01', 2, 120000)],
            [(12, 'Cancion A', 2, 120000, 1, 1)],
            [(4, 'Artista A', 2, 120000, 1, 1)],
            [(1, 10, 2)],
            [('web', 2, 0, 1, 1, 0)],
        ],
    )
    mock_conexion.return_value = conexion_mock

    resultado = obtener_estadisticas_temporales(
        desde=desde,
        hasta=hasta,
        id_cancion=12,
    )

    assert resultado['artista'] is None
    assert resultado['cancion_periodo']['totales'] == {
        'reproducciones': 2,
        'dias_distintos': 1,
        'media_diaria_reproducciones': 2.0,
        'racha_maxima_dias': 1,
        'veces_en_bucle': 1,
        'primera_escucha': desde,
        'ultima_escucha': hasta,
    }
    assert resultado['patrones']['plataformas'] == [('web', 2)]
    tops = resultado['tops']
    assert tops['albumes_reproducciones'] == tops['albumes_tiempo_ms'] == []
    assert resultado['cancion_periodo']['tiempos_ms']['total'] == resultado['tiempos_ms']['total']
    assert resultado['cancion_periodo']['patrones']['tasa_saltos'] == 50.0
    cursor = cursor_mock(conexion_mock)
    assert all(
        12 in llamada.args[1]
        for llamada in cursor.execute.call_args_list
        if len(llamada.args) > 1
    )
    assert resultado['serie_temporal'][0]['reproducciones'] == 2
