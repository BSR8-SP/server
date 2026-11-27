
from datetime import date, datetime, time, timedelta, timezone
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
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
        CheckConstraint(
            "rating_type IN ('late', 'on_the_run')",
            name="ck_ratings_type",
        ),
        # A section goes from one stop to a later one.
        CheckConstraint(
            "section_start >= 0 AND section_end > section_start",
            name="ck_ratings_section",
        ),
        CheckConstraint(
            "crowdedness = -1 OR crowdedness BETWEEN 1 AND 5",
            name="ck_ratings_crowdedness",
        ),
        # Position is optional (late ratings have none), but comes in pairs.
        CheckConstraint(
            "(latitude IS NULL) = (longitude IS NULL)",
            name="ck_ratings_position_pair",
        ),
        CheckConstraint(
            "latitude IS NULL OR latitude BETWEEN -90 AND 90",
            name="ck_ratings_latitude",
        ),
        CheckConstraint(
            "longitude IS NULL OR longitude BETWEEN -180 AND 180",
            name="ck_ratings_longitude",
        ),
        Index(
            "ix_ratings_line_section",
            "bus_line_id",
            "section_start",
            "section_end",
        ),
        Index("ix_ratings_line_date", "bus_line_id", "report_date"),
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

    # SPTrans stop codes (cp) of the section ends. Stop indices can change
    # when SPTrans changes a route; the codes keep the section identifiable.
    start_stop_code: Mapped[str | None] = mapped_column(String, nullable=True)
    end_stop_code: Mapped[str | None] = mapped_column(String, nullable=True)

    # Where the rating was made. None for late ratings (no position).
    latitude: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    longitude: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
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


PROBLEM_CATEGORIES = ("safety", "infrastructure")


class RatingProblem(Base):
    """One problem marked in a late rating.

    code is the text sent by the frontend, stored as is (the backend does
    not validate it). category says which list it came from.
    """

    __tablename__ = "rating_problems"

    __table_args__ = (
        CheckConstraint(
            "category IN ('safety', 'infrastructure')",
            name="ck_rating_problems_category",
        ),
        Index("ix_rating_problems_code", "category", "code"),
    )

    rating_id: Mapped[int] = mapped_column(
        ForeignKey("late_ratings.id", ondelete="CASCADE"),
        primary_key=True,
    )

    category: Mapped[str] = mapped_column(String, primary_key=True)

    code: Mapped[str] = mapped_column(String, primary_key=True)


def answered_or_unanswered(column: str) -> str:
    return f"{column} = -1 OR {column} BETWEEN 1 AND 5"


class LateRating(Rating):
    __tablename__ = "late_ratings"

    __table_args__ = (
        CheckConstraint(
            answered_or_unanswered("perceived_safety"),
            name="ck_late_ratings_perceived_safety",
        ),
        CheckConstraint(
            answered_or_unanswered("infrastructure"),
            name="ck_late_ratings_infrastructure",
        ),
        CheckConstraint(
            answered_or_unanswered("traffic_quality"),
            name="ck_late_ratings_traffic_quality",
        ),
        CheckConstraint(
            "travel_time_minutes = -1 OR travel_time_minutes >= 0",
            name="ck_late_ratings_travel_time",
        ),
    )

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

    problems: Mapped[list[RatingProblem]] = relationship(
        cascade="all, delete-orphan",
        passive_deletes=True,
        lazy="selectin",
        order_by=(RatingProblem.category, RatingProblem.code),
    )

    def problem_codes(self, category: str) -> list[str]:
        return [
            problem.code
            for problem in self.problems
            if problem.category == category
        ]

    def set_problem_codes(self, category: str, codes: list[str] | None):
        """Replace the problems of one category (repeated texts kept once)."""
        others = [
            problem for problem in self.problems
            if problem.category != category
        ]
        unique_codes = dict.fromkeys(
            code.strip() for code in codes or [] if code and code.strip()
        )
        self.problems = others + [
            RatingProblem(category=category, code=code)
            for code in unique_codes
        ]

    # The API keeps the two lists of strings; they live in rating_problems.
    @property
    def infrastructure_questions_response(self) -> list[str]:
        return self.problem_codes("infrastructure")

    @infrastructure_questions_response.setter
    def infrastructure_questions_response(self, codes: list[str] | None):
        self.set_problem_codes("infrastructure", codes)

    @property
    def perceived_safety_questions_response(self) -> list[str]:
        return self.problem_codes("safety")

    @perceived_safety_questions_response.setter
    def perceived_safety_questions_response(self, codes: list[str] | None):
        self.set_problem_codes("safety", codes)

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
