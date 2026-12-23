"""Describe identidades y evidencia musical para las métricas personales"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
import re
from collections import defaultdict


def _entidad(cancion: dict, fuente: str, tipo: str, mbid: str | None) -> dict:
    """Devuelve solo la evidencia vigente sin resolver por nombre."""
    return cancion['entidades'].get((fuente, tipo, mbid), {})


def _artistas(cancion: dict) -> list[dict]:
    """Da crédito a cada participante; el orden no acredita su función."""
    creditos = cancion['datos'].get('creditos') or []
    if creditos:
        artistas = {}
        for i, a in enumerate(creditos):
            union = creditos[i - 1].get('union', '') if i else ''
            invitado = re.search(r'\b(feat\.?|ft\.?|featuring)\b', union, re.I)
            rol = ('invitado_indicado' if invitado else 'primer_credito'
                   if i == 0 else 'desconocido')
            artistas.setdefault(a['mbid'], {'id': 'mb:' + a['mbid'],
                'nombre': a['nombre'], 'rol': rol, 'mbid': a['mbid']})
        return list(artistas.values())
    principal = (cancion.get('artista_principal') or '').strip().casefold()
    return [{'id': f"local:{a['id']}", 'nombre': a['nombre'],
             'rol': 'principal_local' if principal and
                    a['nombre'].strip().casefold() == principal else 'desconocido',
             'mbid': None}
            for a in cancion['artistas_locales']]


def _album(cancion: dict) -> dict | None:
    """Cuenta solo álbumes identificados por Spotify sin enlaces ambiguos."""
    if not cancion.get('enriquecida_api'):
        return None
    locales = [a for a in cancion['albumes_locales'] if a.get('spotify_uri')]
    if len(locales) != 1:
        return None
    album = locales[0]
    if (album.get('tipo_album') or '').strip().lower() != 'album':
        return None
    edicion = cancion['edicion']
    datos = _entidad(cancion, 'musicbrainz', 'edicion', edicion)
    referencia = next((e for e in cancion['datos'].get('ediciones', [])
                       if e['mbid'] == edicion), {})
    titulo = datos.get('titulo') or referencia.get('titulo')
    coincide = titulo and titulo.strip().casefold() == album['nombre'].strip().casefold()
    return {'id': album['spotify_uri'], 'nombre': album['nombre'],
            'edicion': edicion if coincide else None,
            'fecha_edicion': album.get('fecha_lanzamiento'), 'tipo_album': 'album',
            'fuente_tipo_album': 'spotify'}


def _valores(cancion: dict, campo: str, artistas: list[dict]) -> tuple[list[str], str]:
    """Conserva el nivel de evidencia de los atributos múltiples."""
    grabacion = _entidad(cancion, 'wikidata', 'grabacion', cancion['grabacion'])
    if grabacion.get(campo):
        return sorted(set(grabacion[campo])), 'grabacion:wikidata'
    edicion = _entidad(cancion, 'wikidata', 'edicion', cancion['edicion'])
    if edicion.get(campo):
        return sorted(set(edicion[campo])), 'edicion:wikidata'
    valores = set()
    for artista in artistas:
        evidencia = _entidad(cancion, 'wikidata', 'artista', artista['mbid'])
        valores.update(evidencia.get(campo, []))
    return sorted(valores), 'artista:wikidata' if valores else 'desconocido'


def describir(cancion: dict, id_cancion: int) -> dict:
    """Reúne identidades y atributos sin equiparar obras, ediciones y pistas."""
    artistas = _artistas(cancion)
    album = _album(cancion)
    generos, origen_genero = _valores(cancion, 'generos', artistas)
    paises, origen_pais, areas = set(), set(), set()
    origenes_artistas = defaultdict(set)
    for artista in artistas:
        mbid = artista['mbid']
        mb = _entidad(cancion, 'musicbrainz', 'artista', mbid)
        wiki = _entidad(cancion, 'wikidata', 'artista', mbid)
        if wiki.get('paises_origen'):
            origenes = ['wikidata:' + p for p in wiki['paises_origen']]
            origen_pais.add('artista:wikidata')
        elif mb.get('pais'):
            origenes = ['musicbrainz:' + mb['pais']]
            origen_pais.add('artista:musicbrainz')
        else:
            origenes = []
        for origen in origenes:
            paises.add(origen)
            origenes_artistas[origen].add(artista['id'])
        if mb.get('begin_area'):
            areas.add('musicbrainz:' + mb['begin_area']['mbid'])
    idiomas = set()
    for obra in cancion['datos'].get('obras', []):
        mb = _entidad(cancion, 'musicbrainz', 'obra', obra['mbid'])
        wiki = _entidad(cancion, 'wikidata', 'obra', obra['mbid'])
        idiomas.update('musicbrainz:' + i for i in mb.get('idiomas', []))
        idiomas.update('wikidata:' + i for i in wiki.get('idiomas', []))
    fecha = cancion['datos'].get('primera_publicacion', '')
    anio = int(fecha[:4]) if isinstance(fecha, str) and re.match(
        r'^[0-9]{4}', fecha) else None
    clave = ('mb:' + cancion['grabacion'] if cancion['grabacion']
             else f'local:{id_cancion}')
    return {'cancion': {'id': clave, 'nombre': cancion['nombre'],
                        'duracion_ms': cancion['datos'].get('duracion_ms'),
                        'primera_publicacion': fecha or None},
            'artistas': artistas, 'album': album, 'generos': generos,
            'origen_genero': origen_genero, 'paises': sorted(paises),
            'origenes_artistas': dict(origenes_artistas),
            'origen_pais': sorted(origen_pais), 'areas_inicio': sorted(areas),
            'idiomas_obra': sorted(idiomas), 'anio_primera_publicacion': anio,
            'estado_vinculo': cancion['estado'] or 'local'}


def describir_canciones(canciones: dict) -> dict:
    """Prepara una sola descripción por pista local."""
    return {i: describir(c, i) for i, c in canciones.items()}


def incorporar_primeras_escuchas(eventos: list, descripciones: dict, zona) -> None:
    """Añade la primera escucha válida observada hasta el corte."""
    primeras = {}

    def objetos(d: dict):
        yield 'cancion', d['cancion']
        for artista in d['artistas']:
            yield 'artista', artista
        if d['album']:
            yield 'album', d['album']

    for e in eventos:
        if not e.valido:
            continue
        d = descripciones[e.cancion]
        dia = e.instante.astimezone(zona).date()
        for tipo, obj in objetos(d):
            primeras.setdefault((tipo, obj['id']), dia)
    for d in descripciones.values():
        for tipo, obj in objetos(d):
            obj['primera_escucha_personal'] = primeras.get((tipo, obj['id']))
