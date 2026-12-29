"""Database connection, session management and Base model definition."""

from pathlib import Path
from typing import Generator
from sqlalchemy import create_engine, event, inspect
from sqlalchemy.orm import declarative_base, sessionmaker, Session
from app.core.config import get_settings

settings = get_settings()

# Đảm bảo thư mục data/ tồn tại nếu dùng SQLite
if settings.DATABASE_URL.startswith("sqlite"):
    db_path = settings.DATABASE_URL.replace("sqlite:///", "")
    if db_path and db_path != ":memory:":
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    connect_args = {"check_same_thread": False}
else:
    connect_args = {}

engine = create_engine(
    settings.DATABASE_URL,
    connect_args=connect_args,
    echo=False,
    pool_pre_ping=True,
)


@event.listens_for(engine, "connect")
def _set_sqlite_pragmas(dbapi_connection, connection_record) -> None:
    """Bật khóa ngoại, WAL mode và busy_timeout cho kết nối SQLite."""
    if not settings.DATABASE_URL.startswith("sqlite"):
        return
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA foreign_keys=ON;")
        cursor.execute("PRAGMA journal_mode=WAL;")
        cursor.execute("PRAGMA busy_timeout=5000;")
    finally:
        cursor.close()


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency cung cấp Database Session cho mỗi request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _ensure_course_multi_version_schema(target_engine) -> None:
    """Nâng cấp an toàn bảng courses trên SQLite để hỗ trợ nhiều phiên bản ngân hàng cùng ma_hoc_phan."""
    if not settings.DATABASE_URL.startswith("sqlite"):
        return
    inspector = inspect(target_engine)
    if not inspector.has_table("courses"):
        return

    cols = {c["name"] for c in inspector.get_columns("courses")}
    needs_version_label = "version_label" not in cols

    with target_engine.connect() as conn:
        ddl_row = conn.exec_driver_sql(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='courses'"
        ).fetchone()
        table_ddl = (ddl_row[0] or "").lower() if ddl_row else ""
        idx_rows = conn.exec_driver_sql("PRAGMA index_list('courses')").fetchall()
        has_single_unique = False
        for row in idx_rows:
            idx_name = row[1]
            is_unique = bool(row[2])
            if is_unique:
                idx_cols = [
                    r[2]
                    for r in conn.exec_driver_sql(f"PRAGMA index_info('{idx_name}')").fetchall()
                ]
                if idx_cols == ["ma_hoc_phan"]:
                    has_single_unique = True
                    break
        if "ma_hoc_phan" in table_ddl and "unique (ma_hoc_phan)" in table_ddl:
            has_single_unique = True

    if not needs_version_label and not has_single_unique:
        return

    has_bloom = "bloom_distribution" in cols
    has_created = "created_at" in cols
    has_updated = "updated_at" in cols

    with target_engine.connect() as conn:
        conn.exec_driver_sql("PRAGMA foreign_keys=OFF;")
        try:
            conn.exec_driver_sql("BEGIN;")
            conn.exec_driver_sql("DROP TABLE IF EXISTS courses__new;")
            conn.exec_driver_sql(
                """
                CREATE TABLE courses__new (
                    id INTEGER NOT NULL PRIMARY KEY,
                    ma_hoc_phan VARCHAR(50) NOT NULL,
                    ten_hoc_phan VARCHAR(255) NOT NULL,
                    so_tin_chi INTEGER NOT NULL,
                    doi_tuong VARCHAR(100),
                    bank_version INTEGER NOT NULL DEFAULT 1,
                    version_label VARCHAR(120),
                    bloom_distribution JSON,
                    created_at DATETIME,
                    updated_at DATETIME,
                    CONSTRAINT uq_courses_ma_hoc_phan_bank_version UNIQUE (ma_hoc_phan, bank_version)
                );
                """
            )
            bloom_expr = "bloom_distribution" if has_bloom else "NULL"
            created_expr = "created_at" if has_created else "CURRENT_TIMESTAMP"
            updated_expr = "updated_at" if has_updated else "CURRENT_TIMESTAMP"
            label_expr = "version_label" if not needs_version_label else "NULL"
            conn.exec_driver_sql(
                f"""
                INSERT INTO courses__new (
                    id, ma_hoc_phan, ten_hoc_phan, so_tin_chi, doi_tuong,
                    bank_version, version_label, bloom_distribution, created_at, updated_at
                )
                SELECT
                    id, ma_hoc_phan, ten_hoc_phan, so_tin_chi, doi_tuong,
                    COALESCE(bank_version, 1), {label_expr}, {bloom_expr}, {created_expr}, {updated_expr}
                FROM courses;
                """
            )
            conn.exec_driver_sql("DROP TABLE courses;")
            conn.exec_driver_sql("ALTER TABLE courses__new RENAME TO courses;")
            conn.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_courses_id ON courses (id);")
            conn.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_courses_ma_hoc_phan ON courses (ma_hoc_phan);")
            conn.exec_driver_sql("COMMIT;")
        except Exception:
            conn.exec_driver_sql("ROLLBACK;")
            raise
        finally:
            conn.exec_driver_sql("PRAGMA foreign_keys=ON;")


def _ensure_revision_snapshots_table(target_engine) -> None:
    """Đảm bảo bảng revision_snapshots và revision_targets tồn tại ngay cả trên CSDL SQLite cũ đã có alembic_version."""
    from app.models.acceptance import RevisionSnapshotModel, RevisionTargetModel

    inspector = inspect(target_engine)
    if not inspector.has_table("revision_snapshots"):
        RevisionSnapshotModel.__table__.create(bind=target_engine, checkfirst=True)
    if not inspector.has_table("revision_targets"):
        RevisionTargetModel.__table__.create(bind=target_engine, checkfirst=True)


def init_db() -> None:
    """Khởi tạo bảng dữ liệu khi chưa dùng Alembic (an toàn với Alembic)."""
    import app.models  # noqa: F401

    inspector = inspect(engine)
    if not inspector.has_table("alembic_version"):
        Base.metadata.create_all(bind=engine, checkfirst=True)
    _ensure_course_multi_version_schema(engine)
    _ensure_revision_snapshots_table(engine)
