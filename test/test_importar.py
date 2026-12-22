"""Verifica la importación y la conservación de archivos originales"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ## -- ## -- ##
#--| Librerias Python
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch
import json
#--| Terceros
import pytest
#--| Mis imports
from src.backend import importar


#----| Almacén simulado con transacciones y deduplicación
class _AlmacenPrueba:
    """Simula las filas insertadas mediante la clave de raw.reproducciones."""

    def __init__(self) -> None:
        self.filas = set()
        self.llamadas = []
        self.fallar_en = None

    @contextmanager
    def conexion(self):
        """Revierte un lote fallido sin alterar los anteriores."""
        anteriores = self.filas.copy()
        try:
            yield self
        except Exception:
            self.filas = anteriores
            raise

    @contextmanager
    def cursor(self):
        """Entrega un cursor simulado."""
        yield self

    def insertar(self, cursor, consulta, lote, page_size, fetch):
        """Simula RETURNING para filas nuevas y posibles fallos de lote."""
        assert cursor is self
        assert 'ON CONFLICT (hash_evento) DO NOTHING' in consulta
        assert 'RETURNING 1' in consulta
        assert fetch and page_size == len(lote)
        self.llamadas.append(list(lote))
        nuevas = []
        for fila in lote:
            clave = (fila[0], fila[7], fila[2], fila[1])
            if clave not in self.filas:
                self.filas.add(clave)
                nuevas.append((1,))
            if len(self.llamadas) == self.fallar_en:
                raise RuntimeError('Fallo simulado a mitad de lote')
        return nuevas


def _escribir_historial(ruta: Path, eventos: list) -> None:
    """Escribe datos ficticios en un archivo temporal."""
    ruta.write_text(json.dumps(eventos), encoding='utf-8')


def _evento(numero: int) -> dict:
    """Crea un evento ficticio con una clave estable."""
    return {
        'ts': f'2025-01-01T00:00:{numero:02d}Z',
        'platform': 'web', 'ms_played': 1000,
        'spotify_track_uri': f'spotify:track:{numero}',
    }


#----| Archivos válidos, corruptos y homónimos
def test_importar_y_mover_sin_sobrescribir(tmp_path: Path) -> None:
    """Mueve solo archivos completos y conserva el destino homónimo."""
    entrada, salida = tmp_path / 'entrada', tmp_path / 'salida'
    entrada.mkdir()
    salida.mkdir()
    _escribir_historial(entrada / 'a.json', [_evento(1)])
    _escribir_historial(entrada / 'b.json', [_evento(2)])
    (entrada / 'corrupto.json').write_text('{', encoding='utf-8')
    (entrada / 'formato.json').write_text('{}', encoding='utf-8')
    _escribir_historial(entrada / 'parcial.json', [_evento(3), {}, None])
    _escribir_historial(entrada / 'vacio.json', [])
    (salida / 'a.json').write_text('original anterior', encoding='utf-8')
    almacen = _AlmacenPrueba()
    with patch.object(importar, 'gestionar_conexion', almacen.conexion), patch.object(
            importar, 'execute_values', almacen.insertar):
        assert importar.importar_json_entrante(entrada, salida, tamano_lote=3) == 3
    assert len(almacen.llamadas) == 1
    assert len(almacen.llamadas[0][0]) == 15
    assert (salida / 'a.json').read_text(encoding='utf-8') == 'original anterior'
    assert (salida / 'a (1).json').exists()
    assert (salida / 'b.json').exists()
    assert {ruta.name for ruta in entrada.iterdir()} == {
        'corrupto.json', 'formato.json', 'parcial.json', 'vacio.json'}


#----| Reintento tras un lote fallido
def test_fallo_y_reintento_sin_duplicados(tmp_path: Path) -> None:
    """Conserva los originales si falla un lote y deduplica al reanudar."""
    entrada, salida = tmp_path / 'entrada', tmp_path / 'salida'
    entrada.mkdir()
    _escribir_historial(entrada / 'a.json', [_evento(1), _evento(2)])
    _escribir_historial(entrada / 'b.json', [_evento(3), _evento(4)])
    almacen = _AlmacenPrueba()
    almacen.fallar_en = 2
    with patch.object(importar, 'gestionar_conexion', almacen.conexion), patch.object(
            importar, 'execute_values', almacen.insertar):
        with pytest.raises(RuntimeError):
            importar.importar_json_entrante(entrada, salida, tamano_lote=3)
        assert len(almacen.filas) == 3
        assert len(list(entrada.glob('*.json'))) == 2
        assert not salida.exists()
        almacen.fallar_en = None
        assert importar.importar_json_entrante(entrada, salida, tamano_lote=3) == 1
        assert importar.importar_historial_json(salida)['duplicados'] == 4
    assert len(almacen.filas) == 4


#----| Opción sin movimiento y resumen público
def test_importar_sin_mover(tmp_path: Path) -> None:
    """Mantiene el origen y devuelve los conteos habituales."""
    _escribir_historial(tmp_path / 'historial.json', [_evento(1), _evento(1)])
    almacen = _AlmacenPrueba()
    with patch.object(importar, 'gestionar_conexion', almacen.conexion), patch.object(
            importar, 'execute_values', almacen.insertar):
        assert importar.importar_json_entrante(
            tmp_path, tmp_path / 'salida', mover_procesados=False) == 1
        resultado = importar.importar_historial_json(tmp_path)
    assert resultado == {'archivos': 1, 'eventos_leidos': 2,
                         'eventos_insertados': 0, 'duplicados': 2}
    assert (tmp_path / 'historial.json').exists()
    assert not (tmp_path / 'salida').exists()


def test_origen_vacio_y_lote_invalido(tmp_path: Path) -> None:
    """No abre conexión para un origen vacío y rechaza lotes no positivos."""
    with patch.object(importar, 'gestionar_conexion') as conexion:
        assert importar.importar_historial_json(tmp_path) == {
            'archivos': 0, 'eventos_leidos': 0, 'eventos_insertados': 0,
            'duplicados': 0}
        for tamano in (0, -1):
            with pytest.raises(ValueError):
                importar.importar_json_entrante(tmp_path, tamano_lote=tamano)
    conexion.assert_not_called()


def test_archivo_modificado_no_se_mueve(tmp_path: Path) -> None:
    """Conserva un origen que cambió después de leerse."""
    entrada, salida = tmp_path / 'entrada', tmp_path / 'salida'
    entrada.mkdir()
    archivo = entrada / 'a.json'
    _escribir_historial(archivo, [_evento(1)])
    almacen = _AlmacenPrueba()

    def insertar_y_modificar(*args, **kwargs):
        """Simula una modificación externa tras la lectura."""
        resultado = almacen.insertar(*args, **kwargs)
        _escribir_historial(archivo, [_evento(1), _evento(2)])
        return resultado

    with patch.object(importar, 'gestionar_conexion', almacen.conexion), patch.object(
            importar, 'execute_values', insertar_y_modificar):
        assert importar.importar_json_entrante(entrada, salida) == 1
    assert archivo.exists()
    assert not list(salida.glob('*.json'))


def test_fallo_copia_conserva_origen(tmp_path: Path) -> None:
    """Una copia fallida deja el archivo de entrada intacto."""
    entrada, salida = tmp_path / 'entrada', tmp_path / 'salida'
    entrada.mkdir()
    archivo = entrada / 'a.json'
    _escribir_historial(archivo, [_evento(1)])
    almacen = _AlmacenPrueba()
    with patch.object(importar, 'gestionar_conexion', almacen.conexion), patch.object(
            importar, 'execute_values', almacen.insertar), patch.object(
            importar.shutil, 'copyfileobj', side_effect=OSError('Fallo simulado')):
        assert importar.importar_json_entrante(entrada, salida) == 1
    assert archivo.exists()
    assert not list(salida.glob('*.json'))
