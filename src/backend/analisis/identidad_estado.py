"""Conserva preferencias personales y logros en un archivo privado."""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
from datetime import date
from hashlib import sha256
import json
from pathlib import Path

from src.backend.analisis.archivo_privado import guardar_atomico

RANURAS = ('avatar', 'titulo', 'marco', 'fondo', 'color', 'insignia')
INICIALES = {'avatar': 'nota', 'titulo': 'oyente', 'marco': 'sencillo',
             'fondo': 'claro', 'color': 'azul', 'insignia': 'ninguna'}
TIPOS = ('canciones', 'artistas', 'albumes')
FORMATO = 'instantwrapped-identidad-1'
LIMITE_ARCHIVO = 8 * 1024 * 1024


def identidad_vacia() -> dict:
    """Crea preferencias independientes para un propietario nuevo."""
    return {'formato': FORMATO, 'preferencias': [], 'logros': {}}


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
    if (not isinstance(datos, dict) or datos.get('formato') != FORMATO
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
