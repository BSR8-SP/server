"""Testes dos modelos (casos MD-01 a MD-04).

set_problem_codes (V(G) = 8) tem todos-os-usos; as restrições CHECK são
testadas em SQLite em memória. Docstring: ID | módulo | técnica | nível.
"""

from datetime import time

import pytest
from sqlalchemy.exc import IntegrityError

from app.models.bus_line import BusLine
from app.models.comment import Comment
from app.models.line_stop import LineStop
from app.models.rating import LateRating, OnTheRunRating
from app.models.reaction import CommentReaction


LINE = "875A-10.1"


def problems(rating):
    return [(p.category, p.code) for p in rating.problems]


def test_md01_problemas_sem_repetir_e_sem_vazios():
    """MD-01 | models.rating | CB (fluxo) | U. codes None; "" (1ª condição F); "  " (2ª F); repetidos e espaços."""
    rating = LateRating()

    rating.perceived_safety_questions_response = None
    assert rating.perceived_safety_questions_response == []

    rating.perceived_safety_questions_response = ["", "  ", " assalto ", "assalto", "iluminacao"]
    assert rating.perceived_safety_questions_response == ["assalto", "iluminacao"]


def test_md02_troca_uma_categoria_e_mantem_a_outra():
    """MD-02 | models.rating | CB (fluxo) | U. p261 V e F: a outra categoria fica, a mesma é trocada."""
    rating = LateRating()
    rating.infrastructure_questions_response = ["buraco"]
    rating.perceived_safety_questions_response = ["assalto"]

    rating.infrastructure_questions_response = ["calcada_ruim"]

    assert problems(rating) == [("safety", "assalto"), ("infrastructure", "calcada_ruim")]
    assert rating.infrastructure_questions_response == ["calcada_ruim"]


def late(**fields):
    values = dict(bus_line_id=LINE, section_start=0, section_end=1,
                  start_time=time(8), end_time=time(9))
    values.update(fields)
    return LateRating(**values)


@pytest.fixture
def line(db_session):
    db_session.add(BusLine(id=LINE, bus_line_code="875A-10"))
    db_session.commit()


def test_md03_problemas_gravados_em_ordem(db_session, line):
    """MD-03 | models.rating | CB | I. rating_problems volta em ordem (categoria, código)."""
    rating = late(infrastructure_questions_response=["ponto_sem_cobertura", "calcada_ruim"])
    db_session.add(rating)
    db_session.commit()
    db_session.expire_all()

    assert db_session.get(LateRating, rating.id).infrastructure_questions_response == [
        "calcada_ruim", "ponto_sem_cobertura",
    ]


VALID = {"comment_id": 1}


@pytest.mark.parametrize("make, ok", [
    (lambda: BusLine(id="875A-10.2", bus_line_code="875A-10"), True),
    (lambda: BusLine(id="875A-10.3", bus_line_code="875A-10", direction=2), False),
    (lambda: BusLine(id="875A-10.0", bus_line_code="875A-10", direction=0), False),
    (lambda: BusLine(id="875A-10.3", bus_line_code="875A-10", direction=3), False),
    (lambda: late(crowdedness=-1), True),
    (lambda: late(crowdedness=1), True),
    (lambda: late(crowdedness=5), True),
    (lambda: late(crowdedness=0), False),
    (lambda: late(crowdedness=6), False),
    (lambda: late(perceived_safety=0), False),
    (lambda: late(travel_time_minutes=0), True),
    (lambda: late(travel_time_minutes=-0.5), False),
    (lambda: late(section_start=1, section_end=1), False),
    (lambda: late(section_start=-1, section_end=1), False),
    (lambda: late(start_time=time(9), end_time=time(8)), False),
    (lambda: OnTheRunRating(bus_line_id=LINE, section_start=0, section_end=1, start_time=time(8),
                            end_time=time(8), latitude=-23.5, longitude=None), False),
    (lambda: OnTheRunRating(bus_line_id=LINE, section_start=0, section_end=1, start_time=time(8),
                            end_time=time(8), latitude=90.1, longitude=0), False),
    (lambda: OnTheRunRating(bus_line_id=LINE, section_start=0, section_end=1, start_time=time(8),
                            end_time=time(8), latitude=90, longitude=180), True),
    (lambda: OnTheRunRating(bus_line_id=LINE, section_start=0, section_end=1, start_time=time(8),
                            end_time=time(8), latitude=0, longitude=180.1), False),
    (lambda: Comment(body="x", bus_line_id=LINE, section_start=1, section_end=None), False),
    (lambda: Comment(body="x", bus_line_id=LINE, section_start=0, section_end=1), True),
    (lambda: Comment(body="x", bus_line_id=LINE, section_start=2, section_end=2), False),
    (lambda: Comment(body=None, bus_line_id=LINE), False),
    (lambda: Comment(body="x", bus_line_id="9999-10.1"), False),
    (lambda: LineStop(bus_line_id=LINE, stop_index=-1, stop_code="1", latitude=0, longitude=0), False),
    (lambda: LineStop(bus_line_id=LINE, stop_index=0, stop_code="1", latitude=0, longitude=0), True),
])
def test_md04_restricoes_do_banco(db_session, line, make, ok):
    """MD-04 | models | CP | I. CHECK, NOT NULL e FK no SQLite: limites e partições de cada coluna."""
    db_session.add(make())
    if ok:
        db_session.commit()
    else:
        with pytest.raises(IntegrityError):
            db_session.commit()


@pytest.mark.parametrize("value, ok", [(1, True), (-1, True), (0, False), (2, False)])
def test_md04_valor_da_reacao(db_session, line, value, ok):
    """MD-04 | models.reaction | CP | I. comment_reactions.value só 1 ou -1."""
    item = Comment(body="x", bus_line_id=LINE)
    db_session.add(item)
    db_session.commit()

    db_session.add(CommentReaction(comment_id=item.id, client_id="a", value=value))
    if ok:
        db_session.commit()
    else:
        with pytest.raises(IntegrityError):
            db_session.commit()
