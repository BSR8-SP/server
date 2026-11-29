"""Testes de app/services/rating.py e das rotas /ratings (casos RT-01 a RT-09).

SQLite em memória e TestClient; SPTrans e GTFS falsos para a avaliação
on-the-run (que chama o section_locator). Docstring: ID | módulo | técnica | nível.
Os limites de nota, tempo e trecho estão em test_schemas.py (SC-xx).
"""

from datetime import date, datetime

import pytest

from app.main import app
from app.models.bus_line import BusLine
from app.models.rating import GMT_MINUS_3, LateRating, OnTheRunRating, Rating
from app.services.gtfs import get_gtfs
from app.services.sptrans import get_sptrans_client


LINE = "875A-10.0"
LAT = -23.55
STOPS = [(LAT, lon) for lon in (-46.66, -46.65, -46.64, -46.63)]


class FakeSPTrans:
    async def search_lines(self, term):
        return [{"cl": 1, "lc": False, "lt": "875A", "sl": 1, "tl": 10,
                 "tp": "PERDIZES", "ts": "AEROPORTO"}]

    async def fetch_stops(self, line_id):
        return [{"cp": 100 + i, "np": f"PARADA {i}", "ed": "RUA", "py": lat, "px": lon}
                for i, (lat, lon) in enumerate(STOPS)]


class NoGTFS:
    def route_stops(self, bus_line_code, direction):
        return None

    def route_coordinates(self, bus_line_code, direction):
        return None


@pytest.fixture(autouse=True)
def fakes():
    app.dependency_overrides[get_sptrans_client] = lambda: FakeSPTrans()
    app.dependency_overrides[get_gtfs] = lambda: NoGTFS()
    yield
    app.dependency_overrides.clear()


def today():
    return datetime.now(GMT_MINUS_3).date().isoformat()


def late_payload(**changes):
    payload = {
        "bus_line_id": LINE,
        "section_start": 1,
        "section_end": 4,
        "start_time": "08:00:00",
        "end_time": "08:30:00",
        "crowdedness": 3,
        "perceived_safety": 4,
        "infrastructure": 2,
        "traffic_quality": 5,
        "travel_time_minutes": 3,
        "report_date": "2026-10-29",
        "start_stop_code": "100",
        "end_stop_code": "104",
        "infrastructure_questions_response": ["ponto_sem_cobertura", "calcada_ruim"],
        "perceived_safety_questions_response": ["sem_iluminacao"],
    }
    payload.update(changes)
    return payload


def run_payload(**changes):
    # Entre as paradas 1 e 2.
    payload = {"bus_line_id": LINE, "latitude": LAT, "longitude": -46.645, "crowdedness": 4.0}
    payload.update(changes)
    return payload


def test_rt01_avaliacao_late_completa(client, db_session):
    """RT-01 | rating | CB | I. POST /ratings/late completo: todos os campos; linha criada sob demanda; problemas em ordem alfabética."""
    response = client.post("/ratings/late", json=late_payload())

    assert response.status_code == 200
    data = response.json()
    assert data["rating_type"] == "late"
    assert {k: data[k] for k in ("bus_line_id", "section_start", "section_end", "start_time", "end_time",
                                  "crowdedness", "perceived_safety", "infrastructure", "traffic_quality",
                                  "travel_time_minutes", "report_date", "start_stop_code", "end_stop_code")} == {
        "bus_line_id": LINE, "section_start": 1, "section_end": 4, "start_time": "08:00:00",
        "end_time": "08:30:00", "crowdedness": 3, "perceived_safety": 4, "infrastructure": 2,
        "traffic_quality": 5, "travel_time_minutes": 3, "report_date": "2026-10-29",
        "start_stop_code": "100", "end_stop_code": "104",
    }
    assert data["infrastructure_questions_response"] == ["calcada_ruim", "ponto_sem_cobertura"]
    assert data["perceived_safety_questions_response"] == ["sem_iluminacao"]
    assert db_session.get(BusLine, LINE) is not None


@pytest.mark.parametrize("report_date, expected", [
    ("2026-10-29", "2026-10-29"), (None, "today"), ("omit", "today"),
])
def test_rt02_data_do_relato(client, report_date, expected):
    """RT-02 | rating | CB + CP | I. report_date enviada (ternário V), null e omitida (ternário F): hoje em UTC-3."""
    payload = late_payload()
    if report_date == "omit":
        del payload["report_date"]
    else:
        payload["report_date"] = report_date

    data = client.post("/ratings/late", json=payload).json()

    assert data["report_date"] == (today() if expected == "today" else expected)


