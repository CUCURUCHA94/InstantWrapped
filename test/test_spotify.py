"""Verifica la caché y el cliente de Spotify sin servicios externos"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path
from threading import Event
from unittest.mock import MagicMock, patch
import json
import urllib.error
#--| Terceros
import pytest
#--| Mis imports
from src.backend.spotify import enriquecimiento, spotify, spotify_guardado
from src.backend.spotify import spotify_exportar


#----| Cola en memoria para simular los estados de PostgreSQL
class _ColaPrueba:
    """Simula las consultas de caché y los destinos de canciones de prueba."""

    def __init__(self, estados: dict[str, tuple]) -> None:
        self.filas = {
            f'track:{identificador}': {
                'id': identificador, 'estado': estado, 'aplicada': aplicada,
                'respuesta': ({'id': identificador, 'name': identificador}
                              if estado == 'ok' else None),
            }
            for identificador, (estado, aplicada) in estados.items()
        }
        self.destinos = {identificador: 120000 for identificador in estados}
        self.resultado = []

    @contextmanager
    def conexion(self):
        """Revierte los cambios simulados si falla una transacción."""
        anterior = deepcopy((self.filas, self.destinos))
        try:
            yield self
        except Exception:
            self.filas, self.destinos = anterior
            raise

    @contextmanager
    def cursor(self):
        """Proporciona un cursor simulado."""
        yield self

    def execute(self, consulta: str, parametros: tuple = ()) -> None:
        """Representa las operaciones SQL usadas en estas pruebas."""
        sql = ' '.join(consulta.split())
        if sql.startswith('SELECT spotify_id FROM cache_spotify.peticion'):
            self.resultado = [(fila['id'],) for fila in self.filas.values()
                              if fila['estado'] == 'pendiente'][:parametros[1]]
        elif sql.startswith('SELECT clave, tipo, spotify_id, respuesta'):
            self.resultado = [(clave, 'track', fila['id'], fila['respuesta'])
                              for clave, fila in self.filas.items()
                              if fila['estado'] == 'ok' and not fila['aplicada']]
        elif sql.startswith('UPDATE cache_spotify.peticion SET estado'):
            estado, respuesta, _, clave = parametros
            fila = self.filas[clave]
            assert fila['estado'] == 'pendiente'
            fila.update(estado=estado, respuesta=(json.loads(respuesta)
                        if respuesta else None), aplicada=False)
        elif sql.startswith('UPDATE cache_spotify.peticion SET aplicada'):
            self.filas[parametros[0]]['aplicada'] = True
        elif sql.startswith('UPDATE analisis.dim_cancion'):
            identificador = parametros[-1].split(':')[-1]
            if identificador in self.destinos and parametros[0] and parametros[0] > 0:
                self.destinos[identificador] = parametros[0]
        elif sql.startswith('SELECT id_cancion FROM analisis.dim_cancion'):
            identificador = parametros[0].split(':')[-1]
            self.resultado = [(1,)] if identificador in self.destinos else []
        else:
            raise AssertionError(sql)

    def fetchone(self):
        """Devuelve la primera fila simulada."""
        return self.resultado[0] if self.resultado else None

    def fetchall(self):
        """Devuelve las filas simuladas."""
        return self.resultado


#----| Reanudación con todos los estados de la cola
def test_reanudar_cache_sin_repetir_resueltos() -> None:
    """Aplica respuestas locales y reanuda solo los pendientes interrumpidos."""
    cola = _ColaPrueba({
        'aplicada': ('ok', True), 'local': ('ok', False),
        'primera': ('pendiente', False), 'segunda': ('pendiente', False),
        'ausente': ('no_existe', False), 'fallida': ('error', False),
    })
    cliente = MagicMock()
    cliente.obtener_json.side_effect = [
        {'id': 'primera', 'name': 'Primera', 'duration_ms': None},
        InterruptedError(),
        {'id': 'segunda', 'name': 'Segunda', 'duration_ms': 180000},
    ]
    with patch.object(spotify, 'gestionar_conexion', cola.conexion), patch.object(
            spotify_guardado, 'gestionar_conexion', cola.conexion):
        assert spotify_guardado.aplicar_cache() == 1
        hechas, peticiones, errores = {'track': 0}, {'total': 0}, {'total': 0}
        with pytest.raises(InterruptedError):
            enriquecimiento._procesar_tipo(
                cliente, 'track', Event(), hechas, peticiones, errores)
        assert spotify_guardado.aplicar_cache() == 1
        enriquecimiento._procesar_tipo(
            cliente, 'track', Event(), hechas, peticiones, errores)
        assert spotify_guardado.aplicar_cache() == 1
        assert spotify_guardado.aplicar_cache() == 0
    assert [llamada.args[0] for llamada in cliente.obtener_json.call_args_list] == [
        '/tracks/primera', '/tracks/segunda', '/tracks/segunda']
    assert cola.filas['track:local']['aplicada']
    assert cola.filas['track:ausente']['estado'] == 'no_existe'
    assert cola.filas['track:fallida']['estado'] == 'error'
    assert cola.destinos['primera'] == 120000
    assert cola.destinos['segunda'] == 180000


#----| Destinos y respuestas incompletas
def test_cache_sin_destino_no_se_marca() -> None:
    """Conserva una respuesta válida si falta su destino local."""
    cola = _ColaPrueba({'local': ('ok', False)})
    cola.destinos.clear()
    with patch.object(spotify_guardado, 'gestionar_conexion', cola.conexion):
        assert spotify_guardado.aplicar_cache() == 0
    assert cola.filas['track:local']['estado'] == 'ok'
    assert not cola.filas['track:local']['aplicada']


def test_cache_aplica_creditos_y_orden_de_artistas() -> None:
    """La caché de pista guarda artista principal y colaborador."""
    cursor = MagicMock()
    cursor.fetchone.side_effect = [
        (7,), (10, 'Artista A', 'spotify:artist:artistaA'),
        (11, 'Artista B', 'spotify:artist:artistaB'),
    ]
    spotify_guardado._aplicar_track(cursor, 'pistaA', {
        'id': 'pistaA', 'uri': 'spotify:track:pistaA', 'name': 'Tema',
        'duration_ms': 120000, 'external_ids': {'isrc': 'ESAAA2600001'},
        'artists': [
            {'id': 'artistaA', 'uri': 'spotify:artist:artistaA', 'name': 'Artista A'},
            {'id': 'artistaB', 'uri': 'spotify:artist:artistaB', 'name': 'Artista B'},
        ],
    })
    sql_borrados = [llamada.args[0] for llamada in cursor.execute.call_args_list
                    if 'DELETE FROM analisis.artista_cancion' in llamada.args[0]]
    assert len(sql_borrados) == 2
    sql, filas = cursor.executemany.call_args.args
    assert 'orden_credito, origen' in sql
    assert filas == [(7, 10, 0), (7, 11, 1)]


@pytest.mark.parametrize('tipo,clave', [
    ('artist_albums', 'artist_albums:abc'), ('album_tracks', 'album_tracks:abc'),
])
def test_catalogo_sin_destino_no_se_marca(tipo: str, clave: str) -> None:
    """Rechaza catálogos sin destino aunque la lista esté vacía."""
    cursor = MagicMock()
    cursor.fetchone.return_value = None
    with pytest.raises(ValueError):
        spotify_guardado._aplicar_fila(cursor, (clave, tipo, 'abc', {'items': []}))
    recurso = 'artist' if tipo == 'artist_albums' else 'album'
    assert cursor.execute.call_args.args[1] == (f'spotify:{recurso}:abc',)
    assert cursor.execute.call_count == 1


def test_respuesta_vacia_no_se_aplica() -> None:
    """Evita marcar JSON vacío o inválido como aplicado."""
    cursor = MagicMock()
    for respuesta in (None, {}, 'null', 'no json'):
        with pytest.raises(ValueError):
            spotify_guardado._aplicar_fila(cursor, ('track:a', 'track', 'a', respuesta))
    cursor.execute.assert_not_called()


#----| Límites y autorización
def _error_http(codigo: int, cuerpo: str, espera: str = '7'):
    """Construye un error HTTP local para el cliente simulado."""
    return urllib.error.HTTPError(
        'https://api.spotify.com/v1/tracks/a', codigo, 'error',
        {'Retry-After': espera}, BytesIO(cuerpo.encode()))


def test_cuota_detiene_y_conserva_espera() -> None:
    """Detiene la petición al agotarse la cuota y persiste la espera."""
    cliente = spotify.ClienteSpotify('prueba', 'prueba')
    cliente.token, cliente.token_expires = 'prueba', float('inf')
    conexion = MagicMock()
    cursor = conexion.__enter__.return_value.cursor.return_value.__enter__.return_value
    with patch.object(cliente._abridor, 'open',
                      side_effect=_error_http(429, 'QUOTA_EXCEEDED secreto')) as abrir:
        with patch.object(spotify, 'gestionar_conexion', return_value=conexion):
            with pytest.raises(spotify.CuotaExcedida) as error:
                spotify.consultar_y_cachear(cliente, 'track', 'a')
    assert abrir.call_count == 1
    assert error.value.segundos == 7
    assert 'secreto' not in str(error.value)
    parametros = cursor.execute.call_args.args[1]
    assert parametros[0].startswith('ESPERA_SPOTIFY:')
    assert parametros[1] == 'track:a'


def test_espera_persistida() -> None:
    """Respeta una espera pendiente al iniciar otra ejecución."""
    pausa = {'motivo': 'espera',
             'reanudar_desde': datetime.now(timezone.utc) + timedelta(seconds=60)}
    with patch.object(spotify, 'obtener_pausa', return_value=pausa):
        with pytest.raises(spotify.EsperaExcesiva):
            spotify._comprobar_espera_cache()


def test_limite_temporal_interrumpible() -> None:
    """Interrumpe la espera temporal sin efectuar otro intento."""
    parada = Event()
    parada.set()
    cliente = spotify.ClienteSpotify('prueba', 'prueba', parada)
    cliente.token, cliente.token_expires = 'prueba', float('inf')
    with patch.object(cliente._abridor, 'open',
                      side_effect=_error_http(429, 'límite temporal')) as abrir:
        with pytest.raises(InterruptedError):
            cliente.obtener_json('/tracks/a')
    assert abrir.call_count == 1


def test_limite_temporal_acotado() -> None:
    """Detiene los reintentos temporales al alcanzar el límite."""
    cliente = spotify.ClienteSpotify('prueba', 'prueba')
    cliente.token, cliente.token_expires = 'prueba', float('inf')
    with patch.object(cliente._abridor, 'open',
                      side_effect=lambda *a, **k: (_ for _ in ()).throw(
                          _error_http(429, 'temporal'))) as abrir:
        with patch.object(cliente, '_esperar'):
            with pytest.raises(spotify.EsperaExcesiva):
                cliente.obtener_json('/tracks/a')
    assert abrir.call_count == 5


def test_permiso_detiene_sin_guardar_error() -> None:
    """Un 403 detiene el flujo sin modificar la petición pendiente."""
    cliente = spotify.ClienteSpotify('prueba', 'prueba')
    cliente.token, cliente.token_expires = 'prueba', float('inf')
    with patch.object(cliente._abridor, 'open', side_effect=_error_http(
            403, 'secreto')) as abrir, patch.object(spotify, 'gestionar_conexion') as bd:
        with pytest.raises(spotify.PermisoSpotify):
            spotify.consultar_y_cachear(cliente, 'track', 'a')
    assert abrir.call_count == 1
    bd.assert_not_called()


def test_token_rechazado_no_marca_recurso_ausente() -> None:
    """Un 404 del token no se confunde con un recurso inexistente."""
    cliente = spotify.ClienteSpotify('prueba', 'prueba')
    with patch.object(cliente._abridor_token, 'open',
                      side_effect=_error_http(404, 'secreto')), patch.object(
                          spotify, 'gestionar_conexion') as bd:
        with pytest.raises(spotify.PermisoSpotify):
            spotify.consultar_y_cachear(cliente, 'track', 'a')
    bd.assert_not_called()
    assert spotify._SinRedireccion().redirect_request(
        None, None, 302, '', {}, 'https://otro.example') is None


@pytest.mark.parametrize('destino', [
    'https://otro.example/v1/tracks', 'https://api.spotify.com.ejemplo/v1/tracks',
    'https://api.spotify.com/otra', 'https://api.spotify.com/v1/%2e%2e/otra',
    'https://usuario@api.spotify.com/v1/tracks', '//otro.example/v1/tracks',
])
def test_paginacion_rechaza_destino(destino: str) -> None:
    """Rechaza la página ajena antes de enviar autorización."""
    cliente = spotify.ClienteSpotify('prueba', 'prueba')
    with patch.object(cliente, 'obtener_json', return_value={
            'items': [1], 'next': destino, 'total': 2}) as consultar:
        with pytest.raises(ValueError):
            cliente.obtener_paginado('/artists/a/albums')
    assert consultar.call_count == 1


def test_paginacion_incompleta_no_devuelve_cobertura() -> None:
    """Una página ausente no produce una colección parcial."""
    cliente = spotify.ClienteSpotify('prueba', 'prueba')
    with patch.object(cliente, 'obtener_json', side_effect=[{
            'items': [1], 'next': 'https://api.spotify.com/v1/albums/a/tracks?offset=1',
            'total': 2}, None]):
        with pytest.raises(ValueError):
            cliente.obtener_paginado('/albums/a/tracks')


def test_importar_cache_preserva_resueltos() -> None:
    """Limita el upsert a avances de pendientes con respuesta válida."""
    conexion = MagicMock()
    cursor = conexion.__enter__.return_value.cursor.return_value.__enter__.return_value
    cursor.rowcount = 1
    with patch.object(spotify_exportar, 'gestionar_conexion', return_value=conexion):
        assert spotify_exportar._insertar_lote_cache([('prueba',)]) == 1
    consulta = cursor.executemany.call_args.args[0]
    assert "existente.estado IN ('pendiente', 'error')" in consulta
    assert "EXCLUDED.estado = 'ok'" in consulta
    assert 'GREATEST(existente.intentos' in consulta


def test_exportar_cache_no_sobrescribe_ni_elimina(tmp_path: Path) -> None:
    """Cada exportación conserva las anteriores aunque coincida el segundo."""
    anterior = tmp_path / 'cache_anterior.jsonl'
    anterior.write_text('original', encoding='utf-8')
    conexion = MagicMock()
    cursor = conexion.__enter__.return_value.cursor.return_value.__enter__.return_value
    fila = ('track:a', 'track', 'a', 'ok', {'id': 'a'}, 1, None, 2)
    cursor.fetchmany.side_effect = [[fila], [], [fila], []]
    with patch.object(spotify_exportar, 'gestionar_conexion', return_value=conexion):
        primera = spotify_exportar.exportar_cache(tmp_path)
        segunda = spotify_exportar.exportar_cache(tmp_path)
    assert primera != segunda
    assert primera.read_text(encoding='utf-8') == segunda.read_text(encoding='utf-8')
    assert anterior.read_text(encoding='utf-8') == 'original'


@pytest.mark.parametrize('previa, posterior, esperado, actualizar', [
    ((7, None), None, 7, True),
    ((7, 'spotify:artist:otro'), None, None, False),
    (None, (8, 'spotify:artist:otro'), None, False),
    (None, (9, 'spotify:artist:nuevo'), 9, False),
    (None, (10, None), 10, True),
])
def test_uri_de_artista_homonimo(previa, posterior, esperado, actualizar):
    """No sustituye una URI ajena, ni siquiera tras una inserción concurrente."""
    cursor = MagicMock()
    cursor.fetchone.side_effect = [None, previa, posterior]
    assert spotify_guardado._asegurar_artista(cursor, {'name': 'Eco', 'id': 'nuevo'}) == esperado
    consultas = [llamada.args[0] for llamada in cursor.execute.call_args_list]
    assert any('UPDATE analisis.dim_artista' in sql for sql in consultas) is actualizar
    assert any('INSERT INTO analisis.dim_artista' in sql for sql in consultas) is (previa is None)
