"""Genera una proyección web sin identificadores ni escuchas individuales."""
from collections import Counter
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from itertools import groupby
from zoneinfo import ZoneInfo

from config.settings import settings
from src.backend.analisis.datos_personales import (
    describir_canciones, incorporar_primeras_escuchas, obtener_datos_personales,
)
from src.backend.analisis.personales import obtener_albumes, obtener_diversidad
from src.backend.analisis.estado_personal import guardar_atomico, identidad_vacia
from src.backend.analisis.identidad_logros import (
    CATALOGO, METAS, evaluar_logros, leer_logros_privados, mostrar_logros,
)
from src.backend.analisis.general import obtener_diagnostico_calidad, obtener_estadisticas_generales
from src.backend.analisis.perfil_personal import (
    construir_perfil, construir_perfiles_anuales_web,
)
from src.backend.analisis.resumen_personal import (
    obtener_capsula, obtener_rankings, obtener_records, obtener_tendencias,
    resumir_calendario, resumir_meses,
)
from src.backend.analisis.sesiones_personales import (
    fecha_local, preparar, seleccionar,
)
from src.backend.panel_web import (
    MAX_BYTES, Dato, Dia, Fila, PanelMusical, RecuerdoDia, Seccion, Serie, SesionDia, origen_hash,
    MAX_DETALLE, huella_catalogo_actual, ruta_detalle, ruta_panel,
)

## -- ## -- ## -- ## --| PRESENTACION DEL INFORME WEB |-- ## -- ## -- ## -- ##
LIMITE = 15
TIPOS = {'canciones': 'Canciones', 'artistas': 'Artistas', 'albumes': 'Álbumes'}
PRESENTACION_FAMILIAS = {
    'canciones': ('Canciones', 'nota'),
    'reproducciones': ('Reproducciones', 'auriculares'),
    'artistas': ('Artistas', 'microfono'),
    'albumes': ('Álbumes', 'disco'),
    'generos': ('Géneros', 'onda'),
    'decadas': ('Décadas', 'calendario'),
    'origenes': ('Orígenes', 'globo'),
    'colaboraciones': ('Colaboraciones', 'duo'),
    'completos': ('Álbumes completos', 'disco_abierto'),
    'retornos': ('Reencuentros', 'onda'),
    'estrenos': ('Estrenos', 'calendario'),
    'dias': ('Días escuchados', 'calendario'),
    'meses': ('Meses escuchados', 'calendario'),
    'anios': ('Años escuchados', 'calendario'),
    'racha': ('Rachas', 'llama'),
    'minutos': ('Tiempo', 'auriculares'),
    'dias_por_cancion': ('Una canción', 'nota'),
    'dias_por_artista': ('Un artista', 'microfono'),
    'artistas_dia': ('Artistas en un día', 'grupo'),
    'canciones_sesion': ('Canciones por sesión', 'sesion'),
    'sesiones': ('Sesiones escuchadas', 'calendario'),
    'noches': ('Noches', 'luna'),
    'mananas': ('Madrugadas', 'sol'),
    'fines_semana': ('Fines de semana', 'calendario'),
}
assert set(PRESENTACION_FAMILIAS) == set(METAS)
PRESENTACION_LOGROS = {
    fila[0]: (*PRESENTACION_FAMILIAS[categoria], nivel)
    for categoria, filas in METAS.items()
    for nivel, fila in enumerate(filas, start=1)
}
PRESENTACION_LOGROS.update({
    clave: ('Extras', 'estrella', 1)
    for clave in CATALOGO if clave not in PRESENTACION_LOGROS
})
FIGURAS_LOGROS = {
    'cambio_de_anio': 'especial_a', 'hora_espejo': 'especial_b',
    'hora_2222': 'especial_c', 'hora_1234': 'especial_d',
    'fecha_espejo': 'especial_e', 'viernes_trece': 'especial_f',
    'ultimo_minuto': 'especial_g',
    'dia_bisiesto': 'extra_a',
}
ICONOS_EXTRAS = {
    'adicional_0001': 'calendario', 'adicional_0002': 'auriculares',
    'adicional_0003': 'grupo', 'adicional_0004': 'disco',
    'adicional_0005': 'nota', 'adicional_0006': 'disco_abierto',
    'adicional_0007': 'calendario', 'adicional_0008': 'calendario',
    'adicional_0009': 'sesion', 'adicional_0010': 'calendario',
    'adicional_0011': 'globo', 'adicional_0012': 'onda',
}
assert set(PRESENTACION_LOGROS) == set(CATALOGO)
INDICADORES = {
    'exploracion': ('Exploración', 'Porcentaje de artistas nuevos entre los que escuchaste al menos tres veces.'),
    'fidelidad': ('Fidelidad', 'Cuota de los cinco artistas más escuchados. Las colaboraciones reparten su peso.'),
    'diversidad': ('Diversidad', 'Cuanto más se reparte la escucha entre artistas, mayor es el índice.'),
    'nostalgia': ('Nostalgia', 'Temas conocidos desde hace un año o recuperados tras al menos 180 días de ausencia.'),
    'constancia': ('Constancia', 'Porcentaje de días observados con alguna escucha válida.'),
    'repeticion': ('Repetición', 'Escuchas válidas que repiten la misma grabación sin otro tema entre medias y con un máximo de 60 segundos de pausa.'),
}


