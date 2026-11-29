"""Testes de app/services/maps.py e das rotas /maps (casos MP-01 a MP-25).

SPTrans e GTFS falsos: sem rede nem token. Os casos de /maps/locate_section
estão em test_section_locator.py (SL-29, SL-30).
Docstring: ID | módulo | técnica | nível.
"""

import asyncio

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.main import app
from app.services import maps
from app.services.gtfs import get_gtfs
from app.services.sptrans import SPTransError, get_sptrans_client


LINES = [
    {"cl": 1273, "lc": False, "lt": "875A", "sl": 1, "tl": 10, "tp": "PERDIZES", "ts": "AEROPORTO"},
    {"cl": 34041, "lc": False, "lt": "875A", "sl": 2, "tl": 10, "tp": "PERDIZES", "ts": "AEROPORTO"},
    {"cl": 2000, "lc": True, "lt": "875P", "sl": 1, "tl": 10, "tp": "PINHEIROS", "ts": "CENTRO"},
    # A SPTrans busca solto: pode devolver linhas que só contêm o termo.
    {"cl": 3000, "lc": False, "lt": "1875", "sl": 1, "tl": 10, "tp": "VILA A", "ts": "VILA B"},
]

STOPS = [
    {"cp": 1, "np": "PARADA A", "ed": "RUA A", "py": -23.5614, "px": -46.6573},
    {"cp": 2, "np": "PARADA B", "ed": "RUA B", "py": -23.5630, "px": -46.6551},
    {"cp": 3, "np": "PARADA C", "py": -23.5650, "px": -46.6530},
]


class FakeSPTrans:
    def __init__(self, stops=None, fail_search=False, fail_stops=False):
        self.stops = STOPS if stops is None else stops
        self.fail_search = fail_search
        self.fail_stops = fail_stops
        self.searched = []
        self.stops_for = []

    async def search_lines(self, term):
        self.searched.append(term)
        if self.fail_search:
            raise SPTransError("fora do ar")
        return LINES

    async def fetch_stops(self, line_id):
        self.stops_for.append(line_id)
        if self.fail_stops:
            raise SPTransError("fora do ar")
        return self.stops


class FakeGTFS:
    def __init__(self, stops=None, shape=None):
        self.stops = stops
        self.shape = shape

    def route_stops(self, bus_line_code, direction):
        return self.stops

    def route_coordinates(self, bus_line_code, direction):
        return self.shape


def run(coroutine):
    return asyncio.run(coroutine)


def status_of(coroutine):
    with pytest.raises(HTTPException) as error:
        run(coroutine)
    return error.value.status_code


def route(code="875A-10", direction=0, sptrans=None, gtfs=None):
    return run(maps.fetch_route(code, direction, sptrans or FakeSPTrans(), gtfs or FakeGTFS()))


def kinds(result):
    return [feature["properties"]["kind"] for feature in result["features"]]


# --- Funções auxiliares ------------------------------------------------------

def test_mp01_codigo_e_terminais():
    """MP-01 | maps | CB | U. line_code; origin_and_destination com sl 1 (O1-F) e 2 (O1-V); sptrans_direction 0 → 1, 1 → 2."""
    assert maps.line_code(LINES[0]) == "875A-10"
    assert maps.origin_and_destination(LINES[0]) == ("AEROPORTO", "PERDIZES")
    assert maps.origin_and_destination(LINES[1]) == ("PERDIZES", "AEROPORTO")
    assert (maps.sptrans_direction(0), maps.sptrans_direction(1)) == (1, 2)


def test_mp02_busca_falha():
    """MP-02 | maps | CB | U. search_lines com SPTransError: 502."""
    assert status_of(maps.search_lines(FakeSPTrans(fail_search=True), "875A")) == 502


def test_mp03_paradas_do_gtfs(monkeypatch):
    """MP-03 | maps | CB | U. gtfs None usa get_gtfs (F1-F); GTFS com paradas: "gtfs" (F2-V), SPTrans não chamada."""
    monkeypatch.setattr(maps, "get_gtfs", lambda: FakeGTFS(stops=STOPS[:2]))
    sptrans = FakeSPTrans()

    assert run(maps.fetch_line_stops(LINES[0], sptrans)) == (STOPS[:2], "gtfs")
    assert sptrans.stops_for == []


def test_mp04_paradas_da_sptrans():
    """MP-04 | maps | CB | U. GTFS sem paradas: SPTrans pelo cl da linha (F1-V, F2-F)."""
    sptrans = FakeSPTrans()
    assert run(maps.fetch_line_stops(LINES[1], sptrans, FakeGTFS())) == (STOPS, "sptrans")
    assert sptrans.stops_for == [34041]


