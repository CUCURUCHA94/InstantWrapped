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
    evaluar_logros, mostrar_logros,
)
from src.backend.analisis.perfil_personal import construir_perfiles_anuales_web
from src.backend.analisis.personales import obtener_diversidad
from src.backend.analisis.resumen_personal import entidades_de_escucha, resumir
from src.backend.analisis.sesiones_personales import preparar
from src.backend.conexdb import gestionar_conexion
from src.backend.generar_panel import filas_logros

CATEGORIAS = ('artistas', 'canciones', 'albumes')
FORMATO = 'instantwrapped-portatil'
VERSION = 3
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


def _leer_historia(conexion, desde, hasta):
    """Recupera la selección publicada y la evidencia necesaria para el perfil."""
    historia = []
    with conexion.cursor(name='portatil_eventos') as cursor:
        cursor.itersize = 2000
        cursor.execute("""
            WITH seleccion AS (
                SELECT hash_evento, id_cancion, instante, ms, plataforma
                FROM procesamiento.evento
                WHERE (%s::date IS NULL OR fecha >= %s) AND (%s::date IS NULL OR fecha <= %s)
                  AND incognito IS NOT TRUE
            ), evidencia AS (
                SELECT DISTINCT ON (r.hash_evento) r.hash_evento, r.id_reproduccion,
                       r.ms_original, r.ms_tramo, r.id_contexto
                FROM analisis.v_reproduccion_efectiva r
                JOIN seleccion e USING (hash_evento, id_cancion)
                ORDER BY r.hash_evento, r.ts, r.id_reproduccion
            )
            SELECT e.instante, e.id_cancion, e.ms, e.plataforma, r.id_reproduccion,
                   r.ms_original, r.ms_tramo, c.skipped, c.reason_end
            FROM seleccion e LEFT JOIN evidencia r USING (hash_evento)
            LEFT JOIN analisis.dim_contexto c USING (id_contexto)
            ORDER BY e.instante, r.id_reproduccion
        """, (desde, desde, hasta, hasta))
        for instante, cancion, ms, plataforma, ident, original, tramo, salto, fin in cursor:
            if ident is None:
                raise ValueError('Publicación incompleta. Actualiza el historial antes de exportar.')
            historia.append(Escucha(ident, instante, cancion, ms, plataforma,
                                    salto, None, fin, None, ms_original=original, ms_tramo=tramo))
    return historia


def _catalogo(descripciones):
    """Cada entidad se identifica en el archivo por su posición, sin URI ni claves de la BD."""
    catalogo = {tipo: [] for tipo in CATEGORIAS}
    indices = {tipo: {} for tipo in CATEGORIAS}
    referencias = {}
    for clave, ficha in descripciones.items():
        referencias[clave] = []
        for tipo in CATEGORIAS:
            for entidad in entidades_de_escucha(ficha, tipo):
                nombre = _nombre(entidad['nombre'])
                if not nombre:
                    continue
                indice = indices[tipo].setdefault(entidad['id'], len(catalogo[tipo]))
                if indice == len(catalogo[tipo]):
                    dato = {'nombre': nombre}
                    if tipo == 'canciones':
                        creditos = [_nombre(a['nombre']) for a in ficha['artistas']]
                        artistas = ', '.join(filter(None, creditos))
                        if artistas:
                            dato['artista'] = artistas[:255]
                    catalogo[tipo].append(dato)
                referencias[clave].append((tipo, indice))
    return catalogo, referencias


def _sumar(contador, ms):
    contador[0] += 1
    contador[1] += ms


def _pico(contadores):
    """Desempata por el primer día u hora, como el resumen general."""
    indice = max(range(len(contadores)), key=contadores.__getitem__)
    return {'indice': indice, 'reproducciones': contadores[indice]}


