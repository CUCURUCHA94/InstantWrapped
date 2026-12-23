"""Exporta proyecciones locales versionadas sin identificadores privados"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
from collections import defaultdict
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from zoneinfo import ZoneInfo

from src.backend.conexdb import gestionar_conexion

NIVELES = ('basico', 'social', 'completo')
FORMATO = 'instantwrapped-portatil'
_SENSIBLE = re.compile(
    r'https?://|\bwww\.|\bspotify:|\bBearer\s|\b\S+@\S+|\b(?:\d{1,3}\.){3}\d{1,3}\b'
    r'|(?:[0-9a-f]{0,4}:){2,}[0-9a-f]{0,4}|\b[a-z]:[\\/]|/(?:home|users|etc)/'
    r'|\b(?:password|contrase[nñ]a|api[_-]?key|token|secret)\s*[:=]'
    r'|\b(?:localhost|[\w-]+\.(?:internal|local))\b|\b[a-f0-9]{32,}\b'
    r'|\b(?:sk-[\w-]{12,}|gh[pousr]_[\w]{12,}|AKIA[A-Z0-9]{16}|eyJ[\w-]+\.[\w-]+\.[\w-]+)',
    re.I)


def _nombre(valor) -> str | None:
    """Descarta texto de control y posibles datos de contacto en los nombres."""
    if not isinstance(valor, str) or not valor.strip() or _SENSIBLE.search(valor):
        return None
    if any(ord(c) < 32 or ord(c) == 127 for c in valor):
        return None
    return valor.strip()[:255]


def _plataforma(valor) -> str:
    """Reduce la plataforma a una categoría sin datos del dispositivo."""
    texto = (valor or '').lower()
    for categoria, patrones in (('android', ('android',)), ('ios', ('iphone', 'ipad', 'ios')),
            ('windows', ('windows', 'win32')), ('macos', ('osx', 'mac os', 'macos')),
            ('linux', ('linux',)), ('web', ('web', 'browser'))):
        if any(p in texto for p in patrones):
            return categoria
    return 'otro' if texto else 'desconocida'


def resumir_portatil(filas, nivel: str, desde, hasta, zona: str,
                     incluir_plataformas: bool, incluir_incognito: bool) -> dict:
    """Resume filas ya filtradas sin retener eventos individuales."""
    if nivel not in NIVELES:
        raise ValueError('Nivel de exportación inválido.')
    canciones, artistas, dias, plataformas = {}, {}, {}, defaultdict(lambda: [0, 0])
    total = tiempo = 0
    for _, fecha, ident, ms, nombre, artista, plataforma, _ in filas:
        nombre, artista = _nombre(nombre), _nombre(artista)
        total += 1
        tiempo += ms
        if nombre:
            registro = canciones.setdefault(ident, [nombre, 0, 0])
            registro[1] += 1
            registro[2] += ms
        if artista:
            registro = artistas.setdefault(artista, [artista, 0, 0])
            registro[1] += 1
            registro[2] += ms
        dia = dias.setdefault(fecha, [0, 0])
        dia[0] += 1
        dia[1] += ms
        if incluir_plataformas:
            plataforma = plataformas[_plataforma(plataforma)]
            plataforma[0] += 1
            plataforma[1] += ms

    def top(grupos):
        """Ordena nombres y cifras sin exponer claves internas."""
        return [{'nombre': n, 'reproducciones': c, 'tiempo_ms': t}
                for n, c, t in sorted(grupos.values(), key=lambda x: (-x[1], -x[2], x[0]))[:20]]

    salida = {'formato': FORMATO, 'version': 1, 'nivel': nivel,
              'periodo': {'desde': desde.isoformat() if desde else None,
                          'hasta': hasta.isoformat() if hasta else None, 'zona': zona},
              'opciones': {'plataformas': incluir_plataformas, 'incognito': incluir_incognito},
              'resumen': {'reproducciones': total, 'tiempo_ms': tiempo,
                          'dias_activos': len(dias), 'canciones': len(canciones),
                          'artistas': len(artistas)},
              'tops': {'canciones': top(canciones), 'artistas': top(artistas)}}
    if nivel != 'basico':
        salida['dias'] = [{'fecha': d.isoformat(), 'reproducciones': c, 'tiempo_ms': t}
                          for d, (c, t) in sorted(dias.items())]
    if incluir_plataformas:
        salida['plataformas'] = [{'nombre': p, 'reproducciones': c, 'tiempo_ms': t}
                                for p, (c, t) in sorted(plataformas.items())]
    return salida


def proyectar_evento(fila, zona: str, plataformas: bool, incognito: bool) -> dict:
    """Selecciona exclusivamente los campos del perfil completo."""
    instante, _, _, ms, nombre, artista, plataforma, privado = fila
    salida = {'instante': instante.astimezone(ZoneInfo(zona)).isoformat(),
              'cancion': _nombre(nombre), 'artista': _nombre(artista), 'ms': ms}
    if plataformas:
        salida['plataforma'] = _plataforma(plataforma)
    if incognito:
        salida['incognito'] = privado
    return salida


def _filas(conexion, desde, hasta, incluir_incognito: bool):
    """Lee una instantánea con un cursor de servidor para limitar la memoria."""
    with conexion.cursor(name='portatil_eventos') as cursor:
        cursor.itersize = 2000
        cursor.execute("""
            SELECT instante, fecha, id_cancion, ms, nombre, artista, plataforma, incognito
            FROM procesamiento.evento
            WHERE (%s::date IS NULL OR fecha >= %s) AND (%s::date IS NULL OR fecha <= %s)
              AND (%s OR incognito IS NOT TRUE)
            ORDER BY instante, hash_evento
        """, (desde, desde, hasta, hasta, incluir_incognito))
        yield from cursor


@contextmanager
def _archivo_nuevo(ruta: Path):
    """Publica un archivo completo sin reemplazar destinos existentes."""
    temporal = None
    try:
        with NamedTemporaryFile(mode='w', encoding='utf-8', dir=ruta.parent,
                                delete=False) as archivo:
            temporal = Path(archivo.name)
            yield archivo
            archivo.flush()
            os.fsync(archivo.fileno())
        if os.name == 'nt':
            os.rename(temporal, ruta)
        else:
            os.link(temporal, ruta)
    finally:
        if temporal is not None:
            temporal.unlink(missing_ok=True)


def exportar_portatil(nivel: str = 'social', desde=None, hasta=None,
                       incluir_plataformas: bool = False, incluir_incognito: bool = False,
                       salida: Path | None = None, vista_previa: bool = False) -> dict:
    """Previsualiza o escribe una publicación coherente sin modificar la base."""
    if nivel not in NIVELES or (desde and hasta and desde > hasta):
        raise ValueError('Nivel o intervalo de exportación inválido.')
    if vista_previa == (salida is not None):
        raise ValueError('Elige una vista previa o un archivo de salida nuevo.')
    with gestionar_conexion() as conexion:
        with conexion.cursor() as cursor:
            cursor.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
            cursor.execute('SELECT zona FROM procesamiento.publicacion WHERE id')
            fila = cursor.fetchone()
            if not fila:
                raise ValueError('Primero genera una publicación local con procesar ejecutar.')
            zona = fila[0]
            cursor.execute('SELECT EXISTS (SELECT 1 FROM procesamiento.cambio_raw)')
            if cursor.fetchone()[0]:
                raise ValueError('Hay correcciones pendientes. '
                                 'Completa el procesamiento antes de exportar.')
        cabecera = resumir_portatil(_filas(conexion, desde, hasta, incluir_incognito),
            nivel, desde, hasta, zona, incluir_plataformas, incluir_incognito)
        if vista_previa:
            muestra = []
            if nivel == 'completo':
                filas = _filas(conexion, desde, hasta, incluir_incognito)
                try:
                    for fila in filas:
                        muestra.append(proyectar_evento(
                            fila, zona, incluir_plataformas, incluir_incognito))
                        if len(muestra) == 3:
                            break
                finally:
                    filas.close()
            return {'vista_previa': True, 'contenido': cabecera, 'eventos_muestra': muestra}
        with _archivo_nuevo(salida) as archivo:
            if nivel != 'completo':
                json.dump(cabecera, archivo, ensure_ascii=False, separators=(',', ':'))
            else:
                archivo.write('{')
                for clave, valor in cabecera.items():
                    archivo.write(json.dumps(clave) + ':' +
                                  json.dumps(valor, ensure_ascii=False) + ',')
                archivo.write('"eventos":[')
                separador = ''
                for fila in _filas(conexion, desde, hasta, incluir_incognito):
                    archivo.write(separador + json.dumps(proyectar_evento(
                        fila, zona, incluir_plataformas, incluir_incognito), ensure_ascii=False))
                    separador = ','
                archivo.write(']}')
    return {'exportado': True, 'nivel': nivel,
            'reproducciones': cabecera['resumen']['reproducciones']}
