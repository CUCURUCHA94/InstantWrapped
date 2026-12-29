"""Catálogo, reglas privadas, evaluación y presentación de logros musicales."""
from collections import defaultdict
from datetime import date, timedelta, timezone
import json
from pathlib import Path
import re

from src.backend.analisis.datos_personales import origen_comun
from src.backend.analisis.estado_personal import RANURAS, _texto
from src.backend.analisis.sesiones_personales import fecha_local


## -- ## -- ## -- ## --| CATALOGO Y VALIDACION DE REGLAS PRIVADAS |-- ## -- ## -- ## -- ##
_LIMITE_SIN_DURACION_MS = 30 * 60 * 1000
CONJUNTOS = {'canciones', 'artistas', 'albumes', 'generos', 'origenes', 'decadas',
             'colaboraciones', 'dias', 'meses', 'anios', 'coincidencias_horarias'}
SUMAS = {'escuchas', 'escuchas_completas', 'minutos'}
HISTORICAS = {'racha', 'ausencia_dias', 'dias_por_cancion', 'dias_por_artista'}
PERIODOS = {'dia', 'sesion', 'mes', 'anio', 'historial'}
METRICAS = CONJUNTOS | SUMAS | HISTORICAS
RUTA_PRIVADA = Path(__file__).resolve().parents[3] / 'config' / 'logros_privados.json'
LIMITE_CATALOGO = 1024 * 1024


def _niveles(prefijo: str, metas: tuple[int, ...], plural: str, singular: str = '') -> list:
    """Conserva las cinco columnas y los IDs de cada nivel del catálogo."""
    filas = []
    for nivel, meta in enumerate(metas, 1):
        cantidad = f'{meta:,}'.replace(',', '.')
        titulo = f'{cantidad} {singular if meta == 1 else plural}'
        filas.append((f'{prefijo}_{nivel:02d}', titulo, meta, None, None))
    return filas


METAS = {
    'canciones': _niveles('cancion', (100, 500, 1000, 2000, 4000, 6000, 8000, 10000),
                          'canciones distintas'),
    'artistas': _niveles('artista', (10, 50, 100, 250, 500, 1000, 1500, 2000),
                         'artistas distintos'),
    'albumes': _niveles('album', (15, 30, 45, 60, 80, 100, 125, 150),
                        'álbumes distintos'),
    'generos': _niveles('genero', (1, 10, 35, 75, 110, 150, 200, 250),
                        'géneros musicales', 'género musical'),
    'decadas': _niveles('decada', (1, 2, 3, 4, 5, 6, 7, 8),
                        'décadas musicales', 'década musical'),
    'origenes': _niveles('origen', (1, 5, 10, 20, 30, 45, 60, 80),
                         'orígenes musicales', 'origen musical'),
    'colaboraciones': _niveles('colaboracion', (10, 25, 50, 100, 250, 500, 750, 1000),
                               'colaboraciones distintas'),
    'completos': _niveles('album_completo', (2, 5, 10, 20, 35, 50, 75, 100),
                          'álbumes completos'),
    'retornos': _niveles('retorno', (5, 15, 30, 60, 125, 250, 500, 1000),
                         'reencuentros musicales'),
    'estrenos': _niveles('estreno', (1, 3, 5, 10, 25, 50, 75, 100),
                         'canciones escuchadas en su estreno', 'canción escuchada en su estreno'),
    'dias': _niveles('dia', (7, 30, 90, 180, 365, 550, 800, 1095),
                     'días de escucha'),
    'meses': _niveles('mes', (1, 3, 6, 12, 18, 30, 42, 54),
                      'meses de escucha', 'mes de escucha'),
    'anios': _niveles('anio', (1, 2, 3, 4, 5, 6, 7, 8),
                      'años de escucha', 'año de escucha'),
    'racha': _niveles('racha', (1, 7, 30, 90, 180, 365, 550, 730),
                      'días seguidos', 'día seguido'),
    'minutos': _niveles('minuto', (60, 600, 3000, 15000, 60000, 150000, 300000, 600000),
                        'minutos de escucha'),
    'dias_por_cancion': _niveles('dia_por_cancion', (1, 7, 30, 90, 180, 365, 730, 1095),
                                 'días con una canción', 'día con una canción'),
    'dias_por_artista': _niveles('dia_por_artista', (1, 7, 30, 90, 180, 365, 730, 1095),
                                 'días con un artista', 'día con un artista'),
    'artistas_dia': _niveles('artista_dia', (5, 10, 20, 40, 75, 100, 125, 150),
                             'artistas en un día'),
    'canciones_sesion': _niveles('cancion_sesion', (10, 20, 35, 50, 75, 100, 150, 200),
                                 'canciones distintas en una sesión'),
    'sesiones': _niveles('sesion', (10, 50, 200, 500, 1500, 3000, 5000, 8000),
                         'sesiones distintas'),
    'reproducciones': _niveles('reproduccion', (100, 1000, 5000, 15000, 30000, 60000, 100000, 150000),
                               'reproducciones'),
    'noches': _niveles('noche', (1, 5, 15, 40, 90, 200, 350, 500),
                       'noches de escucha', 'noche de escucha'),
    'mananas': _niveles('manana', (1, 5, 15, 40, 120, 300, 550, 800),
                        'madrugadas de escucha', 'madrugada de escucha'),
    'fines_semana': _niveles('fin_semana', (1, 5, 15, 40, 120, 210, 300, 400),
                             'días de fin de semana con música', 'día de fin de semana con música'),
}

