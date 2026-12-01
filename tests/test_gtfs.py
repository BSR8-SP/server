"""Testes de app/services/gtfs.py (casos GT-01 a GT-19).

Arquivos GTFS sintéticos em pastas temporárias; o download usa
httpx.MockTransport (sem rede). Docstring: ID | módulo | técnica | nível.
"""

import io
import zipfile

import httpx
import pytest

from app.services import gtfs as gtfs_module
from app.services.gtfs import GTFS, get_gtfs


TRIPS = (
    "route_id,service_id,trip_id,trip_headsign,direction_id,shape_id\n"
    "875A-10,USD,875A-10-0,Aeroporto,0,100\n"
    "875A-10,USD,875A-10-1,Perdizes,1,200\n"
    "8000-10,USD,8000-10-0,Lapa,0,300\n"
)

# Fora de ordem de propósito: shape_pt_sequence define a ordem.
SHAPES = (
    "shape_id,shape_pt_lat,shape_pt_lon,shape_pt_sequence\n"
    "200,-23.50,-46.60,2\n"
    "100,-23.10,-46.10,1\n"
    "200,-23.40,-46.50,1\n"
    "200,-23.60,-46.70,3\n"
)

# 875A-10-0 passa pelas paradas 30, 10 e X20 (nessa ordem); 99 não existe em stops.txt.
STOP_TIMES = (
    "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n"
    "875A-10-0,08:02:00,08:02:00,10,2\n"
    "875A-10-0,08:00:00,08:00:00,30,1\n"
    "875A-10-0,08:04:00,08:04:00,X20,3\n"
    "875A-10-0,08:05:00,08:05:00,99,4\n"
    "875A-10-1,08:00:00,08:00:00,99,1\n"
)

STOPS = (
    "stop_id,stop_name,stop_desc,stop_lat,stop_lon\n"
    "10,PARADA DEZ,RUA A,-23.11,-46.11\n"
    "30,PARADA TRINTA,,-23.10,-46.10\n"
    "X20,PARADA X,RUA X,-23.12,-46.12\n"
)

ALL_FILES = {
    "trips.txt": TRIPS,
    "shapes.txt": SHAPES,
    "stop_times.txt": STOP_TIMES,
    "stops.txt": STOPS,
}


def write(folder, files):
    folder.mkdir(parents=True, exist_ok=True)
    for name, content in files.items():
        (folder / name).write_text(content)
    return GTFS(folder, url=None)


def make_zip(files, prefix=""):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zip_file:
        for name, content in files.items():
            zip_file.writestr(prefix + name, content)
    return buffer.getvalue()


def http_returning(response):
    requests = []

    def handler(request):
        requests.append(str(request.url))
        return response

    return httpx.Client(transport=httpx.MockTransport(handler)), requests


URL = "https://example.test/gtfs.zip"


# --- Leitura -----------------------------------------------------------------

def test_gt01_pasta_vazia(tmp_path):
    """GT-01 | gtfs | CB | U. Sem arquivos: available/stops_available False; C1-V e RS1-V."""
    gtfs = GTFS(tmp_path, url=None)

    assert gtfs.available() is False
    assert gtfs.stops_available() is False
    assert gtfs.route_coordinates("875A-10", 1) is None
    assert gtfs.route_stops("875A-10", 1) is None


def test_gt02_shape_em_ordem(tmp_path):
    """GT-02 | gtfs | CB + CP | U. Shape ordenado por sequência; sentido 1 → direction_id 0 (a API soma 1); código minúsculo: C1-F, C2-F, C3."""
    gtfs = write(tmp_path, ALL_FILES)

    assert gtfs.route_coordinates("875a-10", 1) == [[-46.10, -23.10]]
    assert gtfs.route_coordinates("875A-10", 2) == [
        [-46.50, -23.40], [-46.60, -23.50], [-46.70, -23.60],
    ]


