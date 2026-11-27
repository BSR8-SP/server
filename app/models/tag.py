from sqlalchemy import Column, ForeignKey, Integer, String, Table
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


# Many-to-many link between comments and tags.
comment_tags = Table(
    "comment_tags",
    Base.metadata,
    Column(
        "comment_id",
        Integer,
        ForeignKey("comments.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "tag_id",
        Integer,
        ForeignKey("tags.id"),
        primary_key=True,
        index=True,
    ),
)


class Tag(Base):
    """A predefined tag that a comment can have (e.g. "lotado")."""

    __tablename__ = "tags"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)

    # Stable identifier used by the API and the frontend.
    code: Mapped[str] = mapped_column(String, unique=True, nullable=False)

    # Text shown to the user.
    label: Mapped[str] = mapped_column(String, nullable=False)


# Tags created by init_db when missing. Edit this list to change the options;
# existing tags are never deleted automatically.
DEFAULT_TAGS: list[tuple[str, str]] = [
    ("lotado", "Lotado"),
    ("atraso", "Atraso"),
    ("demora_entre_onibus", "Demora entre ônibus"),
    ("motorista", "Motorista / cobrador"),
    ("seguranca", "Segurança"),
    ("limpeza", "Limpeza"),
    ("acessibilidade", "Acessibilidade"),
    ("ponto_de_onibus", "Ponto de ônibus"),
    ("conforto", "Conforto (ar, bancos)"),
    ("elogio", "Elogio"),
]
