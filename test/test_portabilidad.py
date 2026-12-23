"""Verifica las proyecciones portátiles y la escritura sin sobrescritura"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
from datetime import date, datetime, timezone

import pytest

from src.backend import portabilidad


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
    assert ('dias' in salida) == (nivel != 'basico')
    assert 'eventos' not in salida and 'plataformas' not in salida
    assert '192.0.2.1' not in str(salida) and 'example.org' not in str(salida)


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