def test_gt03_linha_fora_do_gtfs(tmp_path):
    """GT-03 | gtfs | CB | U. Linha que não está em trips.txt: C2-V, None."""
    assert write(tmp_path, ALL_FILES).route_coordinates("9999-10", 1) is None


def test_gt04_shape_sem_pontos(tmp_path):
    """GT-04 | gtfs | CB | U. shape_id sem pontos em shapes.txt: read_shape vazio vira None."""
    assert write(tmp_path, ALL_FILES).route_coordinates("8000-10", 1) is None


def test_gt05_trips_lido_uma_vez(tmp_path, monkeypatch):
    """GT-05 | gtfs | CB | U. load_shape_ids e load_trip_ids: L1-V depois L1-F; L2-F após load_trips."""
    gtfs = write(tmp_path, ALL_FILES)
    reads = []
    original = gtfs.load_trips

    def counting():
        reads.append(1)
        original()

    monkeypatch.setattr(gtfs, "load_trips", counting)

    gtfs.load_shape_ids()
    gtfs.load_shape_ids()
    gtfs.load_trip_ids()

    assert reads == [1]


def test_gt06_paradas_em_ordem_e_formato(tmp_path):
    """GT-06 | gtfs | CB + CP | U. Ordem de stop_sequence; cp numérico e texto (S2 V/F); stop_desc vazio vira None (S3); parada fora de stops.txt pulada (RS3-F)."""
    stops = write(tmp_path, ALL_FILES).route_stops("875A-10", 1)

    assert stops == [
        {"cp": 30, "np": "PARADA TRINTA", "ed": None, "py": -23.10, "px": -46.10},
        {"cp": 10, "np": "PARADA DEZ", "ed": "RUA A", "py": -23.11, "px": -46.11},
        {"cp": "X20", "np": "PARADA X", "ed": "RUA X", "py": -23.12, "px": -46.12},
    ]


def test_gt07_viagem_fora_do_gtfs(tmp_path):
    """GT-07 | gtfs | CB | U. Linha sem viagem em trips.txt: RS2-V, None."""
    assert write(tmp_path, ALL_FILES).route_stops("9999-10", 1) is None


def test_gt08_nenhuma_parada_conhecida(tmp_path):
    """GT-08 | gtfs | CB | U. Todas as paradas da viagem fora de stops.txt: lista vazia vira None (RS4)."""
    assert write(tmp_path, ALL_FILES).route_stops("875A-10", 2) is None


def test_gt09_stops_lido_uma_vez(tmp_path):
    """GT-09 | gtfs | CB | U. load_stops duas vezes: S1-V depois S1-F (mesmo dicionário)."""
    gtfs = write(tmp_path, ALL_FILES)
    first = gtfs.load_stops()
    (tmp_path / "stops.txt").write_text("stop_id,stop_name,stop_desc,stop_lat,stop_lon\n")
    assert gtfs.load_stops() is first


# --- Download ----------------------------------------------------------------

def test_gt10_arquivos_ja_existem(tmp_path):
    """GT-10 | gtfs | CB | U. Os 4 arquivos existem: D1-V, sem download."""
    write(tmp_path, ALL_FILES)
    http, requests = http_returning(httpx.Response(500))

    assert GTFS(tmp_path, url=URL).download_if_missing(http) is True
    assert requests == []


def test_gt11_sem_url(tmp_path):
    """GT-11 | gtfs | CB + CP | U. Sem GTFS_URL: D2-V; sem arquivos False, só com trips+shapes True."""
    http, requests = http_returning(httpx.Response(500))

    assert GTFS(tmp_path / "vazio", url=None).download_if_missing(http) is False
    write(tmp_path / "shapes", {"trips.txt": TRIPS, "shapes.txt": SHAPES})
    assert GTFS(tmp_path / "shapes", url=None).download_if_missing(http) is True
    assert requests == []


