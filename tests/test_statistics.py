"""Testes de app/services/statistics.py (casos ST-01 a ST-56).

Os casos vêm do plano de testes (casos-statistics-section-locator.md).
Cada teste tem o ID do caso no nome e, na docstring, o ID, o módulo, a
técnica (CB = caixa branca, CP = caixa preta, CB (fluxo) = todos-os-usos)
e o nível (U = unitário, I = integração com SQLite em memória).

Nenhum teste usa token real da SPTrans: o mapa troca get_stop_positions
por uma função falsa.
"""

import asyncio
from collections import Counter
from datetime import date, time
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app import config
from app.models.bus_line import BusLine
from app.models.rating import LateRating, OnTheRunRating, Rating
from app.schemas.statistics import (
    BusLineStatisticsMapSpecification,
    BusLineStatisticsSpecification,
)
from app.services import statistics as st


LINE = "875A-10.1"
OTHER_LINE = "8000-10.2"

SATURDAY = date(2026, 11, 28)
SUNDAY = date(2026, 11, 29)
MONDAY = date(2026, 11, 30)


# --- Ajudantes ------------------------------------------------------------

@pytest.fixture
def lines(db_session):
    db_session.add_all([
        BusLine(id=LINE, bus_line_code="875A-10"),
        BusLine(id=OTHER_LINE, bus_line_code="8000-10"),
    ])
    db_session.commit()


def late(**fields):
    """LateRating com valores padrão válidos para o banco."""
    values = dict(
        bus_line_id=LINE,
        section_start=2,
        section_end=4,
        report_date=MONDAY,
        start_time=time(8, 0),
        end_time=time(9, 0),
        crowdedness=3,
        infrastructure=3,
        perceived_safety=3,
        traffic_quality=3,
        travel_time_minutes=10,
    )
    values.update(fields)
    return LateRating(**values)


def on_the_run(**fields):
    values = dict(
        bus_line_id=LINE,
        section_start=2,
        section_end=4,
        report_date=MONDAY,
        start_time=time(8, 0),
        end_time=time(9, 0),
        crowdedness=3,
        latitude=-23.55,
        longitude=-46.63,
    )
    values.update(fields)
    return OnTheRunRating(**values)


def save(db_session, **ratings):
    """Grava as avaliações e devolve {nome: id}."""
    db_session.add_all(ratings.values())
    db_session.commit()
    return {name: rating.id for name, rating in ratings.items()}


def filtered(db_session, **filters):
    """Nomes (ids) devolvidos por apply_rating_filters."""
    arguments = dict(
        bus_line_id=None,
        section_start=None,
        section_end=None,
        start_time=None,
        end_time=None,
        week_days=None,
    )
    arguments.update(filters)
    query = st.apply_rating_filters(db_session.query(Rating), **arguments)
    return {rating.id for rating in query.all()}


def scores(crowdedness, infrastructure, perceived_safety, traffic_quality,
           section_start=0, section_end=1, travel_time_minutes=-1):
    """Avaliação late só com atributos (para casos unitários com None)."""
    return SimpleNamespace(
        crowdedness=crowdedness,
        infrastructure=infrastructure,
        perceived_safety=perceived_safety,
        traffic_quality=traffic_quality,
        section_start=section_start,
        section_end=section_end,
        travel_time_minutes=travel_time_minutes,
    )


def trip(section_start, section_end, travel_time_minutes):
    return SimpleNamespace(
        section_start=section_start,
        section_end=section_end,
        travel_time_minutes=travel_time_minutes,
    )


# --- 1.2 apply_rating_filters (I) -------------------------------------------

def test_st01_sem_filtros_devolve_tudo(db_session, lines):
    """ST-01 | statistics | CB | I. Todos os filtros None: A1, A2, A4, A6, A7, A8 = F."""
    ids = save(db_session, a=late(), b=late(), c=on_the_run())
    assert filtered(db_session) == set(ids.values())


def test_st02_filtro_por_linha(db_session, lines):
    """ST-02 | statistics | CB | I. bus_line_id: A1-V."""
    ids = save(db_session, a=late(), b=late(bus_line_id=OTHER_LINE))
    assert filtered(db_session, bus_line_id=LINE) == {ids["a"]}


def test_st03_inicio_do_trecho_nao_estrito(db_session, lines):
    """ST-03 | statistics | CB + CP | I. section_start=2, strict=False: A2-V, A3-F; limite início = 2 entra."""
    ids = save(
        db_session,
        s1=late(section_start=1, section_end=5),
        s2=late(section_start=2, section_end=5),
        s3=late(section_start=3, section_end=5),
    )
    assert filtered(db_session, section_start=2) == {ids["s2"], ids["s3"]}


def test_st04_inicio_do_trecho_estrito(db_session, lines):
    """ST-04 | statistics | CB | I. section_start=2, strict=True: A3-V."""
    ids = save(
        db_session,
        s1=late(section_start=1, section_end=5),
        s2=late(section_start=2, section_end=5),
        s3=late(section_start=3, section_end=5),
    )
    assert filtered(db_session, section_start=2, strict=True) == {ids["s2"]}