def dato(nombre, valor, unidad='numero', anterior=None):
    """Descarta métricas sin evidencia y normaliza fechas."""
    if valor is None:
        return None
    if unidad in ('fecha', 'mes'):
        valor = str(valor)
    return Dato(nombre=nombre, valor=valor, unidad=unidad, anterior=anterior)


def cuota(nombre, fraccion):
    """Convierte una fracción conocida en porcentaje."""
    return dato(nombre, round(fraccion * 100, 2) if fraccion is not None else None, 'porcentaje')


def fila(nombre, valor, unidad, *detalles, anterior=None):
    """Agrupa un resultado con los detalles disponibles."""
    if unidad in ('fecha', 'mes') and not isinstance(valor, str) and hasattr(valor, 'isoformat'):
        valor = valor.isoformat()
    return Fila(nombre=nombre or 'Sin título', valor=valor, unidad=unidad,
                detalles=[d for d in detalles if d is not None], anterior=anterior)


def serie(titulo, filas, nota='', resumen=()):
    """Prepara los resultados de una métrica para el selector."""
    return Serie(titulo=titulo, nota=nota, filas=list(filas),
                 resumen=[d for d in resumen if d is not None])


def seccion(titulo, series):
    """Agrupa las métricas de una sección."""
    return Seccion(titulo=titulo, series=list(series))


def _cobertura_catalogo(eventos, fichas):
    escuchas = Counter(e.cancion for e in eventos)
    indicadores = [
        ('Enriquecidas por Spotify', lambda f: f['enriquecida_api']),
        ('Varios artistas acreditados en la base local', lambda f: len(f['artistas_locales']) > 1),
        ('Álbum confirmado', lambda f: f['albumes_locales']),
        ('Grabación vinculada en MusicBrainz', lambda f: f['grabacion']),
        ('Edición vinculada', lambda f: f['edicion']),
        ('Duración en el catálogo abierto', lambda f: f['datos'].get('duracion_ms')),
    ]
    filas = []
    for titulo, tiene_dato in indicadores:
        pistas = [i for i in escuchas if tiene_dato(fichas[i])]
        veces = sum(escuchas[i] for i in pistas)
        filas.append(fila(titulo, len(pistas), 'numero',
                          cuota('Cobertura de pistas', len(pistas) / len(escuchas)),
                          dato('Reproducciones', veces),
                          cuota('Cobertura de escuchas', veces / len(eventos))))
    return serie('Cobertura del catálogo', filas,
                 'Cada publicación cuenta una vez, aunque comparta grabación con otra. '
                 'Los créditos dependen de los metadatos disponibles. '
                 'Abre una fila para ver cuántas reproducciones representa.',
                 [dato('Pistas publicadas', len(escuchas)), dato('Reproducciones', len(eventos))])


def _perfil(perfil, calidad, diagnostico, capsula, cobertura):
    evidencia = perfil['evidencia']
    cambios = perfil['comparacion']['cambios']
    indicadores = []
    for clave, (titulo, texto) in INDICADORES.items():
        indicadores.append(fila(titulo, round(100 * perfil['indicadores'][clave], 2),
                                'porcentaje', dato('Qué mide', texto),
                                dato('Cambio anual en puntos', round(100 * cambios[clave], 2)
                                     if cambios else None)))
    resumen = [
        dato('Escuchas válidas', evidencia['escuchas_validas']),
        dato('Días activos', evidencia['dias_activos']),
        dato('Días observados', evidencia['dias_observables']),
        dato('Artistas acreditados', evidencia['artistas']),
        dato('Descubrimientos', evidencia['artistas_descubiertos']),
        dato('Artistas con tres escuchas', evidencia['artistas_recurrentes']),
        dato('Escuchas de temas antiguos', evidencia['escuchas_de_canciones_antiguas']),
    ]
    recuerdo = capsula['recuerdo']
    if recuerdo:
        nombres = {'primera_escucha': 'Primera escucha', 'redescubrimiento': 'Reencuentro',
                   'aniversario': 'Aniversario', 'record_diario_observado': 'Récord diario',
                   'evolucion': 'Cambio de artista favorito'}
        if recuerdo.get('nombre'):
            resumen.append(dato(nombres[recuerdo['tipo']], recuerdo['nombre']))
        elif recuerdo.get('ahora'):
            cambio = recuerdo['antes'] + ' → ' + recuerdo['ahora']
            resumen.append(dato('Cambio de favorito', cambio))
        else:
            resumen.append(dato('Récord diario', recuerdo.get('tiempo_ms'), 'ms'))
        resumen.append(dato('Fecha del recuerdo', recuerdo['fecha'], 'fecha'))
    clasificacion = {'validas': 'Válidas', 'breves': 'Breves', 'accidentales': 'Accidentales',
                     'ceros': 'Sin duración', 'negativos': 'Duración negativa',
                     'nulos': 'Sin dato', 'solapes': 'Solapamientos',
                     'duracion_sospechosa': 'Duración atípica'}
    maximo = diagnostico.get('maximo') or {}
    return seccion('Perfil', [
        serie('Identidad musical', indicadores,
              'El perfil usa escuchas válidas de al menos 30 s o pistas cortas verificadas. '
              'Usa el catálogo enriquecido. Abre cada indicador para saber más.',
              resumen),
        serie('Calidad de escucha',
              [fila(t, calidad.get(k, 0), 'numero') for k, t in clasificacion.items()],
              'Los solapamientos y las duraciones atípicas pueden contar como escuchas válidas.',
              [dato('Registros', diagnostico['conteos']['total']),
               dato('Tiempo original', calidad.get('original_ms'), 'ms'),
               dato('Tiempo efectivo', calidad.get('efectivo_ms'), 'ms'),
               dato('Sin canción', diagnostico['conteos']['sin_cancion']),
               dato('Escucha más larga', maximo.get('nombre')),
               dato('Tiempo registrado', maximo.get('tiempo_ms'), 'ms'),
               dato('Duración en catálogo', maximo.get('duracion_catalogo_ms'), 'ms'),
               dato('Casos similares', maximo.get('similares_mismo_motivo'))]),
        cobertura,
    ])


