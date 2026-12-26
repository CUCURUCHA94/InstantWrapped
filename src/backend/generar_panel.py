"""Genera una proyección web sin archivos privados, identificadores ni eventos."""
from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
from zoneinfo import ZoneInfo

from config.settings import settings
from src.backend.analisis.archivo_privado import guardar_atomico
from src.backend.analisis.calidad import obtener_diagnostico_calidad
from src.backend.analisis.datos_personales import obtener_datos_personales
from src.backend.analisis.diversidad_personal import obtener_diversidad
from src.backend.analisis.identidad_estado import identidad_vacia
from src.backend.analisis.identidad_logros import evaluar_logros, mostrar_logros
from src.backend.analisis.identidad_catalogo_logros import CATALOGO
from src.backend.analisis.identidades_personales import (
    describir_canciones, incorporar_primeras_escuchas,
)
from src.backend.analisis.general import obtener_estadisticas_generales
from src.backend.analisis.perfil_personal import (
    construir_perfil, construir_perfiles_anuales_web,
)
from src.backend.analisis.recuerdos_personales import (
    obtener_capsula, resumir_calendario, resumir_meses,
)
from src.backend.analisis.resumen_personal import (
    obtener_rankings, obtener_records, obtener_tendencias,
)
from src.backend.analisis.sesiones_personales import (
    fecha_local, obtener_sesiones, preparar, seleccionar,
)
from src.backend.panel_web import (
    MAX_BYTES, Dato, Dia, Fila, PanelMusical, Seccion, Serie, origen_hash,
    huella_catalogo_actual, ruta_panel,
)