SECRETOS = {}
ESPECIALES = {
    'cambio_de_anio': ('ultrasecreto', 'Primer compás', 1, {}, None),
    'hora_espejo': ('secreto', 'Hora espejo', 1, {}, 'Una coincidencia aparece en el reloj.'),
    'hora_2222': ('secreto', 'Doble veintidós', 1, {}, 'Unos números poco habituales coinciden.'),
    'hora_1234': ('secreto', 'En orden', 1, {}, 'El reloj marca una secuencia inesperada.'),
    'fecha_espejo': ('secreto', 'Día duplicado', 1, {}, 'La fecha tiene una pequeña simetría.'),
    'viernes_trece': ('secreto', 'Viernes 13', 1, {}, 'Una fecha popular para las casualidades.'),
    'ultimo_minuto': ('ultrasecreto', 'Último minuto', 1, {}, None),
    'dia_bisiesto': ('ultrasecreto', 'Año intercalado', 1, {}, None),
}
ULTRASECRETOS = {
    clave for clave, (clase, *_resto) in ESPECIALES.items() if clase == 'ultrasecreto'
}
EXPLICACIONES_ESPECIALES = {
    'cambio_de_anio': 'La escucha se registró el 1 de enero durante la hora 00.',
    'hora_espejo': 'La escucha se registró a las 11:11.',
    'hora_2222': 'La escucha se registró a las 22:22.',
    'hora_1234': 'La escucha se registró a las 12:34.',
    'fecha_espejo': 'El día y el mes coincidían en la fecha de escucha.',
    'viernes_trece': 'La fecha de escucha cayó en viernes 13.',
    'ultimo_minuto': 'La escucha se registró el 31 de diciembre a las 23:59.',
    'dia_bisiesto': 'La escucha se registró el 29 de febrero.',
}

REGLAS = {clave: campo for campo, filas in METAS.items()
          for clave, *_ in filas}