def _rankings(r):
    series = []
    for tipo, titulo in TIPOS.items():
        grupo = r['rankings'][tipo]
        diag = grupo['diagnostico_pesos']
        for clave, etiqueta, valor, unidad in [
                ('favoritos_estimados', 'Afinidad', 'estimacion', 'puntos'),
                ('por_reproducciones', 'Escuchas', 'reproducciones', 'numero'),
                ('por_tiempo', 'Tiempo', 'tiempo_ms', 'ms')]:
            filas = []
            for x in grupo[clave]:
                if clave == 'favoritos_estimados':
                    detalles = [dato('Muestra', x['reproducciones'], 'numero'),
                                cuota('Cobertura de componentes', x['cobertura_pesos']),
                                cuota('Fiabilidad de la muestra', x['fiabilidad_muestra'])]
                elif clave == 'por_reproducciones':
                    detalles = [dato('Tiempo escuchado', x['tiempo_ms'], 'ms'),
                                dato('Días activos', x['dias']), dato('Meses activos', x['meses']),
                                dato('Última escucha', x['ultima'], 'fecha')]
                else:
                    detalles = [dato('Escuchas', x['reproducciones']),
                                dato('Días activos', x['dias']), dato('Meses activos', x['meses']),
                                dato('Primera escucha', x['primera'], 'fecha'),
                                dato('Última escucha', x['ultima'], 'fecha')]
                filas.append(fila(x['nombre'], x[valor], unidad, *detalles))
            nota = ('La afinidad combina escuchas, tiempo, días, finalizaciones, permanencia, '
                    'bucles y saltos. Es una estimación ponderada; no es una probabilidad. '
                    'La cobertura indica qué proporción de componentes tuvo datos y la fiabilidad '
                    'reduce la influencia de muestras pequeñas.' if clave == 'favoritos_estimados'
                    else 'Ordenado por ' + ('escuchas válidas.' if clave == 'por_reproducciones'
                                            else 'tiempo de escucha.'))
            series.append(serie(titulo + ' · ' + etiqueta, filas,
                nota,
                [dato('Candidatos', diag['candidatos']),
                 dato('Muestras pequeñas', diag['muestras_pequenas']),
                 dato('Con datos parciales', diag['componentes_incompletos']),
                 dato('Correlación con la duración', diag['duracion_y_estimacion']['pearson'])]))
    return seccion('Favoritos', series)


