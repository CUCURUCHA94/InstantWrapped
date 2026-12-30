"""Exporta proyecciones locales versionadas sin identificadores privados"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
from collections import defaultdict
from contextlib import contextmanager
from datetime import date
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from zoneinfo import ZoneInfo

from src.backend.analisis.datos_personales import (
    Escucha, describir_canciones, leer_catalogo, leer_ediciones,
)
from src.backend.analisis.identidad_logros import (
    evaluar_logros, leer_logros_privados, mostrar_logros,
)
from src.backend.analisis.perfil_personal import construir_perfiles_anuales_web
from src.backend.analisis.personales import obtener_diversidad
from src.backend.analisis.resumen_personal import resumir
from src.backend.analisis.sesiones_personales import preparar
from src.backend.conexdb import gestionar_conexion
from src.backend.generar_panel import filas_logros

NIVELES = ('basico', 'social', 'completo')
FORMATO = 'instantwrapped-portatil'
VERSION = 2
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

    salida = {'formato': FORMATO, 'version': VERSION, 'nivel': nivel,
              'periodo': {'desde': desde.isoformat() if desde else None,
                          'hasta': hasta.isoformat() if hasta else None, 'zona': zona},
              'opciones': {'plataformas': incluir_plataformas, 'incognito': incluir_incognito},
              'resumen': {'reproducciones': total, 'tiempo_ms': tiempo,
                          'dias_activos': len(dias), 'canciones': len(canciones),
                          'artistas': len(artistas)},
              'tops': {'canciones': top(canciones), 'artistas': top(artistas)}}
    if nivel != 'basico':
        meses = {}
        for dia, (cantidad, ms) in sorted(dias.items()):
            mes = dia.isoformat()[:7]
            grupo = meses.setdefault(mes, {'mes': mes, 'dias_activos': 0,
                                          'reproducciones': 0, 'tiempo_ms': 0})
            grupo['dias_activos'] += 1
            grupo['reproducciones'] += cantidad
            grupo['tiempo_ms'] += ms
        salida['meses'] = list(meses.values())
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


_SELECCION = """
    SELECT * FROM procesamiento.evento
    WHERE (%s::date IS NULL OR fecha >= %s) AND (%s::date IS NULL OR fecha <= %s)
      AND (%s OR incognito IS NOT TRUE)
