"""Testes de app/services/section_locator.py (casos SL-01 a SL-31).

Os casos vêm do plano de testes (casos-statistics-section-locator.md).
Cada teste tem o ID do caso no nome e, na docstring, o ID, o módulo, a
técnica (CB = caixa branca, CP = caixa preta, CB (fluxo) = todos-os-usos)
e o nível (U = unitário, I = integração com TestClient).

SPTrans e GTFS são falsos: nenhum teste usa rede nem token real.

Rota sintética: paradas na latitude -23,55 nas longitudes -46,66, -46,65,
-46,64 e -46,63 (cerca de 1019 m entre paradas).
"""

import asyncio
import math

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.main import app
from app.services import section_locator as sl
from app.services.gtfs import get_gtfs
from app.services.section_locator import (
    Route,
    locate_bus_section,
    locate_section,
)
from app.services.sptrans import SPTransError, get_sptrans_client


LAT = -23.55
LONS = [-46.66, -46.65, -46.64, -46.63]
STOPS = [(LAT, lon) for lon in LONS]
A, B, C, D = STOPS


def north(meters: float) -> float:
    """Graus de latitude para andar `meters` para o norte."""
    return math.degrees(meters / sl.EARTH_RADIUS_M)


def east(meters: float, lat: float = LAT) -> float:
    """Graus de longitude para andar `meters` para o leste na latitude `lat`.

    Usa a latitude da própria rota (ref_lat de Route), como to_xy faz.
    """
    return math.degrees(meters / (sl.EARTH_RADIUS_M * math.cos(math.radians(lat))))


def sptrans_stops(points):
    return [
        {"cp": 100 + i, "np": f"PARADA {i}", "ed": "RUA", "py": lat, "px": lon}
        for i, (lat, lon) in enumerate(points)
    ]


LINES = [
    {"cl": 1, "lc": False, "lt": "875A", "sl": 1, "tl": 10,
     "tp": "PERDIZES", "ts": "AEROPORTO"},
    {"cl": 2, "lc": False, "lt": "875A", "sl": 2, "tl": 10,
     "tp": "PERDIZES", "ts": "AEROPORTO"},
]


class FakeSPTrans:
    def __init__(self, lines=None, stops_by_line=None, fail_search=False,
                 fail_stops=False):
        self.lines = LINES if lines is None else lines
        self.stops_by_line = stops_by_line or {
            1: sptrans_stops(STOPS),
            2: sptrans_stops(list(reversed(STOPS))),
        }
        self.fail_search = fail_search
        self.fail_stops = fail_stops

    async def search_lines(self, term):
        if self.fail_search:
            raise SPTransError("SPTrans fora do ar")
        return self.lines

    async def fetch_stops(self, line_id):
        if self.fail_stops:
            raise SPTransError("SPTrans fora do ar")
        return self.stops_by_line[line_id]


class FakeGTFS:
    """GTFS falso: sem paradas e sem shape, a menos que sejam passados."""

    def __init__(self, stops=None, shape=None):
        self.stops = stops
        self.shape = shape or []

    def route_stops(self, bus_line_code, direction):
        return self.stops

    def route_coordinates(self, bus_line_code, direction):
        return self.shape


def run(coroutine):
    return asyncio.run(coroutine)


def locate(code="875A-10", direction=0, lat=LAT, lon=-46.655, sptrans=None,
           gtfs=None, **kwargs):
    return run(locate_bus_section(
        code, direction, lat, lon,
        sptrans or FakeSPTrans(),
        gtfs or FakeGTFS(),
        **kwargs,
    ))


def status_of(**kwargs):
    with pytest.raises(HTTPException) as error:
        locate(**kwargs)
    return error.value.status_code


AB = Route([A, B]).length_m  # ≈ 1019 m


# --- Route ------------------------------------------------------------------

def test_sl01_rota_com_menos_de_dois_pontos():
    """SL-01 | section_locator | CB + CP | U. Route([]) e Route([p]): N1-V; 0 e 1 ponto."""
    with pytest.raises(ValueError):
        Route([])
    with pytest.raises(ValueError):
        Route([A])


def test_sl02_rota_com_exatamente_dois_pontos():
    """SL-02 | section_locator | CP | U. 2 pontos: N1-F no limite; cumulative [0, ≈1019]."""
    route = Route([A, B])
    assert route.cumulative[0] == 0
    assert route.cumulative[1] == pytest.approx(1019, abs=1)
    assert route.length_m == route.cumulative[1]


def test_sl03_segmento_de_comprimento_zero():
    """SL-03 | section_locator | CB | U. Dois pontos iguais seguidos: J1-F, t = 0."""
    route = Route([A, A, B])
    x, y = route.to_xy(LAT + north(30), A[1])

    projection = route.project_on_segment(x, y, 0)

    assert projection.distance_along_m == 0
    assert projection.distance_to_route_m == pytest.approx(30, abs=0.01)