LIMITE = 15
TIPOS = {'canciones': 'Canciones', 'artistas': 'Artistas', 'albumes': 'Álbumes'}
PRESENTACION_LOGROS = {
    'primera_cancion': ('Canciones', 'nota', 1),
    'diez_canciones': ('Canciones', 'nota', 2),
    'veinticinco_canciones': ('Canciones', 'nota', 3),
    'cincuenta_canciones': ('Canciones', 'nota', 4),
    'cien_canciones': ('Canciones', 'nota', 5),
    'doscientas_cincuenta_canciones': ('Canciones', 'nota', 6),
    'mil_canciones': ('Canciones', 'nota', 7),
    'cinco_artistas': ('Artistas', 'microfono', 1),
    'diez_artistas': ('Artistas', 'microfono', 2),
    'veinticinco_artistas': ('Artistas', 'microfono', 3),
    'cincuenta_artistas': ('Artistas', 'microfono', 4),
    'cien_artistas': ('Artistas', 'microfono', 5),
    'doscientos_cincuenta_artistas': ('Artistas', 'microfono', 6),
    'tres_albumes': ('Álbumes', 'disco', 1),
    'cinco_albumes': ('Álbumes', 'disco', 2),
    'diez_albumes': ('Álbumes', 'disco', 3),
    'veinticinco_albumes': ('Álbumes', 'disco', 4),
    'cincuenta_albumes': ('Álbumes', 'disco', 5),
    'tres_generos': ('Géneros', 'onda', 1),
    'cinco_generos': ('Géneros', 'onda', 2),
    'diez_generos': ('Géneros', 'onda', 3),
    'veinte_generos': ('Géneros', 'onda', 4),
    'dos_decadas': ('Décadas', 'calendario', 1),
    'tres_decadas': ('Décadas', 'calendario', 2),
    'cuatro_decadas': ('Décadas', 'calendario', 3),
    'tres_origenes': ('Orígenes', 'globo', 1),
    'cinco_origenes': ('Orígenes', 'globo', 2),
    'diez_origenes': ('Orígenes', 'globo', 3),
    'colaboracion': ('Colaboraciones', 'duo', 1),
    'cinco_colaboraciones': ('Colaboraciones', 'duo', 2),
    'veinticinco_colaboraciones': ('Colaboraciones', 'duo', 3),
    'album_completo': ('Álbumes completos', 'disco_abierto', 1),
    'tres_albumes_completos': ('Álbumes completos', 'disco_abierto', 2),
    'diez_albumes_completos': ('Álbumes completos', 'disco_abierto', 3),
    'redescubrimiento': ('Reencuentros', 'onda', 1),
    'cinco_retornos': ('Reencuentros', 'onda', 2),
    'veinticinco_retornos': ('Reencuentros', 'onda', 3),
    'dia_bisiesto': ('Extras', 'estrella', 1),
    'estreno': ('Extras', 'estrella', 1),
    'siete_dias': ('Días escuchados', 'calendario', 1),
    'treinta_dias': ('Días escuchados', 'calendario', 2),
    'cien_dias': ('Días escuchados', 'calendario', 3),
    'tres_meses': ('Meses escuchados', 'calendario', 1),
    'doce_meses': ('Meses escuchados', 'calendario', 2),
    'veinticuatro_meses': ('Meses escuchados', 'calendario', 3),
    'dos_anios': ('Años escuchados', 'calendario', 1),
    'cinco_anios': ('Años escuchados', 'calendario', 2),
    'racha_tres': ('Rachas', 'llama', 1),
    'racha_siete': ('Rachas', 'llama', 2),
    'racha_treinta': ('Rachas', 'llama', 3),
    'una_hora': ('Tiempo', 'auriculares', 1),
    'diez_horas': ('Tiempo', 'auriculares', 2),
    'cien_horas': ('Tiempo', 'auriculares', 3),
    'cancion_diez_dias': ('Una canción', 'nota', 1),
    'cancion_cincuenta_dias': ('Una canción', 'nota', 2),
    'artista_diez_dias': ('Un artista', 'microfono', 1),
    'artista_treinta_dias': ('Un artista', 'microfono', 2),
    'cinco_artistas_dia': ('Artistas en un día', 'grupo', 1),
    'quince_artistas_dia': ('Artistas en un día', 'grupo', 2),
    'cinco_canciones_sesion': ('Canciones por sesión', 'sesion', 1),
    'quince_canciones_sesion': ('Canciones por sesión', 'sesion', 2),
    'diez_noches': ('Noches', 'luna', 1),
    'diez_mananas': ('Madrugadas', 'sol', 1),
    'diez_fines_semana': ('Fines de semana', 'calendario', 1),
}
FIGURAS_LOGROS = {
    'redescubrimiento': 'especial_a', 'cinco_albumes': 'especial_b',
    'diez_generos': 'especial_c', 'veinte_generos': 'especial_d',
    'veinticinco_retornos': 'especial_e', 'cien_horas': 'especial_f',
    'diez_noches': 'especial_g', 'quince_canciones_sesion': 'especial_h',
    'dia_bisiesto': 'extra_a', 'estreno': 'extra_b',
}
assert set(PRESENTACION_LOGROS) == set(CATALOGO)
INDICADORES = {
    'exploracion': ('Exploración', 'Artistas descubiertos dentro del periodo.'),
    'fidelidad': ('Fidelidad', 'Peso del artista más escuchado, repartiendo los créditos.'),
    'diversidad': ('Diversidad', 'Probabilidad de encontrar artistas distintos en dos escuchas.'),
    'nostalgia': ('Nostalgia', 'Temas que ya conocías desde hacía al menos un año.'),
    'constancia': ('Constancia', 'Días con escuchas válidas sobre los días observados.'),
    'repeticion': ('Repetición', 'Escuchas consecutivas del mismo tema con ≤ 1 min de pausa.'),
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
               dato('Sin canción', diagnostico['conteos']['sin_cancion']),
               dato('Escucha más larga', maximo.get('nombre')),
               dato('Tiempo registrado', maximo.get('tiempo_ms'), 'ms'),
               dato('Duración en catálogo', maximo.get('duracion_catalogo_ms'), 'ms'),
               dato('Casos similares', maximo.get('similares_mismo_motivo'))]),
        cobertura,
    ])


