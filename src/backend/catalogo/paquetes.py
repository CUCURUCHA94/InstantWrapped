"""Construye y verifica módulos portátiles del catálogo CC0"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from datetime import date, datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
from typing import Iterable
from urllib.parse import urlsplit
#--| Terceros
import httpx
#--| Mis imports
from src.backend.catalogo.fuentes import FUENTES, proyectar, validar_registro

MAX_BYTES = 16 * 1024 * 1024
_CAMPOS = {'formato', 'fuente', 'licencia', 'fecha', 'modulo', 'version',
           'cantidad', 'registros'}


#----| Representación estable para verificar el manifiesto y los datos juntos
def _codificar(datos: dict) -> bytes:
    """Serializa de forma determinista sin depender de la plataforma."""
    return json.dumps(datos, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':'), allow_nan=False).encode('utf-8')


def _sin_duplicados(pares: list) -> dict:
    """Impide que un campo oculte otro al decodificar el JSON."""
    datos = dict(pares)
    if len(datos) != len(pares):
        raise ValueError('Clave JSON repetida')
    return datos


def _validar(datos: dict) -> None:
    """Rechaza módulos parciales, desconocidos o con identidades repetidas."""
    if (set(datos) != _CAMPOS or type(datos['formato']) is not int
            or datos['formato'] != 1 or datos['licencia'] != 'CC0-1.0'
            or datos['fuente'] not in FUENTES
            or not isinstance(datos['modulo'], str)
            or not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,62}', datos['modulo'])
            or type(datos['version']) is not int
            or not 1 <= datos['version'] <= 2147483647
            or not isinstance(datos['fecha'], str)
            or date.fromisoformat(datos['fecha']).isoformat() != datos['fecha']
            or type(datos['cantidad']) is not int
            or not isinstance(datos['registros'], list)
            or not datos['cantidad'] == len(datos['registros']) > 0):
        raise ValueError('Manifiesto inválido o incompleto')
    vistos = set()
    for ficha in datos['registros']:
        validar_registro(datos['fuente'], ficha)
        identidad = ficha.get('qid', ficha['mbid'])
        if identidad in vistos:
            raise ValueError('Identidad repetida en el módulo')
        vistos.add(identidad)


def crear_paquete(fuente: str, modulo: str, version: int,
                  entidades: Iterable[dict]) -> bytes:
    """Genera un paquete a partir de entidades públicas, sin acceder a la BD."""
    fichas = []
    tamano = 0
    for entidad in entidades:
        ficha = proyectar(fuente, entidad)
        tamano += len(_codificar(ficha)) + 1
        if tamano > MAX_BYTES:
            raise ValueError('Divide los datos en módulos más pequeños')
        fichas.append(ficha)
    datos = {
        'formato': 1, 'fuente': fuente, 'licencia': 'CC0-1.0',
        'modulo': modulo, 'version': version,
        'fecha': datetime.now(timezone.utc).date().isoformat(),
        'cantidad': len(fichas), 'registros': fichas,
    }
    _validar(datos)
    datos['sha256'] = sha256(_codificar(datos)).hexdigest()
    contenido = _codificar(datos)
    if len(contenido) > MAX_BYTES:
        raise ValueError('El paquete supera el tamaño permitido')
    return contenido


def verificar_paquete(contenido: bytes) -> dict:
    """Verifica el paquete íntegro antes de iniciar la instalación."""
    if len(contenido) > MAX_BYTES:
        raise ValueError('Paquete demasiado grande')
    datos = json.loads(contenido.decode('utf-8'),
                       object_pairs_hook=_sin_duplicados)
    if not isinstance(datos, dict):
        raise ValueError('Se esperaba un objeto JSON')
    huella = datos.pop('sha256', None)
    if huella != sha256(_codificar(datos)).hexdigest():
        raise ValueError('Integridad del paquete incorrecta')
    if datos.get('formato') == 2:
        from src.backend.catalogo.paquetes_entidades import validar_paquete
        validar_paquete(datos)
    else:
        _validar(datos)
    return {**datos, 'sha256': huella}


#----| Entrada y salida de archivos independientes de cualquier historial
def guardar_paquete(destino: Path, contenido: bytes) -> dict:
    """Guarda solo paquetes válidos en destinos nuevos."""
    datos = verificar_paquete(contenido)
    archivo = destino.open('xb')
    try:
        with archivo:
            archivo.write(contenido)
    except OSError:
        destino.unlink(missing_ok=True)
        raise
    return {'modulo': datos['modulo'], 'version': datos['version'],
            'cantidad': datos['cantidad'],
            'sha256_archivo': sha256(contenido).hexdigest()}


def obtener_json(url: str, agente: str, limite: int) -> bytes:
    """Lee un único recurso HTTPS acotado sin redirecciones ni cookies."""
    destino = urlsplit(url)
    if (destino.scheme != 'https' or not destino.hostname
            or destino.username is not None or destino.fragment):
        raise ValueError('Se requiere HTTPS sin credenciales')
    with httpx.stream('GET', url, headers={'User-Agent': agente,
                      'Accept-Encoding': 'identity'}, timeout=20,
                      follow_redirects=False) as respuesta:
        respuesta.raise_for_status()
        if respuesta.headers.get('Content-Encoding', 'identity') != 'identity':
            raise ValueError('Se esperaba JSON sin comprimir')
        contenido = bytearray()
        for bloque in respuesta.iter_bytes(65536):
            if len(contenido) + len(bloque) > limite:
                raise ValueError('Respuesta demasiado grande')
            contenido.extend(bloque)
    return bytes(contenido)


def descargar_paquete(url: str, huella: str, destino: Path) -> dict:
    """Exige la suma del archivo obtenida por un canal de confianza."""
    contenido = obtener_json(url, 'InstantWrapped/1.3.0', MAX_BYTES)
    if sha256(contenido).hexdigest() != huella.lower():
        raise ValueError('La descarga no coincide con la huella indicada')
    return guardar_paquete(destino, contenido)
