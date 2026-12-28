"""Comprueba la integridad y privacidad de los paquetes portátiles"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from hashlib import sha256
import json
from pathlib import Path
from unittest.mock import patch
#--| Utilidades de pruebas
from test.test_fuentes import artista, grabacion
#--| Terceros
import pytest
#--| Mis imports
from src.backend.catalogo import paquetes


def test_paquete_independiente() -> None:
    contenido = paquetes.crear_paquete('wikidata', 'artistas', 2, [artista()])
    datos = paquetes.verificar_paquete(contenido)
    assert datos['version'] == 2 and datos['licencia'] == 'CC0-1.0'
    assert datos['registros'][0]['qid'] == 'Q123'
    with pytest.raises(ValueError):
        paquetes.verificar_paquete(contenido.replace(b'Q123', b'Q124'))


@pytest.mark.parametrize('campo', ['historial', 'licencia', 'cantidad',
                                   'creditos', 'formato', 'fuente', 'version'])
def test_rechaza_incluso_con_suma_recalculada(campo: str) -> None:
    datos = json.loads(paquetes.crear_paquete('musicbrainz', 'uno', 1,
                                             [grabacion()]))
    datos.pop('sha256')
    if campo == 'creditos':
        datos['registros'][0]['creditos'][0]['respuesta'] = 'privado'
    else:
        datos[campo] = {'cantidad': 2, 'formato': 0, 'version': -1,
                        'fuente': 'spotify'}.get(campo, 'privado')
    datos['sha256'] = sha256(paquetes._codificar(datos)).hexdigest()
    with pytest.raises(ValueError):
        paquetes.verificar_paquete(json.dumps(datos).encode())


def test_descarga_verificada(tmp_path: Path) -> None:
    contenido = paquetes.crear_paquete('musicbrainz', 'uno', 1, [grabacion()])
    destino = tmp_path / 'descarga.json'
    url = 'https://example.org/uno.json'
    huella = sha256(contenido).hexdigest()
    with patch.object(paquetes.httpx, 'stream') as abrir:
        respuesta = abrir.return_value.__enter__.return_value
        respuesta.headers = {}
        respuesta.iter_bytes.return_value = [contenido]
        with pytest.raises(ValueError):
            paquetes.descargar_paquete(url, '0' * 64, destino)
        assert not destino.exists()
        paquetes.descargar_paquete(url, huella, destino)
        assert not abrir.call_args.kwargs['follow_redirects']
        with pytest.raises(FileExistsError):
            paquetes.descargar_paquete(url, huella, destino)
        with pytest.raises(ValueError):
            paquetes.obtener_json(url, 'prueba', 1)
    assert destino.read_bytes() == contenido


def test_paquete_incompleto_y_repetido() -> None:
    for entidades in ([], [grabacion(), grabacion()]):
        with pytest.raises(ValueError):
            paquetes.crear_paquete('musicbrainz', 'uno', 1, entidades)
    with pytest.raises(ValueError):
        paquetes.obtener_json('http://example.org', 'prueba', 1)
