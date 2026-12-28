"""Verifica el diagnóstico y la reanudación local de Spotify"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch
import json
#--| Terceros
import pytest
#--| Mis imports
from src.backend import cli
from src.backend.spotify import estado, enriquecimiento, spotify, spotify_exportar
from src.backend.spotify import spotify_guardado


def _conexion():
    """Prepara una conexión con cursor simulado."""
    conexion = MagicMock()
    cursor = conexion.__enter__.return_value.cursor.return_value.__enter__.return_value
    return conexion, cursor


def test_diagnostico_local_sanea_errores_y_cobertura(capsys):
    """La CLI muestra cobertura y categorías sin revelar texto libre."""
    conexion, cursor = _conexion()
    cursor.fetchall.side_effect = [
        [('track', 'ok', True, 2), ('artist', 'pendiente', False, 1)],
        [('HTTP 503', 2), ('token secreto', 3), ('ValueError', 1)],
    ]
    cursor.fetchone.side_effect = [
        (4, 2, 3, 2, 1, 1, 2, 1),
        ('acceso_denegado', None), (None, None),
    ]
    with patch.object(estado, 'gestionar_conexion', return_value=conexion):
        assert cli.main(['spotify-estado']) == 0
    salida = capsys.readouterr().out
    assert 'token secreto' not in salida
    assert 'otro | 3' in salida and 'HTTP 503 | 2' in salida
    assert 'duracion_ms | 3/4 (75.0%)' in salida
    assert 'acceso_denegado' in salida


def test_pausa_antigua_prevalece_y_no_se_puede_acortar():
    """Una pausa manual no permite borrar una espera antigua vigente."""
    conexion, cursor = _conexion()
    cursor.fetchone.side_effect = [
        (True,), ('acceso_denegado', None),
        (int((datetime.now(timezone.utc) + timedelta(seconds=90)).timestamp()), False),
    ]
    with patch.object(estado, 'gestionar_conexion', return_value=conexion):
        with pytest.raises(ValueError, match='espera indicada'):
            estado.reanudar_pausa()
    assert not any('DELETE' in llamada.args[0]
                   for llamada in cursor.execute.call_args_list)


def test_pausa_manual_respeta_bloqueo():
    """No modifica el estado si hay un enriquecimiento activo."""
    conexion, cursor = _conexion()
    cursor.fetchone.return_value = (False,)
    with patch.object(estado, 'gestionar_conexion', return_value=conexion):
        with pytest.raises(ValueError, match='activo'):
            estado.reanudar_pausa()
    assert cursor.execute.call_count == 1


def test_jsonl_legacy_y_version_dos(tmp_path):
    """El formato antiguo requiere autorización y nunca sustituye filas."""
    antiguo = dict(zip(spotify_exportar.CAMPOS_CACHE, (
        'track:abc', 'track', 'abc', 'ok', {'id': 'abc', 'name': 'A'},
        1, 'secreto', 4)))
    nuevo = dict(antiguo, version_formato=2, aplicada=True,
                 creado='2025-01-01T10:00:00', actualizado='2025-01-02T10:00:00')
    ruta = tmp_path / 'cache.jsonl'
    ruta.write_text(json.dumps(antiguo) + '\n' + json.dumps(nuevo), encoding='utf-8')
    with patch.object(spotify_exportar, '_insertar_lote_cache', return_value=1) as guardar:
        assert spotify_exportar.importar_cache(ruta) == 1
        filas = guardar.call_args.args[0]
        assert len(filas) == 1 and filas[0][-1] is True
        assert filas[0][6] is None
        assert spotify_exportar.importar_cache(ruta, permitir_legacy=True) == 1
        filas = guardar.call_args.args[0]
        assert len(filas) == 2 and filas[0][-1] is False
    conexion, cursor = _conexion()
    cursor.rowcount = 0
    with patch.object(spotify_exportar, 'gestionar_conexion', return_value=conexion):
        spotify_exportar._insertar_lote_cache(filas)
    sql = cursor.executemany.call_args.args[0]
    assert 'NOT existente.aplicada' in sql
    assert 'EXCLUDED.actualizado > existente.actualizado' in sql
    assert 'AND %s' in sql


def test_respuesta_incompleta_no_resuelve_ni_se_aplica():
    """Un identificador sin nombre no acredita una respuesta completa."""
    cliente = MagicMock()
    cliente.obtener_json.return_value = {'id': 'abc'}
    conexion, cursor = _conexion()
    with patch.object(spotify, 'gestionar_conexion', return_value=conexion):
        assert spotify.consultar_y_cachear(cliente, 'track', 'abc') == 'error'
    assert cursor.execute.call_args.args[1][2] == 'DATOS_INCOMPLETOS'
    with pytest.raises(ValueError):
        spotify_guardado._aplicar_fila(cursor, ('track:abc', 'track', 'abc', {'id': 'abc'}))


def test_segunda_ejecucion_sin_pendientes_no_crea_cliente():
    """La ejecución sin novedades aplica la caché y evita solicitudes."""
    conexion, cursor = _conexion()
    cursor.fetchone.return_value = (True,)
    with ExitStack() as pila:
        pila.enter_context(patch.object(enriquecimiento, 'gestionar_conexion',
                                       return_value=conexion))
        for nombre in ('_limpiar_salida', 'aplicar_cache', '_comprobar_espera_cache',
                       'reintentar_errores', '_encolar_canciones'):
            pila.enter_context(patch.object(enriquecimiento, nombre))
        pila.enter_context(patch.object(enriquecimiento,
                                       '_obtener_prioridades_artistas', return_value=[]))
        pila.enter_context(patch.object(enriquecimiento, 'siguientes_pendientes',
                                       return_value=[]))
        cliente = pila.enter_context(patch.object(enriquecimiento, 'ClienteSpotify'))
        catalogo = pila.enter_context(patch.object(enriquecimiento, '_encolar_albumes_artista'))
        assert enriquecimiento.ejecutar_enriquecimiento() == 0
    cliente.assert_not_called()
    catalogo.assert_not_called()


def test_perdida_acceso_conserva_cola_y_pausa():
    """Un rechazo detiene Spotify y conserva un motivo sin credenciales."""
    conexion, cursor = _conexion()
    cursor.fetchone.return_value = (True,)
    with ExitStack() as pila:
        pila.enter_context(patch.object(enriquecimiento, 'gestionar_conexion',
                                       return_value=conexion))
        for nombre in ('_limpiar_salida', '_comprobar_espera_cache',
                       'reintentar_errores', '_encolar_canciones'):
            pila.enter_context(patch.object(enriquecimiento, nombre))
        pila.enter_context(patch.object(enriquecimiento, 'siguientes_pendientes',
                                       return_value=['abc']))
        pila.enter_context(patch.object(enriquecimiento.settings, 'SPOTIFY_CLIENT_ID', 'prueba'))
        pila.enter_context(
            patch.object(enriquecimiento.settings, 'SPOTIFY_CLIENT_SECRET', 'prueba'))
        pila.enter_context(patch.object(enriquecimiento, 'ClienteSpotify'))
        pila.enter_context(patch.object(enriquecimiento, '_procesar_tipo',
                                       side_effect=spotify.PermisoSpotify()))
        pausa = pila.enter_context(patch.object(enriquecimiento, 'guardar_pausa'))
        assert enriquecimiento.ejecutar_enriquecimiento() == 3
    pausa.assert_called_once_with('acceso_denegado')
