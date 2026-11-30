"""Se encarga de los test de la API HTTP de InstantWrapped"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Terceros
from datetime import date, datetime
from unittest.mock import MagicMock, patch
import psycopg2
from fastapi.testclient import TestClient
#--| Mis imports
from src.backend.api import app

cliente = TestClient(app)


#----| Devuelve el resumen global existente con una peticion GET
@patch('src.backend.api.obtener_estadisticas_generales')
def test_api_analisis_general(mock_estadisticas: MagicMock) -> None:
    """Reutiliza la funcion general y respeta el limite solicitado."""
    mock_estadisticas.return_value = {'totales': {'reproducciones': 12}}

    respuesta = cliente.get('/api/v1/analisis/general?limite_top=8')

    assert respuesta.status_code == 200
    assert respuesta.json() == {'totales': {'reproducciones': 12}}
    mock_estadisticas.assert_called_once_with(limite_top=8)


#----| Comprueba el origen de desarrollo permitido por CORS
def test_api_cors_local() -> None:
    """Permite peticiones web desde el servidor local de Astro."""
    respuesta = cliente.options(
        '/api/v1/analisis/general',
        headers={
            'Origin': 'http://localhost:4321',
            'Access-Control-Request-Method': 'GET',
        },
    )

    assert respuesta.status_code == 200
    assert respuesta.headers['access-control-allow-origin'] == 'http://localhost:4321'


#----| Rechaza limites fuera del rango que soporta la API
def test_api_rechaza_limite_top_invalido() -> None:
    """No ejecuta analisis con limites arbitrarios."""
    respuesta = cliente.get('/api/v1/analisis/general?limite_top=100')

    assert respuesta.status_code == 422


#----| Rechaza identificadores de cancion no validos
def test_api_rechaza_id_cancion_invalido() -> None:
    """No consulta la base de datos con un ID menor que uno."""
    respuesta = cliente.get('/api/v1/canciones/0/estadisticas')

    assert respuesta.status_code == 422


#----| Usa el analisis temporal con el intervalo y artista indicados
@patch('src.backend.api.obtener_estadisticas_temporales')
def test_api_analisis_temporal(mock_estadisticas: MagicMock) -> None:
    """Expone el filtro de fechas y artista como parametros validados."""
    mock_estadisticas.return_value = {
        'rango': {'desde': date(2025, 1, 1), 'hasta': date(2025, 3, 31)},
        'serie_temporal': [],
    }

    respuesta = cliente.get(
        '/api/v1/analisis/temporal'
        '?desde=2025-01-01&hasta=2025-03-31&granularidad=mes&id_artista=7'
    )

    assert respuesta.status_code == 200
    assert respuesta.json()['rango']['desde'] == '2025-01-01'
    mock_estadisticas.assert_called_once_with(
        desde=date(2025, 1, 1),
        hasta=date(2025, 3, 31),
        granularidad='mes',
        id_artista=7,
        id_cancion=None,
        limite_top=10,
    )


@patch('src.backend.api.obtener_estadisticas_temporales')
def test_api_analisis_temporal_filtra_por_cancion(
        mock_estadisticas: MagicMock) -> None:
    """Permite filtrar el análisis temporal por una canción."""
    mock_estadisticas.return_value = {'cancion_periodo': {}}

    respuesta = cliente.get(
        '/api/v1/analisis/temporal'
        '?desde=2025-01-01&hasta=2025-01-31&id_cancion=8'
    )

    assert respuesta.status_code == 200
    mock_estadisticas.assert_called_once_with(
        desde=date(2025, 1, 1),
        hasta=date(2025, 1, 31),
        granularidad='mes',
        id_artista=None,
        id_cancion=8,
        limite_top=10,
    )


@patch('src.backend.api.obtener_estadisticas_temporales')
def test_api_rechaza_filtros_de_artista_y_cancion_simultaneos(
        mock_estadisticas: MagicMock) -> None:
    """No mezcla los filtros de artista y canción en un mismo análisis."""
    respuesta = cliente.get(
        '/api/v1/analisis/temporal?id_artista=7&id_cancion=8'
    )

    assert respuesta.status_code == 422
    mock_estadisticas.assert_not_called()


@patch('src.backend.api.obtener_estadisticas_temporales')
def test_api_rechaza_id_cancion_temporal_invalido(
        mock_estadisticas: MagicMock) -> None:
    """Valida que el filtro de canción sea un identificador positivo."""
    respuesta = cliente.get('/api/v1/analisis/temporal?id_cancion=0')

    assert respuesta.status_code == 422
    mock_estadisticas.assert_not_called()


#----| Rechaza intervalos invertidos o demasiado extensos para agrupar por dia
@patch('src.backend.api.obtener_estadisticas_temporales')
def test_api_rechaza_intervalo_diario_extenso(
        mock_estadisticas: MagicMock) -> None:
    """Limita a un ano las series diarias y no consulta la base de datos."""
    respuesta = cliente.get(
        '/api/v1/analisis/temporal'
        '?desde=2024-01-01&hasta=2025-01-02&granularidad=dia'
    )

    assert respuesta.status_code == 422
    mock_estadisticas.assert_not_called()


@patch('src.backend.api.obtener_estadisticas_temporales')
def test_api_rechaza_intervalo_mensual_extenso(
        mock_estadisticas: MagicMock) -> None:
    """Limita a veinte anos las series mensuales."""
    respuesta = cliente.get(
        '/api/v1/analisis/temporal'
        '?desde=1900-01-01&hasta=2025-01-01&granularidad=mes'
    )

    assert respuesta.status_code == 422
    mock_estadisticas.assert_not_called()


def test_api_rechaza_fechas_invertidas() -> None:
    """Valida que la fecha inicial no supere la fecha final."""
    respuesta = cliente.get(
        '/api/v1/analisis/temporal?desde=2025-02-01&hasta=2025-01-01'
    )

    assert respuesta.status_code == 422


#----| Serializa las fechas devueltas por el analisis de cancion
@patch('src.backend.api.obtener_estadisticas_cancion')
def test_api_serializa_estadisticas_cancion(mock_estadisticas: MagicMock) -> None:
    """Las fechas existentes se representan como ISO-8601 en JSON."""
    mock_estadisticas.return_value = {
        'totales': {'primera_escucha': datetime(2026, 1, 2, 10, 30)}
    }

    respuesta = cliente.get('/api/v1/canciones/3/estadisticas')

    assert respuesta.status_code == 200
    assert respuesta.json()['totales']['primera_escucha'] == '2026-01-02T10:30:00'


#----| Informa cuando un artista solicitado no existe
@patch('src.backend.api.obtener_estadisticas_artistas')
def test_api_artista_no_encontrado(mock_estadisticas: MagicMock) -> None:
    """Traduce el resultado vacio del analisis a un 404."""
    mock_estadisticas.return_value = {}

    respuesta = cliente.get('/api/v1/artistas/99/estadisticas')

    assert respuesta.status_code == 404


#----| No filtra errores de base de datos al cliente web
@patch('src.backend.api.obtener_estadisticas_generales')
def test_api_base_datos_no_disponible(mock_estadisticas: MagicMock) -> None:
    """Devuelve un error controlado si PostgreSQL no esta disponible."""
    mock_estadisticas.side_effect = psycopg2.OperationalError('credencial secreta')

    respuesta = cliente.get('/api/v1/analisis/general')

    assert respuesta.status_code == 503
    assert 'credencial secreta' not in respuesta.text
