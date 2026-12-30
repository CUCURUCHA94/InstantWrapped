"""Verifica las proyecciones portátiles y la escritura sin sobrescritura"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
from datetime import date, datetime, timezone
import json
from unittest.mock import MagicMock
from zoneinfo import ZoneInfo

import pytest

from src.backend import portabilidad
from src.backend.analisis.datos_personales import Escucha
from src.backend.analisis.identidad_logros import METAS


def _filas():
    """Incluye nombres y valores que no deben filtrarse al archivo."""
    instante = datetime(2026, 1, 1, 12, 34, tzinfo=timezone.utc)
    return [(instante, date(2026, 1, 1), 123, 60000, 'Canción', 'Artista',
             'Android 192.0.2.1', False),
            (instante, date(2026, 1, 1), 456, 30000, 'https://privado.test',
             'persona@example.org', 'web', None)]


@pytest.mark.parametrize('nivel', portabilidad.NIVELES)
def test_campos_permitidos(nivel) -> None:
    """Los perfiles agregados no incluyen identificadores ni instantes exactos."""
    salida = portabilidad.resumir_portatil(_filas(), nivel, None, None, 'UTC', False, False)
    assert salida['resumen']['reproducciones'] == 2
    assert salida['tops']['canciones'] == [{'nombre': 'Canción', 'reproducciones': 1,
                                           'tiempo_ms': 60000}]
    assert salida['version'] == 2 and 'dias' not in salida
    assert ('meses' in salida) == (nivel != 'basico')
    if nivel != 'basico':
        assert salida['meses'] == [{'mes': '2026-01', 'dias_activos': 1,
                                    'reproducciones': 2, 'tiempo_ms': 90000}]
    assert 'eventos' not in salida and 'plataformas' not in salida
    assert '192.0.2.1' not in str(salida) and 'example.org' not in str(salida)


def test_identidad_sin_contexto_ni_fechas():
    """Calcula el perfil anual, favoritos y colección sobre la misma selección."""
    ficha = {'nombre': 'Pista', 'datos': {}, 'entidades': {}, 'estado': None,
             'artistas_locales': [{'id': 42, 'nombre': 'Artista'}], 'grabacion': None, 'edicion': None}
    eventos = [Escucha(i, datetime(anio, 2, dia, 11, 11, tzinfo=timezone.utc),
                       1, 60000, None, False, None, 'trackdone', None)
               for i, (anio, dia) in enumerate([(2024, 29), *[(2025, d) for d in range(1, 9)]])]
    identidad = portabilidad.identidad_portatil(eventos, {1: ficha}, ZoneInfo('UTC'), {}, {})
    assert identidad['escuchas_validas'] == 9
    primero, ultimo = identidad['perfiles_anuales']
    assert primero['tarjeta']['tiempo_ms'] == 60000
    assert ultimo['tarjeta']['tiempo_ms'] == 480000
    assert ultimo['tarjeta']['artistas'] == {'total': 1, 'top': ['Artista']}
    assert ultimo['personalidades'] and ultimo['parcial']
    logros = identidad['logros']
    assert sum(f['clase'] == 'normal' for f in logros['filas']) == sum(map(len, METAS.values()))
    assert any(f['nombre'] == 'Año intercalado' for f in logros['filas'])
    assert any(f['nombre'] == '7 días seguidos' and f['estado'] == 'conseguido'
               for f in logros['filas'])
    assert logros['obtenidos'] == sum(f['estado'] == 'conseguido' and f['clase'] != 'ultrasecreto'
                                     for f in logros['filas'])
    texto = json.dumps(identidad)
    for dato in ('local:', '2024-02-29', '2025-02', '11:11:00', 'contexto', 'recompensas',
                 'hora_1234', 'instante', 'plataforma'):
        assert dato not in texto


def test_identidad_vacia_y_titulos_sensibles():
    """El resumen vacío sigue mostrando las metas y las tarjetas no filtran nombres."""
    vacia = portabilidad.identidad_portatil([], {}, ZoneInfo('UTC'), {}, {})
    assert not vacia['perfiles_anuales'] and vacia['logros']['obtenidos'] == 0
    assert vacia['logros']['filas']
    ficha = {'nombre': 'https://privado.test', 'datos': {}, 'entidades': {}, 'estado': None,
             'artistas_locales': [{'id': 2, 'nombre': 'persona@example.org'}], 'grabacion': None, 'edicion': None}
    evento = Escucha(1, _filas()[0][0], 1, 60000, None, False, None, None, None)
    salida = portabilidad.identidad_portatil([evento], {1: ficha}, ZoneInfo('UTC'), {}, {})
    assert 'example.org' not in str(salida) and 'privado.test' not in str(salida)


@pytest.mark.parametrize('nivel', portabilidad.NIVELES)
def test_archivo_completo_con_seleccion_local(monkeypatch, tmp_path, nivel):
    """Todas las secciones se calculan sobre la misma selección, sin el panel global."""
    bd = MagicMock()
    cursor = bd.cursor.return_value.__enter__.return_value
    cursor.fetchone.side_effect = [('UTC',), (False,)]
    fila = _filas()[0]
    cursor.__iter__.side_effect = [iter([fila + (9, 60000, 60000, False, 'trackdone')]),
                                   iter([fila])]
    monkeypatch.setattr(portabilidad, 'gestionar_conexion', lambda **_: bd)
    bd.__enter__.return_value = bd
    ficha = {'nombre': fila[4], 'datos': {}, 'entidades': {}, 'estado': None,
             'artistas_locales': [{'id': 42, 'nombre': fila[5]}], 'grabacion': None, 'edicion': None}
    monkeypatch.setattr(portabilidad, 'leer_catalogo', lambda _, ids: {ids[0]: ficha})
    monkeypatch.setattr(portabilidad, 'leer_logros_privados', lambda: pytest.fail('Acceso privado'))
    ruta = tmp_path / 'descarga.json'
    portabilidad.exportar_portatil(nivel, fila[1], fila[1], salida=ruta)
    datos = json.loads(ruta.read_text(encoding='utf-8'))
    assert datos['identidad']['perfiles_anuales'][0]['anio'] == 2026
    assert datos['identidad']['logros']['filas'] and not datos['opciones']['logros_privados']
    assert ('meses' in datos) == (nivel != 'basico')
    assert ('eventos' in datos) == (nivel == 'completo')
    assert 'dias' not in datos
    if nivel == 'completo':
        assert datos['eventos'] == [portabilidad.proyectar_evento(fila, 'UTC', False, False)]
    assert cursor.execute.call_args.args[1] == (fila[1], fila[1], fila[1], fila[1], False)


def test_eventos_solo_campos_explicitos() -> None:
    """Las opciones añaden categorías saneadas y el indicador de incógnito."""
    fila = _filas()[0]
    normal = portabilidad.proyectar_evento(fila, 'UTC', False, False)
    assert set(normal) == {'instante', 'cancion', 'artista', 'ms'}
    ampliado = portabilidad.proyectar_evento(fila, 'UTC', True, True)
    assert ampliado['plataforma'] == 'android' and ampliado['incognito'] is False
    assert '192.0.2.1' not in str(ampliado) and '123' not in str(ampliado)
    resumen = portabilidad.resumir_portatil(_filas(), 'social', None, None, 'UTC', True, True)
    assert resumen['plataformas'][0]['nombre'] == 'android'


@pytest.mark.parametrize('texto', [
    '2001:db8::1', r'C:\\Users\\persona', 'token=abc', 'password: secreto',
    'servidor.local', 'a' * 64, 'https://privado.test', 'persona@example.org',
    'spotify:track:' + 'A' * 22, 'sk-' + 'a' * 20,
])
def test_descarta_datos_sensibles_en_nombres(texto) -> None:
    """Evita exportar contactos, secretos y direcciones dentro de nombres."""
    assert portabilidad._nombre(texto) is None


def test_archivo_nuevo_no_sobrescribe_y_limpia(tmp_path) -> None:
    """Una escritura fallida o un destino existente conserva los originales."""
    destino = tmp_path / 'carta.json'
    with portabilidad._archivo_nuevo(destino) as archivo:
        archivo.write('original')
    with pytest.raises(FileExistsError):
        with portabilidad._archivo_nuevo(destino) as archivo:
            archivo.write('nuevo')
    assert destino.read_text(encoding='utf-8') == 'original'
    with pytest.raises(RuntimeError):
        with portabilidad._archivo_nuevo(tmp_path / 'fallo.json') as archivo:
            archivo.write('parcial')
            raise RuntimeError()
    assert list(tmp_path.iterdir()) == [destino]
