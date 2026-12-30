"""Pruebas del informe agregado y de sus límites de publicación."""
import json
from unittest.mock import Mock
from datetime import date, datetime, timezone

import pytest

from config.settings import settings
from src.backend import api, generar_panel, panel_web
from src.backend.analisis.datos_personales import Escucha


@pytest.fixture(name='informe')
def _informe(tmp_path, monkeypatch):
    """Genera con los cálculos reales y una sola pista, sin tocar el historial local."""
    monkeypatch.setattr(settings, 'DATA_DIR', tmp_path)
    monkeypatch.setattr(settings, 'IW_PANEL_WEB', True)
    eventos = [
        Escucha(i, datetime(2026, 1, 6, 15, i, tzinfo=timezone.utc), 1, 60000,
                'plataforma_privada', False, 'playbtn', 'trackdone', True)
        for i in [1, 2]
    ]
    fichas = {1: {'artista_principal': 'Artista', 'nombre': 'Pista',
                  'artistas_locales': [{'id': 1, 'nombre': 'Artista'}],
                  'albumes_locales': [], 'enriquecida_api': False,
                  'estado': None, 'grabacion': None, 'edicion': None, 'datos': {},
                  'entidades': {}}}
    monkeypatch.setattr(generar_panel, 'obtener_datos_personales', lambda _: (eventos, fichas))
    monkeypatch.setattr(generar_panel, 'obtener_diagnostico_calidad',
                        lambda: {'conteos': {'total': 2, 'sin_cancion': 0}})
    resumen = {
        'totales': {'reproducciones': 2}, 'tiempos_ms': {'total': 120000},
        'rango_disponible': {'desde': date(2026, 1, 6), 'hasta': date(2026, 1, 6)},
    }
    monkeypatch.setattr(generar_panel, 'obtener_estadisticas_generales', lambda **_: resumen)
    monkeypatch.setattr(generar_panel, 'huella_catalogo_actual', lambda: 'a' * 64)
    monkeypatch.setattr(panel_web, 'huella_catalogo_actual', lambda: 'a' * 64)
    generar_panel.publicar()
    return panel_web.ruta_panel()


def test_publicacion_agregada(informe):
    """Los tiempos, los totales y el calendario coinciden. No hay eventos en la salida."""
    datos = panel_web.leer_panel(2)
    assert datos is not None
    assert datos['version'] == 1
    assert [s['titulo'] for s in datos['secciones']] == [
        'Perfil', 'Favoritos', 'Tendencias', 'Logros', 'Calendario']
    assert datos['perfiles_anuales'][0]['perfil'] == 'Perfil en formación'
    assert 'exploracion' not in datos['perfiles_anuales'][0]['disponibles']
    assert datos['calendario'][0]['tiempo_ms'] == 120000
    assert datos['calendario'][0]['escuchas_validas'] == 2
    assert {h['clase']: h['valor'] for h in datos['calendario'][0]['recuerdos']} == {
        'cancion': 2, 'artista': 2, 'record': 2}
    dias = {s['titulo']: s['filas'] for s in datos['secciones'][0]['series']
            if s['titulo'].startswith('Días ')}
    assert dias['Días por tiempo sin solapes'][0]['valor'] == 120000
    assert dias['Días con más escuchas'][0]['valor'] == 2
    assert dias['Días con más bucles'][0]['valor'] == 1
    assert dias['Días con más artistas nuevos'][0]['valor'] == 1
    sesiones = datos['calendario'][0]['sesiones']
    assert len(sesiones) == 1
    assert sesiones[0]['tiempo_ms'] == 120000
    assert sesiones[0]['escuchas_validas'] == 2
    assert sesiones[0]['pausas_ms'] == 0
    assert sesiones[0]['bucles'] == 1
    assert datos['destacados'][0]['valor'] == 2
    assert 'origen_hash' not in datos and 'catalogo_hash' not in datos
    cobertura = datos['secciones'][0]['series'][2]
    assert cobertura['titulo'] == 'Cobertura del catálogo'
    assert [dato['valor'] for dato in cobertura['resumen']] == [1, 2]
    assert cobertura['filas'][0]['valor'] == 0
    assert b'plataforma_privada' not in informe.read_bytes()
    assert panel_web.leer_panel(3) is None
    estado = panel_web.inspeccionar_panel({
        'totales': {'reproducciones': 2}, 'tiempos_ms': {'total': 120000},
        'rango_disponible': {'desde': date(2026, 1, 6), 'hasta': date(2026, 1, 6)},
    })
    assert estado['estado'] == 'listo' and estado['verificacion'] == 'comprobada'


