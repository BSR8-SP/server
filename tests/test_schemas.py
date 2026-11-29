"""Testes dos schemas Pydantic (casos SC-01 a SC-07).

Caixa preta por valor limite e partição de equivalência, direto no schema
(unitário). Docstring: ID | módulo | técnica | nível.
"""

from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.schemas.comment import CommentOut
from app.schemas.rating import LateRatingCreate, OnTheRunRatingCreate


def late(**changes):
    values = dict(bus_line_id="875A-10.0", section_start=1, section_end=2,
                  start_time="08:00:00", end_time="08:30:00")
    values.update(changes)
    return LateRatingCreate(**values)


SCORES_OK = [-1, 1, 1.5, 3, 5]
SCORES_BAD = [-5, -1.01, -0.99, 0, 0.99, 5.01, 6, 10]
SCORE_FIELDS = ["crowdedness", "perceived_safety", "infrastructure", "traffic_quality"]


@pytest.mark.parametrize("field", SCORE_FIELDS)
@pytest.mark.parametrize("value", SCORES_OK)
def test_sc01_notas_validas_da_late(field, value):
    """SC-01 | schemas.rating | CP | U. Notas -1 (não respondida) e 1..5, com limites 1 e 5."""
    assert getattr(late(**{field: value}), field) == value


@pytest.mark.parametrize("field", SCORE_FIELDS)
@pytest.mark.parametrize("value", SCORES_BAD)
def test_sc01_notas_invalidas_da_late(field, value):
    """SC-01 | schemas.rating | CP | U. Fora das partições: perto de -1, 0, logo abaixo de 1, logo acima de 5."""
    with pytest.raises(ValidationError):
        late(**{field: value})


@pytest.mark.parametrize("value, ok", [(v, True) for v in SCORES_OK] + [(v, False) for v in SCORES_BAD])
def test_sc02_lotacao_on_the_run(value, ok):
    """SC-02 | schemas.rating | CP | U. Mesmas partições para crowdedness da on-the-run."""
    if ok:
        assert OnTheRunRatingCreate(bus_line_id="875A-10.0", crowdedness=value).crowdedness == value
    else:
        with pytest.raises(ValidationError):
            OnTheRunRatingCreate(bus_line_id="875A-10.0", crowdedness=value)


@pytest.mark.parametrize("value, ok", [
    (-1, True), (0, True), (0.5, True), (45, True),
    (-0.5, False), (-1.01, False), (-5, False),
])
def test_sc03_tempo_de_viagem(value, ok):
    """SC-03 | schemas.rating | CP | U. travel_time_minutes: -1 ou ≥ 0; limites -1, 0 e -0,5."""
    if ok:
        assert late(travel_time_minutes=value).travel_time_minutes == value
    else:
        with pytest.raises(ValidationError):
            late(travel_time_minutes=value)


@pytest.mark.parametrize("start, end, ok", [
    (0, 1, True), (1, 2, True), (2, 2, False), (3, 2, False), (-1, 1, False), (1, -1, False),
])
def test_sc04_trecho(start, end, ok):
    """SC-04 | schemas.rating | CB + CP | U. section_end > section_start ≥ 0; igual, menor e negativo saem."""
    if ok:
        late(section_start=start, section_end=end)
    else:
        with pytest.raises(ValidationError):
            late(section_start=start, section_end=end)


@pytest.mark.parametrize("start, end, ok", [
    ("08:00:00", "08:00:00", True), ("08:00:00", "08:00:01", True), ("08:00:01", "08:00:00", False),
])
def test_sc05_horario(start, end, ok):
    """SC-05 | schemas.rating | CB + CP | U. end_time ≥ start_time; igual entra, 1 s antes sai."""
    if ok:
        late(start_time=start, end_time=end)
    else:
        with pytest.raises(ValidationError):
            late(start_time=start, end_time=end)


def test_sc06_listas_de_problemas():
    """SC-06 | schemas.rating | CP | U. Listas omitidas viram []; item que não é texto é recusado."""
    rating = late()
    assert rating.infrastructure_questions_response == rating.perceived_safety_questions_response == []
    with pytest.raises(ValidationError):
        late(perceived_safety_questions_response=[{"a": 1}])


def test_sc07_codigos_das_tags():
    """SC-07 | schemas.comment | CB | U. CommentOut.tag_codes: texto fica (V) e objeto Tag vira o código (F)."""
    assert CommentOut.tag_codes(["lotado", SimpleNamespace(code="atraso")]) == ["lotado", "atraso"]
