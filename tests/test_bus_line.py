"""Testes de app/services/bus_line.py (casos BL-01 a BL-08).

Casos em plano-de-testes/casos-demais-modulos.md. Docstring de cada teste:
ID | módulo | técnica | nível.
"""

import pytest
from fastapi import HTTPException

from app.models.bus_line import BusLine
from app.services.bus_line import get_or_create_bus_line, parse_bus_line_id


def test_bl01_ids_validos():
    """BL-01 | bus_line | CP | U. Sufixos .1 e .2: P1, P2, P3 = F."""
    assert parse_bus_line_id("875A-10.1") == ("875A-10", 1)
    assert parse_bus_line_id("875A-10.2") == ("875A-10", 2)


def test_bl02_id_sem_ponto():
    """BL-02 | bus_line | CB | U. "9999" sem ponto: P1-V, 422."""
    with pytest.raises(HTTPException) as error:
        parse_bus_line_id("9999")
    assert error.value.status_code == 422


def test_bl03_id_sem_codigo():
    """BL-03 | bus_line | CB | U. ".1" sem código: P2-V, 422."""
    with pytest.raises(HTTPException) as error:
        parse_bus_line_id(".1")
    assert error.value.status_code == 422


@pytest.mark.parametrize("bus_line_id", ["875A-10.0", "875A-10.3", "875A-10.", "875A-10.01"])
def test_bl04_sufixo_invalido(bus_line_id):
    """BL-04 | bus_line | CP | U. Sufixo 0, 3, vazio e 01: P3-V; limites logo abaixo de 1 e logo acima de 2."""
    with pytest.raises(HTTPException) as error:
        parse_bus_line_id(bus_line_id)
    assert error.value.status_code == 422


def test_bl05_cria_linha_nova(db_session):
    """BL-05 | bus_line | CB | I. Linha inexistente: G1-V; sem terminais, G2-F e G3-F."""
    line = get_or_create_bus_line(db_session, "875A-10.2")

    assert (line.id, line.bus_line_code, line.direction) == ("875A-10.2", "875A-10", 2)
    assert (line.origin, line.destination) == (None, None)
    assert db_session.get(BusLine, "875A-10.2") is line


def test_bl06_preenche_terminais_desconhecidos(db_session):
    """BL-06 | bus_line | CB | I. Linha existente sem terminais: G1-F, G2-V, G3-V."""
    get_or_create_bus_line(db_session, "875A-10.1")

    line = get_or_create_bus_line(db_session, "875A-10.1", origin="PERDIZES", destination="AEROPORTO")

    assert (line.origin, line.destination) == ("PERDIZES", "AEROPORTO")
    assert db_session.query(BusLine).count() == 1


def test_bl07_nao_troca_terminais_conhecidos(db_session):
    """BL-07 | bus_line | CB | I. Terminais já conhecidos: G2-F e G3-F pela 2ª condição."""
    get_or_create_bus_line(db_session, "875A-10.1", origin="PERDIZES", destination="AEROPORTO")

    line = get_or_create_bus_line(db_session, "875A-10.1", origin="X", destination="Y")

    assert (line.origin, line.destination) == ("PERDIZES", "AEROPORTO")


def test_bl08_id_com_espacos(db_session):
    """BL-08 | bus_line | CP | I. " 875A-10.2 ": partição com espaços, id normalizado."""
    assert get_or_create_bus_line(db_session, " 875A-10.2 ").id == "875A-10.2"