def test_sesiones_cruzan_medianoche_y_respetan_el_limite(informe, monkeypatch):
    """Se conserva cada total diario, aunque el informe omita franjas antiguas."""
    panel = panel_web.PanelMusical.model_validate_json(informe.read_bytes())
    dia = panel.calendario[0]
    panel.calendario.append(dia.model_copy(update={'fecha': date(2026, 1, 7)}))
    eventos = [
        Escucha(i, datetime.fromisoformat(instante), 1, 60000,
                'privada', False, 'playbtn', 'trackdone', True, valido=True, sesion=grupo)
        for i, (instante, grupo) in enumerate([
            ('2026-01-06T23:59:30+00:00', 1), ('2026-01-07T00:00:30+00:00', 1),
            ('2026-01-07T00:10:30+00:00', 2)])]
    generar_panel._sesiones_diarias(eventos, timezone.utc, panel.calendario)
    assert len(dia.sesiones) == 1
    tramos = panel.calendario[1].sesiones
    assert len(tramos) == 2 and tramos[0].inicio_anterior
    assert tramos[0].inicio == '23:59' and tramos[0].fin == '00:00'
    assert sum(t.tiempo_ms for t in tramos) == 120000
    monkeypatch.setattr(generar_panel, 'MAX_BYTES', len(generar_panel._serializar_panel(panel))-1)
    salida = json.loads(generar_panel._serializar_panel(panel))
    assert 'sesiones' not in salida['calendario'][0]
    assert salida['calendario'][0]['tiempo_ms'] == dia.tiempo_ms
    assert len(salida['calendario'][1]['sesiones']) == 2


def test_recuerdos_diarios_sin_datos_futuros():
    eventos = [Escucha(i, datetime.fromisoformat(d + 'T12:00:00+00:00'), 1, 60000,
                       'web', False, 'playbtn', 'trackdone', True, valido=True)
               for i, d in enumerate(['2025-01-01', '2025-01-02', '2025-01-03', '2025-07-03'])]
    fichas = {1: {'cancion': {'id': 1, 'nombre': 'Tema'}, 'artistas': [],
                  'album': {'id': 1, 'nombre': 'Disco'}}}
    dias = [panel_web.Dia(fecha=e.instante.date(), tiempo_ms=60000, escuchas_validas=1,
                          artistas_nuevos=0, record_tiempo_observado=False, regresos=0)
            for e in eventos]
    generar_panel._recuerdos_diarios(eventos, timezone.utc, dias, fichas)
    assert [h.clase for h in dias[0].recuerdos] == ['cancion', 'album', 'record']
    assert dias[1].recuerdos is None
    assert [(h.clase, h.valor) for h in dias[2].recuerdos] == [('racha', 3)]
    assert [(h.clase, h.valor) for h in dias[3].recuerdos] == [('regreso', 181)]


def test_fechas_de_fila_se_normalizan_antes_del_contrato():
    """Una date real se guarda como ISO, igual que los detalles con fecha."""
    evento = Escucha(1, datetime(2026, 1, 6, 15, tzinfo=timezone.utc), 1, 60000,
                    'plataforma_privada', False, 'playbtn', 'trackdone', True)
    evento.valido = True
    datos = generar_panel._primeros_descubrimientos(
        [evento], {1: {'artistas': [{'id': 8, 'nombre': 'Artista realista'}]}},
        __import__('zoneinfo').ZoneInfo('UTC'))
    assert datos.filas[0].valor == '2026-01-06'


