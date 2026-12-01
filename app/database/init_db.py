from sqlalchemy import select

from app.database.base import Base
from app.database.session import SessionLocal, engine


def seed_tags() -> None:
    """Create the predefined tags that are not in the database yet."""
    from app.models.tag import DEFAULT_TAGS, Tag

    with SessionLocal() as db:
        existing = set(db.scalars(select(Tag.code)))

        db.add_all(
            Tag(code=code, label=label)
            for code, label in DEFAULT_TAGS
            if code not in existing
        )
        db.commit()


def init_db() -> None:

    # Import models so SQLAlchemy registers their tables.
    from app.models.bus_line import BusLine
    from app.models.rating import Rating, LateRating, OnTheRunRating, RatingProblem
    from app.models.tag import Tag
    from app.models.comment import Comment
    from app.models.reaction import CommentReaction
    from app.models.line_stop import LineStop

    Base.metadata.create_all(bind=engine)
    seed_tags()
