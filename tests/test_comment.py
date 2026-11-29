"""Testes de app/services/comment.py e das rotas /comments (casos CM-01 a CM-29).

SQLite em memória (fixture db_session) e TestClient. Docstring:
ID | módulo | técnica | nível.
"""

from datetime import date, datetime, time, timedelta

import pytest
from fastapi import HTTPException

from app.models.bus_line import BusLine
from app.models.comment import Comment
from app.models.rating import GMT_MINUS_3
from app.models.reaction import CommentReaction
from app.models.tag import DEFAULT_TAGS, Tag
from app.services import comment as cs


LINE = "875A-10.0"
OTHER = "8000-10.1"
DEVICE = "11111111-1111-1111-1111-111111111111"
OTHER_DEVICE = "22222222-2222-2222-2222-222222222222"


@pytest.fixture
def tags(db_session):
    db_session.add_all(Tag(code=code, label=label) for code, label in DEFAULT_TAGS)
    db_session.commit()


@pytest.fixture
def lines(db_session, tags):
    db_session.add_all([
        BusLine(id=LINE, bus_line_code="875A-10"),
        BusLine(id=OTHER, bus_line_code="8000-10"),
    ])
    db_session.commit()


def status_of(function, *args, **kwargs):
    with pytest.raises(HTTPException) as error:
        function(*args, **kwargs)
    return error.value.status_code


def comment(db_session, **fields):
    values = dict(body="texto", bus_line_id=LINE)
    values.update(fields)
    tag_codes = values.pop("tag_codes", [])
    item = Comment(**values, tags=cs.find_tags(db_session, tag_codes))
    db_session.add(item)
    db_session.commit()
    return item


# --- Tags e trecho -----------------------------------------------------------

def test_cm01_lista_tags_por_rotulo(db_session, tags):
    """CM-01 | comment | CB | I. list_tags em ordem alfabética do rótulo."""
    labels = [tag.label for tag in cs.list_tags(db_session)]
    assert labels == sorted(labels) and len(labels) == len(DEFAULT_TAGS)


def test_cm02_sem_tags(db_session, tags):
    """CM-02 | comment | CB + CP | I. [] e ["  "]: T1-F, T2-V, devolve []."""
    assert cs.find_tags(db_session, []) == []
    assert cs.find_tags(db_session, ["  "]) == []


def test_cm03_tags_repetidas_e_com_espacos(db_session, tags):
    """CM-03 | comment | CP | I. [" lotado ", "lotado", "atraso"]: 2 tags (T3-F)."""
    assert sorted(t.code for t in cs.find_tags(db_session, [" lotado ", "lotado", "atraso"])) == ["atraso", "lotado"]


def test_cm04_tag_desconhecida(db_session, tags):
    """CM-04 | comment | CB | I. Tag inexistente: T3-V, 422 com o nome dela."""
    with pytest.raises(HTTPException) as error:
        cs.find_tags(db_session, ["lotado", "nao_existe"])
    assert error.value.status_code == 422
    assert "nao_existe" in error.value.detail


def test_cm05_sem_trecho():
    """CM-05 | comment | CB | U. check_section(None, None): K1-V, aceita."""
    assert cs.check_section(None, None) is None


@pytest.mark.parametrize("start, end", [(1, None), (None, 2)])
def test_cm06_trecho_pela_metade(start, end):
    """CM-06 | comment | CB | U. Só um dos lados: K2-V pelas duas condições, 422."""
    assert status_of(cs.check_section, start, end) == 422


@pytest.mark.parametrize("start, end, ok", [
    (0, 1, True), (-1, 1, False), (2, 2, False), (2, 1, False), (2, 3, True),
])
def test_cm07_limites_do_trecho(start, end, ok):
    """CM-07 | comment | CP | U. Início 0 entra e -1 sai; fim igual ou menor que o início sai (K3)."""
    if ok:
        assert cs.check_section(start, end) is None
    else:
        assert status_of(cs.check_section, start, end) == 422


# --- add_comment -------------------------------------------------------------