def test_mp05_paradas_da_sptrans_falham():
    """MP-05 | maps | CB | U. GTFS sem paradas e SPTrans com erro: 502 (F3)."""
    assert status_of(maps.fetch_line_stops(LINES[0], FakeSPTrans(fail_stops=True), FakeGTFS())) == 502


# --- fetch_bus_lines ---------------------------------------------------------

def bus_lines(search, sptrans=None):
    return run(maps.fetch_bus_lines(search, sptrans or FakeSPTrans()))


def test_mp06_busca_em_branco():
    """MP-06 | maps | CB + CP | U. Busca só com espaços: B1-V, [] sem chamar a SPTrans."""
    sptrans = FakeSPTrans()
    assert bus_lines("   ", sptrans) == []
    assert sptrans.searched == []


def test_mp07_busca_por_codigo():
    """MP-07 | maps | CB | U. "875a": os 2 sentidos de 875A-10, ordenados; 875P e 1875 saem (B4 V/F)."""
    assert bus_lines("875a") == [
        {"bus_line_code": "875A-10", "direction": 0, "origin": "AEROPORTO",
         "destination": "PERDIZES", "circular": False},
        {"bus_line_code": "875A-10", "direction": 1, "origin": "PERDIZES",
         "destination": "AEROPORTO", "circular": False},
    ]


def test_mp08_busca_parcial():
    """MP-08 | maps | CP | U. "875": substring em qualquer parte do código (875A, 875P, 1875)."""
    codes = [(line["bus_line_code"], line["direction"]) for line in bus_lines("875")]
    assert codes == [("1875-10", 0), ("875A-10", 0), ("875A-10", 1), ("875P-10", 0)]


def test_mp09_busca_por_terminal():
    """MP-09 | maps | CP | U. "aeroporto": casa pelo nome do terminal."""
    assert {line["bus_line_code"] for line in bus_lines("aeroporto")} == {"875A-10"}


def test_mp10_codigo_completo_busca_sem_sufixo():
    """MP-10 | maps | CP | U. "875A-10": manda "875A" à SPTrans (B2, 1º operando) e acha os 2 sentidos."""
    sptrans = FakeSPTrans()
    assert len(bus_lines("875A-10", sptrans)) == 2
    assert sptrans.searched == ["875A"]


def test_mp11_busca_comecando_com_hifen():
    """MP-11 | maps | CP | U. "-10": parte antes do hífen vazia, manda o termo inteiro (B2, 2º operando)."""
    sptrans = FakeSPTrans()
    assert len(bus_lines("-10", sptrans)) == 4
    assert sptrans.searched == ["-10"]


# --- fetch_route -------------------------------------------------------------

def test_mp12_geojson_com_paradas():
    """MP-12 | maps | CB | U. Sem shape no GTFS: linha reta pelas paradas (R2-F, R3-V, R4-V) e um ponto por parada."""
    result = route()

    assert result["type"] == "FeatureCollection"
    assert (result["bus_line_code"], result["direction"], result["stops_source"]) == ("875A-10", 0, "sptrans")
    line, *points = result["features"]
    assert line["geometry"] == {"type": "LineString",
                                "coordinates": [[s["px"], s["py"]] for s in STOPS]}
    assert line["properties"] == {"kind": "route", "source": "stops"}
    assert [p["properties"] for p in points] == [
        {"kind": "stop", "index": i, "stop_code": s["cp"], "name": s["np"], "address": s.get("ed")}
        for i, s in enumerate(STOPS)
    ]
    assert points[0]["geometry"] == {"type": "Point", "coordinates": [STOPS[0]["px"], STOPS[0]["py"]]}


def test_mp13_codigo_desconhecido():
    """MP-13 | maps | CB | U. Código que a SPTrans não tem: R1 (código) F, R2-V, 404."""
    assert status_of(maps.fetch_route("875A-11", 0, FakeSPTrans(), FakeGTFS())) == 404


def test_mp14_sentido_desconhecido():
    """MP-14 | maps | CB | U. 875P-10 só tem sentido 1; pedir o 2: R1 (sentido) F, 404."""
    assert status_of(maps.fetch_route("875P-10", 1, FakeSPTrans(), FakeGTFS())) == 404


def test_mp15_uma_parada_sem_linha():
    """MP-15 | maps | CB + CP | U. Uma parada só: R4-F (limite 1 ponto), só o ponto da parada."""
    assert kinds(route(sptrans=FakeSPTrans(stops=STOPS[:1]))) == ["stop"]


def test_mp16_shape_do_gtfs():
    """MP-16 | maps | CB | U. GTFS com shape: R3-F, source "gtfs"; código com espaços e minúsculo."""
    shape = [[-46.66, -23.56], [-46.65, -23.56]]
    result = route(code=" 875a-10 ", gtfs=FakeGTFS(shape=shape))

    assert result["bus_line_code"] == "875A-10"
    assert result["features"][0]["geometry"]["coordinates"] == shape
    assert result["features"][0]["properties"]["source"] == "gtfs"