def _tendencias(t):
    series = []
    for n in ('30', '7', '90', '365'):
        if n not in t['ventanas']:
            continue
        v = t['ventanas'][n]
        intervalo = (f"Escuchas válidas del {v['desde']:%d/%m/%Y} al {v['hasta']:%d/%m/%Y} "
                     f"frente al {v['desde_anterior']:%d/%m/%Y} – {v['hasta_anterior']:%d/%m/%Y}.")
        if v['cobertura']['ventana_anterior_precede_historial']:
            intervalo += ' La ventana anterior empieza antes del historial disponible.'
        for tipo, nombre in TIPOS.items():
            for orden, etiqueta in [('subidas', 'Subidas'), ('bajadas', 'Bajadas')]:
                cambios = [] if v['cobertura']['ventana_anterior_precede_historial'] else v['tipos'][tipo][orden]
                filas = [fila(x['nombre'], x['actual'], 'numero', dato('Cambio', x['cambio']),
                              dato('Desde', x['anterior']), dato('Hasta', x['actual']),
                              anterior=x['anterior']) for x in cambios if x['cambio'] != 0]
                series.append(serie(f'{n} días · {nombre} · {etiqueta}', filas,
                                    intervalo))
    historicos = t.get('etapas_historicas_por_tipo')
    for tipo, nombre in TIPOS.items():
        filas_tipo = historicos.get(tipo, []) if isinstance(historicos, dict) else [
            x for x in t.get('etapas_historicas', []) if x.get('tipo') == tipo]
        etapas = []
        for x in filas_tipo[:100]:
            pico = x['maximo_mensual']
            etapas.append(fila(x['nombre'], pico['total'], 'numero',
                               dato('Mes del máximo', f"{pico['anio']}-{pico['mes']:02d}", 'mes'),
                               cuota('Mayor cuota mensual',
                                     x['maxima_cuota_personal']['cuota_personal']),
                               dato('Meses activos', x['meses_activos']),
                               dato('Retornos tras 30 días', len(x['retornos'])),
                               dato('Etapas dominantes', ', '.join(
                                   f"{e['desde']} a {e['hasta']}" for e in x['etapas_dominantes'][:5])
                                    or 'Ninguna')))
        series.append(serie('Máximos mensuales · ' + nombre, etapas,
                            'Máximo de escuchas en un mes; puede darse una sola vez. ' +
                            'Una etapa requiere un 20 % de cuota, 3 días activos y 3 meses seguidos.'))
    return seccion('Tendencias', series)


def _diversidad(v, artistas, canciones, areas):
    series = []
    for campo, titulo in [('artistas', 'Artistas'), ('canciones', 'Canciones'),
                          ('generos', 'Géneros'),
                          ('decadas', 'Décadas'), ('paises_origen', 'Países de origen'),
                          ('areas_inicio', 'Áreas de origen'),
                          ('idiomas_obra', 'Idiomas de las obras')]:
        bloque = v['diversidad'][campo]
        nombres = {'artistas': artistas, 'canciones': canciones,
                   'areas_inicio': areas}.get(campo, {})
        filas = []
        for i, x in enumerate(bloque['distribucion']):
            key = x['valor']
            nombre = x.get('nombre') or nombres.get(key) or (f'Área {i+1}' if campo == 'areas_inicio' else str(key))
            filas.append(fila(nombre, round(x['cuota'] * 100, 2), 'porcentaje',
                              dato('Escuchas ponderadas', x['peso'])))
        resumen = [cuota('Cobertura', bloque['cobertura']),
                   dato('Categorías', bloque['categorias']),
                   dato('Con datos', bloque['conocidos']),
                   dato('Sin datos', bloque['desconocidos'])]
        if bloque['conocidos']:
            resumen.extend([dato('Índice de Shannon', bloque['shannon']),
                            dato('Número efectivo', bloque['numero_efectivo']),
                            cuota('Concentración', bloque['concentracion']),
                            cuota('Peso de los cinco primeros', bloque['peso_cinco_primeros'])])
        series.append(serie(titulo, filas, 'Cuotas sobre las escuchas con información conocida. '
                            'Las categorías comparten el peso si hay varias.', resumen))
    series.append(serie('Pasaporte musical', [
        fila(x['origen'], x['escuchas'], 'numero', dato('Artistas', x['artistas']))
        for x in v['pasaporte']], 'Origen de los artistas según el catálogo, no tu ubicación.'))
    return seccion('Diversidad', series)


