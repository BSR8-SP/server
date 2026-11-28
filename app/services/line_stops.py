from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app import config
from app.models.line_stop import LineStop
from app.models.rating import now_gmt_minus_3
from app.services.bus_line import get_or_create_bus_line, parse_bus_line_id
from app.services.gtfs import GTFS
from app.services.maps import (
    fetch_line_stops,
    line_code,
    origin_and_destination,
    search_lines,
)
from app.services.sptrans import SPTransClient


def cached_stops(db: Session, bus_line_id: str) -> list[LineStop]:
    return (
        db.query(LineStop)
        .filter(LineStop.bus_line_id == bus_line_id)
        .order_by(LineStop.stop_index)
        .all()
    )


def is_fresh(stops: list[LineStop]) -> bool:
    if not stops:
        return False

    max_age = timedelta(days=config.line_stops_max_age_days())
    fetched_at = min(stop.fetched_at for stop in stops)

    # SQLite does not keep the time zone; values are always UTC-3.
    now = now_gmt_minus_3()
    if fetched_at.tzinfo is None:
        now = now.replace(tzinfo=None)

    return now - fetched_at < max_age


async def download_stops(
    db: Session,
    bus_line_id: str,
    sptrans: SPTransClient,
    gtfs: GTFS | None = None,
) -> list[LineStop]:
    """Fetch the stops of a line direction and cache them.

    The stops come from the GTFS when it has the line, else from SPTrans.
    """
    code, direction = parse_bus_line_id(bus_line_id)

    # SPTrans directions are 1 and 2; bus_lines uses 0 and 1.
    lines = await search_lines(sptrans, code.split("-")[0].upper())
    line = next(
        (
            line for line in lines
            if line_code(line).upper() == code.upper()
            and line["sl"] == direction + 1
        ),
        None,
    )
    if line is None:
        raise HTTPException(
            status_code=404,
            detail=f"Route not found for bus line {bus_line_id}",
        )

    raw_stops, _ = await fetch_line_stops(line, sptrans, gtfs)

    origin, destination = origin_and_destination(line)
    bus_line = get_or_create_bus_line(
        db, bus_line_id, origin=origin, destination=destination
    )

    db.execute(delete(LineStop).where(LineStop.bus_line_id == bus_line.id))

    fetched_at = now_gmt_minus_3()
    stops = [
        LineStop(
            bus_line_id=bus_line.id,
            stop_index=index,
            stop_code=str(stop["cp"]),
            name=stop.get("np"),
            # SPTrans: py is latitude, px is longitude.
            latitude=float(stop["py"]),
            longitude=float(stop["px"]),
            fetched_at=fetched_at,
        )
        for index, stop in enumerate(raw_stops)
    ]
    db.add_all(stops)
    db.commit()

    return stops


async def get_line_stops(
    db: Session,
    bus_line_id: str,
    sptrans: SPTransClient,
    gtfs: GTFS | None = None,
) -> list[LineStop]:
    """Stops of a line direction in route order, using the cache.

    The cache is used while it is fresh. When it is old, SPTrans is asked
    again; if SPTrans fails, the old cache is still returned.
    """
    stops = cached_stops(db, bus_line_id)
    if is_fresh(stops):
        return stops

    try:
        return await download_stops(db, bus_line_id, sptrans, gtfs)
    except HTTPException:
        db.rollback()
        if stops:
            return stops
        raise


async def get_stop_positions(
    db: Session,
    bus_line_id: str,
    sptrans: SPTransClient,
    gtfs: GTFS | None = None,
) -> list[tuple[float, float]]:
    """(latitude, longitude) of each stop, like maps.bus_stop_positions."""
    stops = await get_line_stops(db, bus_line_id, sptrans, gtfs)
    return [(stop.latitude, stop.longitude) for stop in stops]
