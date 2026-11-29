from datetime import datetime

import pytest

from app.main import app
from app.models.bus_line import BusLine
from app.models.rating import OnTheRunRating, GMT_MINUS_3
from app.services.gtfs import get_gtfs
from app.services.sptrans import get_sptrans_client


# Since the section locator, the on-the-run rating sends only the position:
# the server finds the section (section_start/section_end) and uses the
# current time. SPTrans and GTFS are fakes, so no network or token is used.

LAT = -23.55
STOPS = [(LAT, lon) for lon in (-46.66, -46.65, -46.64, -46.63)]


class FakeSPTrans:
    async def search_lines(self, term):
        return [{"cl": 1, "lc": False, "lt": "875A", "sl": 1, "tl": 10,
                 "tp": "PERDIZES", "ts": "AEROPORTO"}]

    async def fetch_stops(self, line_id):
        return [
            {"cp": 100 + i, "np": f"PARADA {i}", "ed": "RUA", "py": lat, "px": lon}
            for i, (lat, lon) in enumerate(STOPS)
        ]


class NoGTFS:
    def route_stops(self, bus_line_code, direction):
        return None

    def route_coordinates(self, bus_line_code, direction):
        return []


@pytest.fixture(autouse=True)
def fake_sptrans():
    app.dependency_overrides[get_sptrans_client] = lambda: FakeSPTrans()
    app.dependency_overrides[get_gtfs] = lambda: NoGTFS()
    yield
    app.dependency_overrides.clear()


@pytest.fixture
def bus_line(db_session):
    # Direction 0 of 875A-10 is SPTrans direction (sl) 1.
    bus_line = BusLine(id="875A-10.0", bus_line_code="875A-10")
    db_session.add(bus_line)
    db_session.commit()
    return bus_line


def valid_payload(bus_line):
    return {
        "bus_line_id": bus_line.id,
        # Between stops 1 and 2.
        "latitude": LAT,
        "longitude": -46.645,
        "crowdedness": 4.0,
    }


def test_create_on_the_run_rating(client, bus_line):
    response = client.post(
        "/ratings/on-the-run",
        json=valid_payload(bus_line),
    )

    assert response.status_code == 200

    data = response.json()

    assert data["id"] is not None
    assert data["rating_type"] == "on_the_run"
    assert data["bus_line_id"] == bus_line.id
    assert data["section_start"] == 1
    assert data["section_end"] == 2
    assert data["start_time"] == data["end_time"]
    assert data["crowdedness"] == 4.0


def test_on_the_run_rating_default_values(client, bus_line):
    response = client.post(
        "/ratings/on-the-run",
        json=valid_payload(bus_line),
    )

    data = response.json()

    assert data["is_exception_day"] is False
    assert data["report_date"] == datetime.now(
        GMT_MINUS_3
    ).date().isoformat()

    assert data["created_at"] is not None


def test_on_the_run_rating_persists(db_session, client, bus_line):
    response = client.post(
        "/ratings/on-the-run",
        json=valid_payload(bus_line),
    )

    rating_id = response.json()["id"]

    db_session.expire_all()

    saved_rating = db_session.query(OnTheRunRating).filter_by(
        id=rating_id
    ).first()

    assert saved_rating is not None
    assert saved_rating.bus_line_id == bus_line.id
    assert saved_rating.crowdedness == 4.0
    assert (saved_rating.start_stop_code, saved_rating.end_stop_code) == ("101", "102")


def test_on_the_run_rating_ignores_section_and_time_from_client(client, bus_line):
    # Replaces the old tests of section_start/section_end/start_time/end_time
    # validation: those fields are no longer part of the request.
    payload = valid_payload(bus_line)
    payload.update(
        section_start=5,
        section_end=5,
        start_time="09:15:00",
        end_time="09:00:00",
    )

    response = client.post(
        "/ratings/on-the-run",
        json=payload,
    )

    assert response.status_code == 200
    data = response.json()
    assert (data["section_start"], data["section_end"]) == (1, 2)
    assert data["start_time"] == data["end_time"]


def test_on_the_run_rating_missing_crowdedness(client, bus_line):
    payload = valid_payload(bus_line)
    del payload["crowdedness"]

    response = client.post(
        "/ratings/on-the-run",
        json=payload,
    )

    assert response.status_code == 422


def test_on_the_run_rating_missing_bus_line(client, bus_line):
    payload = valid_payload(bus_line)
    del payload["bus_line_id"]

    response = client.post(
        "/ratings/on-the-run",
        json=payload,
    )

    assert response.status_code == 422