def test_logros_publica_tarjetas_con_tier_y_oculta_identidad_secreta():
    """Usa las familias del catálogo y solo revela la pista de los secretos pendientes."""
    datos = generar_panel._logros({'logros': [
        {'id': 'hora_2222', 'desbloqueado': False, 'clase': 'secreto', 'titulo': 'Nombre privado',
         'pista': 'Pista identificadora', 'progreso': 0, 'meta': 1},
        {'id': 'cancion_01', 'desbloqueado': False, 'clase': 'normal', 'titulo': 'Primera canción',
         'progreso': 2, 'meta': 10},
        {'id': 'racha_02', 'desbloqueado': True, 'clase': 'normal', 'titulo': 'Siete días seguidos',
         'fecha': '2026-01-01', 'recompensas': {}},
        {'id': 'hora_espejo', 'desbloqueado': True, 'clase': 'secreto', 'titulo': 'Reencuentro',
         'fecha': '2026-01-02', 'recompensas': {'titulo': 'nostálgico'}},
        {'id': 'dia_bisiesto', 'desbloqueado': True, 'clase': 'ultrasecreto',
         'titulo': 'Día bisiesto',
         'fecha': '2024-02-29', 'recompensas': {'insignia': 'bisiesto'}},
    ]})
    pendientes = datos.series[1].filas
    assert pendientes[0].nombre == 'Por descubrir'
    assert pendientes[0].icono == 'candado' and pendientes[0].nivel is None
    assert pendientes[0].estado == 'pendiente'
    assert pendientes[0].familia is None and pendientes[0].figura is None
    assert pendientes[1].icono == 'nota' and pendientes[1].nivel == 1
    assert pendientes[1].familia == 'Canciones'
    obtenidos = datos.series[0].filas
    racha = next(item for item in obtenidos if item.nombre == 'Siete días seguidos')
    secreto = next(item for item in obtenidos if item.nombre == 'Reencuentro')
    extra = next(item for item in obtenidos if item.nombre == 'Día bisiesto')
    assert (racha.icono, racha.nivel, racha.familia, racha.estado) == (
        'llama', 2, 'Rachas', 'conseguido')
    assert (secreto.clase, secreto.figura, secreto.estado) == (
        'secreto', 'especial_b', 'conseguido')
    assert (extra.clase, extra.figura, extra.estado) == ('ultrasecreto', 'extra_a', 'conseguido')
    salida = datos.model_dump_json()
    assert 'Nombre privado' not in salida and 'Pista identificadora' in salida


@pytest.mark.usefixtures('informe')
def test_catalogo_cambiado_marca_informe_obsoleto(monkeypatch):
    """La huella de catálogo detecta cambios aunque el total no varíe."""
    monkeypatch.setattr(panel_web, 'huella_catalogo_actual', lambda: 'b' * 64)
    estado = panel_web.inspeccionar_panel(2)
    assert estado['estado'] == 'desactualizado'
    assert 'catálogo' in estado['motivo']


def test_informe_anterior_sin_perfiles_anuales_sigue_valido(informe):
    """Los informes v1 previos no requieren el campo anual opcional."""
    datos = json.loads(informe.read_text(encoding='utf-8'))
    datos.pop('perfiles_anuales', None)
    informe.write_text(json.dumps(datos), encoding='utf-8')
    publicado = panel_web.leer_panel(2)
    assert publicado is not None and publicado['version'] == 1
    assert 'perfiles_anuales' not in publicado


def test_informe_anterior_con_icono_y_nivel_legacy_sigue_valido(informe):
    """Los campos viejos de logros se muestran con una insignia genérica."""
    datos = json.loads(informe.read_text(encoding='utf-8'))
    logros = next(item for item in datos['secciones'] if item['titulo'] == 'Logros')
    logros['series'][0]['filas'] = [{
        'nombre': 'Premio anterior', 'valor': '2020-01-01', 'unidad': 'fecha',
        'detalles': [], 'icono': 'album', 'nivel': 'bronce',
    }]
    informe.write_text(json.dumps(datos), encoding='utf-8')
    publicado = panel_web.leer_panel(2)
    assert publicado is not None and publicado['secciones'][-2]['titulo'] == 'Logros'


