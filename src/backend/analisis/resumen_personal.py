"""Agrega favoritos, tendencias, récords y recuerdos a partir de escuchas clasificadas"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta, timezone
from math import sqrt
from zoneinfo import ZoneInfo

from src.backend.analisis.datos_personales import Escucha
from src.backend.analisis.sesiones_personales import fecha_local

PESOS = {'reproducciones': 25, 'tiempo_ms': 20, 'dias': 20, 'completas': 15,
         'permanencia': 10, 'bucles': 5, 'bajo_abandono': 5}


def entidades_de_escucha(descripcion: dict, tipo: str) -> list[dict]:
    """Devuelve las entidades acreditadas para una dimensión."""
    if tipo == 'canciones':
        return [descripcion['cancion']]
    if tipo == 'artistas':
        return descripcion['artistas']
    return [descripcion['album']] if descripcion['album'] else []


def resumir(eventos: list[Escucha], descripciones: dict, tipo: str,
            zona: ZoneInfo) -> dict:
    """Acumula tiempo positivo y cuenta escuchas válidas por entidad."""
    grupos = {}
    for e in eventos:
        dia = fecha_local(e, zona)
        for obj in entidades_de_escucha(descripciones[e.cancion], tipo):
            g = grupos.setdefault(obj['id'], {'id': obj['id'], 'nombre': obj['nombre'],
                'primera_escucha_personal': obj.get('primera_escucha_personal'),
                'primera_publicacion': obj.get('primera_publicacion'),
                'fecha_edicion': obj.get('fecha_edicion'),
                'reproducciones': 0, 'tiempo_ms': 0, 'dias': set(), 'completas': 0,
                'duracion_conocida': 0, 'bucles': 0, 'saltos': 0,
                'abandono_conocido': 0, 'duracion_suma_ms': 0,
                'duracion_muestras': 0, 'meses': set(), 'primera': None, 'ultima': None})
            g['tiempo_ms'] += e.ms
            if e.salto is not None:
                g['abandono_conocido'] += 1
                g['saltos'] += int(e.salto)
            if not e.valido:
                continue
            g['reproducciones'] += 1
            g['dias'].add(dia)
            g['meses'].add((dia.year, dia.month))
            g['primera'] = min(g['primera'] or dia, dia)
            g['ultima'] = max(g['ultima'] or dia, dia)
            g['bucles'] += int(e.bucle)
            if e.completo is not None:
                g['duracion_conocida'] += 1
                g['completas'] += int(e.completo)
                duracion = descripciones[e.cancion]['cancion']['duracion_ms']
                g['duracion_suma_ms'] += duracion
                g['duracion_muestras'] += 1
    return grupos


def _puntuacion(grupo: dict, maximos: dict, dias_periodo: int) -> dict:
    """Combina componentes visibles y reduce el peso de muestras pequeñas."""
    n = grupo['reproducciones']
    conocidos = grupo['duracion_conocida']
    abandonos = grupo['abandono_conocido']
    valores = {
        'reproducciones': n / maximos['reproducciones'] if maximos['reproducciones'] else 0,
        'tiempo_ms': grupo['tiempo_ms'] / maximos['tiempo_ms'] if maximos['tiempo_ms'] else 0,
        'dias': len(grupo['dias']) / maximos['dias'] if maximos['dias'] else 0,
        'completas': (grupo['completas'] + 2.5) / (conocidos + 5) if conocidos else None,
        'permanencia': ((grupo['ultima'] - grupo['primera']).days /
                        max(1, dias_periodo - 1)) if n else 0,
        'bucles': grupo['bucles'] / (n + 5) if n else None,
        'bajo_abandono': (abandonos - grupo['saltos'] + 2.5) / (abandonos + 5)
                        if abandonos else None,
    }
    disponible = sum(PESOS[k] for k, v in valores.items() if v is not None)
    base = sum(PESOS[k] * v for k, v in valores.items() if v is not None)
    fiabilidad = n / (n + 5)
    return {'estimacion': round(100 * base / disponible * fiabilidad, 2)
            if disponible and n else None,
            'componentes': {k: round(v, 4) if v is not None else None
                            for k, v in valores.items()},
            'cobertura_pesos': disponible / 100, 'fiabilidad_muestra': round(fiabilidad, 4),
            'muestra_pequena': n < 5}


def _correlacion(pares: list[tuple]) -> float | None:
    """Describe la correlación lineal cuando hay variación suficiente."""
    if len(pares) < 3:
        return None
    media_x = sum(x for x, _ in pares) / len(pares)
    media_y = sum(y for _, y in pares) / len(pares)
    cov = sum((x - media_x) * (y - media_y) for x, y in pares)
    var_x = sum((x - media_x) ** 2 for x, _ in pares)
    var_y = sum((y - media_y) ** 2 for _, y in pares)
    return round(cov / sqrt(var_x * var_y), 4) if var_x and var_y else None


def _diagnosticar_pesos(filas: list[dict], limite: int) -> dict:
    """Expone sensibilidad, muestras y correlaciones de la estimación."""
    candidatos = [f for f in filas if f['estimacion'] is not None]
    correlaciones = {}
    nombres = list(PESOS)
    for i, a in enumerate(nombres):
        for b in nombres[i + 1:]:
            pares = [(f['componentes'][a], f['componentes'][b]) for f in candidatos
                     if f['componentes'][a] is not None and f['componentes'][b] is not None]
            correlaciones[a + '/' + b] = {'muestras': len(pares),
                                         'pearson': _correlacion(pares)}
    duraciones = [(f['duracion_suma_ms'] / f['duracion_muestras'], f['estimacion'])
                  for f in candidatos if f['duracion_muestras']]
    alternativos = []
    for f in candidatos:
        componentes = f['componentes']
        disponibles = [(PESOS[k], v) for k, v in componentes.items()
                       if k != 'tiempo_ms' and v is not None]
        total = sum(p for p, _ in disponibles)
        valor = (100 * sum(p * v for p, v in disponibles) / total *
                 f['fiabilidad_muestra']) if total else 0
        alternativos.append({'id': f['id'], 'estimacion': round(valor, 2)})
    return {'candidatos': len(candidatos),
            'muestras_pequenas': sum(f['muestra_pequena'] for f in candidatos),
            'componentes_incompletos': sum(f['cobertura_pesos'] < 1 for f in candidatos),
            'correlacion_componentes': correlaciones,
            'duracion_y_estimacion': {'muestras': len(duraciones),
                                      'pearson': _correlacion(duraciones)},
            'sin_peso_tiempo': sorted(alternativos,
                key=lambda f: (-f['estimacion'], f['id']))[:limite]}


def obtener_rankings(eventos: list[Escucha], descripciones: dict,
                     zona: ZoneInfo, dias_periodo: int, limite: int,
                     limite_favoritos: int | None = None, *, categoria: str | None = None) -> dict:
    """Ordena cifras tradicionales y estimaciones provisionales por separado."""
    limite_favoritos = limite if limite_favoritos is None else limite_favoritos
    if limite < 1 or limite_favoritos < 1:
        raise ValueError('Los límites deben ser positivos.')
    resultado = {}
    for tipo in ((categoria,) if categoria else ('canciones', 'artistas', 'albumes')):
        grupos = list(resumir(eventos, descripciones, tipo, zona).values())
        maximos = {k: max((len(g[k]) if k == 'dias' else g[k] for g in grupos),
                          default=0) for k in ('reproducciones', 'tiempo_ms', 'dias')}
        filas = []
        for g in grupos:
            fila = {**g, 'dias': len(g['dias']), 'meses': len(g['meses'])}
            fila.update(_puntuacion(g, maximos, dias_periodo))
            filas.append(fila)
        resultado[tipo] = {
            'por_reproducciones': sorted((f for f in filas if f['reproducciones']),
                key=lambda f: (-f['reproducciones'], -f['tiempo_ms'], f['id']))[:limite_favoritos],
            'por_tiempo': sorted(filas, key=lambda f: (-f['tiempo_ms'], f['id']))[:limite_favoritos],
            'favoritos_estimados': sorted((f for f in filas if f['estimacion'] is not None),
                key=lambda f: (-f['estimacion'], -f['reproducciones'], f['id']))[:limite_favoritos],
            'diagnostico_pesos': _diagnosticar_pesos(filas, limite),
        }
    return {'pesos_provisionales': PESOS, 'rankings': resultado}


def _comparar(actual: dict, previo: dict) -> list[dict]:
    """Compara intervalos iguales y distingue el crecimiento desde cero."""
    filas = []
    for clave in actual.keys() | previo.keys():
        a, b = actual.get(clave, {}), previo.get(clave, {})
        nuevo, anterior = a.get('reproducciones', 0), b.get('reproducciones', 0)
        filas.append({'id': clave, 'nombre': (a or b)['nombre'], 'actual': nuevo,
            'anterior': anterior, 'cambio': nuevo - anterior,
            'crecimiento_porcentaje': round(100 * (nuevo - anterior) / anterior, 2)
                                      if anterior else None,
            'desde_cero': anterior == 0 and nuevo > 0,
            'dias_activos': len(a.get('dias', [])), 'meses_activos': len(a.get('meses', [])),
            'tiempo_ms': a.get('tiempo_ms', 0)})
    return sorted(filas, key=lambda f: (-f['actual'], -f['cambio'], f['id']))


def obtener_tendencias(historia: list[Escucha], seleccion: list[Escucha],
                       descripciones: dict, zona: ZoneInfo, hasta: date,
                       limite: int, limite_etapas: int | None = None) -> dict:
    """Compara ventanas equivalentes y detecta etapas y retornos observados."""
    limite_etapas = limite if limite_etapas is None else limite_etapas
    if limite < 1 or limite_etapas < 1:
        raise ValueError('Los límites deben ser positivos.')
    historia = [e for e in historia if fecha_local(e, zona) <= hasta]
    ventanas = {}
    primera = min((fecha_local(e, zona) for e in historia if e.valido), default=None)
    for dias in ((7, 30, 90, 365) if hasta.toordinal() >= 731 else ()):
        inicio = hasta - timedelta(days=dias - 1)
        anterior = inicio - timedelta(days=dias)
        actuales = [e for e in historia if e.valido and
                    inicio <= fecha_local(e, zona) <= hasta]
        previos = [e for e in historia if e.valido and
                   anterior <= fecha_local(e, zona) < inicio]
        tipos = {}
        for tipo in ('canciones', 'artistas', 'albumes'):
            cambios = _comparar(resumir(actuales, descripciones, tipo, zona),
                                resumir(previos, descripciones, tipo, zona))
            tipos[tipo] = {'mayor_actividad': cambios[:limite],
                'subidas': sorted((c for c in cambios if c['cambio'] > 0),
                    key=lambda c: (-c['cambio'], c['id']))[:limite],
                'bajadas': sorted((c for c in cambios if c['cambio'] < 0),
                    key=lambda c: (c['cambio'], c['id']))[:limite]}
        ventanas[str(dias)] = {'desde': inicio, 'hasta': hasta,
            'desde_anterior': anterior, 'hasta_anterior': inicio - timedelta(days=1),
            'cobertura': {'primera_fecha_valida': primera,
                'ventana_anterior_precede_historial': primera is None or anterior < primera,
                'dias_activos_actuales': len({fecha_local(e, zona) for e in actuales}),
                'dias_activos_anteriores': len({fecha_local(e, zona) for e in previos}),
                'historial_completo': None},
            'tipos': tipos}
    meses = defaultdict(Counter)
    totales_mes = Counter()
    dias_por_entidad = defaultdict(set)
    for e in historia:
        if not e.valido:
            continue
        dia = fecha_local(e, zona)
        totales_mes[dia.year, dia.month] += 1
        for tipo in ('canciones', 'artistas', 'albumes'):
            for obj in entidades_de_escucha(descripciones[e.cancion], tipo):
                clave = (tipo, obj['id'], obj['nombre'])
                meses[clave][(dia.year, dia.month)] += 1
                dias_por_entidad[clave].add(dia)
    etapas = []
    for clave, serie in meses.items():
        dias = sorted(dias_por_entidad[clave])
        dias_mes_contados = Counter((d.year, d.month) for d in dias)
        pico, valor = min(serie.items(), key=lambda x: (-x[1], x[0]))
        retornos = [{'fecha': b, 'ausencia_dias': (b - a).days - 1}
                   for a, b in zip(dias, dias[1:]) if (b - a).days > 30]
        intensidad = []
        meses_dominantes = []
        for (anio, mes), n in sorted(serie.items()):
            indice = anio * 12 + mes - 1
            previo = divmod(indice - 1, 12)
            previo = (previo[0], previo[1] + 1)
            anterior = serie.get(previo, 0)
            cuota = n / totales_mes[anio, mes]
            dias_mes = dias_mes_contados[anio, mes]
            intensidad.append({'anio': anio, 'mes': mes, 'total': n,
                'dias_activos': dias_mes, 'cuota_personal': round(cuota, 4),
                'variacion': n - anterior, 'desde_cero': anterior == 0})
            if cuota >= .2 and dias_mes >= 3:
                meses_dominantes.append(indice)
        episodios = []
        for indice in meses_dominantes:
            if episodios and indice == episodios[-1][-1] + 1:
                episodios[-1].append(indice)
            else:
                episodios.append([indice])
        max_cuota = min(intensidad, key=lambda x: (-x['cuota_personal'],
                                                   x['anio'], x['mes']))
        etapas.append({'tipo': clave[0], 'id': clave[1], 'nombre': clave[2],
            'primera': dias[0], 'ultima': dias[-1], 'dias_activos': len(dias),
            'meses_activos': len(serie), 'reproducciones': sum(serie.values()),
            'maximo_mensual': {'anio': pico[0], 'mes': pico[1], 'total': valor},
            'maxima_cuota_personal': max_cuota, 'intensidad_mensual': intensidad,
            'etapas_dominantes': [{'desde': f'{p[0] // 12:04d}-{p[0] % 12 + 1:02d}',
                'hasta': f'{p[-1] // 12:04d}-{p[-1] % 12 + 1:02d}',
                'meses': len(p)} for p in episodios if len(p) >= 3],
            'retornos': retornos})
    etapas.sort(key=lambda f: (-f['reproducciones'], f['tipo'], f['id']))
    por_tipo = {
        tipo: [x for x in etapas if x['tipo'] == tipo][:limite_etapas]
        for tipo in ('artistas', 'canciones', 'albumes')
    }
    return {'ventanas': ventanas, 'etapas_historicas': etapas[:limite],
            'etapas_historicas_por_tipo': por_tipo,
            'criterio_dominancia_provisional': '20 % del mes, 3 días y 3 meses seguidos',
            'seleccion_validas': sum(e.valido for e in seleccion)}


def _tiempo_diario(eventos: list[Escucha], zona: ZoneInfo, desde: date) -> Counter:
    """Cuenta una sola vez cada intervalo y lo reparte entre medianoches locales."""
    intervalos = []
    for evento in eventos:
        if evento.ms and evento.ms > 0:
            fin = evento.instante.astimezone(timezone.utc)
            intervalos.append((fin - timedelta(milliseconds=evento.ms_tramo or evento.ms), fin))
    tiempos = Counter()
    cubierto = datetime.combine(desde, time.min, zona).astimezone(timezone.utc)
    for inicio, fin in sorted(intervalos):
        if fin <= cubierto:
            continue
        inicio = max(inicio, cubierto)
        while inicio < fin:
            dia = inicio.astimezone(zona).date()
            # El día local puede durar 23 o 25 horas al cambiar la hora.
            manana = datetime.combine(dia + timedelta(days=1), time.min, zona)
            corte = min(fin, manana.astimezone(timezone.utc))
            tiempos[dia] += (corte - inicio) // timedelta(milliseconds=1)
            inicio = corte
        cubierto = fin
    return tiempos


def obtener_records(historia: list[Escucha], seleccion: list[Escucha],
                    descripciones: dict, zona: ZoneInfo, limite: int,
                    desde: date | None = None) -> dict:
    """Da evidencia de máximos observados y conserva los empates."""
    dias = {fecha_local(e, zona) for e in historia}
    elegidos = {e.id for e in seleccion}
    validas = Counter(fecha_local(e, zona) for e in seleccion if e.valido)
    tiempos = _tiempo_diario(seleccion, zona, desde or min(dias)) if seleccion else Counter()
    jornadas = [{'fecha': d, 'tiempo_ms': tiempos[d], 'reproducciones': validas[d]}
                for d in tiempos.keys() | validas.keys()]
    por_entidad = resumir(seleccion, descripciones, 'canciones', zona)
    rachas = []
    for g in por_entidad.values():
        fechas = sorted(g['dias'])
        inicio = anterior = None
        for dia in fechas:
            if anterior is None or (dia - anterior).days != 1:
                if anterior is not None:
                    rachas.append({'id': g['id'], 'nombre': g['nombre'],
                        'desde': inicio, 'hasta': anterior,
                        'dias': (anterior - inicio).days + 1})
                inicio = dia
            anterior = dia
        if anterior is not None:
            rachas.append({'id': g['id'], 'nombre': g['nombre'], 'desde': inicio,
                'hasta': anterior, 'dias': (anterior - inicio).days + 1})
    grupos = defaultdict(list)
    sesiones = defaultdict(list)
    for e in historia:
        if e.ms and e.ms > 0:
            grupos[e.maraton].append(e)
            sesiones[e.sesion].append(e)
    maratones = []
    ultimo_grupo = max(grupos, default=None)
    for grupo in grupos.values():
        if not any(e.id in elegidos for e in grupo):
            continue
        maratones.append({'desde': grupo[0].instante, 'hasta': grupo[-1].instante,
            'tiempo_ms': sum(e.ms for e in grupo), 'escuchas': len(grupo),
            'inicio_anterior_al_periodo': grupo[0].id not in elegidos,
            'cierre_observado': grupo[-1].maraton != ultimo_grupo})
    bucles = [e for e in seleccion if e.bucle]
    bucles_dia = Counter(fecha_local(e, zona) for e in bucles)
    sesiones_tiempo = []
    for grupo in sesiones.values():
        if not any(e.id in elegidos for e in grupo):
            continue
        inicio = (grupo[0].instante.astimezone(timezone.utc)
                  - timedelta(milliseconds=grupo[0].ms_tramo or grupo[0].ms)).astimezone(zona)
        sesiones_tiempo.append({'inicio': inicio, 'fin': grupo[-1].instante.astimezone(zona),
            'tiempo_ms': sum(e.ms for e in grupo), 'escuchas': len(grupo)})
    return {'alcance': 'máximos observados en el historial disponible',
            'dias_por_tiempo': sorted((j for j in jornadas if j['tiempo_ms']), key=lambda f: (-f['tiempo_ms'],
                f['fecha']))[:limite],
            'dias_por_reproducciones': sorted((j for j in jornadas if j['reproducciones']),
                key=lambda f: (-f['reproducciones'], f['fecha']))[:limite],
            'rachas_canciones': sorted(rachas, key=lambda f: (-f['dias'],
                f['desde'], f['id']))[:limite],
            'maratones_por_tiempo': sorted(maratones,
                key=lambda f: (-f['tiempo_ms'], f['desde']))[:limite],
            'sesiones_por_tiempo': sorted(sesiones_tiempo,
                key=lambda f: (-f['tiempo_ms'], f['inicio']))[:limite],
            'dias_por_bucles': [{'fecha': d, 'bucles': n, 'reproducciones': validas[d],
                                 'tiempo_ms': tiempos[d]} for d, n in
                sorted(bucles_dia.items(), key=lambda x: (-x[1], x[0]))[:limite]],
            'primera_fecha_disponible': min(dias, default=None),
            'ultima_fecha_disponible': max(dias, default=None),
            'cobertura_completa_del_historial': None}


## -- ## -- ## -- ## --| CALENDARIO Y RECUERDOS MUSICALES |-- ## -- ## -- ## -- ##
def _aniversario(anterior: date, actual: date) -> bool:
    """Traslada el 29 de febrero al 28 en años sin día bisiesto."""
    if anterior.year >= actual.year:
        return False
    try:
        aniversario = anterior.replace(year=actual.year)
    except ValueError:
        aniversario = date(actual.year, 2, 28)
    return aniversario == actual


def _tiempos_hasta(eventos: list, zona: ZoneInfo, hasta: date) -> Counter:
    """Calcula los tiempos de calendario sin incorporar escuchas posteriores al corte."""
    visibles = [e for e in eventos if e.ms and e.ms > 0 and fecha_local(e, zona) <= hasta]
    if not visibles:
        return Counter()
    return _tiempo_diario(visibles, zona, min(fecha_local(e, zona) for e in visibles))


def resumir_calendario(eventos: list, descripciones: dict, zona, hasta: date,
                       anio: int | None = None) -> list[dict]:
    """Resume días activos y récords diarios usando solo datos hasta el corte."""
    dias = defaultdict(list)
    for evento in eventos:
        dia = fecha_local(evento, zona)
        if dia <= hasta and evento.ms and evento.ms > 0:
            dias[dia].append(evento)
    artistas, canciones = set(), {}
    maximo = 0
    salida = []
    tiempos = _tiempos_hasta(eventos, zona, hasta)
    for dia in sorted(dias.keys() | tiempos.keys()):
        filas = dias[dia]
        nuevos, retornos = set(), {}
        for evento in filas:
            if not evento.valido:
                continue
            d = descripciones[evento.cancion]
            for artista in d['artistas']:
                if artista['id'] not in artistas:
                    nuevos.add(artista['id'])
                artistas.add(artista['id'])
            cancion = d['cancion']
            anterior = canciones.get(cancion['id'])
            if anterior and (dia - anterior).days >= 180:
                retornos[cancion['id']] = {'nombre': cancion['nombre'],
                    'ultima': anterior, 'ausencia_dias': (dia - anterior).days}
            canciones[cancion['id']] = dia
        tiempo = tiempos[dia]
        record = tiempo > maximo
        maximo = max(maximo, tiempo)
        if anio is None or dia.year == anio:
            salida.append({'fecha': dia, 'tiempo_ms': tiempo,
                'escuchas_validas': sum(e.valido for e in filas),
                'artistas_nuevos': len(nuevos), 'redescubrimientos': list(retornos.values()),
                'record_tiempo_observado': record})
    return salida


def resumir_meses(dias: list[dict]) -> list[dict]:
    """Compara meses observados consecutivos sin asumir cobertura completa."""
    meses = {}
    for dia in dias:
        fecha = dia['fecha']
        indice = fecha.year * 12 + fecha.month - 1
        mes = meses.setdefault(indice, {'anio': fecha.year, 'mes': fecha.month,
            'dias_activos': 0, 'tiempo_ms': 0, 'escuchas_validas': 0, 'artistas_nuevos': 0})
        mes['dias_activos'] += 1
        for campo in ('tiempo_ms', 'escuchas_validas', 'artistas_nuevos'):
            mes[campo] += dia[campo]
    for indice, mes in meses.items():
        anterior = meses.get(indice - 1)
        mes['cambio_escuchas'] = (mes['escuchas_validas'] - anterior['escuchas_validas']
                                  if anterior else None)
    return list(meses.values())


def _evolucion(eventos: list, descripciones: dict, zona, fecha: date) -> dict | None:
    """Busca un cambio de artista entre dos ventanas de treinta días."""
    if fecha.toordinal() < 61:
        return None
    inicio = fecha - timedelta(days=29)
    anterior = inicio - timedelta(days=30)
    ventanas = [Counter(), Counter()]
    dias = [set(), set()]
    escuchas = [0, 0]
    nombres = {}
    for evento in eventos:
        dia = fecha_local(evento, zona)
        if not evento.valido or not anterior <= dia <= fecha:
            continue
        indice = int(dia >= inicio)
        dias[indice].add(dia)
        escuchas[indice] += 1
        for artista in descripciones[evento.cancion]['artistas']:
            ventanas[indice][artista['id']] += 1
            nombres[artista['id']] = artista['nombre']
    if any(len(d) < 3 or n < 5 for d, n in zip(dias, escuchas)):
        return None
    if any(len([n for n in v.values() if n == max(v.values())]) != 1 for v in ventanas):
        return None
    lideres = [sorted(v.items(), key=lambda par: (-par[1], par[0]))[0][0] for v in ventanas]
    if lideres[0] == lideres[1]:
        return None
    return {'tipo': 'evolucion', 'fecha': fecha, 'antes': nombres[lideres[0]],
            'ahora': nombres[lideres[1]], 'desde_anterior': anterior, 'desde_actual': inicio}


def obtener_capsula(eventos: list, descripciones: dict, zona, fecha: date) -> dict:
    """Selecciona un recuerdo reproducible sin usar fechas posteriores."""
    primeras, ultimas = {}, {}
    dias = _tiempos_hasta(eventos, zona, fecha)
    candidatos = []
    for evento in eventos:
        dia = fecha_local(evento, zona)
        if dia > fecha or not evento.ms or evento.ms <= 0:
            continue
        if not evento.valido:
            continue
        cancion = descripciones[evento.cancion]['cancion']
        clave = cancion['id']
        if clave not in primeras:
            primeras[clave] = {'fecha': dia, 'nombre': cancion['nombre']}
        anterior = ultimas.get(clave)
        if dia == fecha and anterior and (dia - anterior).days >= 180:
            candidatos.append({'tipo': 'redescubrimiento', 'fecha': anterior,
                               'nombre': cancion['nombre']})
        ultimas[clave] = dia
    for dato in primeras.values():
        if _aniversario(dato['fecha'], fecha):
            candidatos.append({'tipo': 'aniversario', **dato})
    if dias.get(fecha) and dias[fecha] > max((v for d, v in dias.items() if d < fecha),
                                             default=0):
        candidatos.append({'tipo': 'record_diario_observado', 'fecha': fecha,
                           'tiempo_ms': dias[fecha]})
    evolucion = _evolucion(eventos, descripciones, zona, fecha)
    if evolucion:
        candidatos.append(evolucion)
    if not candidatos:
        candidatos = [{'tipo': 'primera_escucha', **dato} for dato in primeras.values()
                      if dato['fecha'] < fecha]
    candidatos.sort(key=lambda c: (c['tipo'], c['fecha'], c.get('nombre', '')))
    posicion = fecha.toordinal()
    if candidatos and all(c['tipo'] == 'primera_escucha' for c in candidatos):
        posicion //= 7
        if len(candidatos) == 1 and fecha.toordinal() % 7:
            candidatos = []
    elegido = candidatos[posicion % len(candidatos)] if candidatos else None
    return {'fecha': fecha, 'recuerdo': elegido, 'candidatos': len(candidatos)}
