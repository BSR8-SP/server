from fastapi import APIRouter, Depends, HTTPException, Query

from app.services.gtfs import GTFS, get_gtfs
from app.services.sptrans import SPTransClient, SPTransError


def sptrans_direction(direction: int) -> int:
    # The API uses directions 0 and 1 (like BusLine.id "875A-10.0" and the
    # GTFS direction_id); SPTrans "sl" is 1 or 2.
    return direction + 1


def line_code(line: dict) -> str:
    # The code shown on the bus sign, e.g. "875A-10".
    return f"{line['lt']}-{line['tl']}"


def origin_and_destination(line: dict) -> tuple[str, str]:
    # Direction 2 goes from the main terminal (tp) to the secondary one (ts).
    if line["sl"] == 2:
        return line["tp"], line["ts"]
    return line["ts"], line["tp"]


async def search_lines(sptrans: SPTransClient, term: str) -> list[dict]:
    try:
        return await sptrans.search_lines(term)
    except SPTransError as error:
        raise HTTPException(status_code=502, detail=str(error))


async def fetch_line_stops(
    line: dict,
    sptrans: SPTransClient,
    gtfs: GTFS | None = None,
) -> tuple[list[dict], str]:
    """Stops of a SPTrans line (one direction) in route order, and their source.

    The GTFS has every stop in route order, so it comes first. SPTrans
    (Olho Vivo) is only the fallback: it returns part of the stops, sometimes
    one or none, sorted by stop code instead of route order. The source is
    "gtfs" or "sptrans".
    """
    gtfs = gtfs if gtfs is not None else get_gtfs()

    stops = gtfs.route_stops(line_code(line), line["sl"] - 1)
    if stops:
        return stops, "gtfs"

    try:
        return await sptrans.fetch_stops(line["cl"]), "sptrans"
    except SPTransError as error:
        raise HTTPException(status_code=502, detail=str(error))


async def fetch_bus_lines(
    search: str,
    sptrans: SPTransClient,
):
    search = search.strip().upper()
    if not search:
        return []

    # SPTrans does not know the "-10" suffix of "875A-10", so we only send
    # what comes before it. SPTrans matches loosely, so we filter again here.
    lines = await search_lines(sptrans, search.split("-")[0] or search)

    bus_lines = []
    for line in lines:
        code = line_code(line)
        origin, destination = origin_and_destination(line)

        # A line matches when the search is a substring of any of its
        # searchable fields: the code or the terminal names.
        searchable = (code, origin, destination)
        if not any(search in field.upper() for field in searchable):
            continue

        bus_lines.append({
            "bus_line_code": code,
            "direction": line["sl"] - 1,
            "origin": origin,
            "destination": destination,
            "circular": line["lc"],
        })

    bus_lines.sort(key=lambda line: (line["bus_line_code"], line["direction"]))
    return bus_lines


async def fetch_route(
    bus_line_code: str,
    direction: int,
    sptrans: SPTransClient,
    gtfs: GTFS,
):
    code = bus_line_code.strip().upper()

    # Translate bus_line_code + direction into the SPTrans line id (cl).
    lines = await search_lines(sptrans, code.split("-")[0])
    line = next(
        (
            line for line in lines
            if line_code(line).upper() == code
            and line["sl"] == sptrans_direction(direction)
        ),
        None,
    )
    if line is None:
        raise HTTPException(
            status_code=404,
            detail=(
                f"Route not found for bus line {code} "
                f"in direction {direction}"
            ),
        )

    stops, stops_source = await fetch_line_stops(line, sptrans, gtfs)

    # Prefer the street geometry from the GTFS shapes.txt. Without it, fall
    # back to straight lines between the stops.
    coordinates = gtfs.route_coordinates(code, direction)
    source = "gtfs"
    if coordinates is None:
        # GeoJSON uses [longitude, latitude]; SPTrans px is longitude, py latitude.
        coordinates = [[stop["px"], stop["py"]] for stop in stops]
        source = "stops"

    features = []
    if len(coordinates) >= 2:
        features.append({
            "type": "Feature",
            "geometry": {"type": "LineString", "coordinates": coordinates},
            "properties": {"kind": "route", "source": source},
        })

    # The stop index is what defines a section (section_start/section_end).
    for index, stop in enumerate(stops):
        features.append({
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [stop["px"], stop["py"]]},
            "properties": {
                "kind": "stop",
                "index": index,
                "stop_code": stop["cp"],
                "name": stop["np"],
                "address": stop.get("ed"),
            },
        })

    return {
        "type": "FeatureCollection",
        "bus_line_code": code,
        "direction": direction,
        # Where the stops came from: "gtfs" (complete, in route order) or
        # "sptrans" (fallback; may miss stops and be out of order).
        "stops_source": stops_source,
        "features": features,
    }

async def bus_stop_positions(
    bus_line_code: str,
    sptrans: SPTransClient,
    gtfs: GTFS | None = None,
) -> list[tuple[float, float]]:
    """
    Returns all bus stop coordinates in route order.

    Example:
        bus_stop_positions("8084-10.1", sptrans)
    """
    code, separator, direction_suffix = bus_line_code.strip().rpartition(".")

    if not separator or direction_suffix not in ("0", "1"):
        raise HTTPException(
            status_code=400,
            detail="Bus line code must end with .0 or .1",
        )

    direction = int(direction_suffix)

    lines = await search_lines(sptrans, code.split("-")[0].upper())

    line = next(
        (
            line for line in lines
            if line_code(line).upper() == code.upper()
            and line["sl"] == sptrans_direction(direction)
        ),
        None,
    )

    if line is None:
        raise HTTPException(
            status_code=404,
            detail=f"Route not found for bus line {code}",
        )

    stops, _ = await fetch_line_stops(line, sptrans, gtfs)

    return [
        (float(stop["py"]), float(stop["px"]))
        for stop in stops
    ]