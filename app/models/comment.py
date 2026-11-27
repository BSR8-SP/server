from datetime import date, datetime, time

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Text,
    Time,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.rating import now_gmt_minus_3
from app.models.tag import Tag, comment_tags


class Comment(Base):
    __tablename__ = "comments"

    __table_args__ = (
        # The section is optional, but when given it needs both ends.
        CheckConstraint(
            "(section_start IS NULL AND section_end IS NULL)"
            " OR (section_start IS NOT NULL AND section_end IS NOT NULL"
            " AND section_start >= 0 AND section_end > section_start)",
            name="ck_comments_section",
        ),
    )

    id: Mapped[int] = mapped_column(
        primary_key=True,
        autoincrement=True,
    )

    body: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    bus_line_id: Mapped[str] = mapped_column(
        ForeignKey("bus_lines.id"),
        nullable=False,
        index=True,
    )

    # Optional section of the line the comment is about (stop indices).
    section_start: Mapped[int | None] = mapped_column(Integer, nullable=True)
    section_end: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # Optional moment the comment refers to (when it happened).
    observed_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    observed_time: Mapped[time | None] = mapped_column(Time, nullable=True)

    interactions_positive: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )

    interactions_negative: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )

    # When the comment was submitted.
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=now_gmt_minus_3,
        nullable=False,
        index=True,
    )

    bus_line = relationship("BusLine", back_populates="comments")

    # Reactions are deleted with the comment.
    reactions = relationship(
        "CommentReaction",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    # Reaction of the device that made the request ("positive",
    # "negative" or None). Not stored; filled by the comment service.
    my_reaction = None

    tags: Mapped[list[Tag]] = relationship(
        secondary=comment_tags,
        lazy="selectin",
        order_by=Tag.code,
    )
