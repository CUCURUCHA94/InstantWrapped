"""Evalúa metas privadas sobre escuchas cronológicamente compatibles."""
from collections import defaultdict
from datetime import timedelta, timezone

from src.backend.analisis.sesiones_personales import fecha_local

CONJUNTOS = {'canciones', 'artistas', 'albumes', 'generos', 'origenes', 'decadas',
             'colaboraciones', 'dias', 'meses', 'anios', 'coincidencias_horarias'}
SUMAS = {'escuchas', 'escuchas_completas', 'minutos'}
HISTORICAS = {'racha', 'ausencia_dias', 'dias_por_cancion', 'dias_por_artista'}
PERIODOS = {'dia', 'sesion', 'mes', 'anio', 'historial'}
METRICAS = CONJUNTOS | SUMAS | HISTORICAS


def _intervalo(evento, cancion, ultimo_fin):
    """Descarta intervalos solapados o duraciones inverosímiles."""
    if not evento.valido or not evento.ms or evento.ms <= 0 or evento.ms > 86400000:
        return None
    duracion = cancion.get('duracion_ms')
    conocida = isinstance(duracion, int) and not isinstance(duracion, bool) and duracion > 0
    limite = duracion if conocida else 1800000
    if evento.ms > (max(limite * 1.1, limite + 10000) if conocida else limite):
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
        'generos': set(descripcion['generos']), 'origenes': set(descripcion['paises']),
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
