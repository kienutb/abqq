"""User management and CourseMember assignment routes (v2 contract stub for Wave 0; implemented in Wave 1)."""

from typing import List, Optional
from fastapi import APIRouter, Query, status
from app.core.errors import AQBBException
from app.schemas.user import (
    CourseMember,
    CourseMembersUpdateRequest,
    User,
    UserCreateRequest,
    UserRole,
    UserUpdateRequest,
)

router = APIRouter(prefix="/api/v1", tags=["Users & Course Members"])


def _not_implemented() -> AQBBException:
    return AQBBException(
        code="NOT_IMPLEMENTED",
        message="Tính năng quản lý người dùng và phân công học phần đang được hoàn thiện ở Wave 1.",
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
    )


@router.get("/users", response_model=List[User], status_code=status.HTTP_200_OK)
def list_users_endpoint(
    role: Optional[UserRole] = Query(default=None),
    q: Optional[str] = Query(default=None),
) -> List[User]:
    """Danh sách tài khoản người dùng (ADMIN)."""
    raise _not_implemented()


@router.post("/users", response_model=User, status_code=status.HTTP_201_CREATED)
def create_user_endpoint(req: UserCreateRequest) -> User:
    """Tạo tài khoản người dùng mới (ADMIN)."""
    raise _not_implemented()


@router.put("/users/{user_id}", response_model=User, status_code=status.HTTP_200_OK)
def update_user_endpoint(user_id: int, req: UserUpdateRequest) -> User:
    """Cập nhật thông tin hoặc trạng thái hoạt động người dùng (ADMIN)."""
    raise _not_implemented()


@router.get("/courses/{course_id}/members", response_model=List[CourseMember], status_code=status.HTTP_200_OK)
def list_course_members_endpoint(course_id: int) -> List[CourseMember]:
    """Danh sách thành viên được phân công vào học phần."""
    raise _not_implemented()


@router.put("/courses/{course_id}/members", response_model=List[CourseMember], status_code=status.HTTP_200_OK)
def update_course_members_endpoint(course_id: int, req: CourseMembersUpdateRequest) -> List[CourseMember]:
    """Cập nhật phân công vai trò thành viên học phần."""
    raise _not_implemented()