def test_sl04_ponto_antes_do_inicio():
    """SL-04 | section_locator | CB | U. Antes do início no segmento 0: J2-V (1ª condição)."""
    route = Route([A, B, C])
    x, y = route.to_xy(LAT, A[1] - east(100))

    projection = route.project_on_segment(x, y, 0)

    assert projection.distance_along_m == pytest.approx(-100, abs=0.5)


def test_sl05_ponto_depois_do_fim():
    """SL-05 | section_locator | CB | U. Depois do fim no último segmento: J2-V (2ª condição)."""
    route = Route([A, B, C])
    x, y = route.to_xy(LAT, C[1] + east(100))

    projection = route.project_on_segment(x, y, 1)

    assert projection.distance_along_m > route.length_m
    assert projection.distance_along_m == pytest.approx(route.length_m + 100, abs=0.5)


def test_sl06_antes_de_um_segmento_do_meio_fica_preso_em_t0():
    """SL-06 | section_locator | CB | U. Rota de 3 pontos, ponto "antes" do segmento 1: J2-F com raw_t < 0."""
    route = Route([A, B, C])
    x, y = route.to_xy(LAT, A[1])  # antes do segmento B -> C

    projection = route.project_on_segment(x, y, 1)

    assert projection.distance_along_m == pytest.approx(route.cumulative[1])


def test_sl07_ida_e_volta_mantem_a_ordem_das_paradas():
    """SL-07 | section_locator | CB | U. Rota A→B→A, paradas [A, B, A]: K1-F para passagens anteriores."""
    route = Route([A, B, A])

    positions = route.project_stops([A, B, A])

    assert positions[0] == pytest.approx(0)
    assert positions[1] == pytest.approx(AB)
    assert positions[2] == pytest.approx(2 * AB)


def tolerance_route(offset_m):
    """Rota em U: leste em LAT, sobe offset_m e volta para oeste.

    A parada fica sobre a volta (0 m dela) e a offset_m da ida.
    """
    top = LAT + north(offset_m)
    route = Route([(LAT, -46.66), (LAT, -46.65), (top, -46.65), (top, -46.66)])
    stop = (top, -46.655)
    first, _, later = route.projections(*stop)
    return route, stop, first, later


@pytest.mark.parametrize("offset_m, takes_first_pass", [(40, True), (60, False)])
def test_sl08_tolerancia_entre_passagens(offset_m, takes_first_pass):
    """SL-08 | section_locator | CB + CP | U. 40 m: 1ª passagem (K3-V); 60 m: passagem posterior (K3-F)."""
    route, stop, first, later = tolerance_route(offset_m)

    [position] = route.project_stops([stop])

    expected = first if takes_first_pass else later
    assert position == pytest.approx(expected.distance_along_m)


def test_sl08_limite_de_50_metros(monkeypatch):
    """SL-08 | section_locator | CP | U. Limite da tolerância: diferença = tolerância entra, um pouco acima sai.

    A diferença é medida na própria rota (cerca de 50 m) para não depender
    de arredondamento: com STOP_MATCH_TOLERANCE_M igual a ela a 1ª passagem
    ainda vale (<=); com 1e-6 a menos, não.
    """
    route, stop, first, later = tolerance_route(50)
    difference = first.distance_to_route_m - later.distance_to_route_m
    assert difference == pytest.approx(50, abs=0.01)

    monkeypatch.setattr(sl, "STOP_MATCH_TOLERANCE_M", difference)
    assert route.project_stops([stop]) == [pytest.approx(first.distance_along_m)]

    monkeypatch.setattr(sl, "STOP_MATCH_TOLERANCE_M", difference - 1e-6)
    assert route.project_stops([stop]) == [pytest.approx(later.distance_along_m)]


def test_sl09_parada_atras_da_anterior_no_ultimo_segmento():
    """SL-09 | section_locator | CB | U. Rota A→B, paradas [B, A]: K2-V, repete a posição anterior."""
    route = Route([A, B])
    assert route.project_stops([B, A]) == [pytest.approx(AB), pytest.approx(AB)]


# --- locate_section ---------------------------------------------------------

def test_sl10_linha_com_uma_parada():
    """SL-10 | section_locator | CB | U. 1 parada: L1-V."""
    with pytest.raises(ValueError):
        locate_section(LAT, -46.655, [A])


def test_sl11_pessoa_no_meio_do_trecho():
    """SL-11 | section_locator | CB | U. Meio entre paradas 0 e 1: L1-F, L3-V/F, L4-F, L5-F, L6-V."""
    match = locate_section(LAT, -46.655, STOPS)

    assert (match.section_start, match.section_end) == (0, 1)
    assert match.position == "between_stops"
    assert match.progress == pytest.approx(0.5, abs=0.001)


