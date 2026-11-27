from datetime import date, time

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.comment import Comment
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

    return comments


def interact_with_comment(db: Session, comment_id: int, interaction_type: str):
    comment = db.query(Comment).filter(Comment.id == comment_id).first()

    if not comment:
        raise HTTPException(
            status_code=404,
            detail="Comment not found",
        )
    
    if interaction_type not in ("positive", "negative"):
        raise HTTPException(
            status_code=400,
            detail="Invalid interaction type",
        )

    if interaction_type == "positive":
        comment.interactions_positive += 1
    elif interaction_type == "negative":
        comment.interactions_negative += 1
    else:
        return {"error": "Invalid interaction type"}

    db.commit()
    db.refresh(comment)

    return comment
