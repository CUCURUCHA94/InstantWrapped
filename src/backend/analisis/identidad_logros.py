"""Evalúa logros musicales con evidencia fechada y visibilidad gradual"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
from datetime import date

from src.backend.analisis.sesiones_personales import fecha_local

#Cada recompensa queda copiada al desbloquearse para conservarla entre ediciones.
CATALOGO = {
    'primera_cancion': ('normal', 'Primera canción', 1, {'avatar': 'corchea'}, None),
    'diez_canciones': ('normal', 'Diez canciones', 10, {'color': 'verde'}, None),
    'cinco_artistas': ('normal', 'Cinco artistas', 5, {'titulo': 'explorador'}, None),
    'veinticinco_artistas': ('normal', 'Veinticinco artistas', 25, {'marco': 'doble'}, None),
    'tres_albumes': ('normal', 'Tres álbumes', 3, {'fondo': 'salón'}, None),
    'tres_generos': ('normal', 'Tres géneros', 3, {'insignia': 'paleta'}, None),
    'tres_decadas': ('normal', 'Tres décadas', 3, {'color': 'ámbar'}, None),
    'tres_origenes': ('normal', 'Tres orígenes', 3, {'avatar': 'globo'}, None),
    'colaboracion': ('normal', 'Una colaboración', 1, {'insignia': 'acuerdo'}, None),
    'album_completo': ('normal', 'Álbum completo', 1, {'marco': 'disco'}, None),
    'redescubrimiento': ('secreto', 'Reencuentro', 1, {'titulo': 'nostálgico'},
                        'Una canción vuelve después de una larga ausencia.'),
    'diez_generos': ('secreto', 'Diez géneros', 10, {'fondo': 'mosaico'},
                     'Explora sonidos de familias diferentes.'),
    'cinco_albumes': ('secreto', 'Cinco álbumes', 5, {'titulo': 'coleccionista'},
                     'Visita distintos álbumes musicales.'),
    'dia_bisiesto': ('ultrasecreto', 'Día bisiesto', 1, {'insignia': 'bisiesto'}, None),
    'estreno': ('ultrasecreto', 'En su estreno', 1, {'color': 'violeta'}, None),
}


def evaluar_logros(eventos: list, descripciones: dict, zona, ediciones: dict) -> dict:
    """Detecta hitos por descubrimientos y evidencia de catálogo disponible."""
    vistos = {k: set() for k in ('canciones', 'artistas', 'albumes', 'generos',
                                 'decadas', 'origenes', 'colaboraciones',
                                 'completos', 'retornos', 'bisiestos', 'estrenos')}
    reglas = {'primera_cancion': 'canciones', 'diez_canciones': 'canciones',
              'cinco_artistas': 'artistas', 'veinticinco_artistas': 'artistas',
              'tres_albumes': 'albumes', 'cinco_albumes': 'albumes',
              'tres_generos': 'generos', 'diez_generos': 'generos',
              'tres_decadas': 'decadas', 'tres_origenes': 'origenes',
              'colaboracion': 'colaboraciones', 'album_completo': 'completos',
              'redescubrimiento': 'retornos', 'dia_bisiesto': 'bisiestos',
              'estreno': 'estrenos'}
    por_regla = {campo: [k for k, v in reglas.items() if v == campo] for campo in vistos}
    ultimas, pistas_album, encontrados = {}, {}, {}

    def registrar(campo: str, valor: str, dia: date, contexto: dict) -> None:
        vistos[campo].add(valor)
        for clave in por_regla[campo]:
            clase, titulo, meta, recompensas, _ = CATALOGO[clave]
            if clave not in encontrados and len(vistos[campo]) >= meta:
                encontrados[clave] = {'fecha': dia.isoformat(), 'clase': clase,
                    'titulo': titulo, 'recompensas': dict(recompensas),
                    'contexto': contexto}

    for evento in eventos:
        if not evento.valido:
            continue
        dia = fecha_local(evento, zona)
        d = descripciones[evento.cancion]
        cancion = d['cancion']
        clave = cancion['id']
        nueva = clave not in vistos['canciones']
        contexto = {'tipo': 'cancion', 'id': clave, 'nombre': cancion['nombre']}
        registrar('canciones', clave, dia, contexto)
        if clave in ultimas and (dia - ultimas[clave]).days >= 180:
            registrar('retornos', clave, dia, contexto)
        ultimas[clave] = dia
        for artista in d['artistas']:
            registrar('artistas', artista['id'], dia,
                      {'tipo': 'artista', 'id': artista['id'], 'nombre': artista['nombre']})
        if len(d['artistas']) >= 2:
            registrar('colaboraciones', clave, dia, contexto)
        for genero in d['generos']:
            registrar('generos', genero, dia, {'tipo': 'genero', 'id': genero})
        for origen in d['paises']:
            registrar('origenes', origen, dia, {'tipo': 'origen_artista', 'id': origen})
        anio = d['anio_primera_publicacion']
        if anio and 0 < anio <= dia.year:
            registrar('decadas', str(anio // 10 * 10), dia,
                      {'tipo': 'decada', 'anio': anio // 10 * 10})
        if d['album']:
            album = d['album']
            registrar('albumes', album['id'], dia,
                      {'tipo': 'album', 'id': album['id'], 'nombre': album['nombre']})
            edicion = ediciones.get(album['edicion'])
            if edicion and edicion['lista_completa']:
                esperadas = {'mb:' + p for p in edicion['pistas']}
                escuchadas = pistas_album.setdefault(album['id'], set())
                escuchadas.add(clave)
                if (esperadas and len(esperadas) == len(edicion['pistas'])
                        and esperadas <= escuchadas):
                    registrar('completos', album['id'], dia,
                              {'tipo': 'album', 'id': album['id'], 'nombre': album['nombre']})
        if nueva and dia.month == 2 and dia.day == 29:
            registrar('bisiestos', clave, dia, contexto)
        fecha_publicacion = cancion.get('primera_publicacion')
        if nueva and fecha_publicacion == dia.isoformat():
            registrar('estrenos', clave, dia, contexto)
    progreso = {k: min(len(vistos[campo]), CATALOGO[k][2]) for k, campo in reglas.items()}
    return {'encontrados': encontrados, 'progreso': progreso}


def conservar_logros(guardados: dict, encontrados: dict) -> dict:
    """Une hitos nuevos y antiguos, conservando recompensas y fechas tempranas."""
    resultado = {k: dict(v) for k, v in guardados.items()}
    for clave, nuevo in encontrados.items():
        anterior = resultado.get(clave)
        if anterior is None:
            resultado[clave] = nuevo
        elif nuevo['fecha'] < anterior['fecha']:
            resultado[clave] = {**anterior, 'fecha': nuevo['fecha'], 'contexto': nuevo['contexto']}
    return resultado


def mostrar_logros(logros: dict, progreso: dict, fecha: date) -> dict:
    """Oculta los ultrasecretos pendientes y da pistas de los secretos."""
    visibles = []
    vigentes = {k: v for k, v in logros.items() if v['fecha'] <= fecha.isoformat()}
    for clave, (clase, titulo, meta, _, pista) in CATALOGO.items():
        logro = vigentes.get(clave)
        if clase == 'ultrasecreto' and not logro:
            continue
        fila = {'id': clave, 'clase': clase, 'titulo': titulo, 'desbloqueado': bool(logro)}
        if logro:
            fila.update(fecha=logro['fecha'], contexto=logro['contexto'],
                        recompensas=logro['recompensas'])
        elif clase == 'normal':
            fila.update(progreso=progreso.get(clave, 0), meta=meta)
        else:
            fila['pista'] = pista
        visibles.append(fila)
    for clave, logro in vigentes.items():
        if clave not in CATALOGO:
            visibles.append({'id': clave, **logro, 'desbloqueado': True})
    total = sum(v[0] != 'ultrasecreto' for v in CATALOGO.values())
    obtenidos = sum(1 for k, v in vigentes.items() if k in CATALOGO
                    and v['clase'] in ('normal', 'secreto'))
    return {'coleccion': {'obtenidos': obtenidos, 'total': total}, 'logros': visibles}