def test_sl12_pessoa_em_cima_de_uma_parada():
    """SL-12 | section_locator | CP | U. Exatamente na parada 1: limite stop_position <= along."""
    match = locate_section(*B, STOPS)

    assert (match.section_start, match.section_end) == (1, 2)
    assert match.progress == 0.0


def test_sl13_pessoa_na_primeira_parada():
    """SL-13 | section_locator | CP | U. Exatamente na 1ª parada: limite L4 (igual não é antes)."""
    match = locate_section(*A, STOPS)

    assert (match.section_start, match.section_end) == (0, 1)
    assert match.position == "between_stops"
    assert match.progress == 0.0


def test_sl14_pessoa_na_ultima_parada():
    """SL-14 | section_locator | CP | U. Exatamente na última parada: limite L5 (igual não é depois)."""
    match = locate_section(*D, STOPS)

    assert (match.section_start, match.section_end) == (2, 3)
    assert match.position == "between_stops"
    assert match.progress == 1.0


def test_sl15_pessoa_antes_da_primeira_parada():
    """SL-15 | section_locator | CB | U. 300 m antes da 1ª parada: L4-V; progress preso em 0."""
    match = locate_section(LAT, A[1] - east(300), STOPS)

    assert (match.section_start, match.section_end) == (0, 1)
    assert match.position == "before_first_stop"
    assert match.progress == 0.0
    assert match.distance_along_route_m == pytest.approx(-300, abs=0.5)


def test_sl16_pessoa_depois_da_ultima_parada():
    """SL-16 | section_locator | CB | U. 300 m depois da última parada: L5-V; progress preso em 1."""
    match = locate_section(LAT, D[1] + east(300), STOPS)

    assert (match.section_start, match.section_end) == (2, 3)
    assert match.position == "after_last_stop"
    assert match.progress == 1.0


def test_sl17_geometria_da_rota():
    """SL-17 | section_locator | CB + CP | U. route None, com 1 ponto e com 3 pontos: L2, três partições."""
    person = (LAT, -46.655)
    without = locate_section(*person, STOPS, None)
    one_point = locate_section(*person, STOPS, [A])
    # Rota em V entre a 1ª e a última parada: mais comprida que a reta.
    shaped = locate_section(*person, STOPS, [A, (LAT - 0.01, -46.645), D])

    assert one_point == without
    assert without.distance_along_route_m == pytest.approx(AB / 2, abs=1)
    assert shaped.distance_along_route_m != pytest.approx(without.distance_along_route_m, abs=1)


def test_sl18_paradas_repetidas_sem_divisao_por_zero():
    """SL-18 | section_locator | CB | U. Duas paradas no mesmo lugar e a pessoa sobre elas: L6-F."""
    match = locate_section(*B, [A, B, B])

    assert (match.section_start, match.section_end) == (1, 2)
    assert match.progress == 0.0


def test_sl19_distancia_ate_a_rota():
    """SL-19 | section_locator | CP | U. 100 m ao norte do meio do trecho 0–1: distance_to_route_m ≈ 100."""
    match = locate_section(LAT + north(100), -46.655, STOPS)
    assert match.distance_to_route_m == pytest.approx(100.0, abs=0.1)


# --- locate_bus_section (SPTrans e GTFS falsos) -----------------------------

def test_sl20_busca_de_linhas_falha():
    """SL-20 | section_locator | CB | U. search_lines lança SPTransError: B1, 502."""
    assert status_of(sptrans=FakeSPTrans(fail_search=True)) == 502


def test_sl21_codigo_nao_encontrado():
    """SL-21 | section_locator | CB | U. Pede 875A-11, SPTrans só tem 875A-10: B2 (código) F, B3-V, 404."""
    assert status_of(code="875A-11") == 404


def test_sl22_sentido_nao_encontrado():
    """SL-22 | section_locator | CB | U. 875A-10 sentido 1 (sl 2), SPTrans só tem sl = 1: B2 (sentido) F, 404."""
    sptrans = FakeSPTrans(lines=[LINES[0]])
    assert status_of(direction=1, sptrans=sptrans) == 404


def test_sl23_codigo_com_minuscula_e_espacos():
    """SL-23 | section_locator | CP | U. Código " 875a-10 ": encontra e normaliza para 875A-10."""
    result = locate(code=" 875a-10 ")
    assert result["bus_line_code"] == "875A-10"


def test_sl24_paradas_da_sptrans_falham():
    """SL-24 | section_locator | CB | U. Sem paradas no GTFS e fetch_stops lança SPTransError: 502."""
    assert status_of(sptrans=FakeSPTrans(fail_stops=True)) == 502


