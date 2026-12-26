"""User, Auth, and CourseMember schemas matching docs/API_CONTRACT.md §1.1 & §2."""

from enum import Enum
from typing import List, Optional
from pydantic import Field
from app.schemas.common import BaseSchema


class UserRole(str, Enum):
    """Vai trò hệ thống."""
    GIANG_VIEN = "giang_vien"
    HOI_DONG = "hoi_dong"
    ADMIN = "admin"


class CourseRole(str, Enum):
    """Vai trò trong phạm vi từng học phần."""
    CHU_TRI = "chu_tri"
    BIEN_SOAN = "bien_soan"
    CHU_TICH = "chu_tich"
    PHAN_BIEN = "phan_bien"
    THU_KY = "thu_ky"
    UY_VIEN = "uy_vien"


class User(BaseSchema):
    """Thông tin người dùng hệ thống."""
    id: int
    username: str
    full_name: str
    email: Optional[str] = None
    don_vi: Optional[str] = None
    hoc_ham_hoc_vi: Optional[str] = None
    role: UserRole
    is_active: bool = True
    is_demo: bool = False


class UserCreateRequest(BaseSchema):
    """Payload tạo tài khoản người dùng (ADMIN)."""
    username: str = Field(..., min_length=3, max_length=64)
    password: str = Field(..., min_length=8)
    full_name: str = Field(..., min_length=1, max_length=255)
    email: Optional[str] = None
    don_vi: Optional[str] = None
    hoc_ham_hoc_vi: Optional[str] = None
    role: UserRole


class UserUpdateRequest(BaseSchema):
    """Payload cập nhật tài khoản người dùng (ADMIN)."""
    full_name: Optional[str] = None
    email: Optional[str] = None
    don_vi: Optional[str] = None
    hoc_ham_hoc_vi: Optional[str] = None
    role: Optional[UserRole] = None
    is_active: Optional[bool] = None
    reset_password: Optional[str] = Field(default=None, min_length=8)


class LoginRequest(BaseSchema):
    """Payload đăng nhập."""
    username: str
    password: str


class AuthTokenResponse(BaseSchema):
    """Phản hồi đăng nhập thành công."""
    user: User
    access_token: str
    csrf_token: str


class AuthMeResponse(BaseSchema):
    """Phản hồi thông tin phiên hiện tại."""
    user: User
    csrf_token: str


class CourseMember(BaseSchema):
    """Thành viên được phân công vào học phần."""
    id: int
    course_id: int
    user_id: int
    username: str
    full_name: str
    don_vi: Optional[str] = None
    hoc_ham_hoc_vi: Optional[str] = None
    course_role: CourseRole


class CourseMemberAssignment(BaseSchema):
    """Một mục phân công thành viên học phần."""
    user_id: int
    course_role: CourseRole


class CourseMembersUpdateRequest(BaseSchema):
    """Payload cập nhật danh sách thành viên học phần."""
    members: List[CourseMemberAssignment] = Field(default_factory=list)