def _records(r, zona, dias):
    descubrimientos = sorted((d for d in dias if d['artistas_nuevos']),
                             key=lambda d: (-d['artistas_nuevos'], d['fecha']))[:5]
    series = [
        serie('Días por tiempo sin solapes', [
            fila(str(x['fecha']), x['tiempo_ms'], 'ms',
                 dato('Escuchas válidas', x['reproducciones'])) for x in r['dias_por_tiempo']],
            'Si dos canciones suenan a la vez, ese minuto cuenta una sola vez. '
            'Si una cruza la medianoche, cada día recibe su parte, igual que en el calendario.'),
        serie('Días con más escuchas', [
            fila(str(x['fecha']), x['reproducciones'], 'numero',
                 dato('Tiempo sin solapes', x['tiempo_ms'], 'ms')) for x in r['dias_por_reproducciones']],
            'Cada escucha de al menos 30 segundos cuenta el día que termina, aunque repitas canción. '
            'También cuentan las pistas más cortas que se pudieron verificar como completas.'),
        serie('Días con más bucles', [
            fila(str(x['fecha']), x['bucles'], 'numero', dato('Escuchas válidas', x['reproducciones']),
                 dato('Tiempo sin solapes', x['tiempo_ms'], 'ms')) for x in r['dias_por_bucles']],
            'Cada vez que repites la misma grabación sin otra pista entre medias y con una pausa de hasta '
            '60 segundos sumas una repetición. Tres escuchas válidas seguidas suman dos.'),
        serie('Días con más artistas nuevos', [
            fila(str(x['fecha']), x['artistas_nuevos'], 'numero',
                 dato('Escuchas válidas', x['escuchas_validas'])) for x in descubrimientos],
            'Cada artista cuenta solo el día de su primera escucha válida en tu historial. '
            'Una colaboración puede sumar varios artistas nuevos.')]
    series.append(serie('Rachas de canciones', [
        fila(x['nombre'], x['dias'], 'numero', dato('Inicio', x['desde'], 'fecha'),
             dato('Fin', x['hasta'], 'fecha')) for x in r['rachas_canciones']],
        'Días consecutivos con al menos una escucha válida del tema.'))
    series.append(serie('Sesiones más largas', [
        fila(x['inicio'].strftime('%d/%m/%Y · %H:%M'), x['tiempo_ms'], 'ms',
             dato('Inicio estimado', x['inicio'].strftime('%d/%m/%Y · %H:%M')),
             dato('Escuchas', x['escuchas']),
             dato('Fin observado', x['fin'].strftime('%d/%m/%Y · %H:%M')))
        for x in r['sesiones_por_tiempo']],
        'Las cinco sesiones con más tiempo musical. La duración excluye pausas.'))
    series.append(serie('Maratones más largos', [
        fila(str(x['desde'].astimezone(zona).date()), x['tiempo_ms'], 'ms',
             dato('Escuchas', x['escuchas']),
             dato('Último día', x['hasta'].astimezone(zona).date(), 'fecha'))
        for x in r['maratones_por_tiempo']], 'Tiempo acumulado con pausas de hasta 15 minutos.'))
    return seccion('Récords', series)


def _primeros_descubrimientos(eventos, descripciones, zona):
    primeras = {}
    for evento in eventos:
        if not evento.valido:
            continue
        dia = fecha_local(evento, zona)
        for artista in descripciones[evento.cancion]['artistas']:
            primeras.setdefault(artista['id'], (dia, artista['nombre']))
    filas = [fila(nombre, dia, 'fecha') for dia, nombre in
             sorted(primeras.values(), key=lambda x: (x[0], x[1]))[:100]]
    return serie('Primeros descubrimientos', filas,
                 'Artistas ordenados por su primera escucha válida observada.')


def filas_logros(datos):
    """Proyecta los logros visibles sin reglas, recompensas ni contexto del historial."""
    ganados, pendientes = [], []
    for x in datos['logros']:
        clase = x.get('clase', 'normal')
        oculto = not x['desbloqueado'] and clase != 'normal'
        clave = x.get('id')
        familia, icono, nivel = PRESENTACION_LOGROS.get(clave, ('Extras', 'estrella', 1))
        icono = ICONOS_EXTRAS.get(clave, icono)
        if x['desbloqueado']:
            titulo = str(x.get('titulo', 'Logro'))
            explicacion = x.get('explicacion')
            detalle = [dato('Explicación', explicacion)] if explicacion else []
            entrada = fila(titulo, x['fecha'], 'fecha', *detalle)
            actualizacion = {'icono': icono, 'nivel': nivel, 'familia': familia,
                             'clase': clase, 'estado': 'conseguido'}
            if clave in FIGURAS_LOGROS:
                actualizacion['figura'] = FIGURAS_LOGROS[clave]
            ganados.append(entrada.model_copy(update=actualizacion))
        elif oculto:
            pista = x.get('pista')
            detalle = [dato('Pista', pista)] if pista else []
            entrada = fila('Por descubrir', 'Por descubrir', 'numero', *detalle)
            pendientes.append(entrada.model_copy(update={'icono': 'candado', 'clase': 'secreto',
                                                         'estado': 'pendiente'}))
        else:
            titulo = str(x.get('titulo', 'Logro'))
            entrada = fila(titulo, f"{x['progreso']} / {x['meta']}", 'numero')
            pendientes.append(entrada.model_copy(update={'icono': icono, 'nivel': nivel,
                                                         'familia': familia, 'clase': clase,
                                                         'estado': 'pendiente'}))
    return ganados, pendientes


def _logros(datos):
    ganados, pendientes = filas_logros(datos)
    return seccion('Logros', [
        serie('Conseguidos', ganados, 'Los extras curiosos se agrupan abajo con su explicación de desbloqueo.'),
        serie('Pendientes', pendientes, 'Progreso actual de las metas visibles.'),
    ])


