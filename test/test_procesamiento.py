"""Verifica archivos estables y lotes sin servicios externos"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
import json
import os
from unittest.mock import patch

import pytest

from src.backend import importar, procesamiento


def test_archivo_estable_y_parcial(tmp_path) -> None:
    """Los archivos recientes o incompletos no se importan como válidos."""
    ruta = tmp_path / 'historial.json'
    ruta.write_text('[', encoding='utf-8')
    assert procesamiento.leer_archivo_estable(ruta, 10, ahora=ruta.stat().st_mtime + 1) is None
    huella, contenido = procesamiento.leer_archivo_estable(ruta, 0, ahora=ruta.stat().st_mtime)
    assert len(huella) == 64
    with pytest.raises(ValueError):
        procesamiento.validar_historial(contenido)
    ruta.write_text('[{"ts":"2026-01-01T10:00:00Z","ms_played":30000}]', encoding='utf-8')
    os.utime(ruta, (100, 100))
    nueva, contenido = procesamiento.leer_archivo_estable(ruta, 10, ahora=200)
    assert nueva != huella
    assert procesamiento.validar_historial(contenido)[0]['ms_played'] == 30000


@pytest.mark.parametrize('evento', [
    None, {'ts': 'fecha'}, {'ts': '2026-13-01T10:00:00Z'},
    {'ts': '2026-01-01T10:00:00Z', 'ms_played': True},
    {'ts': '2026-01-01T10:00:00Z', 'platform': 'x' * 101},
    {'ts': '2026-01-01T10:00:00Z', 'incognito_mode': 'true'},
])
def test_rechaza_eventos_invalidos(evento) -> None:
    """Rechaza valores incompatibles antes de escribir en PostgreSQL."""
    with pytest.raises(ValueError):
        procesamiento.validar_historial(json.dumps([evento]).encode())


def test_importa_en_lotes_sin_mover() -> None:
    """Cuenta inserciones y duplicados a través del importador existente."""
    eventos = [{'ts': '2026-01-01T10:00:00Z'} for _ in range(3)]
    with patch.object(importar, '_procesar_lote_con_correcciones',
                      side_effect=[(1, 1), (1, 0)]) as lote:
        resultado = importar.importar_eventos(eventos, 2)
    assert lote.call_count == 2
    assert resultado == {'eventos_leidos': 3, 'eventos_insertados': 2,
                         'eventos_corregidos': 1, 'duplicados': 1}
    with pytest.raises(ValueError):
        importar.importar_eventos(eventos, 0)