REGLAS.update({
    'cambio_de_anio': 'momento_anio_nuevo',
    'hora_espejo': 'momento_espejo',
    'hora_2222': 'momento_2222',
    'hora_1234': 'momento_1234',
    'fecha_espejo': 'momento_fecha_espejo',
    'viernes_trece': 'momento_viernes_trece',
    'ultimo_minuto': 'momento_ultimo_minuto',
    'dia_bisiesto': 'momento_bisiesto',
})
CATALOGO = {
    clave: ('ultrasecreto' if clave in ULTRASECRETOS else
            'secreto' if clave in SECRETOS else 'normal',
            titulo, meta, ({ranura: premio} if ranura and premio else {}), SECRETOS.get(clave))
    for filas in METAS.values()
    for clave, titulo, meta, ranura, premio in filas
}
CATALOGO.update(ESPECIALES)
POR_CAMPO = {campo: [clave for clave, regla in REGLAS.items() if regla == campo]
             for campo in set(REGLAS.values())}


def _entero(valor):
    """Acepta metas enteras positivas dentro de un límite razonable."""
    return type(valor) is int and 0 < valor <= 10000000


def _validar_regla(regla):
    """Comprueba una regla declarativa sin ejecutar contenido del archivo."""
    campos = {'id', 'clase', 'titulo', 'metrica', 'periodo', 'unidad', 'meta',
              'umbral', 'recompensas', 'pista', 'oculto', 'explicacion'}
    if not isinstance(regla, dict) or set(regla) - campos:
        raise ValueError
    clave = regla.get('id')
    if (not isinstance(clave, str) or not re.fullmatch(r'[a-z][a-z0-9_]{2,63}', clave)
            or clave in CATALOGO or not _texto(regla.get('titulo'))
            or regla.get('clase') not in ('normal', 'secreto', 'ultrasecreto')
            or not _texto(regla.get('explicacion'))
            or regla.get('metrica') not in METRICAS or regla.get('periodo') not in PERIODOS
            or regla.get('unidad') not in ('maximo', 'periodos', 'exactos')
            or not _entero(regla.get('meta'))):
        raise ValueError
    if regla['metrica'] in HISTORICAS and regla['periodo'] != 'historial':
        raise ValueError
    if not isinstance(regla.get('oculto', True), bool):
        raise ValueError
    if regla['unidad'] in ('periodos', 'exactos'):
        if regla['periodo'] == 'historial' or not _entero(regla.get('umbral')):
            raise ValueError
    elif regla.get('umbral') is not None:
        raise ValueError
    premios = regla.get('recompensas')
    if (not isinstance(premios, dict) or set(premios) - set(RANURAS)
            or not all(_texto(v) for v in premios.values())):
        raise ValueError
    if regla['clase'] == 'secreto':
        if not _texto(regla.get('pista')):
            raise ValueError
    elif regla.get('pista') is not None:
        raise ValueError
    return clave


def leer_logros_privados(ruta: Path | None = None) -> dict:
    """Lee el catálogo local si existe y rechaza reglas inválidas o repetidas."""
    ruta = ruta or RUTA_PRIVADA
    if not ruta.exists():
        return {}
    try:
        if ruta.is_symlink() or not ruta.is_file() or ruta.stat().st_size > LIMITE_CATALOGO:
            raise ValueError
        datos = json.loads(ruta.read_text(encoding='utf-8'))
        if (not isinstance(datos, dict) or datos.get('formato') != 1
                or not isinstance(datos.get('logros'), list) or len(datos['logros']) > 1000):
            raise ValueError
        resultado = {}
        for regla in datos['logros']:
            clave = _validar_regla(regla)
            if clave in resultado:
                raise ValueError
            resultado[clave] = regla
        return resultado
    except (OSError, UnicodeError, ValueError, TypeError) as error:
        raise ValueError('El catálogo local de logros no es válido') from error


def catalogo_con_privados(privados: dict | None) -> dict:
    """Añade las definiciones locales al catálogo público."""
    catalogo = dict(CATALOGO)
    for clave, regla in (privados or {}).items():
        catalogo[clave] = (regla['clase'], regla['titulo'], regla['meta'],
                           regla['recompensas'], regla.get('pista'))
    return catalogo


## -- ## -- ## -- ## --| TIEMPO DE ESCUCHA Y LOGROS AVANZADOS |-- ## -- ## -- ## -- ##
def _duracion_conocida(cancion: dict) -> int | None:
    duracion = cancion.get('duracion_ms')
    if isinstance(duracion, int) and not isinstance(duracion, bool) and duracion > 0:
        return duracion
    return None


