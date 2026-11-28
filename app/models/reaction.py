from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.rating import now_gmt_minus_3


class CommentReaction(Base):
    """The reaction of one device to one comment.

    There is no login: client_id is an anonymous UUID that the app
    creates once, keeps on the device and sends in the X-Client-Id
    header. The primary key allows one reaction per device per comment.
    """

    __tablename__ = "comment_reactions"

    __table_args__ = (
        CheckConstraint("value IN (1, -1)", name="ck_comment_reactions_value"),
    )

    comment_id: Mapped[int] = mapped_column(
        ForeignKey("comments.id", ondelete="CASCADE"),
        primary_key=True,
    )

    client_id: Mapped[str] = mapped_column(
        String,
        primary_key=True,
        index=True,
    )

    # 1 = helpful (positive), -1 = not helpful (negative).
    value: Mapped[int] = mapped_column(Integer, nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=now_gmt_minus_3,
        nullable=False,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=now_gmt_minus_3,
        onupdate=now_gmt_minus_3,
        nullable=False,
    )
