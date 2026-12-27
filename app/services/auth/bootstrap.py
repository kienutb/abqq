"""CLI helper to bootstrap an initial admin user safely without seeding demo accounts."""

import argparse
from typing import Optional
from sqlalchemy.orm import Session

from app.core.database import SessionLocal, init_db
from app.core.security import hash_password
from app.models.user import UserModel
from app.schemas.user import UserRole


def bootstrap_admin_user(
    username: str,
    password: str,
    full_name: str = "Quản trị hệ thống",
    db: Optional[Session] = None,
) -> UserModel:
    """Tạo hoặc cập nhật mật khẩu tài khoản admin ban đầu."""
    own_session = db is None
    session = db or SessionLocal()
    try:
        existing = session.query(UserModel).filter_by(username=username.strip()).first()
        if existing:
            existing.password_hash = hash_password(password)
            existing.role = UserRole.ADMIN.value
            existing.is_active = True
            session.add(existing)
            session.commit()
            session.refresh(existing)
            return existing

        admin_user = UserModel(
            username=username.strip(),
            password_hash=hash_password(password),
            full_name=full_name.strip() or "Quản trị hệ thống",
            role=UserRole.ADMIN.value,
            is_active=True,
            is_demo=False,
        )
        session.add(admin_user)
        session.commit()
        session.refresh(admin_user)
        return admin_user
    finally:
        if own_session:
            session.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Bootstrap initial AQBB admin account.")
    parser.add_argument("--username", required=True)
    parser.add_argument("--password", required=True)
    parser.add_argument("--full-name", default="Quản trị hệ thống")
    args = parser.parse_args()

    init_db()
    user = bootstrap_admin_user(args.username, args.password, args.full_name)
    print(f"Bootstrapped admin user id={user.id} username={user.username}")


if __name__ == "__main__":
    main()