"""


def _filas(conexion, desde, hasta, incluir_incognito: bool, historia=None):
    """Solo en la primera pasada recupera la evidencia para clasificar cada escucha."""
    with conexion.cursor(name='portatil_eventos') as cursor:
        cursor.itersize = 2000
        consulta = 'WITH seleccion AS (' + _SELECCION + ') '
        if historia is not None:
            consulta += """
                , evidencia AS (
                    SELECT DISTINCT ON (r.hash_evento) r.hash_evento, r.id_reproduccion,
                           r.ms_original, r.ms_tramo, r.id_contexto
                    FROM analisis.v_reproduccion_efectiva r
                    JOIN seleccion e USING (hash_evento, id_cancion)
                    ORDER BY r.hash_evento, r.ts, r.id_reproduccion
                )
                SELECT e.instante, e.fecha, e.id_cancion, e.ms, e.nombre, e.artista,
                       e.plataforma, e.incognito, r.id_reproduccion, r.ms_original,
                       r.ms_tramo, c.skipped, c.reason_end
                FROM seleccion e LEFT JOIN evidencia r USING (hash_evento)
                LEFT JOIN analisis.dim_contexto c USING (id_contexto)
                ORDER BY e.instante, r.id_reproduccion
            """
        else:
            consulta += """
                SELECT instante, fecha, id_cancion, ms, nombre, artista, plataforma, incognito
                FROM seleccion ORDER BY instante, hash_evento
            """
        cursor.execute(consulta, (desde, desde, hasta, hasta, incluir_incognito))
        for fila in cursor:
            if historia is not None:
                ident, original, tramo, salto, fin = fila[8:]
                if ident is None:
                    raise ValueError('Publicación incompleta. Vuelve a ejecutar procesar ejecutar.')
                historia.append(Escucha(ident, fila[0], fila[2], fila[3], None, salto,
                                        None, fin, None, ms_original=original, ms_tramo=tramo))
            yield fila[:8]


def _tarjeta(eventos, descripciones, zona):
    """Totales y favoritos del año para crear las tres imágenes sin llamar a la API."""
    tarjeta = {'tiempo_ms': sum(e.ms for e in eventos)}
    for tipo in ('artistas', 'canciones', 'albumes'):
        grupos = resumir(eventos, descripciones, tipo, zona)
        elegibles = [g for g in grupos.values() if g['reproducciones'] and _nombre(g['nombre'])]
        elegibles.sort(key=lambda g: (-g['reproducciones'], -g['tiempo_ms'], g['id']))
        limite = 3 if tipo == 'artistas' else 1
        tarjeta[tipo] = {'total': len(elegibles),
                         'top': [_nombre(g['nombre']) for g in elegibles[:limite]]}
    return tarjeta


def _distribuciones(historia, descripciones, zona):
    """Publica solo cuotas y etiquetas de las categorías musicales disponibles."""
    datos = obtener_diversidad(historia, descripciones, zona, 250)['diversidad']
    grupos = []
    for clave, titulo in [('generos', 'Géneros'), ('paises_origen', 'Países de origen'),
                          ('decadas', 'Décadas'), ('idiomas_obra', 'Idiomas de las obras')]:
        grupo = datos[clave]
        filas = []
        for item in grupo['distribucion']:
            etiqueta = _nombre(item.get('nombre') or item['valor'])
            if etiqueta:
                filas.append({'nombre': etiqueta, 'cuota': item['cuota']})
        if filas:
            grupos.append({'titulo': titulo, 'cobertura': grupo['cobertura'], 'filas': filas})
    return grupos


def identidad_portatil(historia, fichas, zona, ediciones, privados):
    """Aplica las reglas de Mi Wrapped exclusivamente a las reproducciones exportadas."""
    calidad = preparar(historia, fichas)
    descripciones = describir_canciones(fichas)
    corte = historia[-1].instante.astimezone(zona).date() if historia else date.min
    perfiles = construir_perfiles_anuales_web(historia, descripciones, zona, corte)
    por_anio = defaultdict(list)
    for evento in historia:
        por_anio[evento.instante.astimezone(zona).year].append(evento)
    for perfil in perfiles:
        perfil['tarjeta'] = _tarjeta(por_anio[perfil['anio']], descripciones, zona)
        # Ningún agregado necesita revelar el primer o último día de escucha.
        inicio, fin = perfil.pop('desde'), perfil.pop('hasta')
        perfil['parcial'] = (inicio != date(perfil['anio'], 1, 1)
                             or fin != date(perfil['anio'], 12, 31))
        if perfil['secundario'] is None:
            del perfil['secundario']
        perfil['avisos'] = [re.sub(r'desde el \d{2}/\d{2}/\d{4}', 'en parte del año', texto)
                            for texto in perfil['avisos']]
    evaluacion = evaluar_logros(historia, descripciones, zona, ediciones, privados)
    visibles = mostrar_logros(evaluacion['encontrados'], evaluacion['progreso'], corte, privados)
    ganados, pendientes = filas_logros(visibles)
    tarjetas = []
    for fila in ganados + pendientes:
        tarjeta = fila.model_dump(exclude_none=True)
        if fila.estado == 'conseguido':
            tarjeta.update(valor='Conseguido', unidad='numero')
        if privados:
            tarjeta['nombre'] = _nombre(fila.nombre) or 'Logro local'
            tarjeta['detalles'] = [d for d in tarjeta['detalles'] if _nombre(d['valor'])]
        tarjetas.append(tarjeta)
    return {
        'perfiles_anuales': perfiles,
        'distribuciones': _distribuciones(historia, descripciones, zona),
        'escuchas_validas': calidad.get('validas', 0),
        'bucles': sum(e.bucle for e in historia),
        'sesiones': len({e.sesion for e in historia if e.valido and e.sesion}),
        'logros': {**visibles['coleccion'], 'filas': tarjetas},
    }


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
                       salida: Path | None = None, vista_previa: bool = False, *,
                       incluir_logros_privados: bool = False, ediciones: Path | None = None) -> dict:
    """Previsualiza o escribe una publicación coherente sin modificar la base."""
    if nivel not in NIVELES or (desde and hasta and desde > hasta):
        raise ValueError('Nivel o intervalo de exportación inválido.')
    if vista_previa == (salida is not None):
        raise ValueError('Elige una vista previa o un archivo de salida nuevo.')
    with gestionar_conexion(lectura_repetible=True) as conexion:
        with conexion.cursor() as cursor:
            cursor.execute('SELECT zona FROM procesamiento.publicacion WHERE id')
            fila = cursor.fetchone()
            if not fila:
                raise ValueError('Primero genera una publicación local con procesar ejecutar.')
            zona = fila[0]
            cursor.execute('SELECT EXISTS (SELECT 1 FROM procesamiento.cambio_raw)')
            if cursor.fetchone()[0]:
                raise ValueError('Hay correcciones pendientes. '
                                 'Completa el procesamiento antes de exportar.')
        historia = []
        cabecera = resumir_portatil(_filas(conexion, desde, hasta, incluir_incognito, historia),
            nivel, desde, hasta, zona, incluir_plataformas, incluir_incognito)
        with conexion.cursor() as cursor:
            fichas = leer_catalogo(cursor, sorted({e.cancion for e in historia}))
        cabecera['opciones']['logros_privados'] = incluir_logros_privados
        cabecera['identidad'] = identidad_portatil(
            historia, fichas, ZoneInfo(zona), leer_ediciones(ediciones),
            leer_logros_privados() if incluir_logros_privados else {})
        del historia, fichas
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