def test_cm08_comentario_minimo(db_session, tags):
    """CM-08 | comment | CB | I. Só corpo e linha: padrões e linha criada sob demanda."""
    item = cs.add_comment(db_session, "Ônibus lotado", "875A-10.1")

    assert item.id is not None
    assert (item.body, item.bus_line_id) == ("Ônibus lotado", "875A-10.1")
    assert (item.interactions_positive, item.interactions_negative) == (0, 0)
    assert (item.section_start, item.section_end, item.observed_date, item.observed_time) == (None,) * 4
    assert item.tags == [] and item.created_at is not None
    assert db_session.get(BusLine, "875A-10.1") is not None


def test_cm09_comentario_completo(db_session, tags):
    """CM-09 | comment | CB | I. Com trecho, data, hora e tags: tudo gravado."""
    item = cs.add_comment(db_session, "Atrasou", LINE, section_start=1, section_end=3,
                          observed_date=date(2026, 11, 28), observed_time=time(8, 15),
                          tags=["atraso", "lotado"])

    db_session.expire_all()
    saved = db_session.get(Comment, item.id)
    assert (saved.section_start, saved.section_end) == (1, 3)
    assert (saved.observed_date, saved.observed_time) == (date(2026, 11, 28), time(8, 15))
    assert [t.code for t in saved.tags] == ["atraso", "lotado"]


def test_cm10_id_de_linha_mal_formado(db_session, tags):
    """CM-10 | comment | CP | I. bus_line_id "9999": 422 (vem de parse_bus_line_id)."""
    assert status_of(cs.add_comment, db_session, "x", "9999") == 422


def test_cm11_tag_desconhecida_nao_grava(db_session, tags):
    """CM-11 | comment | CB | I. Tag inexistente: 422 e nenhum comentário gravado."""
    assert status_of(cs.add_comment, db_session, "x", LINE, tags=["nao_existe"]) == 422
    db_session.rollback()
    assert db_session.query(Comment).count() == 0


# --- fetch_comments ------------------------------------------------------------

FILTERS = {
    "C1": {"bus_line_id": LINE},
    "C2": {"section_start": 1},
    "C3": {"section_end": 2},
    "C5": {"tags": ["lotado"]},
}

# Ci: o comentário que cai só no filtro i.
FAILS_ON = {"K1": "C1", "K2": "C2", "K3": "C3", "K5": "C5"}

COMBINATIONS = {
    "a": [], "b": ["C1"], "c": ["C2"], "d": ["C3"], "e": ["C5"],
    "f": ["C1", "C2"], "g": ["C1", "C3"], "h": ["C1", "C5"],
    "i": ["C2", "C3"], "j": ["C2", "C5"], "k": ["C3", "C5"],
}


@pytest.fixture
def filter_data(db_session, lines):
    """K0 passa em todos os filtros; Ki muda um campo só."""
    base = datetime(2026, 11, 28, 8, 0, tzinfo=GMT_MINUS_3)
    specs = {
        "K0": dict(),
        "K1": dict(bus_line_id=OTHER),
        "K2": dict(section_start=0, section_end=2),
        "K3": dict(section_start=1, section_end=3),
        "K5": dict(tag_codes=["atraso"]),
    }
    names = {}
    # Mais novo primeiro em "newest"; ordem inversa em "helpful".
    for minutes, (name, fields) in enumerate(specs.items()):
        values = dict(section_start=1, section_end=2, tag_codes=["lotado"],
                      created_at=base - timedelta(minutes=minutes),
                      interactions_positive=minutes)
        values.update(fields)
        names[comment(db_session, **values).id] = name
    return names


@pytest.mark.parametrize("sort", ["newest", "helpful"])
@pytest.mark.parametrize("combination", sorted(COMBINATIONS))
def test_cm12_pares_de_query_entre_filtros(db_session, filter_data, combination, sort):
    """CM-12 | comment | CB (fluxo) | I. Pares d-u de query entre filtros ativos e até a ordenação (tabela 3.4)."""
    arguments = {}
    for node in COMBINATIONS[combination]:
        arguments.update(FILTERS[node])

    result = [filter_data[c.id] for c in cs.fetch_comments(db_session, sort=sort, **arguments)]

    active = set(COMBINATIONS[combination])
    expected = ["K0"] + [k for k, node in FAILS_ON.items() if node not in active]
    if sort == "helpful":
        expected.reverse()
    assert result == expected