def test_st05_fim_do_trecho_nao_estrito(db_session, lines):
    """ST-05 | statistics | CB + CP | I. section_end=4, strict=False: A4-V, A5-F; limite fim = 4 entra."""
    ids = save(
        db_session,
        e3=late(section_start=0, section_end=3),
        e4=late(section_start=0, section_end=4),
        e5=late(section_start=0, section_end=5),
    )
    assert filtered(db_session, section_end=4) == {ids["e3"], ids["e4"]}


def test_st06_fim_do_trecho_estrito(db_session, lines):
    """ST-06 | statistics | CB | I. section_end=4, strict=True: A5-V."""
    ids = save(
        db_session,
        e3=late(section_start=0, section_end=3),
        e4=late(section_start=0, section_end=4),
        e5=late(section_start=0, section_end=5),
    )
    assert filtered(db_session, section_end=4, strict=True) == {ids["e4"]}


def test_st07_horario_inicial_no_limite(db_session, lines):
    """ST-07 | statistics | CP | I. start_time=08:00: A6-V; 08:00 entra, 07:59 sai."""
    ids = save(
        db_session,
        t0759=late(start_time=time(7, 59), end_time=time(10, 0)),
        t0800=late(start_time=time(8, 0), end_time=time(10, 0)),
        t0801=late(start_time=time(8, 1), end_time=time(10, 0)),
    )
    assert filtered(db_session, start_time=time(8, 0)) == {ids["t0800"], ids["t0801"]}


def test_st08_horario_final_no_limite(db_session, lines):
    """ST-08 | statistics | CP | I. end_time=09:00: A7-V; 09:00 entra, 09:01 sai."""
    ids = save(
        db_session,
        t0859=late(start_time=time(8, 0), end_time=time(8, 59)),
        t0900=late(start_time=time(8, 0), end_time=time(9, 0)),
        t0901=late(start_time=time(8, 0), end_time=time(9, 1)),
    )
    assert filtered(db_session, end_time=time(9, 0)) == {ids["t0859"], ids["t0900"]}


def test_st09_lista_de_dias_vazia_nao_filtra(db_session, lines):
    """ST-09 | statistics | CP | I. week_days=[]: A8-F, partição lista vazia."""
    ids = save(db_session, sab=late(report_date=SATURDAY), seg=late(report_date=MONDAY))
    assert filtered(db_session, week_days=[]) == set(ids.values())


def test_st10_domingo_e_o_dia_6(db_session, lines):
    """ST-10 | statistics | CB + CP | I. week_days=[6]: A8-V; limite superior 6 = domingo."""
    ids = save(db_session, sab=late(report_date=SATURDAY), dom=late(report_date=SUNDAY))
    assert filtered(db_session, week_days=[6]) == {ids["dom"]}


def test_st11_segunda_e_o_dia_0(db_session, lines):
    """ST-11 | statistics | CP | I. week_days=[0]: limite inferior 0 = segunda."""
    ids = save(db_session, dom=late(report_date=SUNDAY), seg=late(report_date=MONDAY))
    assert filtered(db_session, week_days=[0]) == {ids["seg"]}


# --- 1.2 Organização e médias (U) -----------------------------------------

def test_st12_separa_por_tipo():
    """ST-12 | statistics | CB | U. split_ratings_by_type: S1-V/F, S2-V/F; Rating base não entra."""
    late_rating = late()
    run_rating = on_the_run()
    base_rating = Rating(bus_line_id=LINE, section_start=0, section_end=1)

    grouped = st.split_ratings_by_type([late_rating, run_rating, base_rating])

    assert grouped["late_ratings"] == [late_rating]
    assert grouped["on_the_run_ratings"] == [run_rating]


def test_st13_media_ignora_negativo_e_conta_zero():
    """ST-13 | statistics | CP | U. calculate_average([-1, 0, 1, 5]) = 2,0: C2-V/F; -1 sai, 0 entra."""
    assert st.calculate_average([-1, 0, 1, 5]) == pytest.approx(2.0)


def test_st14_media_nao_barra_acima_de_5():
    """ST-14 | statistics | CP | U. Partição acima do máximo: o serviço aceita 6 (quem barra é o schema)."""
    assert st.calculate_average([6]) == pytest.approx(6.0)
    assert st.calculate_average([5]) == pytest.approx(5.0)


def test_st15_media_sem_notas_validas_e_zero():
    """ST-15 | statistics | CB | U. [None, -1] e []: C1-F, C3-V; lista vazia."""
    assert st.calculate_average([None, -1]) == 0
    assert st.calculate_average([]) == 0


def test_st16_notas_validas_de_um_atributo():
    """ST-16 | statistics | CB | U. get_valid_scores: G1-V/F, G2-V/F."""
    ratings = [SimpleNamespace(crowdedness=value) for value in (-1, 0, 3, None)]
    assert st.get_valid_scores(ratings, "crowdedness") == [0, 3]


def test_st17_sem_late_so_lotacao(monkeypatch):
    """ST-17 | statistics | CB + CP | U. Nenhuma late e 1 on-the-run, mínimo 0: R0-V, R1-F; limite len = mínimo."""
    monkeypatch.setattr(config, "MIN_RATINGS_PER_STATISTIC", 0)

    averages = st.calculate_rating_averages([], [scores(4, -1, -1, -1)])

    assert averages == {
        "average_crowdedness": 4,
        "average_infrastructure": None,
        "average_perceived_safety": None,
        "average_traffic_quality": None,
    }


