from datetime import date, datetime, time

from pydantic import BaseModel, ConfigDict, field_validator


class TagOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    code: str
    label: str


class CommentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    body: str
    bus_line_id: str

    section_start: int | None
    section_end: int | None

    observed_date: date | None
    observed_time: time | None

    interactions_positive: int
    interactions_negative: int

    created_at: datetime

    # Tag codes, e.g. ["atraso", "lotado"].
    tags: list[str]

    # Reaction of the device that sent X-Client-Id: "positive",
    # "negative" or null (no reaction, or no header sent).
    my_reaction: str | None = None

    @field_validator("tags", mode="before")
    @classmethod
    def tag_codes(cls, tags):
        return [tag if isinstance(tag, str) else tag.code for tag in tags]
