"""Verifica el enriquecimiento automático con proveedores simulados"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
#--| Utilidades de pruebas
from test.helpers import crear_conexion_mock, cursor_mock
from test.test_fuentes import ARTISTA, GRABACION, artista, grabacion
#--| Terceros
import httpx
import pytest
#--| Mis imports
from src.backend.catalogo import automatico, entidades, fuentes, remoto

CONTACTO = 'https://example.org/instantwrapped'


def _resultado(mbid: str = GRABACION, album: str = 'Sol') -> dict:
    return {'id': mbid, 'title': 'Luz',
            'artist-credit': [{'name': 'Eco', 'artist': {
                'id': ARTISTA, 'name': 'Eco'}}],
            'releases': [{'title': album}]}


def test_busqueda_literal_y_versiones() -> None:
    url = automatico._url_busqueda('A "B" / C', 'Eco: D')
    consulta = parse_qs(urlsplit(url).query)['query'][0]
    assert r'\"B\"' in consulta and r'\/' in consulta and r'\:' in consulta
    otra = GRABACION[:-1] + '9'
    filas = [_resultado(), _resultado(otra, 'En directo')]
    datos = {'count': 2, 'recordings': filas}
    elegir = automatico._elegir
    assert elegir(datos, 'Luz', 'Eco', 'Sol')['candidatos'] == [GRABACION]
    assert elegir(datos, 'Luz', 'Eco', 'Otro')['estado'] == 'ambiguo'
    assert elegir(datos, 'Luz', 'Otro', 'Sol')['estado'] == 'sin_datos'
    assert elegir({**datos, 'count': 26}, 'Luz', 'Eco', 'Sol')[
        'estado'] == 'ambiguo'
    with pytest.raises(ValueError):
        elegir({'count': 1}, 'Luz', 'Eco', 'Sol')


def test_wikidata_por_identidad() -> None:
    url = entidades.url_wikidata('artista', ARTISTA)
    consulta = parse_qs(urlsplit(url).query)['query'][0]
    assert ARTISTA in consulta and 'P434' in consulta
    for tipo, propiedad in [('grabacion', 'P4404'), ('obra', 'P435'),
                            ('edicion', 'P5813')]:
        assert propiedad in entidades.url_wikidata(tipo, ARTISTA)
    fila = {'item': {'value': 'http://www.wikidata.org/entity/Q123'}}
    elegir = automatico._elegir_qid
    assert elegir({'results': {'bindings': [fila]}})['qid'] == 'Q123'
    assert elegir({'results': {'bindings': []}})['estado'] == 'sin_datos'
    otra = {'item': {'value': 'http://www.wikidata.org/entity/Q124'}}
    assert elegir({'results': {'bindings': [fila, otra]}})['estado'] == 'ambiguo'
    with pytest.raises(ValueError):
        elegir({'results': {'bindings': [{'item': {'value': 'https://otro'}}]}})


def test_metadatos_ampliados() -> None:
    datos = artista()
    datos['claims']['P136'] = [{'rank': 'normal', 'mainsnak': {
        'snaktype': 'value', 'datavalue': {'value': {'id': 'Q1234'}}}}]
    datos['claims']['P569'] = [{'rank': 'preferred', 'mainsnak': {
        'snaktype': 'value', 'datavalue': {'value': {
            'time': '+1980-00-00T00:00:00Z', 'precision': 9,
            'calendarmodel': 'http://www.wikidata.org/entity/Q1985727'}}}}]
    ficha = fuentes.proyectar('wikidata', datos)
    assert ficha['generos'] == ['Q1234']
    assert ficha['nacimiento'][0]['precision'] == 9
    assert ficha['nacimiento'][0]['calendario'] == 'Q1985727'
    with pytest.raises(ValueError):
        fuentes.validar_registro('wikidata', {**ficha, 'generos': ['privado']})
    mb = fuentes.proyectar('musicbrainz', {**grabacion(),
        'first-release-date': '2020', 'disambiguation': 'live'})
    assert mb['primera_publicacion'] == '2020' and mb['desambiguacion'] == 'live'


def test_etiqueta_wikidata_en_otro_idioma_o_ausente() -> None:
    datos = artista()
    datos['labels'] = {'ja': {'value': '音楽'}}
    ficha = fuentes.proyectar('wikidata', datos)
    assert ficha['idioma_etiqueta'] == 'ja'
    datos['labels'] = {}
    ficha = fuentes.proyectar('wikidata', datos)
    assert ficha == {'mbid': ARTISTA, 'qid': 'Q123'}


def test_pedido_respeta_pausa_y_destino() -> None:
    hasta = datetime.now(timezone.utc) + timedelta(seconds=120)
    conexion = crear_conexion_mock([(True,), (hasta,)], [])
    with patch.object(remoto, 'gestionar_conexion', return_value=conexion), \
            patch.object(remoto, 'obtener_json') as pedir:
        respuesta = remoto.pedir_json('musicbrainz',
            'https://musicbrainz.org/ws/2/recording/', CONTACTO)
        assert respuesta['estado'] == 'pausa'
        pedir.assert_not_called()
    with pytest.raises(ValueError):
        remoto.pedir_json('musicbrainz', 'https://example.org/', CONTACTO)
    with pytest.raises(ValueError):
        remoto.validar_contacto('sin contacto')


def test_429_y_error_transitorio() -> None:
    error = httpx.HTTPStatusError(
        'privado', request=httpx.Request('GET', CONTACTO),
        response=httpx.Response(429, headers={'Retry-After': '60'}))
    conexion = crear_conexion_mock([(True,), None], [])
    with patch.object(remoto, 'gestionar_conexion', return_value=conexion), \
            patch.object(remoto, 'obtener_json', side_effect=error):
        respuesta = remoto.pedir_json('wikidata',
            'https://query.wikidata.org/sparql', CONTACTO)
    assert respuesta['estado'] == 'pausa'
    assert respuesta['reanudar_desde'] > datetime.now(timezone.utc)
    assert 'privado' not in str(respuesta)


def test_dependencias_y_reintentos() -> None:
    conexion = crear_conexion_mock([], [])
    cursor = cursor_mock(conexion)
    trabajo = ('buscar', '7', {}, 0, 10)
    with patch.object(automatico, '_encolar') as encolar:
        assert automatico._terminar(cursor, trabajo, {
            'estado': 'ok', 'candidatos': [GRABACION]}) == 'ok'
        encolar.assert_called_once_with(cursor, 'grabacion', GRABACION, {}, 11)
    assert automatico._terminar(cursor, trabajo, {
        'estado': 'error', 'reintentar': True}) == 'espera'
    assert automatico._terminar(cursor, ('buscar', '7', {}, 4, 10), {
        'estado': 'error', 'reintentar': True}) == 'error'
    with patch.object(automatico, '_encolar') as encolar:
        automatico._terminar(cursor, ('wikidata', ARTISTA,
                                    {'tipo_entidad': 'artista'}, 0, 10), {
            'estado': 'ok', 'qid': 'Q123'})
        encolar.assert_called_once_with(
            cursor, 'entidad_wikidata', ARTISTA,
            {'qid': 'Q123', 'tipo_entidad': 'artista', 'habilitado': True}, 11)
    assert automatico._terminar(cursor, ('ediciones', GRABACION, {'offset': 0},
                                        0, 10), {
        'estado': 'continuar', 'offset': 50}) == 'continuar'
    assert cursor.execute.call_args.args[1][0] == 'pendiente'
    assert cursor.execute.call_args.args[1][1].adapted == {'offset': 50}


def test_wikidata_reutiliza_identificador_instalado() -> None:
    cursor = crear_conexion_mock([], []).__enter__.return_value.cursor.return_value
    trabajo = ('wikidata', ARTISTA, {'tipo_entidad': 'artista'}, 0, 1)
    with patch.object(entidades, 'disponible', return_value=False), \
            patch.object(entidades, 'qids_artista_local', return_value=['Q123']), \
            patch.object(automatico, 'pedir_json') as pedir:
        assert automatico._ejecutar(cursor, trabajo, CONTACTO) == {
            'estado': 'ok', 'qid': 'Q123'}
        pedir.assert_not_called()


def test_flujo_automatico_y_reanudacion() -> None:
    pasos = [{'estado': 'procesado', 'tipo': tipo, 'resultado': 'ok'}
             for tipo in ('buscar', 'grabacion', 'wikidata', 'entidad_wikidata')]
    with patch.object(automatico, '_preparar', return_value={
                'procesadas': 0, 'estados': {}, 'revision': 1}) as preparar, \
            patch.object(automatico, '_procesar_paso', side_effect=pasos) as paso, \
            patch.object(automatico, 'estado_trabajos', return_value=[]):
        datos = automatico.enriquecer_automatico(10, 4, CONTACTO)
    assert datos['trabajos_procesados'] == 4
    assert paso.call_count == 4 and preparar.call_count == 2


def test_solo_local_no_consulta_red() -> None:
    with patch.object(automatico, '_preparar', return_value={}) as preparar, \
            patch.object(automatico, '_procesar_paso') as pedir, \
            patch.object(automatico, 'estado_trabajos', return_value=[]):
        datos = automatico.enriquecer_automatico(solo_local=True)
    assert datos['trabajos_procesados'] == 0
    preparar.assert_called_once()
    pedir.assert_not_called()


def test_migracion_aditiva() -> None:
    sql = (Path(__file__).resolve().parents[1] /
           'sql/7_catalogo_trabajos.sql').read_text(encoding='utf-8').lower()
    assert 'create table if not exists catalogo.trabajo' in sql
    for palabra in ('drop ', 'delete ', 'truncate ', 'alter ', 'cache_spotify'):
        assert palabra not in sql


def test_sincronizacion_prioriza_sin_excluir_y_conserva_parametros() -> None:
    conexion = crear_conexion_mock([], [])
    cursor = cursor_mock(conexion)
    automatico._sincronizar(cursor, 4)
    consultas = cursor.execute.call_args_list
    assert "90 days" in consultas[1].args[0]
    consultas.pop(1)
    assert len(consultas) == 5
    desactivar = consultas[1].args[0]
    assert "parametros ||" in desactivar
    assert "'pendiente', 'espera'" in desactivar
    referencias, parametros = consultas[2].args
    assert parametros == (4, 4)
    assert "r.tipo IN ('artista', 'edicion', 'obra')" in referencias
    assert "'wikidata' FROM referencias r" in referencias
    assert 'nivel' not in referencias
    assert 'SUM(pr.veces)' in referencias
    assert 't.parametros ||' in referencias
    assert "t.tipo = 'entidad_wikidata'" in consultas[3].args[0]


def test_siguiente_omite_trabajos_aplazados() -> None:
    conexion = crear_conexion_mock([None], [])
    cursor = cursor_mock(conexion)
    assert automatico._siguiente(cursor) is None
    consulta = cursor.execute.call_args.args[0]
    assert "t.parametros->>'habilitado' = 'true'" in consulta
    assert "t.tipo IN ('buscar', 'grabacion')" in consulta


def test_diagnostico_cuenta_aplazados() -> None:
    conexion = crear_conexion_mock([(0,), (0,), (2,), None, (None,)], [[], [], []])
    with patch.object(automatico, 'gestionar_conexion', return_value=conexion):
        datos = automatico._diagnosticar()
    assert datos['trabajos_aplazados'] == 2
    assert datos['cambios_por_aplicar'] == 0


def test_supervision_espera_larga_y_limite():
    futuro = datetime.now(timezone.utc) + timedelta(hours=3)
    pasos = [{'estado': 'sin_trabajo', 'proximo': futuro},
             {'estado': 'procesado', 'tipo': 'buscar', 'resultado': 'ok'}]
    with (patch.object(automatico, '_preparar', return_value={}),
          patch.object(automatico, 'ampliar_generos', return_value=False),
          patch.object(automatico, '_procesar_paso', side_effect=pasos),
          patch.object(automatico.time, 'sleep') as dormir,
          patch.object(automatico, 'estado_trabajos', return_value=[])):
        datos = automatico.enriquecer_automatico(10, 1, CONTACTO, supervisar=True)
    dormir.assert_called_once_with(60)
    assert datos['trabajos_procesados'] == 1


def test_reconexion_supervisada_y_error_permanente():
    from unittest.mock import Mock
    temporal = automatico.psycopg2.OperationalError()
    operacion = Mock(side_effect=[temporal] * 10 + ['listo'])
    with patch.object(automatico.time, 'sleep') as espera:
        assert automatico._con_reconexion(operacion, 'cola', supervisar=True) == 'listo'
        assert espera.call_count == 10 and espera.call_args.args == (300,)
        with pytest.raises(automatico.ErrorCatalogoBD):
            automatico._con_reconexion(Mock(side_effect=automatico.psycopg2.ProgrammingError()),
                                       'cola', supervisar=True)
        assert espera.call_count == 10


def test_resumen_separa_pausa_y_estancamiento():
    ahora = datetime.now(timezone.utc)
    antes = ahora - timedelta(hours=1)
    filas = [{'estado': 'pendiente', 'cantidad': 4}, {'estado': 'ambiguo', 'cantidad': 2}]
    resumen = automatico._resumen_operativo(filas, 1, antes, antes)
    assert resumen['estado'] == 'posible_estancamiento'
    assert resumen['activos'] == 3 and resumen['ambiguos'] == 2
    futuro = ahora + timedelta(hours=1)
    assert automatico._resumen_operativo(filas, 1, futuro, antes)['estado'] == 'en_espera'
    assert automatico._resumen_operativo(filas, 4, None, antes)['estado'] == 'sin_trabajo_activo'


def test_generos_sin_etiquetas_no_bloquean_lote_siguiente(tmp_path, monkeypatch):
    from src.backend.catalogo import etiquetas
    from unittest.mock import MagicMock
    conexion = MagicMock()
    cursor = conexion.__enter__.return_value.cursor.return_value.__enter__.return_value
    cursor.__iter__.return_value = [('Q' + str(i),) for i in range(90000000, 90000046)]
    monkeypatch.setattr(etiquetas, '_CACHE', tmp_path / 'cache.json')
    vistos = set()
    with (patch('src.backend.conexdb.gestionar_conexion', return_value=conexion),
          patch.object(remoto, 'pedir_json', return_value={'estado': 'ok', 'datos': {}}) as pedir):
        assert etiquetas.ampliar_generos(CONTACTO, vistos)
        assert len(vistos) == 45
        assert etiquetas.ampliar_generos(CONTACTO, vistos)
        assert len(vistos) == 46
        assert not etiquetas.ampliar_generos(CONTACTO, vistos)
        assert pedir.call_count == 2