def test_st18_uma_late_preenche_todas_as_medias(monkeypatch):
    """ST-18 | statistics | CB | U. 1 late, mínimo 0: R1-V; limite len = mínimo + 1."""
    monkeypatch.setattr(config, "MIN_RATINGS_PER_STATISTIC", 0)

    averages = st.calculate_rating_averages([scores(3, 4, 5, 2)], [])

    assert averages == {
        "average_crowdedness": 3,
        "average_infrastructure": 4,
        "average_perceived_safety": 5,
        "average_traffic_quality": 2,
    }


def test_st19_minimo_de_avaliacoes_diferente_de_zero(monkeypatch):
    """ST-19 | statistics | CP | U. Mínimo = 2: com 2 lates as médias ficam None (lotação também); com 3 são preenchidas."""
    monkeypatch.setattr(config, "MIN_RATINGS_PER_STATISTIC", 2)

    two = st.calculate_rating_averages([scores(3, 4, 4, 4)] * 2, [])
    three = st.calculate_rating_averages([scores(3, 4, 4, 4)] * 3, [])

    assert (two["average_crowdedness"], two["average_infrastructure"],
            two["average_perceived_safety"], two["average_traffic_quality"]) == (None, None, None, None)
    assert three["average_crowdedness"] == 3
    assert (three["average_infrastructure"], three["average_perceived_safety"],
            three["average_traffic_quality"]) == (4, 4, 4)


def test_st20_nota_geral_so_com_lotacao(monkeypatch):
    """ST-20 | statistics | CB | U. late_rating_count=0: O1-F."""
    monkeypatch.setattr(config, "MIN_RATINGS_PER_STATISTIC", 0)
    averages = {
        "average_crowdedness": 4,
        "average_infrastructure": 0,
        "average_perceived_safety": 0,
        "average_traffic_quality": 0,
        "late_rating_count": 0,
    }
    assert st.calculate_overall_average(averages) == pytest.approx(4.0)


def test_st21_nota_geral_com_as_quatro_categorias(monkeypatch):
    """ST-21 | statistics | CB | U. late_rating_count=1, médias 4, 3, 3, 4: O1-V."""
    monkeypatch.setattr(config, "MIN_RATINGS_PER_STATISTIC", 0)
    averages = {
        "average_crowdedness": 4,
        "average_infrastructure": 3,
        "average_perceived_safety": 3,
        "average_traffic_quality": 4,
        "late_rating_count": 1,
    }
    assert st.calculate_overall_average(averages) == pytest.approx(3.5)


# --- 1.2 Notas individuais e variabilidade (U) ------------------------------

def test_st22_notas_individuais():
    """ST-22 | statistics | CB + CP | U. I1-V/F, I2-V/F, I3-V/F; crowdedness 0 entra."""
    lates = [scores(-1, -1, -1, -1), scores(2, 4, -1, -1)]
    runs = [
        SimpleNamespace(crowdedness=-1),
        SimpleNamespace(crowdedness=None),
        SimpleNamespace(crowdedness=0),
    ]
    assert st.calculate_individual_scores(lates, runs) == [pytest.approx(3.0), 0]


def test_st23_variabilidade_com_menos_de_dois_valores():
    """ST-23 | statistics | CB + CP | U. [] e [4]: V1-V; limites 0 e 1 elemento."""
    assert st.calculate_score_variability([]) == (0, [])
    assert st.calculate_score_variability([4]) == (0, [])


def test_st24_desvio_igual_ao_maximo_nao_marca(monkeypatch):
    """ST-24 | statistics | CP | U. [2, 2] e [1, 4]: V1-F (2 elementos), V2-F com desvio = 1,5."""
    monkeypatch.setattr(config, "MAX_SCORE_STD_DEV", 1.5)

    assert st.calculate_score_variability([2, 2]) == (0, [])
    std_score, info = st.calculate_score_variability([1, 4])
    assert std_score == pytest.approx(1.5)
    assert info == []


def test_st25_desvio_acima_do_maximo_marca(monkeypatch):
    """ST-25 | statistics | CB + CP | U. [1, 4.01]: V2-V logo acima do limite."""
    monkeypatch.setattr(config, "MAX_SCORE_STD_DEV", 1.5)

    std_score, info = st.calculate_score_variability([1, 4.01])

    assert std_score == pytest.approx(1.505)
    assert info == ["high_score_variability"]


# --- 1.2 Problemas (U) ------------------------------------------------------

def test_st26_contagem_de_problemas():
    """ST-26 | statistics | CB | U. collect_problem_counts: P1-V/F, P2-V/F."""
    ratings = [
        SimpleNamespace(
            perceived_safety_questions_response=["iluminacao", "assalto"],
            infrastructure_questions_response=None,
        ),
        SimpleNamespace(
            perceived_safety_questions_response=[],
            infrastructure_questions_response=["buraco"],
        ),
    ]

    safety, infrastructure = st.collect_problem_counts(ratings)

    assert safety == Counter({"iluminacao": 1, "assalto": 1})
    assert infrastructure == Counter({"buraco": 1})


def test_st27_problemas_sem_avaliacoes():
    """ST-27 | statistics | CB | U. total_ratings == 0: Q1-V."""
    assert st.get_problem_statistics(Counter(), 0, 5.0) == ([], [])


