from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.bus_line import BusLine


def parse_bus_line_id(bus_line_id: str) -> tuple[str, int]:
    """Split "875A-10.1" into ("875A-10", 1).

    Raises 422 when the id does not end with ".0" or ".1".
    """
    code, separator, direction = bus_line_id.strip().rpartition(".")

    if not separator or not code or direction not in ("0", "1"):
        raise HTTPException(
            status_code=422,
            detail="bus_line_id must look like '875A-10.0' or '875A-10.1'",
        )

    return code, int(direction)


def get_or_create_bus_line(
    db: Session,
    bus_line_id: str,
    origin: str | None = None,
    destination: str | None = None,
) -> BusLine:
    """Return the bus line with this id, creating it when it is new.

    Ratings and comments point to bus_lines with a foreign key, so the
    line must exist before they are saved. Terminal names are filled in
    when given and still unknown. The caller commits.
    """
    code, direction = parse_bus_line_id(bus_line_id)
    bus_line_id = f"{code}.{direction}"

    bus_line = db.get(BusLine, bus_line_id)

    if bus_line is None:
        bus_line = BusLine(
            id=bus_line_id,
            bus_line_code=code,
            direction=direction,
        )
        db.add(bus_line)

    if origin and not bus_line.origin:
        bus_line.origin = origin
    if destination and not bus_line.destination:
        bus_line.destination = destination

    db.flush()
    return bus_line