def _recuerdos_diarios(seleccion, zona, calendario, descripciones):
    """Elige un estreno por categoría y los hitos alcanzados hasta cada día."""
    por_fecha = {dia.fecha: dia for dia in calendario}
    vistos, rachas = set(), {}
    maximo = 0
    for fecha, eventos in groupby(seleccion, key=lambda e: fecha_local(e, zona)):
        nuevos, nombres, temas = Counter(), {}, set()
        escuchas = 0
        for evento in eventos:
            if not evento.valido:
                continue
            escuchas += 1
            ficha = descripciones[evento.cancion]
            objetos = [('cancion', ficha['cancion']), ('album', ficha['album'])]
            objetos.extend(('artista', a) for a in ficha['artistas'])
            for clase, objeto in objetos:
                if not objeto:
                    continue
                clave = (clase, objeto['id'])
                if clave not in vistos:
                    nuevos[clave] += 1
                nombres[clave] = objeto['nombre']
                if clase == 'cancion':
                    temas.add(clave)
        vistos.update(nuevos)
        hitos = []
        for clase in ('cancion', 'artista', 'album'):
            candidatos = [k for k in nuevos if k[0] == clase]
            if candidatos:
                k = max(candidatos, key=nuevos.get)
                hitos.append(RecuerdoDia(clase=clase, nombre=nombres[k], valor=nuevos[k]))
        regreso = (0, '')
        for clave in temas:
            anterior, longitud = rachas.get(clave, (fecha, 0))
            distancia = (fecha - anterior).days
            rachas[clave] = (fecha, longitud + 1 if distancia == 1 else 1)
            if distancia >= 180:
                regreso = max(regreso, (distancia, nombres[clave]))
        if regreso[0]:
            hitos.append(RecuerdoDia(clase='regreso', nombre=regreso[1], valor=regreso[0]))
        if temas:
            k = max(temas, key=lambda k: (rachas[k][1], nombres[k]))
            if rachas[k][1] >= 3:
                hitos.append(RecuerdoDia(clase='racha', nombre=nombres[k], valor=rachas[k][1]))
        if escuchas > maximo:
            hitos.append(RecuerdoDia(clase='record', nombre='Récord de escuchas', valor=escuchas))
            maximo = escuchas
        if fecha in por_fecha and hitos:
            por_fecha[fecha].recuerdos = hitos


def _sesiones_diarias(seleccion, zona, calendario):
    """Usa los grupos de preparar y el día local de fin de cada escucha."""
    por_fecha = {dia.fecha: dia for dia in calendario}
    for fecha, eventos in groupby(seleccion, key=lambda e: fecha_local(e, zona)):
        if fecha not in por_fecha:
            continue
        tramos = []
        for _, grupo in groupby(eventos, key=lambda e: e.sesion):
            filas = list(grupo)
            inicio = (filas[0].instante.astimezone(timezone.utc)
                      - timedelta(milliseconds=filas[0].ms_tramo or filas[0].ms)).astimezone(zona)
            tramos.append(SesionDia(
                inicio=inicio.strftime('%H:%M'), inicio_anterior=inicio.date() < fecha or None,
                fin=filas[-1].instante.astimezone(zona).strftime('%H:%M'),
                tiempo_ms=sum(e.ms for e in filas), escuchas_validas=sum(e.valido for e in filas),
                pausas_ms=sum(e.pausa_ms or 0 for e in filas[1:]),
                bucles=sum(e.bucle for e in filas)))
        por_fecha[fecha].sesiones = tramos


def _colaboraciones(datos: dict) -> Seccion:
    """Reutiliza las parejas confirmadas y la red del análisis personal."""
    return seccion('Álbumes', [
        serie('Dúos', [
            fila(' y '.join(par['artistas'])[:350], par['reproducciones'], 'numero',
                 dato('Canciones', par['canciones']), dato('Primera escucha', par['primera'], 'fecha'),
                 dato('Última escucha', par['ultima'], 'fecha')) for par in datos['duos']]),
        serie('Red de colaboradores', [
            fila(nodo['nombre'], nodo['colaboradores'], 'numero',
                 dato('Canciones', nodo['canciones'])) for nodo in datos['conexiones']]),
        serie('Dúos por canciones distintas', [
            fila(' y '.join(par['artistas'])[:350], par['canciones'], 'numero',
                 dato('Escuchas', par['reproducciones']), dato('Primera escucha', par['primera'], 'fecha'),
                 dato('Última escucha', par['ultima'], 'fecha')) for par in datos['duos_por_canciones']]),
    ])


