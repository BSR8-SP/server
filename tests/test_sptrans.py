"""Testes de app/services/sptrans.py (casos SP-01 a SP-09).

A API Olho Vivo é simulada com httpx.MockTransport: nenhum teste usa rede
nem token real. Docstring: ID | módulo | técnica | nível.
"""

import asyncio

import httpx
import pytest

from app.services import sptrans as sptrans_module
from app.services.sptrans import SPTransClient, SPTransError, get_sptrans_client


LINES = [{"cl": 1273, "lc": False, "lt": "875A", "sl": 1, "tl": 10,
          "tp": "PERDIZES", "ts": "AEROPORTO"}]


class Api:
    """Olho Vivo falsa: guarda os caminhos pedidos."""

    def __init__(self, login=True, login_status=200, search_status=(200,)):
        self.calls = []
        self.login = login
        self.login_status = login_status
        self.search_status = list(search_status)

    def __call__(self, request):
        self.calls.append(request.url.path)
        if request.url.path == "/Login/Autenticar":
            return httpx.Response(self.login_status, json=self.login)
        status = self.search_status.pop(0) if len(self.search_status) > 1 else self.search_status[0]
        if status != 200:
            return httpx.Response(status)
        return httpx.Response(200, json={"path": request.url.path, "params": dict(request.url.params)})


def client_for(api, token="abc"):
    http = httpx.AsyncClient(base_url="https://sptrans.test", transport=httpx.MockTransport(api))
    return SPTransClient(token=token, http_client=http)


def run(coroutine):
    return asyncio.run(coroutine)


def test_sp01_construtor(monkeypatch):
    """SP-01 | sptrans | CB | U. Token None lê SPTRANS_TOKEN; token explícito vale; sem http_client cria um: I1 V/F, I2."""
    monkeypatch.setenv("SPTRANS_TOKEN", "do-ambiente")

    from_env = SPTransClient()
    explicit = SPTransClient(token="explicito")

    assert from_env.token == "do-ambiente"
    assert explicit.token == "explicito"
    assert str(from_env.http.base_url).startswith(sptrans_module.SPTRANS_BASE_URL)
    assert from_env.authenticated is False
    run(from_env.close())
    run(explicit.close())


def test_sp02_login_uma_vez_so():
    """SP-02 | sptrans | CB | U. 1ª chamada faz login (G1-V); 2ª não (G1-F). Regressão do defeito D2."""
    api = Api()
    client = client_for(api)

    run(client.search_lines("875A"))
    run(client.search_lines("875A"))

    assert api.calls == ["/Login/Autenticar", "/Linha/Buscar", "/Linha/Buscar"]


def test_sp03_401_refaz_login():
    """SP-03 | sptrans | CB | U. Resposta 401: novo login e nova tentativa (G2-V)."""
    api = Api(search_status=(401, 200))
    client = client_for(api)

    result = run(client.search_lines("875A"))

    assert result["path"] == "/Linha/Buscar"
    assert api.calls == ["/Login/Autenticar", "/Linha/Buscar", "/Login/Autenticar", "/Linha/Buscar"]


@pytest.mark.parametrize("token", ["", None])
def test_sp04_sem_token(monkeypatch, token):
    """SP-04 | sptrans | CB + CP | U. Token vazio e ausente: A1-V, erro sem chamar a API."""
    monkeypatch.delenv("SPTRANS_TOKEN", raising=False)
    api = Api()
    client = client_for(api, token=token)

    with pytest.raises(SPTransError, match="SPTRANS_TOKEN"):
        run(client.fetch_stops(1273))
    assert api.calls == []


@pytest.mark.parametrize("login, status", [(False, 200), (True, 500)])
def test_sp05_login_recusado(login, status):
    """SP-05 | sptrans | CB | U. Login responde false (A2, 2ª condição) ou 500 (A2, 1ª condição)."""
    client = client_for(Api(login=login, login_status=status))

    with pytest.raises(SPTransError, match="authentication failed"):
        run(client.search_lines("875A"))


def test_sp06_erro_http():
    """SP-06 | sptrans | CB | U. GET com 500: httpx.HTTPError vira SPTransError (G3)."""
    client = client_for(Api(search_status=(500,)))

    with pytest.raises(SPTransError, match="request failed"):
        run(client.fetch_stops(1273))


def test_sp07_caminhos_e_parametros():
    """SP-07 | sptrans | CP | U. search_lines manda termosBusca; fetch_stops manda codigoLinha."""
    client = client_for(Api())

    search = run(client.search_lines("875A"))
    stops = run(client.fetch_stops(1273))

    assert search == {"path": "/Linha/Buscar", "params": {"termosBusca": "875A"}}
    assert stops == {"path": "/Parada/BuscarParadasPorLinha", "params": {"codigoLinha": "1273"}}


def test_sp08_close_fecha_o_http():
    """SP-08 | sptrans | CB | U. close fecha o cliente httpx."""
    client = client_for(Api())
    run(client.close())
    assert client.http.is_closed


def test_sp09_cliente_unico():
    """SP-09 | sptrans | CB | U. get_sptrans_client devolve sempre o mesmo cliente."""
    assert get_sptrans_client() is get_sptrans_client() is sptrans_module.sptrans_client
