from datetime import date, datetime, time
from pydantic import BaseModel, ConfigDict, Field, model_validator, field_validator


class OnTheRunRatingCreate(BaseModel):
    bus_line_id: str = Field(min_length=1)

    latitude: float = 0
    longitude: float = 0

    crowdedness: float

    @field_validator("crowdedness")
    @classmethod
    def validate_crowdedness(cls, value: float) -> float:
        if value == -1 or 1 <= value <= 5:
            return value

        raise ValueError(
            "Rating must be -1 (unanswered) or between 1 and 5"
        )


class LateRatingCreate(BaseModel):
    bus_line_id: str = Field(min_length=1)

    section_start: int = Field(ge=0)
    section_end: int = Field(ge=0)

    start_time: time
    end_time: time

    crowdedness: float = -1
    perceived_safety: float = -1
    infrastructure: float = -1
    traffic_quality: float = -1
    # -1 means unanswered, as in the other rating fields.
    travel_time_minutes: float = -1

    report_date: date | None = None

    # Optional SPTrans stop codes (cp) of the section ends.
    start_stop_code: str | None = None
    end_stop_code: str | None = None

    # Problems picked in the form, as the texts sent by the frontend.
    infrastructure_questions_response: list[str] = Field(default_factory=list)
    perceived_safety_questions_response: list[str] = Field(default_factory=list)

    @field_validator(
        "crowdedness",
        "perceived_safety",
        "infrastructure",
        "traffic_quality",
    )
    @classmethod
    def validate_rating_value(cls, value: float) -> float:
        if value == -1 or 1 <= value <= 5:
            return value

        raise ValueError(
            "Rating must be -1 (unanswered) or between 1 and 5"
        )

    @field_validator("travel_time_minutes")
    @classmethod
    def validate_travel_time(cls, value: float) -> float:
        if value == -1 or value >= 0:
            return value

        raise ValueError(
            "Travel time must be -1 (unanswered) or at least 0"
        )

    @model_validator(mode="after")
    def validate_ranges(self):
        # A section goes from one stop to a later one (see section_locator).
        if self.section_end <= self.section_start:
            raise ValueError(
                "section_end must be greater than section_start"
            )
        if self.end_time < self.start_time:
            raise ValueError("end_time must be greater than or equal to start_time")
        return self


class RatingOut(BaseModel):
    """Fields shared by both rating responses."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    rating_type: str
    bus_line_id: str

    section_start: int
    section_end: int
    start_stop_code: str | None
    end_stop_code: str | None

    # None for late ratings.
    latitude: float | None
    longitude: float | None

    crowdedness: float

    report_date: date
    start_time: time
    end_time: time
    created_at: datetime
    is_exception_day: bool


class OnTheRunRatingOut(RatingOut):
    pass


class LateRatingOut(RatingOut):
    perceived_safety: float
    infrastructure: float
    traffic_quality: float
    travel_time_minutes: float

    infrastructure_questions_response: list[str]
    perceived_safety_questions_response: list[str]
