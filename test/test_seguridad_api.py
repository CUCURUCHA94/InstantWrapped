"""Verifica autenticación y permisos de la API con consultas simuladas"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
import hashlib
import json
import os
import subprocess
import sys
from textwrap import dedent
from unittest.mock import MagicMock
#--| Terceros
from fastapi.testclient import TestClient
import pytest
#--| Mis imports
from src.backend import api, seguridad_api

cliente = TestClient(api.app)
TOKEN = 'token-sintetico-para-pruebas'
RESUMEN = hashlib.sha256(TOKEN.encode()).hexdigest()


def test_autenticacion_obligatoria_por_defecto() -> None:
    """La API rechaza el arranque sin clientes fuera del modo de pruebas."""
    programa = dedent('''
        import dotenv
        dotenv.load_dotenv = lambda **kwargs: False
        from config.settings import settings
        assert settings.API_AUTH_REQUERIDA
        try:
            from src.backend import seguridad_api
        except ValueError as error:
            assert 'autenticación' in str(error)
        else:
            raise AssertionError('La API debe exigir clientes')
    ''')
    entorno = os.environ.copy()
    for clave in ('INSTANTWRAPPED_TEST_DIR', 'API_AUTH_REQUERIDA', 'API_CLIENTES_JSON'):
        entorno.pop(clave, None)
    subprocess.run([sys.executable, '-B', '-c', programa], env=entorno,
                   check=True, capture_output=True, text=True)


#----| Configuración de clientes
def test_cargar_clientes() -> None:
    """Acepta permisos conocidos y mantiene el modo anterior sin configuración."""
    configuracion = json.dumps({
        'lector': {'token_sha256': RESUMEN, 'permisos': ['analisis:general']},
    })
    assert not seguridad_api.cargar_clientes('')
    with pytest.raises(ValueError):
        seguridad_api.cargar_clientes('', requerida=True)
    assert seguridad_api.cargar_clientes(configuracion, requerida=True)
    assert seguridad_api.cargar_clientes(configuracion) == {
        RESUMEN: frozenset({'analisis:general'}),
    }


@pytest.mark.parametrize('configuracion', [
    ' ', '{', '{}', '[]',
    json.dumps({'lector': {'token_sha256': 'secreto', 'permisos': ['health']}}),
    json.dumps({'lector': {'token_sha256': RESUMEN, 'permisos': ['admin']}}),
    json.dumps({'lector': {'token_sha256': RESUMEN, 'permisos': []}}),
    json.dumps({'a': {'token_sha256': RESUMEN, 'permisos': ['health']},
                'b': {'token_sha256': RESUMEN, 'permisos': ['health']}}),
])
def test_cargar_clientes_rechaza_configuracion_invalida(configuracion: str) -> None:
    """Una configuración errónea detiene el arranque sin revelar secretos."""
    with pytest.raises(ValueError) as error:
        seguridad_api.cargar_clientes(configuracion)
    assert 'secreto' not in str(error.value)


#----| Cada ruta requiere su permiso antes de consultar
@pytest.mark.parametrize(('ruta', 'permiso', 'consulta'), [
    ('/api/v1/health', 'health', 'verificar_conexion'),
    ('/api/v1/analisis/general', 'analisis:general', 'obtener_estadisticas_generales'),
    ('/api/v1/analisis/temporal', 'analisis:temporal', 'obtener_estadisticas_temporales'),
    ('/api/v1/artistas', 'artistas:listar', 'listar_artistas'),
    ('/api/v1/canciones', 'canciones:listar', 'listar_canciones'),
    ('/api/v1/albumes', 'albumes:listar', 'listar_albumes'),
    ('/api/v1/artistas/1/estadisticas', 'artistas:estadisticas',
     'obtener_estadisticas_artistas'),
    ('/api/v1/canciones/1/estadisticas', 'canciones:estadisticas',
     'obtener_estadisticas_cancion'),
    ('/api/v1/albumes/1/estadisticas', 'albumes:estadisticas',
     'obtener_estadisticas_album'),
])
def test_permisos_por_ruta(monkeypatch: pytest.MonkeyPatch, ruta: str,
                          permiso: str, consulta: str) -> None:
    """Rechaza clientes ausentes o sin permiso y acepta al autorizado."""
    consulta_simulada = MagicMock(return_value=True if permiso == 'health'
                                  else {'resultado': 'ok'})
    monkeypatch.setattr(api, consulta, consulta_simulada)
    monkeypatch.setattr(seguridad_api, 'CLIENTES_API', {RESUMEN: frozenset()})
    ausente = cliente.get(ruta)
    incorrecto = cliente.get(ruta, headers={'Authorization': 'Bearer incorrecto'})
    sin_permiso = cliente.get(ruta, headers={'Authorization': f'Bearer {TOKEN}'})
    assert ausente.status_code == incorrecto.status_code == 401
    assert ausente.headers['www-authenticate'] == 'Bearer'
    assert sin_permiso.status_code == 403
    consulta_simulada.assert_not_called()

    monkeypatch.setattr(seguridad_api, 'CLIENTES_API', {
        RESUMEN: frozenset({permiso}),
    })
    autorizado = cliente.get(ruta, headers={'Authorization': f'Bearer {TOKEN}'})
    assert autorizado.status_code == 200
    consulta_simulada.assert_called_once()


#----| CORS permite enviar el encabezado sin conceder acceso a los datos
def test_cors_no_sustituye_autenticacion(monkeypatch: pytest.MonkeyPatch) -> None:
    """La preconsulta admite Bearer y la petición sin token sigue bloqueada."""
    monkeypatch.setattr(seguridad_api, 'CLIENTES_API', {
        RESUMEN: frozenset({'analisis:general'}),
    })
    origen = 'http://localhost:4321'
    preconsulta = cliente.options('/api/v1/analisis/general', headers={
        'Origin': origen, 'Access-Control-Request-Method': 'GET',
        'Access-Control-Request-Headers': 'authorization',
    })
    respuesta = cliente.get('/api/v1/analisis/general', headers={'Origin': origen})
    assert preconsulta.status_code == 200
    assert respuesta.status_code == 401
    assert respuesta.headers['access-control-allow-origin'] == origen
    otro = cliente.options('/api/v1/analisis/general', headers={
        'Origin': 'https://otro.example',
        'Access-Control-Request-Method': 'GET',
        'Access-Control-Request-Headers': 'authorization',
    })
    assert otro.status_code == 400
    assert 'access-control-allow-origin' not in otro.headers


#----| Identificadores y desplazamientos representables en PostgreSQL
@pytest.mark.parametrize('ruta', [
    '/api/v1/artistas?desplazamiento=9223372036854775808',
    '/api/v1/canciones?desplazamiento=9223372036854775808',
    '/api/v1/albumes?desplazamiento=9223372036854775808',
    '/api/v1/artistas/9223372036854775808/estadisticas',
    '/api/v1/canciones/9223372036854775808/estadisticas',
    '/api/v1/albumes/9223372036854775808/estadisticas',
    '/api/v1/analisis/temporal?id_artista=9223372036854775808',
    '/api/v1/analisis/temporal?id_cancion=9223372036854775808',
    '/api/v1/analisis/temporal?id_album=9223372036854775808',
])
def test_rechaza_enteros_fuera_de_bigint(monkeypatch: pytest.MonkeyPatch,
                                         ruta: str) -> None:
    """Rechaza valores imposibles antes de ejecutar consultas."""
    consulta = MagicMock()
    for nombre in ('listar_artistas', 'listar_canciones',
                   'listar_albumes',
                   'obtener_estadisticas_artistas', 'obtener_estadisticas_cancion',
                   'obtener_estadisticas_album',
                   'obtener_estadisticas_temporales'):
        monkeypatch.setattr(api, nombre, consulta)
    assert cliente.get(ruta).status_code == 422
    consulta.assert_not_called()


#----| Comprueba el arranque con autenticación activa
def test_documentacion_desactivada_en_modo_privado() -> None:
    """El esquema no se publica al arrancar con clientes configurados."""
    programa = dedent('''
        import hashlib, json
        from config.settings import settings
        from fastapi.testclient import TestClient
        settings.API_DOCUMENTACION_LOCAL = True
        token = 'token-sintetico'
        settings.API_CLIENTES_JSON = json.dumps({
            'salud': {
                'token_sha256': hashlib.sha256(token.encode()).hexdigest(),
                'permisos': ['health'],
            },
        })
        from src.backend import api
        api.verificar_conexion = lambda: True
        cliente = TestClient(api.app)
        for ruta in ('/docs', '/redoc', '/openapi.json'):
            assert cliente.get(ruta).status_code == 404
        assert cliente.get('/api/v1/health').status_code == 401
        assert cliente.get('/api/v1/health', headers={
            'Authorization': 'Bearer ' + token,
        }).status_code == 200
    ''')
    subprocess.run([sys.executable, '-B', '-c', programa],
                   check=True, capture_output=True, text=True)


def test_documentacion_solo_por_activacion_local() -> None:
    """La documentación está cerrada por defecto y exige activación de desarrollo."""
    assert cliente.get('/docs').status_code == 404
    programa = dedent('''
        from config.settings import settings
        settings.API_DOCUMENTACION_LOCAL = True
        settings.ENVIRONMENT = 'development'
        from src.backend import api
        from fastapi.testclient import TestClient
        respuesta = TestClient(api.app).get('/openapi.json')
        assert respuesta.status_code == 200
        esquema = respuesta.json()
        assert 'ResumenGeneral' in esquema['components']['schemas']
        assert '200' in esquema['paths']['/api/v1/analisis/general']['get']['responses']
    ''')
    subprocess.run([sys.executable, '-B', '-c', programa],
                   check=True, capture_output=True, text=True)