def _tiempo_escucha(evento, cancion: dict) -> int:
    """Limita tiempos anómalos usando la duración conocida o treinta minutos."""
    return min(max(evento.ms or 0, 0), _duracion_conocida(cancion) or _LIMITE_SIN_DURACION_MS)


def _intervalo(evento, cancion, ultimo_fin):
    """Descarta intervalos solapados o duraciones inverosímiles."""
    if not evento.valido or not evento.ms or evento.ms <= 0 or evento.ms > 86400000:
        return None
    duracion = _duracion_conocida(cancion)
    limite = duracion or _LIMITE_SIN_DURACION_MS
    if evento.ms > (max(limite * 1.1, limite + 10000) if duracion else limite):
        return None
    milisegundos = min(evento.ms, limite)
    fin = evento.instante.astimezone(timezone.utc)
    try:
        inicio = fin - timedelta(milliseconds=milisegundos)
    except OverflowError:
        return None
    if ultimo_fin is not None and inicio < ultimo_fin:
        return None
    return fin, milisegundos


def _dia_identidad(tabla, ident, dia):
    """Devuelve los días distintos de escucha de una identidad."""
    ultimo, cantidad = tabla.get(ident, (None, 0))
    if ultimo != dia:
        cantidad += 1
        tabla[ident] = (dia, cantidad)
    return cantidad