def test_st28_porcentagem_minima_no_limite():
    """ST-28 | statistics | CB + CP | U. Q1-F, Q2-V/F; 5,0% exato entra, 4,76% fica só em all."""
    main, everything = st.get_problem_statistics(Counter({"x": 1, "y": 2}), 20, 5.0)
    assert everything == [
        {"problem": "y", "percentage": 10.0},
        {"problem": "x", "percentage": 5.0},
    ]
    assert main == everything

    main, everything = st.get_problem_statistics(Counter({"z": 1}), 21, 5.0)
    assert everything == [{"problem": "z", "percentage": 4.76}]
    assert main == []


# --- 1.2 Tempo de viagem e resposta (U) -------------------------------------

def test_st29_tempo_sem_trecho_completo():
    """ST-29 | statistics | CB | U. section_start ou section_end None: T1-V pelas duas condições."""
    lates = [trip(2, 3, 10)]
    assert st.calculate_average_travel_time(lates, None, 3) is None
    assert st.calculate_average_travel_time(lates, 2, None) is None


def test_st30_tempo_so_do_trecho_exato():
    """ST-30 | statistics | CB | U. T1-F, cada condição de T2 falsa uma vez, T3-F."""
    lates = [
        trip(2, 3, 10),
        trip(2, 3, 20),
        trip(2, 4, 30),
        trip(1, 3, 40),
        trip(2, 3, -1),
    ]
    assert st.calculate_average_travel_time(lates, 2, 3) == pytest.approx(15.0)


def test_st31_tempo_sem_tempos_validos():
    """ST-31 | statistics | CB | U. Só tempo -1: T3-V."""
    assert st.calculate_average_travel_time([trip(2, 3, -1)], 2, 3) is None


def test_st32_resposta_arredonda_tempo():
    """ST-32 | statistics | CB | U. build_statistics_response com tempo None e 12,345: B1-V/F."""
    spec = BusLineStatisticsSpecification(
        bus_line_id=LINE,
        section_start=1,
        section_end=2,
        start_time=time(6, 0),
        end_time=time(23, 0),
    )
    averages = {
        "average_crowdedness": 1,
        "average_infrastructure": 2,
        "average_perceived_safety": 3,
        "average_traffic_quality": 4,
    }

    def build(travel_time):
        return st.build_statistics_response(
            spec=spec,
            averages=averages,
            hourly_averages=[],
            average_score=2.5,
            std_score=0.5,
            average_travel_time=travel_time,
            problem_statistics={},
            additional_info=[],
        )

    assert build(None)["average_travel_time_minutes"] is None
    assert build(12.345)["average_travel_time_minutes"] == 12.35


# --- 1.2 Pontos do mapa ------------------------------------------------------

STOPS = [(-23.55, -46.60 - i / 100) for i in range(5)]


def test_st33_pontos_do_mapa_por_parada():
    """ST-33 | statistics | CB | U. M1-V/F; M2–M4 com isinstance V/F e nota V/F; trecho de 1 parada."""
    late_a = late(section_start=1, section_end=2, crowdedness=-1,
                  infrastructure=3, perceived_safety=-1, traffic_quality=4)
    late_a.id = 1
    late_b = late(section_start=0, section_end=0, crowdedness=3,
                  infrastructure=-1, perceived_safety=2, traffic_quality=-1)
    late_b.id = 2
    run = on_the_run(section_start=3, section_end=4, crowdedness=2)
    run.id = 3

    points = st.build_rating_map_points([late_a, late_b, run], STOPS)

    assert len(points) == 5
    a1, a2, b, r1, r2 = points
    assert (a1["latitude"], a1["longitude"]) == STOPS[1]
    assert (a2["latitude"], a2["longitude"]) == STOPS[2]
    assert a1 == {"id": 1, "latitude": STOPS[1][0], "longitude": STOPS[1][1],
                  "crowdedness": None, "infrastructure": 3,
                  "perceived_safety": None, "traffic_quality": 4}
    assert b == {"id": 2, "latitude": STOPS[0][0], "longitude": STOPS[0][1],
                 "crowdedness": 3, "infrastructure": None,
                 "perceived_safety": 2, "traffic_quality": None}
    for point, stop in ((r1, STOPS[3]), (r2, STOPS[4])):
        assert point == {"id": 3, "latitude": stop[0], "longitude": stop[1],
                         "crowdedness": 2, "infrastructure": None,
                         "perceived_safety": None, "traffic_quality": None}


def test_st34_trecho_alem_das_paradas_e_lista_vazia():
    """ST-34 | statistics | CP | U. Trecho 3–9 com 5 paradas corta sem erro; stops=[] dá 0 pontos."""
    rating = late(section_start=3, section_end=9)
    rating.id = 1

    assert len(st.build_rating_map_points([rating], STOPS)) == 2
    assert st.build_rating_map_points([rating], []) == []


