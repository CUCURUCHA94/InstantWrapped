"""Prueba las esperas compartidas sin dormir ni iniciar clientes"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from datetime import datetime, timezone
from unittest.mock import Mock, patch
#--| Mis imports
from src.backend.supervision import esperar_reanudacion, obtener_espera


def test_plazo_http() -> None:
    with patch('src.backend.supervision.time.time', return_value=0):
        assert obtener_espera('Thu, 01 Jan 1970 00:01:00 GMT') == 60
    assert obtener_espera('3.5') == 3.5
    assert obtener_espera('nan') is None
    assert obtener_espera('mal') is None


def test_interrupcion() -> None:
    esperar = Mock(return_value=True)
    assert not esperar_reanudacion(datetime.now(timezone.utc), Mock(), esperar)
    esperar.assert_called_once_with(0)