def test_cm13_ordem_util_desempata_por_data(db_session, lines):
    """CM-13 | comment | CB | I. sort="helpful": saldo positivo-negativo, depois mais novo (C6-V); "newest" só data (C6-F)."""
    base = datetime(2026, 11, 28, 8, 0, tzinfo=GMT_MINUS_3)
    old = comment(db_session, created_at=base - timedelta(hours=1), interactions_positive=3, interactions_negative=1)
    new = comment(db_session, created_at=base, interactions_positive=2)
    newest = comment(db_session, created_at=base + timedelta(hours=1), interactions_negative=1)

    assert [c.id for c in cs.fetch_comments(db_session, sort="helpful")] == [new.id, old.id, newest.id]
    assert [c.id for c in cs.fetch_comments(db_session, sort="newest")] == [newest.id, new.id, old.id]


def test_cm14_paginacao(db_session, lines):
    """CM-14 | comment | CP | I. 5 comentários, limit 2: páginas 1, 3 e 4 (além do fim)."""
    base = datetime(2026, 11, 28, 8, 0, tzinfo=GMT_MINUS_3)
    ids = [comment(db_session, created_at=base + timedelta(minutes=i)).id for i in range(5)]

    page = lambda n: [c.id for c in cs.fetch_comments(db_session, page=n, limit=2)]
    assert page(1) == [ids[4], ids[3]]
    assert page(3) == [ids[0]]
    assert page(4) == []


def test_cm15_tags_em_branco_nao_filtram(db_session, lines):
    """CM-15 | comment | CB + CP | I. tags=["  "]: C4-F, C5-F, sem filtro."""
    comment(db_session)
    assert len(cs.fetch_comments(db_session, tags=["  "])) == 1


def test_cm16_minha_reacao(db_session, lines):
    """CM-16 | comment | CB | I. fill_my_reaction: sem client_id (M1-V), lista vazia (M1-V), com reação e sem."""
    first, second = comment(db_session), comment(db_session)
    db_session.add(CommentReaction(comment_id=first.id, client_id=DEVICE, value=1))
    db_session.commit()

    cs.fill_my_reaction(db_session, [first, second], None)
    assert (first.my_reaction, second.my_reaction) == (None, None)
    cs.fill_my_reaction(db_session, [], DEVICE)

    fetched = {c.id: c.my_reaction for c in cs.fetch_comments(db_session, client_id=DEVICE)}
    assert fetched == {first.id: "positive", second.id: None}


# --- interact_with_comment ---------------------------------------------------

def interact(db_session, comment_id, kind, device=DEVICE):
    item = cs.interact_with_comment(db_session, comment_id, kind, device)
    return item.interactions_positive, item.interactions_negative, item.my_reaction


def test_cm17_primeira_reacao(db_session, lines):
    """CM-17 | comment | CB | I. Primeira reação positiva do aparelho: cria a reação (I4-F, I6-V)."""
    item = comment(db_session)
    assert interact(db_session, item.id, "positive") == (1, 0, "positive")


def test_cm18_mesma_reacao_duas_vezes(db_session, lines):
    """CM-18 | comment | CB | I. A mesma reação de novo: atualiza (I6-F) e conta uma vez só."""
    item = comment(db_session)
    interact(db_session, item.id, "positive")
    assert interact(db_session, item.id, "positive") == (1, 0, "positive")


def test_cm19_troca_a_reacao(db_session, lines):
    """CM-19 | comment | CB | I. Positiva e depois negativa: troca o valor."""
    item = comment(db_session)
    interact(db_session, item.id, "positive")
    assert interact(db_session, item.id, "negative") == (0, 1, "negative")


def test_cm20_remover(db_session, lines):
    """CM-20 | comment | CB | I. remove com reação (I5-V) e sem reação (I5-F)."""
    item = comment(db_session)
    interact(db_session, item.id, "negative")
    assert interact(db_session, item.id, "remove") == (0, 0, None)
    assert interact(db_session, item.id, "remove") == (0, 0, None)
    assert db_session.query(CommentReaction).count() == 0