def test_st35_mapa_busca_paradas_uma_vez_por_linha(db_session, lines, monkeypatch):
    """ST-35 | statistics | CB | I. get_all_ratings_for_map: laços com 0 e com N iterações."""
    calls = []

    async def fake_stop_positions(db, bus_line_id, sptrans_client, gtfs):
        calls.append(bus_line_id)
        return STOPS

    monkeypatch.setattr(st, "get_stop_positions", fake_stop_positions)

    assert asyncio.run(st.get_all_ratings_for_map(db_session, None, None)) == []
    assert calls == []

    save(
        db_session,
        a=late(section_start=0, section_end=1),
        b=on_the_run(section_start=1, section_end=2),
        c=late(bus_line_id=OTHER_LINE, section_start=3, section_end=4),
    )

    points = asyncio.run(st.get_all_ratings_for_map(db_session, None, None))

    assert sorted(calls) == sorted([LINE, OTHER_LINE])
    assert len(points) == 6


# --- 1.2 Serviço completo e rota (I) ----------------------------------------

def st36_data(db_session):
    save(
        db_session,
        l1=late(section_start=1, section_end=2, crowdedness=4, infrastructure=3,
                perceived_safety=2, traffic_quality=5, travel_time_minutes=10,
                perceived_safety_questions_response=["iluminacao"],
                infrastructure_questions_response=["buraco"]),
        l2=late(section_start=1, section_end=2, crowdedness=2, infrastructure=-1,
                perceived_safety=4, traffic_quality=3, travel_time_minutes=20,
                perceived_safety_questions_response=["iluminacao", "assalto"]),
        r=on_the_run(section_start=1, section_end=2, crowdedness=5),
        other=late(bus_line_id=OTHER_LINE, section_start=1, section_end=2,
                   crowdedness=1, perceived_safety_questions_response=["outro"]),
    )


def hour_element(hour, count=0, crowdedness=None, infrastructure=None,
                 perceived_safety=None, traffic_quality=None):
    """Elemento esperado de hourly_averages."""
    return {
        "start_time": f"{hour:02d}:00",
        "end_time": f"{(hour + 1) % 24:02d}:00",
        "rating_count": count,
        "average_crowdedness": crowdedness,
        "average_infrastructure": infrastructure,
        "average_perceived_safety": perceived_safety,
        "average_traffic_quality": traffic_quality,
    }


ST36_SPEC = {
    "bus_line_id": LINE,
    "section_start": 1,
    "section_end": 2,
    "start_time": "06:00:00",
    "end_time": "23:00:00",
}

ST36_EXPECTED = {
    "bus_line_id": LINE,
    "average_score": 3.42,
    "average_crowdedness": 3.67,
    "average_infrastructure": 3.0,
    "average_perceived_safety": 3.0,
    "average_traffic_quality": 4.0,
    "std_score": 0.85,
    "hourly_averages": [
        # As 3 avaliações da linha são 08:00-09:00: intervalo [início, fim),
        # então contam só na hora 8.
        hour_element(hour, 3, 3.67, 3.0, 3.0, 4.0) if hour == 8 else hour_element(hour)
        for hour in range(24)
    ],
    "average_travel_time_minutes": 15.0,
    "main_safety_problems": [
        {"problem": "iluminacao", "percentage": 100.0},
        {"problem": "assalto", "percentage": 50.0},
    ],
    "all_safety_problems": [
        {"problem": "iluminacao", "percentage": 100.0},
        {"problem": "assalto", "percentage": 50.0},
    ],
    "main_infrastructure_problems": [{"problem": "buraco", "percentage": 50.0}],
    "all_infrastructure_problems": [{"problem": "buraco", "percentage": 50.0}],
    "additional_info": [],
}


def test_st36_servico_completo(db_session, lines):
    """ST-36 | statistics | CB | I. get_bus_line_statistics, caminho completo (sequência)."""
    st36_data(db_session)
    spec = BusLineStatisticsSpecification(**ST36_SPEC)

    assert st.get_bus_line_statistics(spec, db_session) == ST36_EXPECTED


def test_st37_rota_bus_line(client, db_session, lines):
    """ST-37 | statistics | CP | I. POST /statistics/bus-line com o corpo do ST-36."""
    st36_data(db_session)

    response = client.post("/statistics/bus-line", json=ST36_SPEC)

    assert response.status_code == 200
    assert response.json() == ST36_EXPECTED


def test_st38_rota_sem_section_start(client):
    """ST-38 | statistics | CP | I. Corpo sem section_start: 422."""
    body = {key: value for key, value in ST36_SPEC.items() if key != "section_start"}
    assert client.post("/statistics/bus-line", json=body).status_code == 422


# --- 3.1.1 Fluxo de dados: pares de query (ST-39) ---------------------------

ST39_FILTERS = {
    "A1": {"bus_line_id": LINE},
    "A2": {"section_start": 2},
    "A4": {"section_end": 4},
    "A6": {"start_time": time(8, 0)},
    "A7": {"end_time": time(9, 0)},
    "A8": {"week_days": [0]},
}

# Ri cai só no filtro indicado.
ST39_FAILS_ON = {"R1": "A1", "R2": "A2", "R3": "A4", "R4": "A6", "R5": "A7", "R6": "A8"}

ST39_COMBINATIONS = {
    "a": ["A1", "A2", "A4", "A6", "A7", "A8"],
    "b": ["A1", "A4", "A8"],
    "c": ["A1", "A6"],
    "d": ["A1", "A7"],
    "e": ["A1", "A8"],
    "f": ["A2", "A6", "A8"],
    "g": ["A2", "A7"],
    "h": ["A2", "A8"],
    "i": ["A4", "A7"],
}

