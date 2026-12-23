"""Escribe archivos privados de forma atómica y con control de concurrencia"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
from collections.abc import Callable
import os
from pathlib import Path
from tempfile import NamedTemporaryFile


def guardar_atomico(ruta: Path, contenido: bytes, huella: str | None,
                    leer_huella: Callable[[], str | None]) -> None:
    """Sustituye el archivo si sigue teniendo la huella leída."""
    bloqueo = Path(str(ruta) + '.lock')
    descriptor = os.open(bloqueo, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    temporal = None
    try:
        os.close(descriptor)
        if leer_huella() != huella:
            raise ValueError('El archivo cambió durante la operación')
        with NamedTemporaryFile(mode='wb', dir=ruta.parent, delete=False) as archivo:
            temporal = Path(archivo.name)
            archivo.write(contenido)
            archivo.flush()
            os.fsync(archivo.fileno())
        os.replace(temporal, ruta)
        temporal = None
    finally:
        if temporal is not None:
            temporal.unlink(missing_ok=True)
        bloqueo.unlink(missing_ok=True)
