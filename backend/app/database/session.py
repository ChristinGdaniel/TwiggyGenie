"""Database engine, session factory, and initialization helpers."""

from typing import Generator

from sqlalchemy import Engine, create_engine, event, inspect, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.database.base import Base


def _configure_sqlite_pragma(dbapi_connection, _connection_record) -> None:
    """Enable foreign key constraints on SQLite connections."""
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


def create_db_engine(database_url: str | None = None) -> Engine:
    """Create a SQLAlchemy 2.0 engine configured for SQLite or PostgreSQL."""
    url = database_url or get_settings().DATABASE_URL
    is_sqlite = url.startswith("sqlite")

    connect_args = {"check_same_thread": False} if is_sqlite else {}
    engine = create_engine(
        url,
        connect_args=connect_args,
        pool_pre_ping=not is_sqlite,
        future=True,
    )

    if is_sqlite:
        event.listen(engine, "connect", _configure_sqlite_pragma)

    return engine


engine = create_db_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def _apply_additive_migrations(target: Engine) -> None:
    """Safely add new columns to existing tables on SQLite or PostgreSQL."""
    inspector = inspect(target)
    existing_tables = set(inspector.get_table_names())
    migrations = [
        ("restaurants", "image_url", "VARCHAR(500)"),
        ("dishes", "image_url", "VARCHAR(500)"),
        ("cart_items", "offer_id", "INTEGER"),
        ("cart_items", "original_unit_price", "FLOAT"),
        ("order_items", "offer_id", "INTEGER"),
        ("order_items", "original_unit_price", "FLOAT"),
    ]
    with target.begin() as conn:
        for table_name, col_name, col_type in migrations:
            if table_name not in existing_tables:
                continue
            cols = {c["name"] for c in inspector.get_columns(table_name)}
            if col_name not in cols:
                conn.execute(
                    text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_type}")
                )


def init_db(target_engine: Engine | None = None) -> None:
    """Create all registered tables if they do not exist and apply additive migrations."""
    # Import models so they register with Base.metadata before create_all
    import app.models  # noqa: F401

    target = target_engine or engine
    Base.metadata.create_all(bind=target)
    _apply_additive_migrations(target)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency that yields a scoped database session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
