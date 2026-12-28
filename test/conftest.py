"""Aísla las pruebas de la configuración privada y los servicios reales"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import logging
import os
import re
import socket
import sys
import urllib.request
#--| Terceros
import psycopg2
from psycopg2.extensions import parse_dsn
import pytest


#----| Permite únicamente el par interno de sockets de asyncio en Windows
_conectar_socket = socket.socket.connect


@pytest.fixture(autouse=True)
def aislar_logros_privados(monkeypatch, tmp_path):
    """Impide que las pruebas lean el catálogo privado del propietario."""
    monkeypatch.setattr('src.backend.analisis.identidad_logros.RUTA_PRIVADA',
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
    with ExitStack() as recursos:
        carpeta = recursos.enter_context(TemporaryDirectory(ignore_cleanup_errors=True))
        config.add_cleanup(recursos.pop_all().close)
    config._instant_temporal = Path(carpeta).resolve()
    config._instant_entorno = os.environ.get('INSTANTWRAPPED_TEST_DIR')
    os.environ['INSTANTWRAPPED_TEST_DIR'] = carpeta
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
    carpeta = config._instant_temporal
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


#----| Conexión reservada a las pruebas de integración
@pytest.fixture
def dsn_postgres():
    """Exige una base local desechable antes de crear los esquemas de prueba.

    Solo acepta un puerto explícito y nombres con el prefijo instantwrapped_test_.
    Cada grupo de pruebas comprueba además que sus esquemas estén libres.
    """
    dsn = os.environ.get('INSTANTWRAPPED_TEST_PG_DSN')
    if not dsn:
        pytest.skip('Falta una base local desechable de pruebas')
    opciones = parse_dsn(dsn)
    if (set(opciones) - {'host', 'port', 'dbname', 'user', 'password'}
            or opciones.get('host') != '127.0.0.1' or not opciones.get('port')
            or not re.fullmatch(r'instantwrapped_test_[a-z0-9_]+', opciones.get('dbname', ''))):
        pytest.fail('El DSN debe identificar una base local de pruebas explícita')
    return dsn