def resumir_portatil(historia, descripciones, zona):
    """Agrega el historial una vez. Los periodos sin actividad no generan filas."""
    catalogo, referencias = _catalogo(descripciones)
    dias = set()
    meses, trimestres = {}, {}
    plataformas = defaultdict(lambda: [0, 0])
    semana = [0] * 7
    horas = [0] * 24
    tiempo = 0
    for evento in historia:
        local = evento.instante.astimezone(zona)
        fecha, ms = local.date(), evento.ms
        tiempo += ms
        mes = fecha.isoformat()[:7]
        grupo = meses.setdefault(mes, {'mes': mes, 'dias_activos': 0,
                                       'reproducciones': 0, 'tiempo_ms': 0})
        grupo['dias_activos'] += int(fecha not in dias)
        dias.add(fecha)
        grupo['reproducciones'] += 1
        grupo['tiempo_ms'] += ms
        _sumar(plataformas[_plataforma(evento.plataforma)], ms)
        semana[local.weekday()] += 1
        horas[local.hour] += 1
        periodo = f'{fecha.year:04d}-T{(fecha.month - 1) // 3 + 1}'
        if periodo not in trimestres:
            trimestres[periodo] = {tipo: defaultdict(lambda: [0, 0]) for tipo in CATEGORIAS}
        for tipo, indice in referencias[evento.cancion]:
            _sumar(trimestres[periodo][tipo][indice], ms)

    # La suma de los trimestres también proporciona el ranking global.
    bloques = []
    for periodo, grupos in sorted(trimestres.items()):
        bloques.append({'periodo': periodo, **{
            tipo: [[i, n, ms] for i, (n, ms) in datos.items()]
            for tipo, datos in grupos.items()}})
    return {
        'formato': FORMATO, 'version': VERSION, 'zona': zona.key,
        'resumen': {'reproducciones': len(historia), 'tiempo_ms': tiempo,
                    'dias_activos': len(dias), **{k: len(v) for k, v in catalogo.items()}},
        'meses': [meses[k] for k in sorted(meses)],
        'picos': {'dia': _pico(semana), 'hora': _pico(horas)} if historia else None,
        'plataformas': [{'nombre': p, 'reproducciones': n, 'tiempo_ms': ms}
                        for p, (n, ms) in sorted(plataformas.items())],
        'catalogo': catalogo, 'trimestres': bloques,
    }


def _tarjeta(eventos, descripciones, zona):
    """Totales y favoritos del año para crear las tres imágenes sin llamar a la API."""
    tarjeta = {'tiempo_ms': sum(e.ms for e in eventos)}
    for tipo in CATEGORIAS:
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


def identidad_portatil(historia, fichas, descripciones, zona, ediciones):
    """Aplica las reglas de Mi Wrapped exclusivamente a las reproducciones exportadas."""
    calidad = preparar(historia, fichas)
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
    evaluacion = evaluar_logros(historia, descripciones, zona, ediciones, {})
    visibles = mostrar_logros(evaluacion['encontrados'], evaluacion['progreso'], corte, {})
    ganados, pendientes = filas_logros(visibles)
    tarjetas = []
    for fila in ganados + pendientes:
        tarjeta = fila.model_dump(exclude_none=True)
        if fila.estado == 'conseguido':
            tarjeta.update(valor='Conseguido', unidad='numero')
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


def generar_portatil(*, desde=None, hasta=None, ediciones: Path | None = None) -> dict:
    """Lee una instantánea coherente y termina la transacción antes de calcular el informe."""
    if desde and hasta and desde > hasta:
        raise ValueError('El inicio del intervalo debe ser anterior o igual al final.')
    with gestionar_conexion(lectura_repetible=True) as conexion:
        with conexion.cursor() as cursor:
            cursor.execute('SELECT zona FROM procesamiento.publicacion WHERE id')
            fila = cursor.fetchone()
            if not fila:
                raise ValueError('Actualiza el historial antes de exportar.')
            zona = ZoneInfo(fila[0])
            cursor.execute('SELECT EXISTS (SELECT 1 FROM procesamiento.cambio_raw)')
            if cursor.fetchone()[0]:
                raise ValueError('Hay correcciones pendientes. Actualiza el historial antes de exportar.')
        historia = _leer_historia(conexion, desde, hasta)
        with conexion.cursor() as cursor:
            fichas = leer_catalogo(cursor, sorted({e.cancion for e in historia}))
    descripciones = describir_canciones(fichas)
    # Una instalación sin enriquecer puede tener solo el nombre importado de Spotify.
    for clave, ficha in fichas.items():
        principal = _nombre(ficha.get('artista_principal'))
        if principal and not descripciones[clave]['artistas']:
            descripciones[clave]['artistas'] = [
                {'id': 'nombre:' + principal.casefold(), 'nombre': principal, 'rol': 'principal_local',
                 'mbid': None}]
    informe = resumir_portatil(historia, descripciones, zona)
    informe['identidad'] = identidad_portatil(historia, fichas, descripciones, zona,
                                               leer_ediciones(ediciones))
    return informe


def exportar_portatil(*, salida: Path | None = None, vista_previa: bool = False,
                       desde=None, hasta=None, ediciones: Path | None = None) -> dict:
    """Previsualiza o guarda el mismo informe que descarga la miniweb."""
    if vista_previa == (salida is not None):
        raise ValueError('Elige una vista previa o un archivo de salida nuevo.')
    informe = generar_portatil(desde=desde, hasta=hasta, ediciones=ediciones)
    if vista_previa:
        return {'vista_previa': True, 'contenido': informe}
    with _archivo_nuevo(salida) as archivo:
        json.dump(informe, archivo, ensure_ascii=False, separators=(',', ':'))
    return {'exportado': True, 'archivo': str(salida),
            'reproducciones': informe['resumen']['reproducciones']}
