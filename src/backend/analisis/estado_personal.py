"""Guarda el progreso del análisis y la identidad en archivos privados independientes."""
from collections.abc import Callable
from datetime import date
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from src.backend.analisis.datos_personales import Escucha
from src.backend.analisis.sesiones_personales import clave_cancion

## -- ## -- ## -- ## --| ESTADO PRIVADO Y ESCRITURA ATOMICA |-- ## -- ## -- ## -- ##
FORMATO = 'instantwrapped-personales-1'
RANURAS = ('avatar', 'titulo', 'marco', 'fondo', 'color', 'insignia')
INICIALES = {'avatar': 'nota', 'titulo': 'oyente', 'marco': 'sencillo',
             'fondo': 'claro', 'color': 'azul', 'insignia': 'ninguna'}
TIPOS = ('canciones', 'artistas', 'albumes')
FORMATO_IDENTIDAD = 'instantwrapped-identidad-1'
LIMITE_ARCHIVO = 8 * 1024 * 1024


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
        campos = (e.id, e.instante.isoformat(), e.cancion, e.ms, e.ms_tramo, e.ms_original, e.fin,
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
    sobre = {'datos': datos, 'sha256': sha256(_json(datos)).hexdigest()}
    guardar_atomico(ruta, _json(sobre), huella_anterior, lambda: leer_estado(ruta)[1])


def identidad_vacia() -> dict:
    """Crea preferencias independientes para un propietario nuevo."""
    return {'formato': FORMATO_IDENTIDAD, 'preferencias': [], 'logros': {}}


def _serializar(datos: dict) -> bytes:
    """Produce una representación estable para comprobar la integridad."""
    return json.dumps(datos, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':')).encode('utf-8')


def _texto(valor) -> bool:
    """Limita el tamaño de los valores introducidos por el propietario."""
    return isinstance(valor, str) and 0 < len(valor.strip()) <= 160


def _fecha(valor) -> bool:
    """Acepta fechas ISO completas y canónicas."""
    try:
        return isinstance(valor, str) and date.fromisoformat(valor).isoformat() == valor
    except ValueError:
        return False


def _validar(datos: dict) -> None:
    """Rechaza archivos ajenos, incompletos o con preferencias inválidas."""
    if (not isinstance(datos, dict) or datos.get('formato') != FORMATO_IDENTIDAD
            or not isinstance(datos.get('preferencias'), list)
            or not isinstance(datos.get('logros'), dict)):
        raise ValueError('Archivo de identidad inválido')
    fecha_anterior = ''
    for entrada in datos['preferencias']:
        if (not isinstance(entrada, dict) or not _fecha(entrada.get('fecha'))
                or not isinstance(entrada.get('equipado'), dict)
                or set(entrada['equipado']) != set(RANURAS)
                or not all(_texto(v) for v in entrada['equipado'].values())
                or not isinstance(entrada.get('declarados'), dict)
                or set(entrada['declarados']) != set(TIPOS)):
            raise ValueError('Preferencias inválidas')
        if entrada['fecha'] < fecha_anterior:
            raise ValueError('Las preferencias no están ordenadas')
        fecha_anterior = entrada['fecha']
        for valores in entrada['declarados'].values():
            if not isinstance(valores, list) or not all(_texto(v) for v in valores):
                raise ValueError('Favoritos declarados inválidos')
    for clave, logro in datos['logros'].items():
        if (not _texto(clave) or not isinstance(logro, dict)
                or not _fecha(logro.get('fecha')) or not _texto(logro.get('titulo'))
                or logro.get('clase') not in ('normal', 'secreto', 'ultrasecreto')
                or not isinstance(logro.get('recompensas'), dict)
                or not all(k in RANURAS and _texto(v) for k, v in logro['recompensas'].items())
                or not isinstance(logro.get('contexto'), dict)):
            raise ValueError('Logro guardado inválido')


def leer_identidad(ruta: Path) -> tuple[dict, str | None]:
    """Lee un archivo privado sin modificarlo y conserva su huella."""
    if ruta.is_symlink():
        raise ValueError('El archivo de identidad no puede ser un enlace')
    if not ruta.exists():
        return identidad_vacia(), None
    if not ruta.is_file() or ruta.stat().st_size > LIMITE_ARCHIVO:
        raise ValueError('Archivo de identidad inválido o demasiado grande')
    contenido = ruta.read_bytes()
    sobre = json.loads(contenido)
    datos = sobre.get('datos') if isinstance(sobre, dict) else None
    if not isinstance(datos, dict) or sobre.get('sha256') != sha256(_serializar(datos)).hexdigest():
        raise ValueError('La identidad no supera la comprobación de integridad')
    _validar(datos)
    return datos, sha256(contenido).hexdigest()


def guardar_identidad(ruta: Path, datos: dict, huella: str | None) -> None:
    """Guarda atómicamente sin sobrescribir cambios de otro proceso."""
    _validar(datos)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    sobre = {'datos': datos, 'sha256': sha256(_serializar(datos)).hexdigest()}
    contenido = _serializar(sobre)
    if len(contenido) > LIMITE_ARCHIVO:
        raise ValueError('El archivo de identidad supera el tamaño permitido')
    guardar_atomico(ruta, contenido, huella, lambda: leer_identidad(ruta)[1])


def preferencias_en(datos: dict, fecha: date) -> dict:
    """Recupera las preferencias vigentes en la fecha solicitada."""
    for entrada in reversed(datos['preferencias']):
        if entrada['fecha'] <= fecha.isoformat():
            return {'equipado': dict(entrada['equipado']), 'declarados': {
                k: list(v) for k, v in entrada['declarados'].items()}}
    return {'equipado': dict(INICIALES), 'declarados': {t: [] for t in TIPOS}}


def inventario(datos: dict, fecha: date) -> dict:
    """Devuelve las opciones iniciales y cualquier opción guardada históricamente."""
    opciones = {r: {INICIALES[r]} for r in RANURAS}
    for logro in datos['logros'].values():
        if logro['fecha'] <= fecha.isoformat():
            for ranura, opcion in logro['recompensas'].items():
                opciones[ranura].add(opcion)
    return {r: sorted(v) for r, v in opciones.items()}


def cambiar_preferencias(datos: dict, fecha: date, ranura: str | None = None,
                         opcion: str | None = None, tipo: str | None = None,
                         valores: list[str] | None = None) -> None:
    """Añade una revisión fechada de la personalización del propietario."""
    preferencias = preferencias_en(datos, fecha)
    if ranura is not None:
        if ranura not in RANURAS or opcion not in inventario(datos, fecha)[ranura]:
            raise ValueError('La recompensa no está disponible')
        preferencias['equipado'][ranura] = opcion
    elif tipo in TIPOS and valores is not None:
        if not all(_texto(v) for v in valores) or len(valores) > 20:
            raise ValueError('Favoritos declarados inválidos')
        preferencias['declarados'][tipo] = list(dict.fromkeys(v.strip() for v in valores))
    else:
        raise ValueError('Cambio de preferencias inválido')
    if datos['preferencias'] and datos['preferencias'][-1]['fecha'] > fecha.isoformat():
        raise ValueError('La fecha precede a una revisión guardada')
    datos['preferencias'].append({'fecha': fecha.isoformat(), **preferencias})
