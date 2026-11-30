from datetime import time

from pydantic import BaseModel

class BusLineStatisticsSpecification(BaseModel):
    bus_line_id: str

    section_start: int
    section_end: int

    start_time: time
    end_time: time

    week_days: list[int] | None = None

class BusLineStatisticsMapSpecification(BaseModel):
    bus_line_id: str

    start_time: time
    end_time: time

    week_days: list[int] | None = None

class RatingMapElement(BaseModel):
    id: int
    latitude: float
    longitude: float

    crowdedness: float | None
    infrastructure: float | None
    perceived_safety: float | None
    traffic_quality: float | None