def _sesiones(s):
    dias = ['Lunes', 'Martes', 'Miércoles', 'Jueves', 'Viernes', 'Sábado', 'Domingo']
    resumen = [dato('Tiempo de escucha', s['tiempo_ms'], 'ms'),
               dato('Escuchas con duración', s['escuchas'])]
    series = []
    for clave, titulo, pausa in [('sesion', 'Sesiones', 5), ('continua', 'Escucha continua', 1),
                                 ('maraton', 'Maratones', 15)]:
        grupos = s['grupos'][clave]
        series.append(serie(titulo, [
            fila(g['inicio_estimado'].strftime('%d/%m/%Y · %H:%M'), g['tiempo_ms'], 'ms',
                 dato('Escuchas', g['escuchas']), dato('Pausas', g['pausas_ms'], 'ms'),
                 dato('Cambios de plataforma', g['cambios_plataforma']),
                 dato('Categoría', g['banda']),
                 dato('Fin observado', 'Sí' if g['cierre_observado'] else 'No'))
            for g in grupos],
            f'Grupos recientes con pausas de hasta {pausa} min. La duración excluye pausas.',
            [dato('Total de grupos', s['totales_grupos'][clave]), *resumen]))
    nombres = {'trackdone': 'Fin de pista', 'clickrow': 'Selección manual', 'fwdbtn': 'Siguiente',
               'backbtn': 'Anterior', 'appload': 'Inicio de la app', 'playbtn': 'Reproducir',
               'remote': 'Control remoto', 'endplay': 'Fin de reproducción',
               'logout': 'Cierre de sesión',
               'trackerror': 'Error de reproducción', 'unexpected-exit': 'Cierre inesperado',
               'unexpected-exit-while-paused': 'Cierre en pausa', 'unknown': 'Desconocido',
               'switched-to-video': 'Cambio a vídeo'}
    for campo, titulo in [('franjas', 'Franjas horarias'), ('dias_iso', 'Días de la semana'),
                          ('horas', 'Horas del día'), ('estaciones', 'Estaciones'),
                          ('motivos_inicio', 'Cómo empieza la escucha'),
                          ('motivos_fin', 'Cómo termina')]:
        filas = []
        for k, v in sorted(s[campo].items()):
            nombre = dias[k-1] if campo == 'dias_iso' else (
                f'{k:02d}:00' if campo == 'horas' else nombres.get(k, str(k).capitalize()))
            filas.append(fila(nombre, v, 'numero', cuota('Peso', v / s['escuchas'])))
        series.append(serie(titulo, filas[:40], 'Reproducciones con duración positiva.'))
    return seccion('Sesiones', series)


