import io
import shutil
from pathlib import Path
from typing import Generator
import pytest
from PIL import Image
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker, Session

from app.config import get_settings
from app.database import Base, get_db
from app.main import app
from app.models.admin_audit_log import AdminAuditLog
from app.models.classification_feedback import ClassificationFeedback
from app.models.collection_request import CollectionRequest
from app.models.item_knowledge_base import ItemKnowledgeBase
from app.models.user import User, UserRole
from app.models.waste_report import WasteReport
from app.utils.rate_limit import limiter
from app.utils.security import get_password_hash, create_access_token

TEST_DB_FILE = Path(__file__).parent / "test_waste_management.db"
TEST_DATABASE_URL = f"sqlite:///{TEST_DB_FILE.resolve()}"
TEST_UPLOAD_DIR = Path(__file__).parent.parent / "test_uploads"

test_engine = create_engine(
    TEST_DATABASE_URL,
    connect_args={"check_same_thread": False},
    echo=False,
)


@event.listens_for(test_engine, "connect")
def set_sqlite_pragma(dbapi_connection, connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON;")
    cursor.close()


TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)


@pytest.fixture(scope="session", autouse=True)
def setup_test_environment():
    if TEST_DB_FILE.exists():
        TEST_DB_FILE.unlink()
    if TEST_UPLOAD_DIR.exists():
        shutil.rmtree(TEST_UPLOAD_DIR)
    TEST_UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

    settings = get_settings()
    original_upload_dir = settings.UPLOAD_DIR
    settings.UPLOAD_DIR = TEST_UPLOAD_DIR.name

    # Keep general API fixture tests offline and deterministic using ONNX test provider;
    # test_gemini_classifier.py exercises GeminiVisionClassifier and 503 unavailability directly.
    from app.services.waste_classifier import reload_waste_classifier
    reload_waste_classifier(provider_override="onnx")

    Base.metadata.create_all(bind=test_engine)

    yield

    reload_waste_classifier(provider_override="onnx")
    Base.metadata.drop_all(bind=test_engine)
    test_engine.dispose()
    if TEST_DB_FILE.exists():
        try:
            TEST_DB_FILE.unlink()
        except Exception:
            pass
    if TEST_UPLOAD_DIR.exists():
        shutil.rmtree(TEST_UPLOAD_DIR, ignore_errors=True)
    settings.UPLOAD_DIR = original_upload_dir


@pytest.fixture(scope="function")
def db_session() -> Generator[Session, None, None]:
    session = TestingSessionLocal()
    limiter.reset()
    try:
        yield session
    finally:
        session.rollback()
        session.query(AdminAuditLog).delete()
        session.query(ClassificationFeedback).delete()
        session.query(CollectionRequest).delete()
        session.query(WasteReport).delete()
        session.query(ItemKnowledgeBase).delete()
        session.query(User).delete()
        session.commit()
        session.close()
        limiter.reset()


@pytest.fixture(scope="function")
def client(db_session: Session) -> Generator[TestClient, None, None]:
    def override_get_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture
def normal_user(db_session: Session):
    user = User(
        name="Test Regular User",
        email="regular@ecocycle.test",
        password_hash=get_password_hash("Password123!"),
        role=UserRole.USER.value,
        is_active=True,
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)

    token = create_access_token({"sub": str(user.id), "email": user.email, "role": user.role})
    return {
        "user": user,
        "token": token,
        "headers": {"Authorization": f"Bearer {token}"},
    }


@pytest.fixture
def second_user(db_session: Session):
    user = User(
        name="Second Test User",
        email="second@ecocycle.test",
        password_hash=get_password_hash("Password123!"),
        role=UserRole.USER.value,
        is_active=True,
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)

    token = create_access_token({"sub": str(user.id), "email": user.email, "role": user.role})
    return {
        "user": user,
        "token": token,
        "headers": {"Authorization": f"Bearer {token}"},
    }


@pytest.fixture
def admin_user(db_session: Session):
    admin = User(
        name="Test Admin User",
        email="admin@ecocycle.test",
        password_hash=get_password_hash("Admin123!"),
        role=UserRole.ADMIN.value,
        is_active=True,
    )
    db_session.add(admin)
    db_session.commit()
    db_session.refresh(admin)

    token = create_access_token({"sub": str(admin.id), "email": admin.email, "role": admin.role})
    return {
        "user": admin,
        "token": token,
        "headers": {"Authorization": f"Bearer {token}"},
    }


def make_test_image(format="JPEG", color=(34, 139, 34), size=(100, 100)) -> bytes:
    buf = io.BytesIO()
    img = Image.new("RGB", size, color=color)
    img.save(buf, format=format)
    return buf.getvalue()