def test_gt12_extrai_so_os_arquivos_do_gtfs(tmp_path):
    """GT-12 | gtfs | CB | U. Zip com pasta interna e arquivo extra: extrai os 4 (E2-F, E3 V/F), D5-F."""
    files = {**ALL_FILES, "agency.txt": "nao usado\n"}
    http, requests = http_returning(httpx.Response(200, content=make_zip(files, "gtfs/")))
    gtfs = GTFS(tmp_path / "gtfs", url=URL)

    assert gtfs.download_if_missing(http) is True
    assert requests == [URL]
    assert sorted(p.name for p in (tmp_path / "gtfs").iterdir()) == [
        "shapes.txt", "stop_times.txt", "stops.txt", "trips.txt",
    ]
    assert (tmp_path / "gtfs" / "stops.txt").read_text() == STOPS
    assert not http.is_closed  # cliente de quem chamou não é fechado


def test_gt13_erro_http(tmp_path):
    """GT-13 | gtfs | CB | U. Download com 500: D4 (httpx.HTTPError), devolve False."""
    http, _ = http_returning(httpx.Response(500))
    assert GTFS(tmp_path / "gtfs", url=URL).download_if_missing(http) is False


def test_gt14_nao_e_zip(tmp_path):
    """GT-14 | gtfs | CP | U. Conteúdo que não é zip: D4 (BadZipFile), False."""
    http, _ = http_returning(httpx.Response(200, content=b"nao e zip"))
    assert GTFS(tmp_path / "gtfs", url=URL).download_if_missing(http) is False


def test_gt15_zip_sem_shapes(tmp_path):
    """GT-15 | gtfs | CB | U. Zip sem shapes.txt: E2-V (KeyError), nada gravado."""
    http, _ = http_returning(httpx.Response(200, content=make_zip({"trips.txt": TRIPS})))
    gtfs = GTFS(tmp_path / "gtfs", url=URL)

    assert gtfs.download_if_missing(http) is False
    assert not (tmp_path / "gtfs").exists()


def test_gt16_zip_sem_arquivos_de_paradas(tmp_path):
    """GT-16 | gtfs | CB (fluxo) | U. Zip só com trips+shapes: members p103-F para os de paradas."""
    files = {"trips.txt": TRIPS, "shapes.txt": SHAPES}
    http, _ = http_returning(httpx.Response(200, content=make_zip(files)))
    gtfs = GTFS(tmp_path / "gtfs", url=URL)

    assert gtfs.download_if_missing(http) is True
    assert gtfs.stops_available() is False


def test_gt17_arquivo_vazio_no_zip(tmp_path):
    """GT-17 | gtfs | CB (fluxo) | U. stops.txt vazio no zip: chunk p107-F na 1ª leitura, arquivo criado vazio."""
    files = {"trips.txt": TRIPS, "shapes.txt": SHAPES, "stop_times.txt": STOP_TIMES, "stops.txt": ""}
    http, _ = http_returning(httpx.Response(200, content=make_zip(files)))

    GTFS(tmp_path / "gtfs", url=URL).download_if_missing(http)

    assert (tmp_path / "gtfs" / "stops.txt").read_bytes() == b""


def test_gt18_sem_cliente_cria_e_fecha(tmp_path, monkeypatch):
    """GT-18 | gtfs | CB | U. Sem http_client: cria httpx.Client (D3, 2º operando) e fecha no fim (D5-V)."""
    created = []
    real_client = httpx.Client

    def fake_client(**kwargs):
        client = real_client(transport=httpx.MockTransport(
            lambda request: httpx.Response(200, content=make_zip(ALL_FILES))
        ))
        created.append(client)
        return client

    monkeypatch.setattr(gtfs_module.httpx, "Client", fake_client)

    assert GTFS(tmp_path / "gtfs", url=URL).download_if_missing() is True
    assert len(created) == 1 and created[0].is_closed


def test_gt19_gtfs_unico():
    """GT-19 | gtfs | CB | U. get_gtfs devolve sempre a mesma instância."""
    assert get_gtfs() is get_gtfs() is gtfs_module.gtfs