@pytest.mark.parametrize("count, status", [(0, 404), (1, 404), (2, None)])
def test_sl25_quantidade_de_paradas(count, status):
    """SL-25 | section_locator | CB + CP | U. 0, 1 e 2 paradas: B5-V/F; limite 2 paradas."""
    sptrans = FakeSPTrans(stops_by_line={1: sptrans_stops(STOPS[:count])})
    if status is None:
        assert locate(sptrans=sptrans)["section_start"] == 0
    else:
        assert status_of(sptrans=sptrans) == status


def test_sl26_shape_do_gtfs():
    """SL-26 | section_locator | CB | U. Shape vazio e shape [lon, lat]: B6-V/F, B7.

    Também confere stops_source: paradas do GTFS quando ele tem, senão da SPTrans.
    """
    without_shape = locate(gtfs=FakeGTFS())
    assert without_shape["route_source"] == "stops"
    assert without_shape["stops_source"] == "sptrans"

    # Shape no formato do GTFS: [longitude, latitude].
    shape = [[lon, lat] for lat, lon in STOPS]
    gtfs_stops = sptrans_stops(STOPS)
    with_shape = locate(gtfs=FakeGTFS(stops=gtfs_stops, shape=shape))
    assert with_shape["route_source"] == "gtfs"
    assert with_shape["stops_source"] == "gtfs"
    # Se as coordenadas não fossem invertidas, a rota ficaria a milhares de km.
    assert with_shape["distance_to_route_m"] < 1


def test_sl27_formato_do_id_e_paradas():
    """SL-27 | section_locator | CP | U. Sentido 0 → 875A-10.0, sentido 1 → 875A-10.1; start/end_stop com cp e np."""
    going = locate(direction=0)
    back = locate(direction=1)

    assert going["bus_line_id"] == "875A-10.0"
    assert back["bus_line_id"] == "875A-10.1"
    assert going["start_stop"] == {"stop_code": 100, "name": "PARADA 0"}
    assert going["end_stop"] == {"stop_code": 101, "name": "PARADA 1"}


def test_sl28_limite_de_max_distance_m():
    """SL-28 | section_locator | CP | U. max_distance_m = X, X + 0,1 e X - 0,1: on_route True, True, False."""
    lat = LAT + north(120)
    x = locate(lat=lat)["distance_to_route_m"]  # já arredondado a 0,1 m

    assert locate(lat=lat, max_distance_m=x)["on_route"] is True
    assert locate(lat=lat, max_distance_m=x + 0.1)["on_route"] is True
    assert locate(lat=lat, max_distance_m=x - 0.1)["on_route"] is False


# --- Rota GET /maps/locate_section (I) --------------------------------------

@pytest.fixture
def api():
    app.dependency_overrides[get_sptrans_client] = lambda: FakeSPTrans()
    app.dependency_overrides[get_gtfs] = lambda: FakeGTFS()
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


VALID = {"bus_line_code": "875A-10", "direction": 0, "latitude": LAT, "longitude": -46.655}


@pytest.mark.parametrize("change, status", [
    ({"direction": -1}, 422),
    ({"direction": 0}, 200),
    ({"direction": 1}, 200),
    ({"direction": 2}, 422),
    ({"latitude": 90}, 200),
    ({"latitude": 90.1}, 422),
    ({"longitude": 180}, 200),
    ({"longitude": 180.1}, 422),
    ({"max_distance_m": 0}, 422),
    ({"max_distance_m": 0.1}, 200),
    ({"bus_line_code": ""}, 422),
])
def test_sl29_limites_dos_parametros(api, change, status):
    """SL-29 | section_locator | CP | I. Limites dos Query de GET /maps/locate_section."""
    response = api.get("/maps/locate_section", params={**VALID, **change})
    assert response.status_code == status


@pytest.mark.parametrize("meters, on_route", [(150, True), (250, False)])
def test_sl30_max_distance_m_padrao(api, meters, on_route):
    """SL-30 | section_locator | CB | I. Sem max_distance_m (padrão 200 m): 150 m dentro, 250 m fora."""
    params = {**VALID, "latitude": LAT + north(meters)}

    response = api.get("/maps/locate_section", params=params)

    assert response.status_code == 200
    assert response.json()["on_route"] is on_route


# --- 3.5 Fluxo de dados: positions em project_stops -------------------------

def test_sl31_pares_de_positions():
    """SL-31 | section_locator | CB (fluxo) | U. Rota A→B: [], [B, A, A], [B, A, B]; pares de positions."""
    route = Route([A, B])

    assert route.project_stops([]) == []
    assert route.project_stops([B, A, A]) == [pytest.approx(AB)] * 3
    assert route.project_stops([B, A, B]) == [pytest.approx(AB)] * 3
