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


ZONA = ZoneInfo('UTC')


def _identidad(eventos, fichas):
    descripciones = portabilidad.describir_canciones(fichas)
    informe = portabilidad.resumir_portatil(eventos, descripciones, ZONA)
    return portabilidad.identidad_portatil(eventos, fichas, descripciones, ZONA, {}, informe)


def test_periodos_y_creditos_sin_identificadores():
    """Una canción con varios créditos y un álbum se cuenta una vez por entidad."""
    tema = {'cancion': {'nombre': 'Pista', 'id': 'local:1'},
            'artistas': [{'nombre': 'A', 'id': 42}, {'nombre': 'B', 'id': 45}],
            'album': {'nombre': 'Disco', 'id': 'spotify:album:123'}}
    fechas = [(2025, 12, 31, 22), (2025, 12, 31, 23), (2026, 3, 31, 22), (2026, 4, 2, 22)]
    historia = [Escucha(i, datetime(*fecha, tzinfo=timezone.utc), 1, 60000,
                        'Android 192.0.2.1', False, None, None, None)
                for i, fecha in enumerate(fechas)]
    salida = portabilidad.resumir_portatil(historia, {1: tema}, ZoneInfo('Europe/Madrid'))
    assert salida['catalogo']['albumes'] == [{'nombre': 'Disco'}]
    assert salida['catalogo']['canciones'] == [{'nombre': 'Pista', 'artista': 'A, B'}]
    assert [t['periodo'] for t in salida['trimestres']] == ['2025-T4', '2026-T1', '2026-T2']
    assert salida['trimestres'][-1]['albumes'] == [[0, 2, 120000]]
    assert salida['trimestres'][-1]['artistas'] == [[0, 2, 120000], [1, 2, 120000]]
    assert salida['meses'][-1] == {'mes': '2026-04', 'dias_activos': 2,
                                    'reproducciones': 2, 'tiempo_ms': 120000}
    assert salida['picos']['hora'] == {'indice': 0, 'reproducciones': 3}
    assert salida['plataformas'][0]['nombre'] == 'android'
    for dato in ('local:', 'spotify:', '192.0.2.1', '2025-12-31', 'instante', 'eventos'):
        assert dato not in json.dumps(salida)


def test_identidad_sin_contexto_ni_fechas():
    """Calcula el perfil anual, favoritos y colección sobre la misma selección."""
    ficha = {'nombre': 'Pista', 'datos': {}, 'entidades': {}, 'estado': None,
             'artistas_locales': [{'id': 42, 'nombre': 'Artista'}], 'grabacion': None, 'edicion': None}
    eventos = [Escucha(i, datetime(anio, 2, dia, 11, 11, tzinfo=timezone.utc),
                       1, 60000, None, False, None, 'trackdone', None)
               for i, (anio, dia) in enumerate([(2024, 29), *[(2025, d) for d in range(1, 9)]])]
    identidad = _identidad(eventos, {1: ficha})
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
    vacia = _identidad([], {})
    assert not vacia['perfiles_anuales'] and vacia['logros']['obtenidos'] == 0
    assert vacia['logros']['filas']
    ficha = {'nombre': 'https://privado.test', 'datos': {}, 'entidades': {}, 'estado': None,
             'artistas_locales': [{'id': 2, 'nombre': 'persona@example.org'}], 'grabacion': None, 'edicion': None}
    evento = Escucha(1, datetime(2026, 1, 1, tzinfo=timezone.utc), 1, 60000, None, False, None, None, None)
    salida = _identidad([evento], {1: ficha})
    assert 'example.org' not in str(salida) and 'privado.test' not in str(salida)


def test_archivo_completo_con_seleccion_local(monkeypatch, tmp_path):
    """La descarga se calcula sobre la misma selección, sin el panel global."""
    bd = MagicMock()
    cursor = bd.cursor.return_value.__enter__.return_value
    cursor.fetchone.side_effect = [('UTC',), (False,)]
    instante = datetime(2026, 1, 1, 12, 34, tzinfo=timezone.utc)
    cursor.__iter__.return_value = [(instante, 123, 60000, 'linux', 9, 60000, 60000, False, 'trackdone')]
    monkeypatch.setattr(portabilidad, 'gestionar_conexion', lambda **_: bd)
    bd.__enter__.return_value = bd
    ficha = {'nombre': 'Pista', 'datos': {}, 'entidades': {}, 'estado': None,
             'artistas_locales': [{'id': 42, 'nombre': 'Artista'}], 'grabacion': None, 'edicion': None}
    monkeypatch.setattr(portabilidad, 'leer_catalogo', lambda _, ids: {ids[0]: ficha})
    ruta = tmp_path / 'descarga.json'
    dia = instante.date()
    portabilidad.exportar_portatil(desde=dia, hasta=dia, salida=ruta)
    datos = json.loads(ruta.read_text(encoding='utf-8'))
    assert datos['identidad']['perfiles_anuales'][0]['anio'] == 2026
    assert datos['identidad']['logros']['filas'] and datos['version'] == 3
    assert datos['catalogo']['albumes'] == []
    assert 'dias' not in datos and 'eventos' not in datos
    sql, parametros = cursor.execute.call_args.args
    assert 'incognito IS NOT TRUE' in sql and parametros == (dia, dia, dia, dia)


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


def test_tarjeta_y_tendencias_comparten_reproducciones_y_desempates():
    fichas = {i: {'nombre': nombre, 'datos': {}, 'entidades': {}, 'estado': None,
                  'artistas_locales': [], 'artista_principal': nombre,
                  'grabacion': None, 'edicion': None}
              for i, nombre in [(1, 'Z'), (2, 'A'), (3, 'C')]}
    eventos = [Escucha(i, datetime(2026, mes, 1, tzinfo=timezone.utc),
                       tema, ms, None, False, None, None, None)
               for i, (mes, tema, ms) in enumerate([(1, 2, 60000), (2, 1, 60000),
                                                   (4, 3, 4000), (5, 3, 5000)])]
    resultado = _identidad(eventos, fichas)
    tarjeta = resultado['perfiles_anuales'][0]['tarjeta']
    assert resultado['escuchas_validas'] == 2
    assert tarjeta['artistas'] == {'total': 3, 'top': ['C', 'Z', 'A']}
    assert tarjeta['canciones']['top'] == ['C']
    assert tarjeta['tiempo_ms'] == 129000


def test_anos_sin_actividad_no_mezclan_tarjetas():
    ficha = {'nombre': 'Pista', 'datos': {}, 'entidades': {}, 'estado': None,
             'artistas_locales': [], 'grabacion': None, 'edicion': None}
    eventos = [Escucha(i, datetime(anio, 3, 5, tzinfo=timezone.utc), 1, 60000,
                       None, False, None, None, None) for i, anio in enumerate([2024, 2026])]
    perfiles = _identidad(eventos, {1: ficha})['perfiles_anuales']
    assert [p['tarjeta']['tiempo_ms'] for p in perfiles] == [60000, 0, 60000]
    assert perfiles[1]['tarjeta']['canciones'] == {'total': 0, 'top': []}