ST39_EXPECTED = {
    "a": {"R0"},
    "b": {"R0", "R2", "R4", "R5"},
    "c": {"R0", "R2", "R3", "R5", "R6"},
    "d": {"R0", "R2", "R3", "R4", "R6"},
    "e": {"R0", "R2", "R3", "R4", "R5"},
    "f": {"R0", "R1", "R3", "R5"},
    "g": {"R0", "R1", "R3", "R4", "R6"},
    "h": {"R0", "R1", "R3", "R4", "R5"},
    "i": {"R0", "R1", "R2", "R4", "R6"},
}


@pytest.mark.parametrize("combination", sorted(ST39_COMBINATIONS))
def test_st39_pares_de_query_entre_filtros(db_session, lines, combination):
    """ST-39 | statistics | CB (fluxo) | I. Pares d-u de query entre filtros ativos (tabela 3.1.1)."""
    ids = save(
        db_session,
        R0=late(),
        R1=late(bus_line_id=OTHER_LINE),
        R2=late(section_start=1, section_end=4),
        R3=late(section_start=2, section_end=5),
        R4=late(start_time=time(7, 59)),
        R5=late(end_time=time(9, 1)),
        R6=late(report_date=SUNDAY),
    )
    names = {rating_id: name for name, rating_id in ids.items()}

    filters = {}
    for node in ST39_COMBINATIONS[combination]:
        filters.update(ST39_FILTERS[node])

    result = {names[rating_id] for rating_id in filtered(db_session, **filters)}

    # Conferência da própria tabela: R0 e todo Ri cujo filtro não está ativo.
    active = set(ST39_COMBINATIONS[combination])
    derived = {"R0"} | {r for r, node in ST39_FAILS_ON.items() if node not in active}
    assert derived == ST39_EXPECTED[combination]

    assert result == ST39_EXPECTED[combination]


# --- 3.2 e 3.3 Fluxo de dados (U) -------------------------------------------

def test_st40_pares_de_individual_scores():
    """ST-40 | statistics | CB (fluxo) | U. Pares d307→c331, d307→c329, d329→c329, d323→c331; score None na late."""
    assert st.calculate_individual_scores([], []) == []
    assert st.calculate_individual_scores(
        [], [SimpleNamespace(crowdedness=3), SimpleNamespace(crowdedness=4)]
    ) == [3, 4]
    assert st.calculate_individual_scores(
        [scores(1, 2, 3, None)], [SimpleNamespace(crowdedness=-1)]
    ) == [pytest.approx(2.0)]


def test_st41_tempo_com_laco_vazio_e_tempo_none():
    """ST-41 | statistics | CB (fluxo) | U. Laço vazio; p-uso travel_time is not None F."""
    assert st.calculate_average_travel_time([], 2, 3) is None
    assert st.calculate_average_travel_time([trip(2, 3, None)], 2, 3) is None


# --- Rota do mapa (I) ---------------------------------------------------------

def test_st42_rota_do_mapa(client, db_session, lines, monkeypatch):
    """ST-42 | statistics | CB | I. GET /statistics/map: um ponto por parada coberta, no formato RatingMapElement."""

    async def fake_stop_positions(db, bus_line_id, sptrans_client, gtfs):
        return STOPS

    monkeypatch.setattr(st, "get_stop_positions", fake_stop_positions)
    save(db_session, a=late(section_start=0, section_end=1, crowdedness=-1))

    response = client.get("/statistics/map")

    assert response.status_code == 200
    data = response.json()
    assert len(data) == 2
    assert data[0]["crowdedness"] is None
    assert (data[0]["latitude"], data[0]["longitude"]) == STOPS[0]


def test_st43_mapa_pula_linha_nao_encontrada(client, db_session, lines, monkeypatch):
    """ST-43 | statistics | CB | I. Linha sem rota (404) é pulada; as outras continuam no mapa."""

    async def fake_stop_positions(db, bus_line_id, sptrans_client, gtfs):
        if bus_line_id == OTHER_LINE:
            raise HTTPException(status_code=404, detail="Route not found")
        return STOPS

    monkeypatch.setattr(st, "get_stop_positions", fake_stop_positions)
    ids = save(
        db_session,
        bad=late(bus_line_id=OTHER_LINE, section_start=0, section_end=1),
        good=late(section_start=0, section_end=1),
    )

    response = client.get("/statistics/map")

    assert response.status_code == 200
    data = response.json()
    assert [point["id"] for point in data] == [ids["good"], ids["good"]]


# --- 1.2 Média opcional e médias por hora (U) --------------------------------

def test_st44_media_opcional():
    """ST-44 | statistics | CB + CP | U. calculate_optional_average: [] -> None; [0] -> 0,0; arredonda 2 casas."""
    assert st.calculate_optional_average([]) is None
    assert st.calculate_optional_average([0]) == 0.0
    assert st.calculate_optional_average([1, 2, 2]) == 1.67


def test_st45_medias_por_hora_sem_avaliacoes():
    """ST-45 | statistics | CB + CP | U. Lista vazia: 24 horas sem notas; a última termina em 00:00."""
    hourly = st.calculate_hourly_averages([])

    assert hourly == [hour_element(hour) for hour in range(24)]
    assert (hourly[0]["start_time"], hourly[0]["end_time"]) == ("00:00", "01:00")
    assert (hourly[23]["start_time"], hourly[23]["end_time"]) == ("23:00", "00:00")


