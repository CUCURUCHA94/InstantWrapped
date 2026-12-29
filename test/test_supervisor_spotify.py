"""Verifica la reanudación supervisada sin servicios externos"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, patch
#--| Mis imports
from src.backend.spotify import enriquecimiento


def test_reanuda_tras_espera():
    """Espera el plazo persistido y vuelve a ejecutar."""
    pausa = {'reanudar_desde': datetime.now(timezone.utc) + timedelta(seconds=30)}
    esperar = Mock(return_value=False)
    with patch.object(enriquecimiento, 'ejecutar_enriquecimiento', side_effect=[3, 0]) as ejecutar:
        with patch.object(enriquecimiento, 'obtener_pausa', return_value=pausa):
            assert enriquecimiento.supervisar(esperar=esperar) == 0
    assert ejecutar.call_count == 2
    assert 0 < esperar.call_args.args[0] <= 30


def test_no_reintenta_sin_fecha():
    """Un rechazo sin plazo requiere revisión manual."""
    with patch.object(enriquecimiento, 'ejecutar_enriquecimiento', return_value=3) as ejecutar:
        with patch.object(enriquecimiento, 'obtener_pausa',
                          return_value={'reanudar_desde': None}):
            assert enriquecimiento.supervisar() == 3
    ejecutar.assert_called_once()


def test_interrumpe_espera():
    """Una parada interrumpe la espera sin repetir peticiones."""
    pausa = {'reanudar_desde': datetime.now(timezone.utc) + timedelta(seconds=30)}
    with patch.object(enriquecimiento, 'ejecutar_enriquecimiento', return_value=3) as ejecutar:
        with patch.object(enriquecimiento, 'obtener_pausa', return_value=pausa):
            assert enriquecimiento.supervisar(esperar=lambda _: True) == 130
    ejecutar.assert_called_once()


def test_publica_tras_pausa_con_fecha_y_al_terminar():
    pausa = {'reanudar_desde': datetime.now(timezone.utc) + timedelta(seconds=30)}
    with (patch.object(enriquecimiento, 'ejecutar_enriquecimiento', side_effect=[3, 0]),
          patch.object(enriquecimiento, 'obtener_pausa', return_value=pausa),
          patch('src.backend.generar_panel.actualizar_tras_lote', return_value='listo') as panel):
        assert enriquecimiento.supervisar(esperar=lambda _: False, actualizar_panel=True) == 0
    assert panel.call_count == 2
