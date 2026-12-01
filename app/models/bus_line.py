from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def direction_from_id(context) -> int:
    """Default for `direction`: the suffix of the id ("875A-10.1" -> 1)."""
    return int(context.get_current_parameters()["id"].rsplit(".", 1)[1])


def now_gmt_minus_3() -> datetime:
    # Imported here to avoid a circular import with app.models.rating.
    from app.models.rating import now_gmt_minus_3 as now

    return now()


class BusLine(Base):
    """One bus line in one direction.

    id is "<bus_line_code>.<direction>", e.g. "875A-10.1" and "875A-10.2"
    for the two directions of line 875A-10 (direction = GTFS direction_id).
    """

    __tablename__ = "bus_lines"

    __table_args__ = (
        UniqueConstraint(
            "bus_line_code",
            "direction",
            name="uq_bus_lines_code_direction",
        ),
        CheckConstraint(
            "direction IN (1, 2)",
            name="ck_bus_lines_direction",
        ),
        CheckConstraint(
            "id = bus_line_code || '.' || direction",
            name="ck_bus_lines_id_format",
        ),
    )

    id: Mapped[str] = mapped_column(
        String,
        primary_key=True,
        autoincrement=False,
    )

    # Same code for both directions, so it is not unique on its own.
    bus_line_code: Mapped[str] = mapped_column(
        String,
        nullable=False,
        index=True,
    )

    direction: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=direction_from_id,
    )

    # Terminal names, filled when known (e.g. from SPTrans).
    origin: Mapped[str | None] = mapped_column(String, nullable=True)
    destination: Mapped[str | None] = mapped_column(String, nullable=True)

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=now_gmt_minus_3,
        onupdate=now_gmt_minus_3,
        nullable=False,
    )

    comments = relationship(
        "Comment",
        back_populates="bus_line",
        cascade="all, delete-orphan",
    )

    ratings = relationship(
        "Rating",
        back_populates="bus_line",
        cascade="all, delete-orphan",
    )

    # Cached stops, in route order (see app/services/line_stops.py).
    stops = relationship(
        "LineStop",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="LineStop.stop_index",
    )
