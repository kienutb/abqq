"""User management and CourseMember assignment routes (RBAC)."""

from typing import List, Optional
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import require_course_role, require_roles
from app.models.user import UserModel
from app.schemas.user import (
    CourseMember,
    CourseMembersUpdateRequest,
    User,
    UserCreateRequest,
    UserRole,
    UserUpdateRequest,
)
from app.services.auth.service import (
    create_user_account,
    list_course_members,
    list_users,
    replace_course_members,
    update_user_account,
)

router = APIRouter(prefix="/api/v1", tags=["Users & Course Members"])


@router.get("/users", response_model=List[User], status_code=status.HTTP_200_OK)
def list_users_endpoint(
    role: Optional[UserRole] = Query(default=None),
    q: Optional[str] = Query(default=None),
    current_user: UserModel = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> List[User]:
    """Danh sách tài khoản người dùng (ADMIN)."""
    return list_users(db=db, role=role, q=q)


@router.post("/users", response_model=User, status_code=status.HTTP_201_CREATED)
def create_user_endpoint(
    req: UserCreateRequest,
    current_user: UserModel = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> User:
    """Tạo tài khoản người dùng mới (ADMIN)."""
    return create_user_account(req=req, db=db, actor=current_user.username)


@router.put("/users/{user_id}", response_model=User, status_code=status.HTTP_200_OK)
def update_user_endpoint(
    user_id: int,
    req: UserUpdateRequest,
    current_user: UserModel = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> User:
    """Cập nhật thông tin hoặc trạng thái hoạt động người dùng (ADMIN)."""
    return update_user_account(user_id=user_id, req=req, db=db, actor=current_user.username)


@router.get("/courses/{course_id}/members", response_model=List[CourseMember], status_code=status.HTTP_200_OK)
def list_course_members_endpoint(
    course_id: int,
    current_user: UserModel = Depends(require_course_role("giang_vien", "hoi_dong", "admin")),
    db: Session = Depends(get_db),
) -> List[CourseMember]:
    """Danh sách thành viên được phân công vào học phần."""
    return list_course_members(course_id=course_id, db=db)


@router.put("/courses/{course_id}/members", response_model=List[CourseMember], status_code=status.HTTP_200_OK)
def update_course_members_endpoint(
    course_id: int,
    req: CourseMembersUpdateRequest,
    current_user: UserModel = Depends(require_course_role("giang_vien", "admin", allowed_course_roles=("chu_tri",))),
    db: Session = Depends(get_db),
) -> List[CourseMember]:
    """Cập nhật phân công vai trò thành viên học phần (GV chủ trì hoặc ADMIN)."""
    return replace_course_members(
        course_id=course_id,
        assignments=req.members,
        db=db,
        actor=current_user.username,
    )