def test_cm21_dois_aparelhos(db_session, lines):
    """CM-21 | comment | CB | I. Dois aparelhos: cada um conta uma vez; my_reaction é do aparelho que pediu."""
    item = comment(db_session)
    interact(db_session, item.id, "positive")
    assert interact(db_session, item.id, "negative", OTHER_DEVICE) == (1, 1, "negative")


def test_cm22_comentario_inexistente(db_session, lines):
    """CM-22 | comment | CB | I. Comentário que não existe: I1-V, 404."""
    assert status_of(cs.interact_with_comment, db_session, 9999, "positive", DEVICE) == 404


def test_cm23_tipo_invalido(db_session, lines):
    """CM-23 | comment | CB | I. Chamada direta com "neutral": I2-V, 400 (a rota já barra antes, ver CM-25)."""
    item = comment(db_session)
    assert status_of(cs.interact_with_comment, db_session, item.id, "neutral", DEVICE) == 400


def test_cm24_aparelho_em_branco(db_session, lines):
    """CM-24 | comment | CB + CP | I. X-Client-Id só com espaços: I3-V, 422."""
    item = comment(db_session)
    assert status_of(cs.interact_with_comment, db_session, item.id, "positive", "   ") == 422


# --- Rotas (integração) ------------------------------------------------------

@pytest.mark.parametrize("headers, kind, status", [
    ({}, "positive", 422),
    ({"X-Client-Id": DEVICE}, "neutral", 422),
    ({"X-Client-Id": DEVICE}, "positive", 200),
    ({"X-Client-Id": DEVICE}, "remove", 200),
])
def test_cm25_rota_interact(client, db_session, lines, headers, kind, status):
    """CM-25 | comment | CP | I. POST /comments/interact: header ausente e tipo fora do padrão dão 422."""
    item = comment(db_session)
    response = client.post("/comments/interact", params={"comment_id": item.id, "interaction_type": kind},
                           headers=headers)
    assert response.status_code == status


@pytest.mark.parametrize("params, status", [
    ({"page": 0}, 422), ({"page": 1}, 200),
    ({"limit": 0}, 422), ({"limit": 1}, 200), ({"limit": 100}, 200), ({"limit": 101}, 422),
    ({"sort": "helpful"}, 200), ({"sort": "x"}, 422),
])
def test_cm26_limites_de_fetch(client, lines, params, status):
    """CM-26 | comment | CP | I. GET /comments/fetch: page ≥ 1, limit 1..100, sort newest|helpful."""
    assert client.get("/comments/fetch", params=params).status_code == status


def test_cm27_rota_add(client, lines):
    """CM-27 | comment | CP | I. POST /comments/add: sem bus_line_id 422; com tags devolve os códigos (tag_codes)."""
    assert client.post("/comments/add", params={"body": "x"}).status_code == 422

    response = client.post("/comments/add", params={
        "body": "Lotado", "bus_line_id": LINE, "section_start": 1, "section_end": 2,
        "observed_date": "2026-11-28", "observed_time": "08:15:00", "tags": ["lotado", "atraso"],
    })

    assert response.status_code == 200
    data = response.json()
    assert data["tags"] == ["atraso", "lotado"]
    assert (data["section_start"], data["section_end"]) == (1, 2)
    assert data["my_reaction"] is None


def test_cm28_rota_tags(client, tags):
    """CM-28 | comment | CB | I. GET /comments/tags: todas as tags, com code e label."""
    data = client.get("/comments/tags").json()
    assert {item["code"] for item in data} == {code for code, _ in DEFAULT_TAGS}


def test_cm29_rota_fetch_com_aparelho(client, db_session, lines):
    """CM-29 | comment | CB | I. GET /comments/fetch com X-Client-Id e filtro de linha: my_reaction preenchido."""
    item = comment(db_session)
    comment(db_session, bus_line_id=OTHER)
    client.post("/comments/interact", params={"comment_id": item.id, "interaction_type": "positive"},
                headers={"X-Client-Id": DEVICE})

    data = client.get("/comments/fetch", params={"bus_line_id": LINE}, headers={"X-Client-Id": DEVICE}).json()

    assert [(c["id"], c["my_reaction"], c["interactions_positive"]) for c in data] == [(item.id, "positive", 1)]