#----| Datos sintéticos de las ventanas de tendencias
def _cambio(nombre, anterior=1, actual=2):
    """Calcula la variación y marca las entidades sin escuchas en la ventana anterior."""
    return {'nombre': nombre, 'anterior': anterior, 'actual': actual,
            'cambio': actual - anterior, 'desde_cero': anterior == 0}


def test_tendencias_web_conserva_crecimiento_desde_cero_y_ventanas_incompletas():
    """La vista web conserva ceros, caídas a cero y oculta solo ventanas incompletas."""
    tipos = {name: {'subidas': [_cambio('Desde cero', 0, 3), _cambio('Sube', 2, 5)],
                    'bajadas': [_cambio('Cae a cero', 4, 0)]}
             for name in ('canciones', 'artistas', 'albumes')}
    ventana = {'desde': date(2025, 1, 8), 'hasta': date(2025, 1, 14),
        'desde_anterior': date(2025, 1, 1), 'hasta_anterior': date(2025, 1, 7),
        'cobertura': {'ventana_anterior_precede_historial': False}, 'tipos': tipos}
    datos = generar_panel._tendencias({'ventanas': {'7': ventana}, 'etapas_historicas': []})
    subidas = next(s for s in datos.series if s.titulo == '7 días · Artistas · Subidas')
    bajadas = next(s for s in datos.series if s.titulo == '7 días · Artistas · Bajadas')
    assert [row.nombre for row in subidas.filas] == ['Desde cero', 'Sube']
    assert [row.nombre for row in bajadas.filas] == ['Cae a cero']

    ventana['cobertura']['ventana_anterior_precede_historial'] = True
    incompleta = generar_panel._tendencias({'ventanas': {'7': ventana}, 'etapas_historicas': []})
    assert all(not series.filas for series in incompleta.series)


def test_tendencias_web_prepara_maximos_mensuales_por_categoria():
    """Los máximos por categoría no compiten por un límite global de cinco."""
    tipos = {name: {'subidas': [_cambio(name)], 'bajadas': []}
             for name in ('canciones', 'artistas', 'albumes')}
    ventana = {'desde': date(2025, 1, 8), 'hasta': date(2025, 1, 14),
        'desde_anterior': date(2025, 1, 1), 'hasta_anterior': date(2025, 1, 7),
        'cobertura': {'ventana_anterior_precede_historial': False}, 'tipos': tipos}
    def maximo(nombre):
        return {
            'nombre': nombre, 'reproducciones': 20,
            'maximo_mensual': {'anio': 2025, 'mes': 1, 'total': 4},
            'maxima_cuota_personal': {'cuota_personal': .2}, 'meses_activos': 3,
            'retornos': [], 'etapas_dominantes': [],
        }

    datos = generar_panel._tendencias({'ventanas': {'7': ventana}, 'etapas_historicas': [],
        'etapas_historicas_por_tipo': {
            'artistas': [maximo('Artista')], 'canciones': [maximo('Canción')],
            'albumes': [maximo('Álbum')],
        }})
    maximos = [s for s in datos.series if s.titulo.startswith('Máximos mensuales')]
    assert [s.titulo for s in maximos] == [
        'Máximos mensuales · Canciones', 'Máximos mensuales · Artistas',
        'Máximos mensuales · Álbumes']
    assert [s.filas[0].nombre for s in maximos] == ['Canción', 'Artista', 'Álbum']