def construir_panel():
    """Una secuencia compartida para todos los bloques. Ninguna escritura en la BD."""
    zona = ZoneInfo(settings.ZONA_HORARIA)
    eventos, fichas = obtener_datos_personales(None)
    calidad = preparar(eventos, fichas)
    calidad['original_ms'] = sum(e.ms_original or e.ms or 0 for e in eventos)
    calidad['efectivo_ms'] = sum(e.ms or 0 for e in eventos)
    seleccion = seleccionar(eventos, None, zona)
    if not seleccion:
        raise ValueError('No hay historial con tiempo de escucha para preparar el panel.')
    descripciones = describir_canciones(fichas)
    incorporar_primeras_escuchas(eventos, descripciones, zona)
    desde, hasta = fecha_local(eventos[0], zona), fecha_local(eventos[-1], zona)
    perfil = construir_perfil(eventos, descripciones, zona, hasta, None, identidad_vacia())
    perfiles_anuales = construir_perfiles_anuales_web(eventos, descripciones, zona, hasta)
    cap = obtener_capsula(eventos, descripciones, zona, hasta)
    diagnostico = obtener_diagnostico_calidad()
    rankings = obtener_rankings(seleccion, descripciones, zona, (hasta-desde).days+1,
                                LIMITE, limite_favoritos=100)
    tendencias = obtener_tendencias(eventos, seleccion, descripciones, zona, hasta, 5,
                                    limite_etapas=100)
    diversidad = obtener_diversidad(seleccion, descripciones, zona, LIMITE, limite_generos=250)
    records = obtener_records(eventos, seleccion, descripciones, zona, 5)
    privados = leer_logros_privados()
    evaluacion = evaluar_logros(eventos, descripciones, zona, {}, privados)
    logros = mostrar_logros(evaluacion['encontrados'], evaluacion['progreso'], hasta, privados)
    coleccion = logros['coleccion']
    dias = resumir_calendario(eventos, descripciones, zona, hasta)
    calendario = [
        Dia(fecha=d['fecha'], tiempo_ms=d['tiempo_ms'], escuchas_validas=d['escuchas_validas'],
            artistas_nuevos=d['artistas_nuevos'], regresos=len(d['redescubrimientos']),
            record_tiempo_observado=d['record_tiempo_observado']) for d in dias[-3660:]]
    _sesiones_diarias(seleccion, zona, calendario)
    _recuerdos_diarios(seleccion, zona, calendario, descripciones)
    meses = [fila(f"{x['anio']}-{x['mes']:02d}", x['escuchas_validas'], 'numero',
                  dato('Tiempo sin solapes', x['tiempo_ms'], 'ms'), dato('Días activos', x['dias_activos']),
                  dato('Artistas nuevos', x['artistas_nuevos']),
                  dato('Cambio mensual', x['cambio_escuchas']))
             for x in resumir_meses(dias)[-100:]]
    regresos = [fila(x['nombre'], x['ausencia_dias'], 'numero',
                     dato('Regreso', d['fecha'], 'fecha'),
                     dato('Escucha anterior', x['ultima'], 'fecha'))
                for d in reversed(dias) for x in d['redescubrimientos']][:50]
    artistas = {a['id']: a['nombre'] for d in descripciones.values() for a in d['artistas']}
    canciones = {d['cancion']['id']: d['cancion']['nombre'] for d in descripciones.values()}
    areas = {'musicbrainz:' + area['mbid']: area.get('nombre') for c in fichas.values()
             for e in c['entidades'].values() if (area := e.get('begin_area')) and area.get('mbid')}
    perfil_seccion = _perfil(perfil, calidad, diagnostico, cap,
                             _cobertura_catalogo(eventos, fichas))
    tendencias_seccion = _tendencias(tendencias)
    tendencias_seccion.series.append(_primeros_descubrimientos(eventos, descripciones, zona))
    return PanelMusical(
        version=1,
        generado=datetime.now(timezone.utc), desde=desde, hasta=hasta, zona=zona.key,
        total=diagnostico['conteos']['total'],
        perfil=(perfil['arquetipo_principal'] or {}).get('nombre', 'Perfil en formación'),
        secundario=(perfil['arquetipo_secundario'] or {}).get('nombre'),
        destacados=[dato('Escuchas válidas', perfil['evidencia']['escuchas_validas']),
                    dato('Bucles', perfil['evidencia']['bucles']),
                    dato('Logros', f"{coleccion['obtenidos']}/{coleccion['total']}")],
        calendario=calendario,
        perfiles_anuales=perfiles_anuales,
        secciones=[
            seccion('Perfil', perfil_seccion.series +
                    _diversidad(diversidad, artistas, canciones, areas).series +
                    _records(records, zona, dias).series),
            _rankings(rankings), tendencias_seccion,
            _logros(logros),
            _colaboraciones(obtener_albumes(eventos, seleccion, descripciones, {}, zona, LIMITE)),
            seccion('Calendario', [
                serie('Actividad mensual', meses[::-1], 'Escuchas válidas por mes.'),
                serie('Reencuentros', regresos,
                      'Días sin escuchar un tema antes de recuperarlo tras al menos 180 días.')]),
        ])


def _serializar_panel(panel):
    """Si falta espacio, conserva los días completos más recientes con detalle."""
    contenido = panel.model_dump_json(exclude_none=True).encode('utf-8')
    exceso = len(contenido) - MAX_BYTES
    if exceso <= 0:
        return contenido
    for campo in ('sesiones', 'recuerdos'):
        for dia in panel.calendario:
            if getattr(dia, campo) is None:
                continue
            previo = len(dia.model_dump_json(exclude_none=True).encode('utf-8'))
            setattr(dia, campo, None)
            exceso -= previo - len(dia.model_dump_json(exclude_none=True).encode('utf-8'))
            if exceso <= 0:
                break
        if exceso <= 0:
            break
    return panel.model_dump_json(exclude_none=True).encode('utf-8')