def _albumes(a, artistas):
    discos = []
    for disco in a['albumes']:
        detalles = [dato('Pistas distintas', disco['pistas_distintas']),
                    cuota('Peso de la pista favorita', disco['concentracion_pista']),
                    dato('Primera escucha', disco['primera_escucha_personal'], 'fecha'),
                    dato('Lanzamiento', disco['fecha_edicion'])]
        if disco['cobertura']:
            detalles.append(cuota('Cobertura', disco['cobertura']['proporcion']))
            for campo, titulo in [('cobertura', 'Ciclos'), ('misma_sesion', 'En una sesión'),
                                  ('orden_original', 'En orden'),
                                  ('shuffle_registrado', 'En aleatorio'),
                                  ('escucha_integra', 'Íntegros')]:
                detalles.append(dato(titulo, disco['ciclos'][campo]))
        discos.append(fila(disco['nombre'], disco['reproducciones'], 'numero', *detalles))
    return seccion('Álbumes', [
        serie('Álbumes más escuchados', discos,
              'Escuchas válidas en álbumes confirmados por Spotify. '
              'Los ciclos requieren una lista de pistas completa.'),
        serie('Dúos', [fila(' × '.join(x['artistas']), x['reproducciones'], 'numero',
                             dato('Temas en común', x['canciones']),
                             dato('Primera vez', x['primera'], 'fecha'),
                             dato('Última vez', x['ultima'], 'fecha')) for x in a['duos']],
              'Escuchas con créditos para ambos artistas. Un tema puede incluir varios dúos.'),
        serie('Red de colaboradores', [fila(x['nombre'], x['colaboradores'], 'numero',
                                            dato('Canciones', x['canciones']))
                                      for x in a['conexiones']],
              'Número de artistas distintos con los que comparte créditos.'),
        serie('Primeros descubrimientos', [fila(artistas.get(x['id']), str(x['primera']), 'fecha')
                                          for x in a['descubrimientos_artistas']]),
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
            nombre = nombres.get(key) or (f'Área {i+1}' if campo == 'areas_inicio' else str(key))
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


def _records(r, zona):
    series = []
    for campo, titulo, valor, unidad in [
            ('dias_por_tiempo', 'Días con más tiempo', 'tiempo_ms', 'ms'),
            ('dias_por_reproducciones', 'Días con más escuchas', 'reproducciones', 'numero'),
            ('dias_por_bucles', 'Días con más bucles', 'bucles', 'numero')]:
        series.append(serie(titulo, [
            fila(str(x['fecha']), x[valor], unidad,
                 dato('Escuchas válidas', x.get('reproducciones')),
                 dato('Tiempo', x.get('tiempo_ms'), 'ms')) for x in r[campo]],
            'El tiempo acumulado suma las reproducciones, incluso si se solapan.'))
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


def _logros(datos):
    ganados, pendientes = [], []
    for x in datos['logros']:
        clase = x.get('clase', 'normal')
        oculto = not x['desbloqueado'] and clase != 'normal'
        clave = x.get('id')
        familia, icono, nivel = PRESENTACION_LOGROS.get(clave, ('Otros hitos', 'estrella', 1))
        if x['desbloqueado']:
            titulo = str(x.get('titulo', 'Logro'))
            entrada = fila(titulo, x['fecha'], 'fecha',
                           dato('Recompensas', ', '.join(x['recompensas'].values()) or None))
            actualizacion = {'icono': icono, 'nivel': nivel, 'familia': familia,
                             'clase': clase, 'estado': 'conseguido'}
            if clave in FIGURAS_LOGROS:
                actualizacion['figura'] = FIGURAS_LOGROS[clave]
            ganados.append(entrada.model_copy(update=actualizacion))
        elif oculto:
            entrada = fila('Por descubrir', 'Por descubrir', 'numero')
            pendientes.append(entrada.model_copy(update={'icono': 'candado', 'clase': 'secreto',
                                                         'estado': 'pendiente'}))
        else:
            titulo = str(x.get('titulo', 'Logro'))
            entrada = fila(titulo, f"{x['progreso']} / {x['meta']}", 'numero')
            pendientes.append(entrada.model_copy(update={'icono': icono, 'nivel': nivel,
                                                         'familia': familia, 'clase': clase,
                                                         'estado': 'pendiente'}))
    return seccion('Logros', [
        serie('Conseguidos', ganados, 'Los extras son ultrasecretos y no cuentan para completar la colección.'),
        serie('Pendientes', pendientes, 'Progreso actual de las metas visibles.'),
    ])


def construir_panel():
    """Una secuencia compartida para todos los bloques. Ninguna escritura en la BD."""
    zona = ZoneInfo(settings.ZONA_HORARIA)
    eventos, fichas = obtener_datos_personales(None)
    calidad = preparar(eventos, fichas)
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
    diversidad = obtener_diversidad(seleccion, descripciones, zona, LIMITE)
    records = obtener_records(eventos, seleccion, descripciones, zona, 5)
    evaluacion = evaluar_logros(eventos, descripciones, zona, {})
    logros = mostrar_logros(evaluacion['encontrados'], evaluacion['progreso'], hasta)
    coleccion = logros['coleccion']
    dias = resumir_calendario(eventos, descripciones, zona, hasta)
    calendario = [
        Dia(fecha=d['fecha'], tiempo_ms=d['tiempo_ms'], escuchas_validas=d['escuchas_validas'],
            artistas_nuevos=d['artistas_nuevos'], regresos=len(d['redescubrimientos']),
            record_tiempo_observado=d['record_tiempo_observado']) for d in dias[-3660:]]
    meses = [fila(f"{x['anio']}-{x['mes']:02d}", x['escuchas_validas'], 'numero',
                  dato('Tiempo', x['tiempo_ms'], 'ms'), dato('Días activos', x['dias_activos']),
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
                    _records(records, zona).series),
            _rankings(rankings), tendencias_seccion,
            _logros(logros),
            seccion('Calendario', [
                serie('Actividad mensual', meses[::-1], 'Escuchas válidas por mes.'),
                serie('Reencuentros', regresos,
                      'Días sin escuchar un tema antes de recuperarlo tras al menos 180 días.')]),
        ])


def publicar():
    """Reemplaza el informe de forma atómica si su versión anterior no ha cambiado."""
    ruta = ruta_panel()
    ruta.parent.mkdir(parents=True, exist_ok=True)

    def huella():
        return sha256(ruta.read_bytes()).hexdigest() if ruta.exists() else None

    anterior = huella()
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
    panel = panel.model_copy(update={
        'tiempo_ms_total': resumen.get('tiempos_ms', {}).get('total'),
        'resumen_desde': rangos.get('desde'),
        'resumen_hasta': rangos.get('hasta'),
        'origen_hash': origen_hash(),
        'catalogo_hash': catalogo_hash,
    })
    contenido = panel.model_dump_json(exclude_none=True).encode('utf-8')
    if len(contenido) > MAX_BYTES:
        raise ValueError('El informe supera el tamaño admitido.')
    panel_validado = PanelMusical.model_validate_json(contenido)
    if total_actual is not None and panel_validado.total != total_actual:
        raise ValueError('El informe no coincide con el resumen actual de la API.')
    guardar_atomico(ruta, contenido, anterior, huella)
    print(f'Panel generado hasta {panel.hasta} · {len(panel.secciones)} secciones · '
          f'{len(contenido)} bytes')
    return {'estado': 'listo', 'generado': panel.generado.isoformat(),
            'desde': panel.desde.isoformat(), 'hasta': panel.hasta.isoformat(),
            'total': panel.total, 'bytes': len(contenido)}


if __name__ == '__main__':
    publicar()
