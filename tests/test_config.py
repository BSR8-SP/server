"""Testes de cors_origins em app/config.py (casos CF-01 a CF-04).

Casos em plano-de-testes/casos-demais-modulos.md. Docstring de cada teste:
ID | módulo | técnica | nível.
"""

from app.config import DEFAULT_CORS_ORIGINS, cors_origins


def test_cf01_sem_variavel(monkeypatch):
    """CF-01 | config | CB | U. value None e CORS_ORIGINS ausente: C1-V, lista vazia, padrão do Vite."""
    monkeypatch.delenv("CORS_ORIGINS", raising=False)
    assert cors_origins() == list(DEFAULT_CORS_ORIGINS)


def test_cf02_variavel_de_ambiente(monkeypatch):
    """CF-02 | config | CB | U. value None e CORS_ORIGINS com uma origem: C1-V, C2-V."""
    monkeypatch.setenv("CORS_ORIGINS", "https://bus-rate.vercel.app")
    assert cors_origins() == ["https://bus-rate.vercel.app"]


def test_cf03_lista_com_espacos_e_barra():
    """CF-03 | config | CP | U. Duas origens com espaços, barra final e item vazio: C1-F, C2-V e C2-F."""
    value = " https://bus-rate.vercel.app/ ,, https://www.bus-rate.com.br "
    assert cors_origins(value) == [
        "https://bus-rate.vercel.app",
        "https://www.bus-rate.com.br",
    ]


def test_cf04_so_virgulas_e_espacos():
    """CF-04 | config | CP | U. " , ": C2-F em todos, lista vazia, padrão do Vite."""
    assert cors_origins(" , ") == list(DEFAULT_CORS_ORIGINS)
