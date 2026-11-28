from datetime import date, time

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.comment import Comment
from app.models.reaction import CommentReaction
from app.models.tag import Tag, comment_tags
from app.services.bus_line import get_or_create_bus_line


def list_tags(db: Session) -> list[Tag]:
    return list(db.scalars(select(Tag).order_by(Tag.label)))


def find_tags(db: Session, codes: list[str]) -> list[Tag]:
    """Return the tags with these codes; 422 if any of them does not exist."""
    codes = list(dict.fromkeys(code.strip() for code in codes if code.strip()))
    if not codes:
        return []

    tags = list(db.scalars(select(Tag).where(Tag.code.in_(codes))))

    unknown = sorted(set(codes) - {tag.code for tag in tags})
    if unknown:
        raise HTTPException(
            status_code=422,
            detail=f"Unknown tags: {', '.join(unknown)}",
        )

    return tags


def check_section(section_start: int | None, section_end: int | None) -> None:
    if section_start is None and section_end is None:
        return

    if section_start is None or section_end is None:
        raise HTTPException(
            status_code=422,
            detail="section_start and section_end must be sent together",
        )

    if section_start < 0 or section_end <= section_start:
        raise HTTPException(
            status_code=422,
            detail="section_end must be greater than section_start (>= 0)",
        )


def add_comment(
    db: Session,
    body: str = "",
    bus_line_id: str | None = None,
    section_start: int | None = None,
    section_end: int | None = None,
    observed_date: date | None = None,
    observed_time: time | None = None,
    tags: list[str] | None = None,
):
    check_section(section_start, section_end)
    bus_line = get_or_create_bus_line(db, bus_line_id)

    comment = Comment(
        body=body,
        bus_line_id=bus_line.id,
        section_start=section_start,
        section_end=section_end,
        observed_date=observed_date,
        observed_time=observed_time,
        tags=find_tags(db, tags or []),
    )

    db.add(comment)
    db.commit()
    db.refresh(comment)

    return comment


def fetch_comments(
    db: Session,
    bus_line_id: str | None = None,
    page: int = 1,
    limit: int = 10,
    tags: list[str] | None = None,
    section_start: int | None = None,
    section_end: int | None = None,
    sort: str = "newest",
    client_id: str | None = None,
):
    """List comments, optionally filtered by line, section and tags.

    tags: comments with at least one of these tags.
    section: comments about exactly this section.
    sort: "newest" (most recent first) or "helpful" (positive minus
    negative interactions, then most recent).
    """
    query = db.query(Comment)

    if bus_line_id is not None:
        query = query.filter(Comment.bus_line_id == bus_line_id)

    if section_start is not None:
        query = query.filter(Comment.section_start == section_start)

    if section_end is not None:
        query = query.filter(Comment.section_end == section_end)

    codes = [code.strip() for code in tags or [] if code.strip()]
    if codes:
        tagged = (
            select(comment_tags.c.comment_id)
            .join(Tag, Tag.id == comment_tags.c.tag_id)
            .where(Tag.code.in_(codes))
        )
        query = query.filter(Comment.id.in_(tagged))

    if sort == "helpful":
        query = query.order_by(
            (Comment.interactions_positive - Comment.interactions_negative).desc(),
            Comment.created_at.desc(),
            Comment.id.desc(),
        )
    else:
        query = query.order_by(Comment.created_at.desc(), Comment.id.desc())

    offset = (page - 1) * limit
    comments = query.offset(offset).limit(limit).all()

    fill_my_reaction(db, comments, client_id)
    return comments


REACTION_VALUES = {"positive": 1, "negative": -1}
REACTION_NAMES = {1: "positive", -1: "negative"}


def fill_my_reaction(db: Session, comments: list[Comment], client_id: str | None):
    """Set comment.my_reaction for the device that made the request."""
    if not client_id or not comments:
        return

    reactions = db.scalars(
        select(CommentReaction).where(
            CommentReaction.client_id == client_id,
            CommentReaction.comment_id.in_([comment.id for comment in comments]),
        )
    )
    by_comment = {reaction.comment_id: reaction.value for reaction in reactions}

    for comment in comments:
        comment.my_reaction = REACTION_NAMES.get(by_comment.get(comment.id))


def refresh_interaction_counts(db: Session, comment: Comment):
    """Recount the cached totals from comment_reactions."""
    positive, negative = db.execute(
        select(
            func.count().filter(CommentReaction.value == 1),
            func.count().filter(CommentReaction.value == -1),
        ).where(CommentReaction.comment_id == comment.id)
    ).one()

    comment.interactions_positive = positive
    comment.interactions_negative = negative


def interact_with_comment(
    db: Session,
    comment_id: int,
    interaction_type: str,
    client_id: str,
):
    """Set, change or remove the reaction of one device to a comment.

    interaction_type: "positive", "negative" or "remove". Sending the same
    reaction twice changes nothing, so a device counts at most once.
    """
    comment = db.get(Comment, comment_id)

    if not comment:
        raise HTTPException(
            status_code=404,
            detail="Comment not found",
        )

    if interaction_type not in ("positive", "negative", "remove"):
        raise HTTPException(
            status_code=400,
            detail="Invalid interaction type",
        )

    client_id = client_id.strip()
    if not client_id:
        raise HTTPException(
            status_code=422,
            detail="X-Client-Id header is required",
        )

    reaction = db.get(CommentReaction, (comment_id, client_id))

    if interaction_type == "remove":
        if reaction is not None:
            db.delete(reaction)
    elif reaction is None:
        db.add(CommentReaction(
            comment_id=comment_id,
            client_id=client_id,
            value=REACTION_VALUES[interaction_type],
        ))
    else:
        reaction.value = REACTION_VALUES[interaction_type]

    db.flush()
    refresh_interaction_counts(db, comment)
    db.commit()
    db.refresh(comment)

    fill_my_reaction(db, [comment], client_id)
    return comment