def test_rt03_padroes_da_late(client):
    """RT-03 | rating | CB | I. Late mínima: notas -1, listas vazias, sem posição, is_exception_day False."""
    payload = {"bus_line_id": LINE, "section_start": 0, "section_end": 1,
               "start_time": "08:00:00", "end_time": "08:00:00"}

    data = client.post("/ratings/late", json=payload).json()

    assert (data["crowdedness"], data["perceived_safety"], data["infrastructure"],
            data["traffic_quality"], data["travel_time_minutes"]) == (-1,) * 5
    assert data["infrastructure_questions_response"] == data["perceived_safety_questions_response"] == []
    assert (data["latitude"], data["longitude"], data["is_exception_day"]) == (None, None, False)
    assert data["created_at"] is not None


def test_rt04_late_gravada(client, db_session):
    """RT-04 | rating | CB | I. A late fica no banco como LateRating, com os problemas."""
    rating_id = client.post("/ratings/late", json=late_payload()).json()["id"]

    db_session.expire_all()
    saved = db_session.get(Rating, rating_id)
    assert isinstance(saved, LateRating)
    assert saved.perceived_safety_questions_response == ["sem_iluminacao"]
    assert saved.report_date == date(2026, 10, 29)


def test_rt05_on_the_run_acha_o_trecho(client, db_session):
    """RT-05 | rating | CB | I. POST /ratings/on-the-run: trecho pela posição, códigos das paradas, hora atual."""
    response = client.post("/ratings/on-the-run", json=run_payload())

    assert response.status_code == 200
    data = response.json()
    assert data["rating_type"] == "on_the_run"
    assert (data["section_start"], data["section_end"]) == (1, 2)
    assert (data["start_stop_code"], data["end_stop_code"]) == ("101", "102")
    assert (data["latitude"], data["longitude"], data["crowdedness"]) == (LAT, -46.645, 4.0)
    assert data["start_time"] == data["end_time"]
    assert data["report_date"] == today()
    assert data["is_exception_day"] is False
    db_session.expire_all()
    assert isinstance(db_session.get(Rating, data["id"]), OnTheRunRating)


def test_rt06_on_the_run_ignora_trecho_e_hora_do_cliente(client):
    """RT-06 | rating | CP | I. Campos section_*/start_time/end_time enviados são ignorados (partição: campos extras)."""
    data = client.post("/ratings/on-the-run", json=run_payload(
        section_start=5, section_end=5, start_time="09:15:00", end_time="09:00:00",
    )).json()

    assert (data["section_start"], data["section_end"]) == (1, 2)


def test_rt07_on_the_run_linha_desconhecida(client, db_session):
    """RT-07 | rating | CB | I. Linha que a SPTrans não tem: 404 e nada gravado."""
    response = client.post("/ratings/on-the-run", json=run_payload(bus_line_id="9999-10.0"))

    assert response.status_code == 404
    assert db_session.query(Rating).count() == 0


@pytest.mark.parametrize("route, payload", [
    ("/ratings/on-the-run", run_payload(bus_line_id="875A-10")),
    ("/ratings/late", late_payload(bus_line_id="875A-10.2")),
])
def test_rt08_id_de_linha_mal_formado(client, route, payload):
    """RT-08 | rating | CP | I. bus_line_id sem sufixo ou com .2: 422."""
    assert client.post(route, json=payload).status_code == 422


@pytest.mark.parametrize("route, payload, field", [
    ("/ratings/late", late_payload(), "bus_line_id"),
    ("/ratings/on-the-run", run_payload(), "bus_line_id"),
    ("/ratings/on-the-run", run_payload(), "crowdedness"),
    ("/ratings/late", late_payload(), "section_start"),
    ("/ratings/late", late_payload(), "start_time"),
])
def test_rt09_campo_obrigatorio_ausente(client, route, payload, field):
    """RT-09 | rating | CP | I. Campo obrigatório ausente: 422 (partição corpo incompleto)."""
    del payload[field]
    assert client.post(route, json=payload).status_code == 422
