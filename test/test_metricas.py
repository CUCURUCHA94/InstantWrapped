"""Pruebas de los cálculos compartidos de escucha"""
## -- ## -- ## -- ## --| IMPORT|-- ## -- ## -- ## -- ##
#--| Librerias Python
from datetime import datetime, timedelta, timezone
#--| Terceros
import pytest
#--| Mis imports
from src.backend.analisis.metricas import (
    actividad_diaria, porcentaje, porcentaje_repeticion, ratio,
)
from src.backend.analisis.temporal import _actividad_periodo


@pytest.mark.parametrize(('parte', 'total', 'esperado'), [
    (1, 3, 33.33), (0, 0, 0.0), (1, 0, 0.0), (2, 4, 50.0),
])
def test_porcentajes(parte, total, esperado):
    """Redondea y evita divisiones por cero."""
    assert porcentaje(parte, total) == esperado


def test_ratios_y_repeticion_historica():
    """Distingue la repetición histórica de las secuencias consecutivas."""
    assert ratio(10, 4) == 2.5
    assert ratio(10, 0) == 0.0
    assert porcentaje_repeticion(3, 2) == 33.33
    assert porcentaje_repeticion(0, 0) == 0.0
    assert actividad_diaria(9000, 3) == {
        'dias_activos': 3, 'media_diaria_ms': 3000.0}


def test_mes_por_tiempo_agrupa_dias_y_desempata():
    """Suma días del mismo mes y elige el mes anterior en empate."""
    serie = [('2024-12-31', 1, 4000), ('2025-01-01', 1, 2000),
             ('2025-01-02', 1, 2000), ('2025-02-01', 0, 0)]
    assert _actividad_periodo(8000, 3, serie) == {
        'dias_activos': 3, 'media_diaria_ms': 2666.67,
        'mes_mayor_tiempo': {'periodo': '2024-12', 'tiempo_ms': 4000},
    }
    assert _actividad_periodo(0, 0, [])['mes_mayor_tiempo'] is None


def test_impacto_propuestas_sobre_datos_sinteticos():
    """Cuantifica propuestas sin sustituir las métricas históricas."""
    eventos = [
        ('2025-03-30T00:00:10+01:00', 120000, 'web', 'trackdone', False),
        ('2025-03-30T01:00:00+01:00', 10000, 'unknown', 'fwdbtn', False),
        ('2025-03-30T03:00:30+02:00', 30000, 'web', 'fwdbtn', False),
        ('2025-03-30T03:05:30+02:00', 60000, 'web', 'trackdone', True),
    ]
    filas = [(datetime.fromisoformat(ts), ms, plataforma, motivo, salto)
             for ts, ms, plataforma, motivo, salto in eventos]
    filtradas = [f for f in filas if not (f[1] < 30000 and f[2] == 'unknown')]
    assert (len(filas), sum(f[1] for f in filas)) == (4, 220000)
    assert (len(filtradas), sum(f[1] for f in filtradas)) == (3, 210000)
    assert len({f[0].date() for f in filtradas}) == 1
    assert len({f[0].astimezone(timezone.utc).date() for f in filtradas}) == 2
    antiguas = sum(f[3] in ('trackdone', 'fwdbtn', 'endplay') and not f[4]
                   for f in filtradas)
    nuevas = sum(f[3] == 'trackdone' and not f[4] for f in filtradas)
    assert (antiguas, nuevas) == (2, 1)
    pausa = filtradas[2][0] - timedelta(milliseconds=filtradas[2][1]) - filtradas[1][0]
    assert pausa == timedelta(seconds=240)
    pausas = [actual[0] - timedelta(milliseconds=actual[1]) - anterior[0]
              for anterior, actual in zip(filtradas, filtradas[1:])]
    assert 1 + sum(p > timedelta(minutes=5) for p in pausas) == 2
