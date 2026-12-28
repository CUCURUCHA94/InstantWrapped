"""Comprueba los límites de consultas y la liberación de plazas"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
from fastapi import HTTPException
import pytest

from src.backend import seguridad_api


def test_concurrencia_y_frecuencia(monkeypatch) -> None:
    """Devuelve 503 cuando está ocupado y 429 al superar la ventana."""
    reloj = [0.0]
    monkeypatch.setattr(seguridad_api, 'monotonic', lambda: reloj[0])
    limites = seguridad_api.LimitesAPI(1, 2, 1000)
    with limites.admitir():
        with pytest.raises(HTTPException) as error:
            with limites.admitir():
                pass
        assert error.value.status_code == 503
    with limites.admitir():
        pass
    with pytest.raises(HTTPException) as error:
        with limites.admitir():
            pass
    assert error.value.status_code == 429
    with limites.admitir(contar=False):
        pass
    reloj[0] = 60
    with limites.admitir():
        pass


def test_libera_plaza_tras_error() -> None:
    """Las excepciones no dejan el servicio ocupado."""
    limites = seguridad_api.LimitesAPI(1, 10, 1000)
    with pytest.raises(RuntimeError):
        with limites.admitir():
            raise RuntimeError()
    with limites.admitir():
        pass
    with pytest.raises(ValueError):
        seguridad_api.LimitesAPI(0, 1, 1)