def actualizar_tras_lote(*, comprobar=False, refrescar=True):
    """Actualiza el reparto y publica una vez, sin solapar dos generaciones."""
    from src.backend.conexdb import gestionar_conexion
    from src.backend.logs import logger_personalizado

    try:
        with gestionar_conexion() as conexion:
            with conexion.cursor() as cursor:
                cursor.execute('SELECT pg_try_advisory_lock(%s)', (187946216,))
                if not cursor.fetchone()[0]:
                    return 'ocupado'
                ruta = ruta_panel()
                if ruta.exists():
                    if ruta.stat().st_size > MAX_BYTES:
                        return 'requiere_revision'
                    previo = PanelMusical.model_validate_json(ruta.read_bytes())
                    if previo.origen_hash != origen_hash():
                        return 'origen_distinto'
                    if comprobar and ruta_detalle(previo).is_file():
                        from src.backend.analisis.general import resumen_para_validar_panel
                        from src.backend.panel_web import inspeccionar_panel
                        estado = inspeccionar_panel(resumen_para_validar_panel())
                        if estado.get('verificacion') == 'comprobada':
                            return 'vigente'
                inicio = huella_catalogo_actual()
                if refrescar:
                    cursor.execute("SET LOCAL lock_timeout = '5s'")
                    cursor.execute('REFRESH MATERIALIZED VIEW CONCURRENTLY analisis.reparto_tiempo')
            conexion.commit()
            return publicar(inicio)['estado']
    except Exception as error:  # El enriquecimiento ya confirmado debe continuar.
        logger_personalizado('PANEL_LOTE', 'catalogo.log').warning(
            '[PANEL_PENDIENTE] --> tipo=%s', type(error).__name__)
        return 'pendiente'


def publicar(huella_inicial=None):
    """Reemplaza el informe de forma atómica si su versión anterior no ha cambiado."""
    ruta = ruta_panel()
    ruta.parent.mkdir(parents=True, exist_ok=True)

    def huella():
        """Devuelve la huella del informe previo.

        Args:
            Esta función no recibe argumentos.

        Returns:
            Huella SHA-256 o None si el informe todavía no existe.
        """
        return sha256(ruta.read_bytes()).hexdigest() if ruta.exists() else None

    anterior = huella()
    previo = PanelMusical.model_validate_json(ruta.read_bytes()) if anterior else None
    if previo and previo.origen_hash != origen_hash():
        raise ValueError('El informe procede de otra base local.')
    panel = construir_panel()
    resumen = obtener_estadisticas_generales(limite_top=1)
    total_actual = resumen.get('totales', {}).get('reproducciones')
    if total_actual is not None and panel.total != total_actual:
        raise ValueError('El origen cambió mientras se preparaba el informe; vuelve a generarlo.')
    rangos = resumen.get('rango_disponible') or {}
    try:
        catalogo_hash = huella_catalogo_actual()
    except Exception:  # pylint: disable=broad-exception-caught
        catalogo_hash = None
    if huella_inicial is not None and catalogo_hash != huella_inicial:
        raise ValueError('El catálogo cambió durante la publicación.')
    panel = panel.model_copy(update={
        'tiempo_ms_total': resumen.get('tiempos_ms', {}).get('total'),
        'resumen_desde': rangos.get('desde'),
        'resumen_hasta': rangos.get('hasta'),
        'origen_hash': origen_hash(),
        'catalogo_hash': catalogo_hash,
    })
    detalle = panel.model_dump_json(exclude_none=True).encode()
    if len(detalle) > MAX_DETALLE:
        raise ValueError('El detalle supera el tamaño admitido.')
    # El límite histórico de v1 no debe recortar el calendario de v2.
    compatible = panel.model_copy(deep=True)
    compatible.secciones = [g for g in compatible.secciones if g.titulo != 'Álbumes']
    contenido = _serializar_panel(compatible)
    if len(contenido) > MAX_BYTES:
        raise ValueError('El informe supera el tamaño admitido.')
    panel_validado = PanelMusical.model_validate_json(contenido)
    if total_actual is not None and panel_validado.total != total_actual:
        raise ValueError('El informe no coincide con el resumen actual de la API.')
    complemento = ruta_detalle(panel_validado)
    guardar_atomico(complemento, detalle, None, lambda: 'existe' if complemento.exists() else None)
    try:
        guardar_atomico(ruta, contenido, anterior, huella)
    except Exception:
        complemento.unlink(missing_ok=True)
        raise
    if previo:
        try:
            ruta_detalle(previo).unlink(missing_ok=True)
        except OSError:
            pass  # Un lector de Windows puede mantener abierta la copia anterior.
    if huella_inicial is None:
        print(f'Panel generado hasta {panel.hasta} · {len(panel.secciones)} secciones · '
              f'{len(contenido)} bytes')
    return {'estado': 'listo', 'generado': panel.generado.isoformat(),
            'desde': panel.desde.isoformat(), 'hasta': panel.hasta.isoformat(),
            'total': panel.total, 'bytes': len(contenido)}


if __name__ == '__main__':
    publicar()