def test_st46_medias_por_hora_avaliacao_dentro_de_uma_hora():
    """ST-46 | statistics | CB | U. Late 10:15-10:45 e on-the-run 14:30-14:30 (início = fim): H2-V na 1ª volta, H5-V/F."""
    ratings = [
        late(start_time=time(10, 15), end_time=time(10, 45), crowdedness=5,
             infrastructure=3, perceived_safety=4, traffic_quality=2),
        on_the_run(start_time=time(14, 30), end_time=time(14, 30), crowdedness=4),
    ]

    hourly = st.calculate_hourly_averages(ratings)

    assert hourly[10] == hour_element(10, 1, 5.0, 3.0, 4.0, 2.0)
    # A on-the-run só tem lotação.
    assert hourly[14] == hour_element(14, 1, 4.0)
    assert sum(element["rating_count"] for element in hourly) == 2


def test_st47_medias_por_hora_fim_na_hora_cheia():
    """ST-47 | statistics | CB + CP | U. Intervalo [início, fim): 08:00-09:00 fica só na 8 (H2-V); 08:00-10:00 cobre 8 e 9; 08:30-09:01 cobre 8 e 9 (H2-F pelo minuto); 23:00-23:59:59 fica na 23."""
    ratings = [
        late(start_time=time(8, 0), end_time=time(9, 0), crowdedness=1),
        late(start_time=time(8, 0), end_time=time(10, 0), crowdedness=3),
        late(start_time=time(8, 30), end_time=time(9, 1), crowdedness=2),
        late(start_time=time(23, 0), end_time=time(23, 59, 59), crowdedness=5),
    ]

    hourly = st.calculate_hourly_averages(ratings)

    assert hourly[8] == hour_element(8, 3, 2.0, 3.0, 3.0, 3.0)
    assert hourly[9] == hour_element(9, 2, 2.5, 3.0, 3.0, 3.0)
    # 08:00-10:00 termina às 10:00 em ponto: não conta na hora 10.
    assert hourly[10] == hour_element(10)
    assert hourly[11] == hour_element(11)
    assert hourly[23] == hour_element(23, 1, 5.0, 3.0, 3.0, 3.0)


def test_st48_medias_por_hora_ignora_notas_invalidas():
    """ST-48 | statistics | CB | U. -1 não entra na média da hora; lotação junta late e on-the-run."""
    ratings = [
        late(start_time=time(7, 10), end_time=time(7, 20), crowdedness=-1,
             infrastructure=1, perceived_safety=2, traffic_quality=-1),
        late(start_time=time(7, 10), end_time=time(7, 20), crowdedness=3,
             infrastructure=2, perceived_safety=2, traffic_quality=4),
        on_the_run(start_time=time(7, 30), end_time=time(7, 30), crowdedness=4),
        on_the_run(start_time=time(7, 40), end_time=time(7, 40), crowdedness=-1),
    ]

    hourly = st.calculate_hourly_averages(ratings)

    assert hourly[7] == hour_element(7, 4, 3.5, 1.5, 2.0, 4.0)


def test_st49_servico_medias_por_hora_ignoram_horario(db_session, lines):
    """ST-49 | statistics | CB | I. hourly_averages usa o dia inteiro, mas respeita trecho e dias da semana."""
    save(
        db_session,
        inside=late(section_start=1, section_end=2, start_time=time(8, 0),
                    end_time=time(8, 30), crowdedness=4),
        later=late(section_start=1, section_end=2, start_time=time(10, 15),
                   end_time=time(10, 45), crowdedness=2),
        sunday=late(section_start=1, section_end=2, report_date=SUNDAY,
                    start_time=time(10, 15), end_time=time(10, 45), crowdedness=1),
        other_section=late(section_start=4, section_end=5, start_time=time(10, 15),
                           end_time=time(10, 45), crowdedness=1),
    )
    spec = BusLineStatisticsSpecification(
        bus_line_id=LINE,
        section_start=1,
        section_end=2,
        start_time=time(7, 0),
        end_time=time(9, 0),
        week_days=[0],
    )

    data = st.get_bus_line_statistics(spec, db_session)

    assert data["average_crowdedness"] == 4.0
    assert data["hourly_averages"][8]["average_crowdedness"] == 4.0
    assert data["hourly_averages"][10]["rating_count"] == 1
    assert data["hourly_averages"][10]["average_crowdedness"] == 2.0


# --- 1.2 Mapa por trechos da linha (I) ---------------------------------------

MAP_SPEC = {
    "bus_line_id": LINE,
    "start_time": "07:00:00",
    "end_time": "09:00:00",
}


def section_element(section_start, crowdedness=None, perceived_safety=None,
                    infrastructure=None, traffic_quality=None):
    return {
        "section_start": section_start,
        "section_end": section_start + 1,
        "average_crowdedness": crowdedness,
        "average_perceived_safety": perceived_safety,
        "average_infrastructure": infrastructure,
        "average_traffic_quality": traffic_quality,
    }


def sectioned_map(db_session, **fields):
    spec = BusLineStatisticsMapSpecification(**{**MAP_SPEC, **fields})
    return spec, st.get_sectioned_map_statistics(spec, db_session)


