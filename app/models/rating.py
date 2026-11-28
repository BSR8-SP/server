
from datetime import date, datetime, time, timedelta, timezone
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    Time,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


# Fixed UTC-3 timezone (e.g. Brasília time).
GMT_MINUS_3 = timezone(timedelta(hours=-3))


def now_gmt_minus_3() -> datetime:
    return datetime.now(GMT_MINUS_3)


class Rating(Base):
    __tablename__ = "ratings"

    __table_args__ = (
        CheckConstraint(
            "end_time >= start_time",
            name="ck_rating_valid_time_range",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    # Discriminator for the joined-table inheritance (late / on_the_run).
    rating_type: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
    )

    # Bus line is mandatory.
    bus_line_id: Mapped[str] = mapped_column(
        ForeignKey("bus_lines.id"),
        nullable=False,
    )

    bus_line: Mapped["BusLine"] = relationship(
        "BusLine",
        back_populates="ratings",
    )

    section_start: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    section_end: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    latitude: Mapped[float] = mapped_column(
        Float,
        default=0,
        nullable=False,
    )

    longitude: Mapped[float] = mapped_column(
        Float,
        default=0,
        nullable=False,
    )

    # Optional aspects: -1 means unanswered.
    crowdedness: Mapped[float] = mapped_column(
        Float,
        default=-1,
        nullable=False,
    )

    # Calendar date and time interval are separate concepts.
    report_date: Mapped[date] = mapped_column(
        Date,
        default=lambda: now_gmt_minus_3().date(),
        nullable=False,
    )

    start_time: Mapped[time] = mapped_column(
        Time,
        nullable=False,
    )

    end_time: Mapped[time] = mapped_column(
        Time,
        nullable=False,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=now_gmt_minus_3,
        nullable=False,
    )

    is_exception_day: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
    )

    __mapper_args__ = {
        "polymorphic_on": rating_type,
        "polymorphic_identity": "rating",
    }


class LateRating(Rating):
    __tablename__ = "late_ratings"

    id: Mapped[int] = mapped_column(
        ForeignKey("ratings.id"),
        primary_key=True,
    )

    perceived_safety: Mapped[float] = mapped_column(
        Float,
        default=-1,
        nullable=False,
    )

    infrastructure: Mapped[float] = mapped_column(
        Float,
        default=-1,
        nullable=False,
    )

    traffic_quality: Mapped[float] = mapped_column(
        Float,
        default=-1,
        nullable=False,
    )

    travel_time_minutes: Mapped[float] = mapped_column(
        Float,
        default=-1,
        nullable=False,
    )

    # Lists of problem texts sent by the frontend. Still stored as JSON;
    # they move to a rating_problems table in a later step.
    infrastructure_questions_response: Mapped[
        list[str] | None
    ] = mapped_column(JSON, nullable=True)

    perceived_safety_questions_response: Mapped[
        list[str] | None
    ] = mapped_column(JSON, nullable=True)

    __mapper_args__ = {
        "polymorphic_identity": "late",
    }


class OnTheRunRating(Rating):
    __tablename__ = "on_the_run_ratings"

    id: Mapped[int] = mapped_column(
        ForeignKey("ratings.id"),
        primary_key=True,
    )

    __mapper_args__ = {
        "polymorphic_identity": "on_the_run",
    }
