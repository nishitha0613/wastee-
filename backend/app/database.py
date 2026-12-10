import json
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import declarative_base, sessionmaker
from app.config import get_settings

settings = get_settings()

db_url = settings.DATABASE_URL
if db_url.startswith("postgres://"):
    db_url = db_url.replace("postgres://", "postgresql://", 1)

is_sqlite = db_url.startswith("sqlite")

engine_kwargs = {"echo": False}

if is_sqlite:
    engine_kwargs["connect_args"] = {"check_same_thread": False}
else:
    engine_kwargs["pool_pre_ping"] = True
    engine_kwargs["pool_size"] = 10
    engine_kwargs["max_overflow"] = 20

engine = create_engine(db_url, **engine_kwargs)


@event.listens_for(Engine, "connect")
def set_sqlite_pragma(dbapi_connection, connection_record):
    """Enforce foreign key constraints on SQLite connections."""
    if is_sqlite:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def seed_knowledge_base_if_empty() -> None:
    """Idempotently populate item_knowledge_base from JSON if the table is empty."""
    from app.models.item_knowledge_base import ItemKnowledgeBase
    from app.services.knowledge_base import load_kb_items_from_json

    db = SessionLocal()
    try:
        if db.query(ItemKnowledgeBase.id).first() is not None:
            return
        items = load_kb_items_from_json()
        if not items:
            return
        rows = [
            ItemKnowledgeBase(
                slug=item["slug"],
                item_name=item["item_name"],
                aliases=json.dumps(item.get("aliases", [])),
                fine_class=item["fine_class"],
                waste_type=item["waste_type"],
                category=item["category"],
                india_bin=item["india_bin"],
                recommended_bin=item["recommended_bin"],
                subtype=item.get("subtype"),
                do_steps=json.dumps(item.get("do_steps", [])),
                dont_steps=json.dumps(item.get("dont_steps", [])),
                recyclable=bool(item.get("recyclable", True)),
                is_hazardous=bool(item.get("is_hazardous", False)),
                india_notes=item.get("india_notes"),
                environmental_impact=item.get("environmental_impact"),
            )
            for item in items
        ]
        db.add_all(rows)
        db.commit()
    except Exception:
        db.rollback()
    finally:
        db.close()


def init_db():
    """Create all database tables defined in app.models."""
    import app.models  # noqa: F401

    Base.metadata.create_all(bind=engine)


def drop_db():
    """Drop all database tables (useful for test resets)."""
    import app.models  # noqa: F401

    Base.metadata.drop_all(bind=engine)
