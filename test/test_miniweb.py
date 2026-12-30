"""Pruebas del montaje estático y de la ruta de lectura usada por la miniweb."""
import pytest
from fastapi.testclient import TestClient
from starlette.routing import Mount

from src.backend import api


cliente = TestClient(api.app)


def test_miniweb_monta_archivos_estaticos(monkeypatch, tmp_path):
    """FastAPI entrega HTML estático bajo la ruta local esperada."""
    index = tmp_path / 'index.html'
    index.write_text('<!doctype html><title>InstantWrapped</title>', encoding='utf-8')
    montaje = next(
        ruta for ruta in api.app.routes
        if isinstance(ruta, Mount) and ruta.path == '/miniweb'
    )
    monkeypatch.setattr(montaje.app, 'directory', str(tmp_path))
    monkeypatch.setattr(montaje.app, 'all_directories', [str(tmp_path)])
    respuesta = cliente.get('/miniweb/')
    assert respuesta.status_code == 200
    assert 'text/html' in respuesta.headers['content-type']
    assert 'InstantWrapped' in respuesta.text


def test_modo_local_incluye_panel_y_estado_de_panel_ausente(monkeypatch):
    """El opt-in local permite cargar el panel y conserva los estados seguros."""
    monkeypatch.setattr(api.settings, 'IW_MINIWEB_LOCAL', True)
    monkeypatch.setattr(api.settings, 'IW_PANEL_WEB', True)
    monkeypatch.setattr(api, 'CLIENTES_API', {})
    monkeypatch.setattr(api, '_consultar_bd', lambda consulta, contar=True: consulta())
    monkeypatch.setattr(api, 'obtener_estadisticas_generales', lambda **_: {
        'totales': {'reproducciones': 12},
        'tiempos_ms': {'total': 300000},
    })
    monkeypatch.setattr(api, 'respuesta_panel', lambda _: {'panel': {'version': 1}})
    assert api.analisis_general(5)['panel'] == {'version': 1}

    estado = {'estado': 'ausente', 'motivo': 'No existe un informe preparado.'}
    monkeypatch.setattr(api, 'respuesta_panel', lambda _: {'panel_estado': estado})
    assert api.analisis_general(5)['panel_estado'] == estado


ORIGEN = 'http://127.0.0.1:8001'
CABECERAS = {'Origin': ORIGEN, 'X-InstantWrapped': 'miniweb', 'Sec-Fetch-Site': 'same-origin'}


@pytest.fixture
def local(monkeypatch):
    monkeypatch.setattr(api.settings, 'IW_MINIWEB_LOCAL', True)
    monkeypatch.setattr(api, 'CLIENTES_API', {})
    monkeypatch.setattr(api, '_consultar_bd', lambda consulta: consulta())
    return TestClient(api.app, base_url=ORIGEN)


def test_descarga_local_privada(local, monkeypatch):
    destinos = []

    def exportar(nivel, *, salida, incluir_plataformas, incluir_logros_privados):
        assert nivel == 'social' and incluir_plataformas and incluir_logros_privados
        destinos.append(salida)
        salida.write_text('{"version":2}', encoding='utf-8')

    monkeypatch.setattr(api, 'exportar_portatil', exportar)
    respuesta = local.post('/miniweb/exportar?nivel=social&plataformas=true&privados=true',
                           headers=CABECERAS)
    assert respuesta.status_code == 200 and respuesta.json() == {'version': 2}
    assert 'instantwrapped-social.json' in respuesta.headers['content-disposition']
    assert 'no-store' in respuesta.headers['cache-control']
    assert not destinos[0].parent.exists()


def test_descarga_restringida(local, monkeypatch):
    monkeypatch.setattr(api, 'exportar_portatil', lambda *_a, **_kw: pytest.fail('Acceso indebido'))
    ruta = '/miniweb/exportar?nivel=basico'
    for cabeceras in ({'Origin': ORIGEN}, {**CABECERAS, 'Origin': 'https://otro.test'},
                      {**CABECERAS, 'Sec-Fetch-Site': 'cross-site'}):
        assert local.post(ruta, headers=cabeceras).status_code == 403
    for extra in ('incognito=true', 'salida=otro.json', 'nivel=completo'):
        assert local.post(ruta + '&' + extra, headers=CABECERAS).status_code == 422
    assert local.post('/miniweb/exportar?nivel=otro', headers=CABECERAS).status_code == 422
    monkeypatch.setattr(api.settings, 'IW_MINIWEB_LOCAL', False)
    assert local.post(ruta, headers=CABECERAS).status_code == 404


def test_error_exportacion_limpia_temporales(local, monkeypatch):
    destinos = []

    def fallo(_nivel, *, salida, **_opciones):
        destinos.append(salida)
        salida.write_text('parcial', encoding='utf-8')
        raise ValueError('detalle interno')

    monkeypatch.setattr(api, 'exportar_portatil', fallo)
    respuesta = local.post('/miniweb/exportar?nivel=basico', headers=CABECERAS)
    assert respuesta.status_code == 409 and 'detalle interno' not in respuesta.text
    assert not destinos[0].parent.exists()
