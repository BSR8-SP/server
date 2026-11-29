from datetime import date, time

from app.models.rating import LateRating, OnTheRunRating


def add_ratings(db_session, bus_line):
    db_session.add_all([
        LateRating(
            bus_line_id=bus_line.id,
            section_start=1,
            section_end=3,
            report_date=date(2026, 11, 23),  # Monday
            start_time=time(8, 0),
            end_time=time(8, 30),
            crowdedness=4,
            perceived_safety=2,
            infrastructure=3,
            traffic_quality=5,
            travel_time_minutes=20,
            perceived_safety_questions_response=["sem_iluminacao"],
            infrastructure_questions_response=[],
        ),
        OnTheRunRating(
            bus_line_id=bus_line.id,
            section_start=1,
            section_end=2,
            report_date=date(2026, 11, 24),  # Tuesday
            start_time=time(8, 10),
            end_time=time(8, 10),
            crowdedness=2,
        ),
    ])
    db_session.commit()


def spec(bus_line, **overrides):
    payload = {
        "bus_line_id": bus_line.id,
        "section_start": 0,
        "section_end": 10,
        "start_time": "07:00:00",
        "end_time": "09:00:00",
    }
    payload.update(overrides)
    return payload


def test_bus_line_statistics_returns_averages(client, db_session, bus_line):
    add_ratings(db_session, bus_line)

    response = client.post("/statistics/bus-line", json=spec(bus_line))

    assert response.status_code == 200
    data = response.json()
    assert data["bus_line_id"] == bus_line.id
    assert data["average_crowdedness"] == 3
    assert data["average_perceived_safety"] == 2
    assert data["main_safety_problems"] == [
        {"problem": "sem_iluminacao", "percentage": 100.0}
    ]


def test_bus_line_statistics_filters_by_week_day(client, db_session, bus_line):
    add_ratings(db_session, bus_line)

    # Application week days: Monday = 0. Only the late rating is on Monday.
    response = client.post(
        "/statistics/bus-line",
        json=spec(bus_line, week_days=[0]),
    )

    assert response.status_code == 200
    assert response.json()["average_crowdedness"] == 4


def test_bus_line_statistics_without_ratings(client, bus_line):
    response = client.post("/statistics/bus-line", json=spec(bus_line))

    assert response.status_code == 200
    assert response.json()["average_score"] == 0


def test_bus_line_statistics_includes_full_day_hourly_averages(
    client, db_session, bus_line
):
    add_ratings(db_session, bus_line)
    db_session.add_all([
        LateRating(
            bus_line_id=bus_line.id,
            section_start=1,
            section_end=3,
            report_date=date(2026, 11, 23),  # Monday
            start_time=time(10, 15),
            end_time=time(10, 45),
            crowdedness=5,
            perceived_safety=4,
            infrastructure=3,
            traffic_quality=2,
            travel_time_minutes=20,
        ),
        LateRating(
            bus_line_id=bus_line.id,
            section_start=4,
            section_end=5,
            report_date=date(2026, 11, 23),  # Monday, outside section
            start_time=time(11, 15),
            end_time=time(11, 45),
            crowdedness=1,
            perceived_safety=1,
            infrastructure=1,
            traffic_quality=1,
            travel_time_minutes=10,
        ),
        LateRating(
            bus_line_id=bus_line.id,
            section_start=1,
            section_end=3,
            report_date=date(2026, 11, 24),  # Tuesday, outside weekdays
            start_time=time(12, 15),
            end_time=time(12, 45),
            crowdedness=1,
            perceived_safety=1,
            infrastructure=1,
            traffic_quality=1,
            travel_time_minutes=10,
        ),
    ])
    db_session.commit()

    response = client.post(
        "/statistics/bus-line",
        json=spec(
            bus_line,
            section_start=1,
            section_end=3,
            start_time="07:00:00",
            end_time="09:00:00",
            week_days=[0],
        ),
    )

    assert response.status_code == 200
    data = response.json()
    hourly = data["hourly_averages"]
    assert len(hourly) == 24
    assert hourly[8] == {
        "start_time": "08:00",
        "end_time": "09:00",
        "crowdedness": 4,
        "infrastructure": 3,
        "perceived_safety": 2,
        "traffic_quality": 5,
    }
    assert hourly[9]["crowdedness"] is None
    assert hourly[10] == {
        "start_time": "10:00",
        "end_time": "11:00",
        "crowdedness": 5,
        "infrastructure": 3,
        "perceived_safety": 4,
        "traffic_quality": 2,
    }
    assert hourly[11]["crowdedness"] is None
    assert hourly[12]["crowdedness"] is None
    assert data["average_crowdedness"] == 4


def test_sectioned_map_statistics_expands_ratings_to_consecutive_sections(
    client, db_session, bus_line
):
    add_ratings(db_session, bus_line)
    db_session.add(
        LateRating(
            bus_line_id=bus_line.id,
            section_start=0,
            section_end=1,
            report_date=date(2026, 11, 23),
            start_time=time(9, 0),
            end_time=time(9, 30),
            crowdedness=1,
            perceived_safety=1,
            infrastructure=1,
            traffic_quality=1,
            travel_time_minutes=10,
        )
    )
    db_session.commit()

    response = client.post(
        "/statistics/bus-line-map",
        json=spec(
            bus_line,
            section_start=0,
            section_end=1,
            start_time="07:00:00",
            end_time="09:00:00",
        ),
    )

    assert response.status_code == 200
    assert response.json() == [
        {
            "section_start": 1,
            "section_end": 2,
            "infrastructure": 3,
            "safety": 2,
        },
        {
            "section_start": 2,
            "section_end": 3,
            "infrastructure": 3,
            "safety": 2,
        },
    ]
