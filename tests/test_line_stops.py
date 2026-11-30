"""Testes de app/services/line_stops.py (casos LS-01 a LS-10).

SQLite em memória; SPTrans e GTFS falsos. Docstring: ID | módulo | técnica | nível.
"""

import asyncio
from datetime import datetime, timedelta

import pytest
from fastapi import HTTPException

from app.models.bus_line import BusLine
from app.models.line_stop import LineStop
from app.models.rating import GMT_MINUS_3
from app.services import line_stops as ls
from app.services.sptrans import SPTransError


LINE = "875A-10.1"
NOW = datetime(2026, 11, 29, 12, 0, tzinfo=GMT_MINUS_3)

LINES = [{"cl": 1273, "lc": False, "lt": "875A", "sl": 1, "tl": 10,
          "tp": "PERDIZES", "ts": "AEROPORTO"}]

NEW_STOPS = [
    {"cp": 10, "np": "NOVA A", "py": -23.50, "px": -46.60},
    {"cp": 20, "np": "NOVA B", "py": -23.51, "px": -46.61},
]


class FakeSPTrans:
    def __init__(self, fail=False):
        self.fail = fail
        self.calls = 0

    async def search_lines(self, term):
        self.calls += 1
        if self.fail:
            raise SPTransError("fora do ar")
        return LINES

    async def fetch_stops(self, line_id):
        return NEW_STOPS


class NoGTFS:
    def route_stops(self, bus_line_code, direction):
        return None


@pytest.fixture(autouse=True)
def fixed_now(monkeypatch):
    monkeypatch.setattr(ls, "now_gmt_minus_3", lambda: NOW)


def stop(index, fetched_at, code="1"):
    return LineStop(bus_line_id=LINE, stop_index=index, stop_code=code, name="VELHA",
                    latitude=-23.0, longitude=-46.0, fetched_at=fetched_at)


def cache(db_session, fetched_at):
    db_session.add(BusLine(id=LINE, bus_line_code="875A-10"))
    db_session.add_all([stop(1, fetched_at, "B"), stop(0, fetched_at, "A")])
    db_session.commit()


def get(db_session, sptrans, bus_line_id=LINE):
    return asyncio.run(ls.get_line_stops(db_session, bus_line_id, sptrans, NoGTFS()))


def test_ls01_cache_vazio_nao_e_fresco():
    """LS-01 | line_stops | CB | U. is_fresh([]): F1-V."""
    assert ls.is_fresh([]) is False


@pytest.mark.parametrize("age, fresh", [
    (timedelta(days=30) - timedelta(seconds=1), True),
    (timedelta(days=30), False),
    (timedelta(days=31), False),
])
def test_ls02_limite_de_30_dias_sem_fuso(age, fresh):
    """LS-02 | line_stops | CB + CP | U. fetched_at sem fuso (SQLite): F2-V; 30 dias menos 1 s fresco, 30 dias não (F3)."""
    fetched_at = (NOW - age).replace(tzinfo=None)
    assert ls.is_fresh([stop(0, fetched_at)]) is fresh


def test_ls03_data_com_fuso():
    """LS-03 | line_stops | CB | U. fetched_at com fuso: F2-F; usa a parada mais antiga."""
    stops = [stop(0, NOW - timedelta(days=1)), stop(1, NOW - timedelta(days=40))]
    assert ls.is_fresh(stops) is False
    assert ls.is_fresh(stops[:1]) is True


def test_ls04_sem_cache_baixa_e_grava(db_session):
    """LS-04 | line_stops | CB | I. Sem cache: baixa, grava em ordem e preenche os terminais (G1-F)."""
    stops = get(db_session, FakeSPTrans())

    assert [(s.stop_index, s.stop_code, s.name) for s in stops] == [(0, "10", "NOVA A"), (1, "20", "NOVA B")]
    line = db_session.get(BusLine, LINE)
    assert (line.origin, line.destination) == ("AEROPORTO", "PERDIZES")
    assert db_session.query(LineStop).count() == 2


def test_ls05_cache_fresco(db_session):
    """LS-05 | line_stops | CB | I. Cache fresco: G1-V, SPTrans não é chamada; ordem por stop_index."""
    cache(db_session, NOW - timedelta(days=1))
    sptrans = FakeSPTrans()

    stops = get(db_session, sptrans)

    assert [s.stop_code for s in stops] == ["A", "B"]
    assert sptrans.calls == 0


def test_ls06_cache_velho_e_substituido(db_session):
    """LS-06 | line_stops | CB | I. Cache velho e SPTrans no ar: paradas antigas apagadas e trocadas."""
    cache(db_session, NOW - timedelta(days=40))

    stops = get(db_session, FakeSPTrans())

    assert [s.stop_code for s in stops] == ["10", "20"]
    assert [s.stop_code for s in ls.cached_stops(db_session, LINE)] == ["10", "20"]


def test_ls07_cache_velho_e_sptrans_fora(db_session):
    """LS-07 | line_stops | CB | I. Cache velho e SPTrans com erro: devolve o cache velho (G2, G3-V)."""
    cache(db_session, NOW - timedelta(days=40))
    assert [s.stop_code for s in get(db_session, FakeSPTrans(fail=True))] == ["A", "B"]


def test_ls08_sem_cache_e_sptrans_fora(db_session):
    """LS-08 | line_stops | CB | I. Sem cache e SPTrans com erro: o 502 sobe (G3-F)."""
    with pytest.raises(HTTPException) as error:
        get(db_session, FakeSPTrans(fail=True))
    assert error.value.status_code == 502


def test_ls09_linha_nao_encontrada(db_session):
    """LS-09 | line_stops | CB | I. Sentido que a SPTrans não tem (875A-10.2 → sl 2): D2-V, 404."""
    with pytest.raises(HTTPException) as error:
        get(db_session, FakeSPTrans(), "875A-10.2")
    assert error.value.status_code == 404


def test_ls10_posicoes(db_session):
    """LS-10 | line_stops | CB | I. get_stop_positions: (latitude, longitude) de cada parada."""
    positions = asyncio.run(ls.get_stop_positions(db_session, LINE, FakeSPTrans(), NoGTFS()))
    assert positions == [(-23.50, -46.60), (-23.51, -46.61)]
