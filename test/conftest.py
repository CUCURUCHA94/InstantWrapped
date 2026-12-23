"""Aísla las pruebas de la configuración privada y los servicios reales"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import logging
import os
import socket
import sys
import urllib.request
#--| Terceros
import psycopg2
import pytest


#----| Permite únicamente el par interno de sockets de asyncio en Windows
_conectar_socket = socket.socket.connect


@pytest.fixture(autouse=True)
def aislar_logros_privados(monkeypatch, tmp_path):
    """Impide que las pruebas lean el catálogo privado del propietario."""
    monkeypatch.setattr('src.backend.analisis.identidad_logros_privados.RUTA_PRIVADA',
                        tmp_path / 'logros_privados.json')


def _conectar_par_interno(sock, direccion):
    """Bloquea conexiones de red salvo el par local creado por socketpair."""
    origen = sys._getframe(1).f_code
    par = getattr(socket, '_fallback_socketpair', None)
    if (par and origen is par.__code__ and isinstance(direccion, tuple)
            and direccion[0] in ('127.0.0.1', '::1')):
        return _conectar_socket(sock, direccion)
    raise RuntimeError('Servicio externo deshabilitado en pruebas')


#----| Preparación previa a la importación de la aplicación
def pytest_configure(config) -> None:
    """Prepara rutas temporales y bloquea servicios durante la verificación."""
    if config.option.markexpr == 'ejecucion_real':
        return
    config._instant_temporal = TemporaryDirectory(ignore_cleanup_errors=True)
    config._instant_entorno = os.environ.get('INSTANTWRAPPED_TEST_DIR')
    os.environ['INSTANTWRAPPED_TEST_DIR'] = config._instant_temporal.name
    fallo = RuntimeError('Servicio externo deshabilitado en pruebas')
    config._instant_bloqueos = [
        patch.object(psycopg2, 'connect', side_effect=fallo),
        patch.object(urllib.request, 'urlopen', side_effect=fallo),
        patch.object(urllib.request.OpenerDirector, 'open', side_effect=fallo),
        patch.object(socket.socket, 'connect', new=_conectar_par_interno),
        patch.object(socket.socket, 'connect_ex', side_effect=fallo),
    ]
    for bloqueo in config._instant_bloqueos:
        bloqueo.start()


def pytest_unconfigure(config) -> None:
    """Cierra los archivos temporales y restaura el entorno de pruebas."""
    if not hasattr(config, '_instant_temporal'):
        return
    carpeta = Path(config._instant_temporal.name).resolve()
    for logger in logging.root.manager.loggerDict.values():
        if isinstance(logger, logging.Logger):
            for handler in list(logger.handlers):
                if isinstance(handler, logging.FileHandler):
                    if carpeta in Path(handler.baseFilename).resolve().parents:
                        logger.removeHandler(handler)
                        handler.close()
    for bloqueo in reversed(config._instant_bloqueos):
        bloqueo.stop()
    if config._instant_entorno is None:
        os.environ.pop('INSTANTWRAPPED_TEST_DIR', None)
    else:
        os.environ['INSTANTWRAPPED_TEST_DIR'] = config._instant_entorno
    config._instant_temporal.cleanup()
