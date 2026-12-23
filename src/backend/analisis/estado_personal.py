"""Conserva puntos de reanudación privados de los análisis personales"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from src.backend.analisis.datos_personales import Escucha
from src.backend.analisis.sesiones_personales import clave_cancion

FORMATO = 'instantwrapped-personales-1'


def _json(datos) -> bytes:
    """Serializa de forma estable después de normalizar fechas y claves."""
    normalizado = json.loads(json.dumps(datos, ensure_ascii=False, default=str))
    return json.dumps(normalizado, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':')).encode('utf-8')


def huellas_eventos(eventos: list[Escucha], canciones: dict) -> list[str]:
    """Incluye los campos que cambian la clasificación o la secuencia."""
    huellas = []
    for e in eventos:
        cancion = canciones[e.cancion]
        campos = (e.id, e.instante.isoformat(), e.cancion, e.ms, e.fin,
                  e.salto, e.plataforma, e.inicio, e.shuffle,
                  clave_cancion(e.cancion, canciones),
                  cancion['datos'].get('duracion_ms'))
        huellas.append(sha256(_json(campos)).hexdigest())
    return huellas


def prefijo_comun(actuales: list[str], anteriores: list[str]) -> int:
    """Localiza el primer evento cambiado, incluidas importaciones tardías."""
    for indice, (actual, anterior) in enumerate(zip(actuales, anteriores)):
        if actual != anterior:
            return indice
    return min(len(actuales), len(anteriores))


def anotaciones_eventos(eventos: list[Escucha]) -> list:
    """Extrae el estado necesario para continuar la secuencia."""
    return [[e.valido, e.completo, e.bucle, e.sesion, e.continua, e.maraton,
             e.pausa_ms] for e in eventos]


def leer_estado(ruta: Path) -> tuple[dict | None, str | None]:
    """Lee un estado íntegro y rechaza archivos ajenos o enlaces."""
    if ruta.is_symlink():
        raise ValueError('El estado no puede ser un enlace')
    if not ruta.exists():
        return None, None
    contenido = ruta.read_bytes()
    sobre = json.loads(contenido)
    datos = sobre.get('datos') if isinstance(sobre, dict) else None
    if (not isinstance(datos, dict) or datos.get('formato') != FORMATO
            or sobre.get('sha256') != sha256(_json(datos)).hexdigest()
            or not isinstance(datos.get('huellas'), list)
            or not isinstance(datos.get('anotaciones'), list)
            or len(datos['huellas']) != len(datos['anotaciones'])
            or not isinstance(datos.get('resultado'), dict)
            or not isinstance(datos.get('configuracion'), dict)):
        raise ValueError('El archivo no contiene un estado personal válido')
    return datos, sha256(contenido).hexdigest()


def guardar_estado(ruta: Path, datos: dict, huella_anterior: str | None) -> None:
    """Sustituye el estado solo tras un cálculo completo y sin pisar otro proceso."""
    bloqueo = Path(str(ruta) + '.lock')
    descriptor = os.open(bloqueo, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    temporal = None
    try:
        os.close(descriptor)
        _, huella_actual = leer_estado(ruta)
        if huella_actual != huella_anterior:
            raise ValueError('El estado cambió durante el cálculo')
        sobre = {'datos': datos, 'sha256': sha256(_json(datos)).hexdigest()}
        with NamedTemporaryFile(mode='wb', dir=ruta.parent, delete=False) as archivo:
            temporal = Path(archivo.name)
            archivo.write(_json(sobre))
            archivo.flush()
            os.fsync(archivo.fileno())
        os.replace(temporal, ruta)
        temporal = None
    finally:
        if temporal is not None:
            temporal.unlink(missing_ok=True)
        bloqueo.unlink(missing_ok=True)
