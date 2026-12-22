"""Verifica la actualización atómica y la lectura local del catálogo"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from pathlib import Path
from unittest.mock import patch
#--| Terceros
import pytest
#--| Mis imports
from src.backend.catalogo import almacen
from src.backend.catalogo.paquetes import crear_paquete, verificar_paquete
from test.helpers import crear_conexion_mock
from test.test_fuentes import ARTISTA, GRABACION, artista, grabacion


def test_migracion_aditiva() -> None:
    ruta = Path(__file__).resolve().parents[1] / 'sql/6_catalogo_abierto.sql'
    sql = ruta.read_text(encoding='utf-8').lower()
    for termino in ('drop ', 'delete ', 'truncate ', 'alter ', 'cache_spotify'):
        assert termino not in sql
    assert 'begin;' in sql and 'commit;' in sql
    assert 'jsonb_each' in sql


def test_actualizacion_y_reanudacion(tmp_path: Path) -> None:
    archivo = tmp_path / 'uno.json'
    contenido = crear_paquete('musicbrainz', 'uno', 2, [grabacion()])
    archivo.write_bytes(contenido)
    actual = (2, verificar_paquete(contenido)['sha256'])
    conexion = crear_conexion_mock([(True,), (1, 'a'), (8,), (1,),
                                    (True,), actual], [])
    with patch.object(almacen, 'gestionar_conexion', return_value=conexion):
        with patch.object(almacen, 'execute_values') as insertar:
            assert almacen.instalar_paquete(archivo)['estado'] == 'instalado'
            assert almacen.instalar_paquete(archivo)['estado'] == 'vigente'
            insertar.assert_called_once()
            assert list(insertar.call_args.args[2])[0][:3] == (
                8, GRABACION, GRABACION)
    cursor = conexion.__enter__.return_value.cursor.return_value.__enter__()
    cambio = next(c for c in cursor.execute.call_args_list
                  if 'UPDATE catalogo.vinculo' in c.args[0])
    assert 'p.activo OR p.id_paquete' in cambio.args[0]
    assert 'IN (SELECT titulo FROM cambios)' in cambio.args[0]
    assert cambio.args[1] == ('uno', 8)


def test_etiqueta_wikidata_conserva_progreso(tmp_path: Path) -> None:
    archivo = tmp_path / 'artistas.json'
    archivo.write_bytes(crear_paquete('wikidata', 'dos', 2, [artista()]))
    conexion = crear_conexion_mock([(True,), (1, 'a'), (8,), (1,)], [])
    with patch.object(almacen, 'gestionar_conexion', return_value=conexion), \
            patch.object(almacen, 'execute_values'):
        assert almacen.instalar_paquete(archivo)['estado'] == 'instalado'
    cursor = conexion.__enter__.return_value.cursor.return_value.__enter__()
    assert 'catalogo.vinculo' not in str(cursor.execute.call_args_list)


@pytest.mark.parametrize('filas', [
    [(False,)], [(True,), (3, 'a')], [(True,), (2, 'otra')],
    [(True,), (1, 'a'), (8,), (0,)],
])
def test_conserva_version_valida(tmp_path: Path, filas: list) -> None:
    archivo = tmp_path / 'uno.json'
    archivo.write_bytes(crear_paquete('musicbrainz', 'uno', 2, [grabacion()]))
    conexion = crear_conexion_mock(filas, [])
    with patch.object(almacen, 'gestionar_conexion', return_value=conexion):
        with patch.object(almacen, 'execute_values'), pytest.raises(ValueError):
            almacen.instalar_paquete(archivo)
    cursor = conexion.__enter__.return_value.cursor.return_value.__enter__()
    assert 'UPDATE catalogo.paquete' not in str(cursor.execute.call_args_list)
    assert issubclass(conexion.__exit__.call_args.args[0], ValueError)


def test_sin_historial_ni_credenciales() -> None:
    creditos = [{'nombre': 'Eco', 'mbid': ARTISTA}]
    filas = [(GRABACION, GRABACION, 'creditos', creditos, 'musicbrainz',
              'uno', 1, 'CC0-1.0', '2026-01-01', 1.0, 'observado')]
    artista = [(ARTISTA, 'Q123', 'etiqueta', 'Eco', 'wikidata', 'dos', 1,
                'CC0-1.0', '2026-01-01', 1.0, 'observado')]
    conexion = crear_conexion_mock([], [filas, artista, [], [], [], []])
    with patch.object(almacen, 'gestionar_conexion', return_value=conexion):
        ficha = almacen.consultar_grabacion(GRABACION)
        assert [d['fuente'] for d in ficha['metadatos']] == [
            'musicbrainz', 'wikidata']
        assert not ficha['catalogo_completo']
        assert not almacen.consultar_grabacion(GRABACION)['metadatos']
        assert not almacen.obtener_estado()['modulos']
    cursor = conexion.__enter__.return_value.cursor.return_value.__enter__()
    assert 'analisis.' not in str(cursor.execute.call_args_list)
