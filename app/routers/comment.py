from datetime import date, time

from fastapi import APIRouter, Depends, Header, Query
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.schemas.comment import CommentOut, TagOut
from app.services import comment as comment_service

router = APIRouter(
    prefix="/comments",
    tags=["comment"],
)

@router.get("/tags", response_model=list[TagOut])
def fetch_tags(db: Session = Depends(get_db)):
    """Predefined tags a comment can have."""
    return comment_service.list_tags(db)

@router.post("/add", response_model=CommentOut)
def create_comment(
    db: Session = Depends(get_db),
    body: str = "",
    bus_line_id: str = Query(min_length=1),
    section_start: int | None = Query(default=None),
    section_end: int | None = Query(default=None),
    observed_date: date | None = Query(default=None),
    observed_time: time | None = Query(default=None),
    # Repeat the parameter for several tags: ?tags=lotado&tags=atraso
    tags: list[str] = Query(default=[]),
):
    return comment_service.add_comment(
        db,
        body,
        bus_line_id,
        section_start=section_start,
        section_end=section_end,
        observed_date=observed_date,
        observed_time=observed_time,
        tags=tags,
    )

@router.get("/fetch", response_model=list[CommentOut])
def fetch_comments(
    db: Session = Depends(get_db),
    bus_line_id: str | None = None,
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=10, ge=1, le=100),
    # Comments with at least one of these tags: ?tags=lotado&tags=atraso
    tags: list[str] = Query(default=[]),
    section_start: int | None = Query(default=None),
    section_end: int | None = Query(default=None),
    sort: str = Query(default="newest", pattern="^(newest|helpful)$"),
    # Optional: fills my_reaction for this device.
    x_client_id: str | None = Header(default=None),
):
    return comment_service.fetch_comments(
        db,
        bus_line_id,
        page,
        limit,
        tags=tags,
        section_start=section_start,
        section_end=section_end,
        sort=sort,
        client_id=x_client_id,
    )

@router.post("/interact", response_model=CommentOut)
def interact_with_comment(
    db: Session = Depends(get_db),
    comment_id: int = Query(),
    # "remove" takes back this device's reaction.
    interaction_type: str = Query(
        default="positive",
        pattern="^(positive|negative|remove)$",
    ),
    # Anonymous UUID of the device (no login): one reaction per device.
    x_client_id: str = Header(min_length=1),
):
    return comment_service.interact_with_comment(
        db, comment_id, interaction_type, x_client_id
    )