def test_opcional_por_cliente(informe, monkeypatch):
    """Solo se añade a la respuesta general al activar publicación y autenticación."""
    monkeypatch.setattr(api, 'obtener_estadisticas_generales',
                        lambda **_: {'totales': {'reproducciones': 2}})
    monkeypatch.setattr(api, 'CLIENTES_API', {})
    assert 'panel' not in api.analisis_general(5)
    monkeypatch.setattr(api, 'CLIENTES_API', {'web': {}})
    # Simula una publicación concurrente justo después de comprobar el origen.
    def sustituir_informe():
        nuevo = json.loads(informe.read_text(encoding='utf-8'))
        nuevo['total'] = 999
        informe.write_text(json.dumps(nuevo), encoding='utf-8')
        return 'a' * 64

    huella = Mock(side_effect=sustituir_informe)
    monkeypatch.setattr(panel_web, 'huella_catalogo_actual', huella)
    assert api.analisis_general(5)['panel']['total'] == 2
    huella.assert_called_once_with()
    assert api.analisis_general(5)['panel_estado']['estado'] == 'desactualizado'
    monkeypatch.setattr(settings, 'IW_PANEL_WEB', False)
    assert 'panel' not in api.analisis_general(5)
    assert informe.is_file()


def test_rechazar_informes_incompatibles(informe, monkeypatch):
    """Los fallos de versión, campos o tamaño dejan disponible el resumen original."""
    original = json.loads(informe.read_text(encoding='utf-8'))
    for cambio in [{'version': 2}, {'eventos': []}, {'calendario': [None]}]:
        informe.write_text(json.dumps({**original, **cambio}), encoding='utf-8')
        assert panel_web.leer_panel(2) is None
    informe.write_text(json.dumps(original), encoding='utf-8')
    monkeypatch.setattr(panel_web, 'MAX_BYTES', 10)
    assert panel_web.leer_panel(2) is None
    informe.write_bytes(b'{')
    assert panel_web.leer_panel(2) is None
    monkeypatch.setattr(settings, 'DATA_DIR', informe.parent / 'ausente')
    assert panel_web.leer_panel(2) is None


def test_cambio_durante_generacion_conserva_panel(informe):
    anterior = informe.read_bytes()
    with pytest.raises(ValueError, match='catálogo'):
        generar_panel.publicar('b' * 64)
    assert informe.read_bytes() == anterior


def test_precarga_y_detalles_comparten_revision(informe, monkeypatch):
    """Comprueba ambos contratos y el rechazo de revisiones obsoletas."""
    resumen = generar_panel.obtener_estadisticas_generales()
    ligera = panel_web.respuesta_panel(resumen, ligera=True)['panel']
    completa = panel_web.respuesta_panel(resumen)['panel']
    assert 'revision' not in completa and 'sesiones' not in ligera['calendario'][0]
    assert not panel_web._PRIVADOS.intersection(ligera)
    revision = ligera['revision']
    panel = panel_web.panel_vigente(resumen, revision)
    assert panel and not panel_web.panel_vigente(resumen, '0' * 64)
    dia = panel_web.detalle_panel(panel, 'dia', panel.hasta)['calendario'][0]
    assert dia['sesiones'] == completa['calendario'][0]['sesiones']
    assert 'recuerdos' not in dia
    red = panel_web.detalle_panel(panel, 'colaboraciones', None)['secciones'][0]
    assert [s['titulo'] for s in red['series']] == [
        'Dúos', 'Red de colaboradores', 'Dúos por canciones distintas']
    monkeypatch.setattr(panel_web, 'huella_catalogo_actual', lambda: 'b' * 64)
    assert panel_web.panel_vigente(resumen, revision) is None


def test_actualizacion_exclusiva_y_origen(informe, monkeypatch):
    from unittest.mock import MagicMock
    conexion = MagicMock()
    cursor = conexion.__enter__.return_value.cursor.return_value.__enter__.return_value
    monkeypatch.setattr('src.backend.conexdb.gestionar_conexion', lambda: conexion)
    cursor.fetchone.return_value = (False,)
    assert generar_panel.actualizar_tras_lote() == 'ocupado'
    cursor.fetchone.return_value = (True,)
    assert generar_panel.actualizar_tras_lote() == 'listo'
    assert any('REFRESH MATERIALIZED VIEW CONCURRENTLY' in c.args[0]
               for c in cursor.execute.call_args_list)
    anterior = informe.read_bytes()
    monkeypatch.setattr(generar_panel, 'origen_hash', lambda: 'otro')
    assert generar_panel.actualizar_tras_lote() == 'origen_distinto'
    assert informe.read_bytes() == anterior
