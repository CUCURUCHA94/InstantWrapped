"""Valida los manifiestos privados de transporte del catálogo local."""
# pylint: disable=protected-access
from hashlib import sha256
import json
from pathlib import Path
from unittest.mock import patch

from test.test_fuentes import OBRA
import pytest

from src.backend.catalogo import portabilidad_bd
from src.backend.catalogo.paquetes import _codificar, verificar_paquete
from src.backend.catalogo.paquetes_entidades import crear_paquete


def _documento_consulta() -> dict:
    original = {'id': OBRA, 'title': 'Luz', 'type': 'Song'}
    paquete = crear_paquete('musicbrainz', 'obra', 'demo', 1, [original])
    ficha = verificar_paquete(paquete)['registros'][0]
    return {
        'formato': 'instantwrapped-entidades-consulta', 'version': 1,
        'cantidad': 1,
        'registros': [{
            'fuente': 'musicbrainz', 'tipo': 'obra',
            'mbid': ficha['mbid'], 'modulo': 'consulta', 'version': 3,
            'identificador': ficha['identificador'], 'datos': ficha['datos'],
            'licencia': 'CC0-1.0', 'fecha': '2026-03-01 10:00:00+00:00',
        }],
    }


def _guardar(ruta: Path, datos: dict) -> None:
    documento = {**datos, 'sha256': sha256(_codificar(datos)).hexdigest()}
    ruta.write_bytes(_codificar(documento))


def test_entidades_consultadas_validan_y_detectan_cambios(tmp_path: Path) -> None:
    """Valida la huella y el contrato de identidad del manifiesto."""
    ruta = tmp_path / 'entidades-consulta.json'
    _guardar(ruta, _documento_consulta())
    assert len(portabilidad_bd._leer_consultas(ruta)) == 1

    alterado = json.loads(ruta.read_text(encoding='utf-8'))
    alterado['registros'][0]['identificador'] = 'identidad-distinta'
    ruta.write_text(json.dumps(alterado), encoding='utf-8')
    with pytest.raises(ValueError, match='huella'):
        portabilidad_bd._leer_consultas(ruta)


def test_instalacion_rechaza_manifiesto_invalido_antes_de_conectar(
        tmp_path: Path) -> None:
    """Rechaza entidades dañadas antes de iniciar una transacción."""
    _guardar(tmp_path / 'entidades-consulta.json', _documento_consulta())
    documento = json.loads((tmp_path / 'entidades-consulta.json').read_text(
        encoding='utf-8'))
    documento['registros'][0]['fecha'] = 'fecha sin zona'
    _guardar(tmp_path / 'entidades-consulta.json', {
        clave: valor for clave, valor in documento.items() if clave != 'sha256'
    })

    with patch.object(portabilidad_bd, 'gestionar_conexion') as conectar:
        with pytest.raises(ValueError, match='Fecha de entidad'):
            portabilidad_bd.instalar_directorio(tmp_path)
    conectar.assert_not_called()