def test_st50_mapa_por_trechos_sem_avaliacoes(db_session, lines):
    """ST-50 | statistics | CB | I. Nenhuma avaliação da linha: {spec, values: []} (M3-V)."""
    save(db_session, other=late(bus_line_id=OTHER_LINE))

    spec, data = sectioned_map(db_session)

    assert data == {"spec": spec, "values": []}


def test_st51_mapa_por_trechos_quebra_em_trechos_consecutivos(db_session, lines):
    """ST-51 | statistics | CB | I. Avaliação 1-3 vira trechos 1-2 e 2-3; buraco sem nota; on-the-run entra só na lotação."""
    save(
        db_session,
        a=late(section_start=1, section_end=3, crowdedness=4, infrastructure=2,
               perceived_safety=-1, traffic_quality=3),
        b=late(section_start=2, section_end=3, crowdedness=2, infrastructure=4,
               perceived_safety=5, traffic_quality=-1),
        r=on_the_run(section_start=2, section_end=3, crowdedness=5),
        c=late(section_start=5, section_end=6, crowdedness=1, infrastructure=1,
               perceived_safety=1, traffic_quality=1),
    )

    _, data = sectioned_map(db_session)

    assert data["values"] == [
        section_element(1, 4.0, None, 2.0, 3.0),
        # Lotação (4 + 2 + 5) / 3: a on-the-run entra; nas outras notas, não.
        section_element(2, 3.67, 5.0, 3.0, 3.0),
        section_element(3),
        section_element(4),
        section_element(5, 1.0, 1.0, 1.0, 1.0),
    ]


def test_st52_mapa_por_trechos_filtros(db_session, lines):
    """ST-52 | statistics | CP | I. Horário 07:00-09:00 nos limites, outra linha e dia da semana."""
    save(
        db_session,
        at_limits=late(section_start=0, section_end=1, start_time=time(7, 0),
                       end_time=time(9, 0), crowdedness=5),
        early=late(section_start=0, section_end=1, start_time=time(6, 59),
                   end_time=time(8, 0), crowdedness=1),
        late_end=late(section_start=0, section_end=1, start_time=time(8, 0),
                      end_time=time(9, 1), crowdedness=1),
        sunday=late(section_start=0, section_end=1, report_date=SUNDAY, crowdedness=1),
        other=late(bus_line_id=OTHER_LINE, section_start=0, section_end=1, crowdedness=1),
    )

    _, data = sectioned_map(db_session, week_days=[0])

    assert [item["average_crowdedness"] for item in data["values"]] == [5.0]


def test_st53_rota_mapa_por_trechos(client, db_session, lines):
    """ST-53 | statistics | CP | I. POST /statistics/bus-line-map: 200; sem start_time 422; GET 405."""
    save(db_session, a=late(section_start=0, section_end=1, crowdedness=4))

    response = client.post("/statistics/bus-line-map", json=MAP_SPEC)

    assert response.status_code == 200
    assert response.json() == {
        "spec": {**MAP_SPEC, "start_time": "07:00:00", "week_days": None},
        "values": [section_element(0, 4.0, 3.0, 3.0, 3.0)],
    }
    body = {key: value for key, value in MAP_SPEC.items() if key != "start_time"}
    assert client.post("/statistics/bus-line-map", json=body).status_code == 422
    assert client.get("/statistics/bus-line-map").status_code == 405


# --- 1.2 Médias sem avaliações suficientes (U e I) ---------------------------

def test_st54_medias_sem_avaliacoes(monkeypatch):
    """ST-54 | statistics | CB + CP | U. Nenhuma avaliação, mínimo 0: R0-F e R1-F, todas as médias None."""
    monkeypatch.setattr(config, "MIN_RATINGS_PER_STATISTIC", 0)

    assert st.calculate_rating_averages([], []) == {
        "average_crowdedness": None,
        "average_infrastructure": None,
        "average_perceived_safety": None,
        "average_traffic_quality": None,
    }


def test_st55_nota_geral_ignora_none(monkeypatch):
    """ST-55 | statistics | CB | U. calculate_overall_average: só None dá None (O3-V); None no meio é pulado (O2-V/F)."""
    monkeypatch.setattr(config, "MIN_RATINGS_PER_STATISTIC", 0)
    empty = {
        "average_crowdedness": None,
        "average_infrastructure": None,
        "average_perceived_safety": None,
        "average_traffic_quality": None,
        "late_rating_count": 0,
    }
    mixed = {
        "average_crowdedness": None,
        "average_infrastructure": 3,
        "average_perceived_safety": None,
        "average_traffic_quality": 4,
        "late_rating_count": 1,
    }

    assert st.calculate_overall_average(empty) is None
    assert st.calculate_overall_average(mixed) == pytest.approx(3.5)


def test_st56_rota_bus_line_sem_avaliacoes(client, db_session, lines):
    """ST-56 | statistics | CP | I. POST /statistics/bus-line sem avaliações: 200 com médias e nota geral null."""
    response = client.post("/statistics/bus-line", json=ST36_SPEC)

    assert response.status_code == 200
    data = response.json()
    assert (data["average_score"], data["average_crowdedness"],
            data["average_infrastructure"]) == (None, None, None)
    assert data["std_score"] == 0
    assert data["average_travel_time_minutes"] is None
    assert data["hourly_averages"] == [hour_element(hour) for hour in range(24)]
