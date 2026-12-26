"""Pytest configuration and shared fixtures."""

from typing import Callable, Generator, Optional
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker, Session
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.core.security import create_access_token, hash_password
from app.main import app as fastapi_app
from app.models.user import CourseMemberModel, UserModel

# In-memory SQLite engine for fast, isolated tests
TEST_DATABASE_URL = "sqlite:///:memory:"
test_engine = create_engine(
    TEST_DATABASE_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)


@event.listens_for(test_engine, "connect")
def _set_test_sqlite_pragmas(dbapi_connection, connection_record) -> None:
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA foreign_keys=ON;")
    finally:
        cursor.close()


TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)


def _build_user(
    db: Session,
    username: str,
    role: str = "giang_vien",
    password: str = "TestPass@123",
    full_name: Optional[str] = None,
    is_active: bool = True,
) -> UserModel:
    existing = db.query(UserModel).filter_by(username=username).first()
    if existing is not None:
        return existing
    user = UserModel(
        username=username,
        password_hash=hash_password(password),
        full_name=full_name or f"Test {username}",
        role=role,
        is_active=is_active,
        is_demo=False,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@pytest.fixture(scope="function")
def db_session() -> Generator[Session, None, None]:
    """Tạo mới toàn bộ bảng cho mỗi test case và dọn dẹp sau khi chạy."""
    import importlib

    importlib.import_module("app.models")

    Base.metadata.create_all(bind=test_engine)
    session = TestingSessionLocal()

    def override_get_db():
        try:
            yield session
        finally:
            pass

    fastapi_app.dependency_overrides[get_db] = override_get_db
    try:
        yield session
    finally:
        fastapi_app.dependency_overrides.clear()
        session.close()
        Base.metadata.drop_all(bind=test_engine)


@pytest.fixture(scope="function")
def create_user(db_session: Session) -> Callable[..., UserModel]:
    """Factory tạo user trong db_session cho test RBAC/IDOR."""
    def _create(
        username: str,
        role: str = "giang_vien",
        password: str = "TestPass@123",
        full_name: Optional[str] = None,
        is_active: bool = True,
    ) -> UserModel:
        return _build_user(
            db_session,
            username=username,
            role=role,
            password=password,
            full_name=full_name,
            is_active=is_active,
        )

    return _create


@pytest.fixture(scope="function")
def assign_course_role(db_session: Session) -> Callable[[int, UserModel, str], CourseMemberModel]:
    """Factory gán vai trò học phần (course_members) cho user."""
    def _assign(course_id: int, user: UserModel, course_role: str) -> CourseMemberModel:
        existing = (
            db_session.query(CourseMemberModel)
            .filter_by(course_id=course_id, user_id=user.id, course_role=course_role)
            .first()
        )
        if existing is not None:
            return existing
        member = CourseMemberModel(
            course_id=course_id,
            user_id=user.id,
            course_role=course_role,
        )
        db_session.add(member)
        db_session.commit()
        db_session.refresh(member)
        return member

    return _assign


@pytest.fixture(scope="function")
def auth_headers() -> Callable[[UserModel], dict[str, str]]:
    """Sinh header Authorization Bearer JWT cho user."""
    def _headers(user: UserModel) -> dict[str, str]:
        token = create_access_token(user)
        return {"Authorization": f"Bearer {token}"}

    return _headers


@pytest.fixture(scope="function")
def admin_user(db_session: Session) -> UserModel:
    return _build_user(db_session, username="test_admin", role="admin", full_name="Admin Test")


@pytest.fixture(scope="function")
def gv_user(db_session: Session) -> UserModel:
    return _build_user(db_session, username="test_gv", role="giang_vien", full_name="Giảng viên Test")


@pytest.fixture(scope="function")
def hd_user(db_session: Session) -> UserModel:
    return _build_user(db_session, username="test_hd", role="hoi_dong", full_name="Hội đồng Test")


@pytest.fixture(scope="function")
def anon_client(db_session: Session) -> Generator[TestClient, None, None]:
    """TestClient chưa đăng nhập (dùng kiểm tra 401 UNAUTHORIZED và cookie/CSRF)."""
    with TestClient(fastapi_app) as test_client:
        yield test_client


@pytest.fixture(scope="function")
def client(db_session: Session, admin_user: UserModel) -> Generator[TestClient, None, None]:
    """TestClient đã xác thực mặc định quyền admin cho các luồng nghiệp vụ."""
    token = create_access_token(admin_user)
    with TestClient(fastapi_app, headers={"Authorization": f"Bearer {token}"}) as test_client:
        yield test_client


@pytest.fixture(scope="function")
def admin_client(client: TestClient) -> TestClient:
    return client


@pytest.fixture(scope="function")
def gv_client(db_session: Session, gv_user: UserModel) -> Generator[TestClient, None, None]:
    token = create_access_token(gv_user)
    with TestClient(fastapi_app, headers={"Authorization": f"Bearer {token}"}) as test_client:
        yield test_client


@pytest.fixture(scope="function")
def hd_client(db_session: Session, hd_user: UserModel) -> Generator[TestClient, None, None]:
    token = create_access_token(hd_user)
    with TestClient(fastapi_app, headers={"Authorization": f"Bearer {token}"}) as test_client:
        yield test_client
