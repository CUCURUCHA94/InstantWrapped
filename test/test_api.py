"""Se encarga de los test de la API HTTP de InstantWrapped"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Terceros
from datetime import datetime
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