def test_mp17_shape_de_um_ponto_e_sem_paradas():
    """MP-17 | maps | CB (fluxo) | U. Shape com 1 ponto e 0 paradas: d116→p124-F, d123→c152, features []."""
    assert route(sptrans=FakeSPTrans(stops=[]), gtfs=FakeGTFS(shape=[[-46.6, -23.5]]))["features"] == []


def test_mp18_shape_sem_paradas():
    """MP-18 | maps | CB (fluxo) | U. Shape com 2 pontos e 0 paradas: d125→c152, só a linha."""
    result = route(sptrans=FakeSPTrans(stops=[]), gtfs=FakeGTFS(shape=[[-46.6, -23.5], [-46.7, -23.6]]))
    assert kinds(result) == ["route"]


def test_mp19_sem_shape_e_sem_paradas():
    """MP-19 | maps | CB (fluxo) | U. Sem shape e 0 paradas: d120→p124-F com lista vazia, features []."""
    assert route(sptrans=FakeSPTrans(stops=[]))["features"] == []


# --- Rotas (integração) ------------------------------------------------------

@pytest.fixture
def api():
    sptrans = FakeSPTrans()
    app.dependency_overrides[get_sptrans_client] = lambda: sptrans
    app.dependency_overrides[get_gtfs] = lambda: FakeGTFS()
    with TestClient(app) as client:
        yield client, sptrans
    app.dependency_overrides.clear()


@pytest.mark.parametrize("params, status", [
    ({"bus_line_code": "875A-10", "direction": -1}, 422),
    ({"bus_line_code": "875A-10", "direction": 0}, 200),
    ({"bus_line_code": "875A-10", "direction": 1}, 200),
    ({"bus_line_code": "875A-10", "direction": 2}, 422),
    ({"bus_line_code": "", "direction": 0}, 422),
    ({"direction": 0}, 422),
])
def test_mp20_limites_de_fetch_route(api, params, status):
    """MP-20 | maps | CP | I. GET /maps/fetch_route: direction -1..2 e código vazio ou ausente."""
    client, _ = api
    assert client.get("/maps/fetch_route", params=params).status_code == status


def test_mp20_fetch_route_sptrans_fora_do_ar(api):
    """MP-20 | maps | CB | I. GET /maps/fetch_route com SPTrans fora do ar: 502."""
    client, sptrans = api
    sptrans.fail_search = True
    response = client.get("/maps/fetch_route", params={"bus_line_code": "875A-10", "direction": 0})
    assert response.status_code == 502


@pytest.mark.parametrize("params, status", [({"search": ""}, 422), ({}, 422), ({"search": "875A"}, 200)])
def test_mp21_limites_de_fetch_bus_lines(api, params, status):
    """MP-21 | maps | CP | I. GET /maps/fetch_bus_lines: search vazio/ausente 422, "875A" 200."""
    client, _ = api
    assert client.get("/maps/fetch_bus_lines", params=params).status_code == status


# --- bus_stop_positions ------------------------------------------------------

def test_mp22_posicoes_das_paradas():
    """MP-22 | maps | CB | U. "875A-10.0": sentido SPTrans 1, (lat, lon) em float (Q1-F, Q3-F)."""
    sptrans = FakeSPTrans()
    positions = run(maps.bus_stop_positions("875A-10.0", sptrans, FakeGTFS()))

    assert positions == [(s["py"], s["px"]) for s in STOPS]
    assert sptrans.stops_for == [1273]


@pytest.mark.parametrize("bus_line_id", ["875A-10", "875A-10.2"])
def test_mp23_sufixo_invalido(bus_line_id):
    """MP-23 | maps | CB + CP | U. Sem ponto (Q1, 1ª condição) e sufixo .2 (Q1, 2ª condição): 400."""
    assert status_of(maps.bus_stop_positions(bus_line_id, FakeSPTrans(), FakeGTFS())) == 400


@pytest.mark.parametrize("bus_line_id", ["875A-11.0", "875P-10.1"])
def test_mp24_linha_nao_encontrada(bus_line_id):
    """MP-24 | maps | CB | U. Código desconhecido e sentido inexistente: Q2 F, Q3-V, 404."""
    assert status_of(maps.bus_stop_positions(bus_line_id, FakeSPTrans(), FakeGTFS())) == 404


def test_mp25_codigo_minusculo():
    """MP-25 | maps | CP | U. "875a-10.1": acha o sentido SPTrans 2 (cl 34041)."""
    sptrans = FakeSPTrans()
    run(maps.bus_stop_positions("875a-10.1", sptrans, FakeGTFS()))
    assert sptrans.stops_for == [34041]