def _datos_evento(evento, descripcion, dia, estado, zona):
    """Extrae valores de evidencia y actualiza las métricas históricas."""
    cancion = descripcion['cancion']['id']
    artistas = {a['id'] for a in descripcion['artistas']}
    album = descripcion.get('album')
    anio = descripcion.get('anio_primera_publicacion')
    momento = evento.instante.astimezone(zona)
    coincidencias = ({'11:11'} if (momento.hour, momento.minute) == (11, 11) else set())
    if (momento.hour, momento.minute) == (22, 22):
        coincidencias.add('22:22')
    anterior = estado['ultimas'].get(cancion)
    ausencia = (dia - anterior).days if anterior else 0
    estado['ultimas'][cancion] = dia
    if dia != estado['dia']:
        estado['racha'] = (estado['racha'] + 1 if estado['dia']
                           and (dia - estado['dia']).days == 1 else 1)
        estado['dia'] = dia
    dias_artista = max((_dia_identidad(estado['artistas'], a, dia) for a in artistas), default=0)
    return {
        'canciones': {cancion}, 'artistas': artistas, 'albumes': {album['id']} if album else set(),
        'generos': set(descripcion['generos']), 'origenes': {origen_comun(p) for p in descripcion['paises']},
        'decadas': {anio // 10 * 10} if anio and 0 < anio <= dia.year else set(),
        'colaboraciones': {cancion} if len(artistas) >= 2 else set(),
        'dias': {dia}, 'meses': {(dia.year, dia.month)}, 'anios': {dia.year},
        'coincidencias_horarias': coincidencias,
        'escuchas': 1, 'escuchas_completas': int(evento.completo is True),
        'racha': estado['racha'], 'ausencia_dias': ausencia,
        'dias_por_cancion': _dia_identidad(estado['canciones'], cancion, dia),
        'dias_por_artista': dias_artista,
    }


def _periodos(evento, dia):
    """Identifica grupos locales y sesiones previamente calculadas."""
    return {'historial': 0, 'dia': dia, 'mes': (dia.year, dia.month),
            'anio': dia.year, 'sesion': evento.sesion if evento.sesion > 0 else None}


def _actualizar_valor(valores, metrica, dato):
    """Acumula conjuntos, sumas o máximos según el tipo de métrica."""
    if metrica in CONJUNTOS:
        conjunto = valores.setdefault(metrica, set())
        anterior = len(conjunto)
        conjunto.update(dato)
        return anterior, len(conjunto)
    anterior = valores.get(metrica, 0)
    nuevo = anterior + dato if metrica in SUMAS else max(anterior, dato)
    valores[metrica] = nuevo
    if metrica == 'minutos':
        return anterior // 60000, nuevo // 60000
    return anterior, nuevo


def evaluar_avanzados(eventos, descripciones, zona, privados):
    """Calcula fechas y progreso sin contar intervalos incompatibles."""
    reglas = defaultdict(lambda: defaultdict(list))
    for clave, regla in privados.items():
        reglas[regla['periodo']][regla['metrica']].append((clave, regla))
    grupos, encontrados = {}, {}
    progreso = dict.fromkeys(privados, 0)
    estado = {'ultimas': {}, 'canciones': {}, 'artistas': {}, 'dia': None, 'racha': 0}
    ultimo_fin = None

    def cerrar_periodo(periodo, grupo):
        """Evalúa condiciones exactas cuando un día, sesión, mes o año termina."""
        _, valores, ultimo_dia = grupo
        if ultimo_dia is None:
            return
        for metrica, metas in reglas.get(periodo, {}).items():
            valor = valores.get(metrica)
            if valor is None:
                continue
            cantidad = len(valor) if isinstance(valor, set) else valor
            for clave, regla in metas:
                if regla['unidad'] != 'exactos' or cantidad != regla['umbral']:
                    continue
                progreso[clave] += 1
                if clave not in encontrados and progreso[clave] >= regla['meta']:
                    encontrados[clave] = {
                        'fecha': ultimo_dia.isoformat(), 'clase': regla['clase'],
                        'titulo': regla['titulo'], 'recompensas': dict(regla['recompensas']),
                        'explicacion': regla['explicacion'],
                        'contexto': {'tipo': 'periodo', 'periodo': periodo,
                                     'fecha': ultimo_dia.isoformat()}}

    for evento in eventos:
        descripcion = descripciones[evento.cancion]
        intervalo = _intervalo(evento, descripcion['cancion'], ultimo_fin)
        if intervalo is None:
            continue
        ultimo_fin, milisegundos = intervalo
        dia = fecha_local(evento, zona)
        datos = _datos_evento(evento, descripcion, dia, estado, zona)
        datos['minutos'] = milisegundos
        periodos = _periodos(evento, dia)
        for periodo, metricas in reglas.items():
            identificador = periodos[periodo]
            grupo = grupos.get(periodo)
            if grupo is not None and grupo[0] != identificador:
                cerrar_periodo(periodo, grupo)
                grupos.pop(periodo)
            if identificador is None:
                continue
            if periodo not in grupos:
                grupos[periodo] = (identificador, {}, dia)
            _, valores, _ = grupos[periodo]
            grupos[periodo] = (identificador, valores, dia)
            for metrica, metas in metricas.items():
                anterior, nuevo = _actualizar_valor(valores, metrica, datos[metrica])
                if nuevo <= anterior:
                    continue
                for clave, regla in metas:
                    if regla['unidad'] == 'maximo':
                        progreso[clave] = max(progreso[clave], nuevo)
                    elif anterior < regla['umbral'] <= nuevo:
                        if regla['unidad'] == 'exactos':
                            continue
                        progreso[clave] += 1
                    if clave not in encontrados and progreso[clave] >= regla['meta']:
                        encontrados[clave] = {
                            'fecha': dia.isoformat(), 'clase': regla['clase'],
                            'titulo': regla['titulo'], 'recompensas': dict(regla['recompensas']),
                            'explicacion': regla['explicacion'],
                            'contexto': {'tipo': 'periodo', 'periodo': periodo,
                                         'fecha': dia.isoformat()}}
    for periodo, grupo in grupos.items():
        cerrar_periodo(periodo, grupo)
    return encontrados, {k: min(v, privados[k]['meta']) for k, v in progreso.items()}


## -- ## -- ## -- ## --| EVALUACION CONJUNTA Y PRESENTACION DE RESULTADOS |-- ## -- ## -- ## -- ##
def _registrar_album(album: dict, clave: str, dia: date, ediciones: dict,
                     pistas_album: dict, registrar) -> None:
    """Separa las pistas escuchadas por edición antes de completar un álbum."""
    ficha = {'tipo': 'album', 'id': album['id'], 'nombre': album['nombre']}
    registrar('albumes', album['id'], dia, ficha)
    edicion = ediciones.get(album['edicion'])
    if not edicion or not edicion['lista_completa'] or not clave.startswith('mb:'):
        return
    esperadas = {'mb:' + p for p in edicion['pistas']}
    if clave not in esperadas:
        return
    escuchadas = pistas_album.setdefault((album['id'], album['edicion']), set())
    escuchadas.add(clave)
    if esperadas and len(esperadas) == len(edicion['pistas']) and esperadas <= escuchadas:
        registrar('completos', album['id'], dia, ficha)


def evaluar_logros(eventos: list, descripciones: dict, zona, ediciones: dict,
                   privados: dict | None = None) -> dict:
    """Evalúa hitos cronológicos sobre escuchas válidas y evidencia disponible."""
    vistos = {campo: set() for campo in POR_CAMPO}
    maximos = dict.fromkeys(POR_CAMPO, 0)
    encontrados, ultimas, pistas_album = {}, {}, {}
    dias_cancion, dias_artista = {}, {}
    artistas_dia, canciones_sesion = set(), set()
    dia_anterior = sesion_anterior = None
    racha = milisegundos = 0

    def alcanzar(campo: str, cantidad: int, dia: date, contexto: dict) -> None:
        """Registra el primer instante en que se alcanza cada meta."""
        if cantidad <= maximos[campo]:
            return
        maximos[campo] = cantidad
        for clave in POR_CAMPO[campo]:
            clase, titulo, meta, recompensas, _ = CATALOGO[clave]
            if clave not in encontrados and cantidad >= meta:
                encontrados[clave] = {'fecha': dia.isoformat(), 'clase': clase,
                    'titulo': titulo, 'recompensas': dict(recompensas),
                    'contexto': dict(contexto)}

    def registrar(campo: str, valor: str, dia: date, contexto: dict) -> None:
        """Cuenta identidades distintas, incluso si se escuchan repetidamente."""
        if valor not in vistos[campo]:
            vistos[campo].add(valor)
            alcanzar(campo, len(vistos[campo]), dia, contexto)

    def contar_dias(campo: str, tabla: dict, ident: str, dia: date,
                    contexto: dict) -> None:
        """Cuenta como máximo una escucha por identidad y día local."""
        ultimo, cantidad = tabla.get(ident, (None, 0))
        if ultimo != dia:
            tabla[ident] = (dia, cantidad + 1)
            alcanzar(campo, cantidad + 1, dia, contexto)

    def registrar_fecha(evento, dia: date) -> None:
        """Actualiza días, rachas y franjas en la zona elegida."""
        nonlocal dia_anterior, racha
        if dia != dia_anterior:
            racha = racha + 1 if dia_anterior and (dia - dia_anterior).days == 1 else 1
            artistas_dia.clear()
            dia_anterior = dia
            contexto = {'tipo': 'dia', 'fecha': dia.isoformat()}
            registrar('dias', dia.isoformat(), dia, contexto)
            registrar('meses', dia.strftime('%Y-%m'), dia, contexto)
            registrar('anios', str(dia.year), dia, contexto)
            alcanzar('racha', racha, dia, contexto)
            if dia.weekday() >= 5:
                registrar('fines_semana', dia.isoformat(), dia, contexto)
        hora = evento.instante.astimezone(zona).hour
        contexto = {'tipo': 'dia', 'fecha': dia.isoformat()}
        if hora < 5:
            registrar('noches', dia.isoformat(), dia, contexto)
        elif hora < 8:
            registrar('mananas', dia.isoformat(), dia, contexto)

    def registrar_sesion(evento, clave: str, dia: date) -> None:
        """Cuenta canciones diferentes dentro de una misma sesión."""
        nonlocal sesion_anterior
        if evento.sesion > 0:
            if evento.sesion != sesion_anterior:
                canciones_sesion.clear()
                sesion_anterior = evento.sesion
            canciones_sesion.add(clave)
            alcanzar('canciones_sesion', len(canciones_sesion), dia, {'tipo': 'sesion'})

    ordenados = sorted(eventos, key=lambda e: (e.instante.astimezone(timezone.utc), e.id))
    for evento in ordenados:
        if not evento.valido:
            continue
        dia = fecha_local(evento, zona)
        d = descripciones[evento.cancion]
        cancion = d['cancion']
        clave = cancion['id']
        contexto = {'tipo': 'cancion', 'id': clave, 'nombre': cancion['nombre']}
        registrar('reproducciones', str(evento.id), dia,
                  {'tipo': 'reproduccion', 'nombre': cancion['nombre']})
        nueva = clave not in vistos['canciones']
        registrar('canciones', clave, dia, contexto)
        if clave in ultimas and (dia - ultimas[clave]).days >= 180:
            registrar('retornos', clave, dia, contexto)
        ultimas[clave] = dia
        contar_dias('dias_por_cancion', dias_cancion, clave, dia, contexto)

        registrar_fecha(evento, dia)
        momento = evento.instante.astimezone(zona)
        if dia.month == 1 and dia.day == 1 and momento.hour == 0:
            alcanzar('momento_anio_nuevo', 1, dia,
                     {'tipo': 'momento', 'fecha': dia.isoformat()})
        if momento.hour == 11 and momento.minute == 11:
            alcanzar('momento_espejo', 1, dia,
                     {'tipo': 'momento', 'fecha': dia.isoformat()})
        if momento.hour == 22 and momento.minute == 22:
            alcanzar('momento_2222', 1, dia,
                     {'tipo': 'momento', 'fecha': dia.isoformat()})
        if dia.month == 2 and dia.day == 29:
            alcanzar('momento_bisiesto', 1, dia,
                     {'tipo': 'momento', 'fecha': dia.isoformat()})
        if momento.hour == 12 and momento.minute == 34:
            alcanzar('momento_1234', 1, dia,
                     {'tipo': 'momento', 'fecha': dia.isoformat()})
        if dia.day == dia.month:
            alcanzar('momento_fecha_espejo', 1, dia,
                     {'tipo': 'momento', 'fecha': dia.isoformat()})
        if dia.weekday() == 4 and dia.day == 13:
            alcanzar('momento_viernes_trece', 1, dia,
                     {'tipo': 'momento', 'fecha': dia.isoformat()})
        if dia.month == 12 and dia.day == 31 and momento.hour == 23 and momento.minute == 59:
            alcanzar('momento_ultimo_minuto', 1, dia,
                     {'tipo': 'momento', 'fecha': dia.isoformat()})
        if evento.sesion > 0:
            registrar('sesiones', str(evento.sesion), dia,
                      {'tipo': 'sesion', 'id': str(evento.sesion)})
        registrar_sesion(evento, clave, dia)
        milisegundos += _tiempo_escucha(evento, cancion)
        alcanzar('minutos', milisegundos // 60000, dia, {'tipo': 'tiempo'})
        for artista in d['artistas']:
            ident = artista['id']
            ficha = {'tipo': 'artista', 'id': ident, 'nombre': artista['nombre']}
            registrar('artistas', ident, dia, ficha)
            contar_dias('dias_por_artista', dias_artista, ident, dia, ficha)
            artistas_dia.add(ident)
            alcanzar('artistas_dia', len(artistas_dia), dia, {'tipo': 'dia',
                     'fecha': dia.isoformat()})
        if len({a['id'] for a in d['artistas']}) >= 2:
            registrar('colaboraciones', clave, dia, contexto)
        for genero in d['generos']:
            registrar('generos', genero, dia, {'tipo': 'genero', 'id': genero})
        for origen in d['paises']:
            registrar('origenes', origen_comun(origen), dia, {'tipo': 'origen_artista', 'id': origen})
        anio = d['anio_primera_publicacion']
        if anio and 0 < anio <= dia.year:
            decada = anio // 10 * 10
            registrar('decadas', str(decada), dia, {'tipo': 'decada', 'anio': decada})
        if d['album']:
            _registrar_album(d['album'], clave, dia, ediciones, pistas_album, registrar)
        if nueva and cancion.get('primera_publicacion') == dia.isoformat():
            registrar('estrenos', clave, dia, contexto)

    progreso = {clave: min(maximos[campo], CATALOGO[clave][2])
                for clave, campo in REGLAS.items()}
    if privados:
        nuevos, avance = evaluar_avanzados(ordenados, descripciones, zona, privados)
        encontrados.update(nuevos)
        progreso.update(avance)
    return {'encontrados': encontrados, 'progreso': progreso}


def conservar_logros(guardados: dict, encontrados: dict) -> dict:
    """Reevalúa extras y descarta IDs antiguos que ya no están en el catálogo."""
    resultado = {k: {**v, 'recompensas': {}} for k, v in guardados.items()
                 if k in CATALOGO and (REGLAS.get(k) not in ('generos', 'origenes')
                     or k.endswith('_01') or v.get('titulo') == CATALOGO[k][1])}
    for clave, nuevo in encontrados.items():
        anterior = resultado.get(clave)
        if anterior is None:
            resultado[clave] = {**nuevo, 'recompensas': {}}
        elif nuevo['fecha'] < anterior['fecha']:
            resultado[clave] = {**anterior, 'fecha': nuevo['fecha'],
                                'contexto': nuevo['contexto'], 'recompensas': {}}
    return resultado


def mostrar_logros(logros: dict, progreso: dict, fecha: date,
                   privados: dict | None = None) -> dict:
    """Oculta los ultrasecretos pendientes y da pistas de los secretos."""
    visibles = []
    catalogo = catalogo_con_privados(privados)
    vigentes = {k: v for k, v in logros.items() if v['fecha'] <= fecha.isoformat()}
    for clave, (clase, titulo, meta, _, pista) in catalogo.items():
        logro = vigentes.get(clave)
        if not logro and privados and clave in privados and privados[clave].get('oculto', True):
            continue
        if clase == 'ultrasecreto' and not logro:
            continue
        fila = {'id': clave, 'clase': clase, 'titulo': titulo, 'desbloqueado': bool(logro)}
        if logro:
            fila.update(fecha=logro['fecha'], contexto=logro['contexto'],
                        recompensas=logro['recompensas'])
            explicacion = logro.get('explicacion') or EXPLICACIONES_ESPECIALES.get(clave)
            if explicacion:
                fila['explicacion'] = explicacion
        elif clase == 'normal':
            fila.update(progreso=progreso.get(clave, 0), meta=meta)
        else:
            fila['pista'] = pista
        visibles.append(fila)
    if any(clase == 'ultrasecreto' and clave not in vigentes
           for clave, (clase, *_resto) in catalogo.items()):
        visibles.append({'id': 'ocultos_pendientes', 'clase': 'secreto',
                         'titulo': 'Por descubrir', 'desbloqueado': False})
    for clave, logro in vigentes.items():
        if (clave not in catalogo and not clave.startswith('adicional_')
                and not clave.startswith('bisiestos_nivel_')):
            visibles.append({'id': clave, **logro, 'desbloqueado': True})
    total = sum(v[0] != 'ultrasecreto' for v in catalogo.values())
    obtenidos = sum(1 for k, v in vigentes.items() if k in catalogo
                    and v['clase'] in ('normal', 'secreto'))
    return {'coleccion': {'obtenidos': obtenidos, 'total': total}, 'logros': visibles}
