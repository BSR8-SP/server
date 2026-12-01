from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Float, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.rating import now_gmt_minus_3


class LineStop(Base):
    """Cached stop of a bus line direction, in route order.

    stop_index is the same index used by section_start/section_end, so the
    cache also records what each section meant when it was fetched.
    """

    __tablename__ = "line_stops"

    __table_args__ = (
        CheckConstraint("stop_index >= 0", name="ck_line_stops_index"),
    )

    bus_line_id: Mapped[str] = mapped_column(
        ForeignKey("bus_lines.id", ondelete="CASCADE"),
        primary_key=True,
    )

    stop_index: Mapped[int] = mapped_column(Integer, primary_key=True)

    # SPTrans stop code (cp).
    stop_code: Mapped[str] = mapped_column(String, nullable=False)

    name: Mapped[str | None] = mapped_column(String, nullable=True)

    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)

    # When this list of stops was fetched from SPTrans.
    fetched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=now_gmt_minus_3,
        nullable=False,
    )
