from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker, Session
from collections.abc import Generator

DATABASE_URL = "sqlite:///db"

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False},
)



# SQLite only checks foreign keys when this is turned on, per connection.
@event.listens_for(engine, "connect")
def enable_sqlite_foreign_keys(dbapi_connection, connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys = ON")
    cursor.close()


SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    expire_on_commit=False,
)

def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()