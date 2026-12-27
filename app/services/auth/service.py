"""Auth business logic: user bootstrap, login verification, user CRUD, and course_members RBAC."""

from typing import List, Optional
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AQBBException, EntityNotFoundException
from app.core.logging import get_logger
from app.core.security import hash_password, verify_password
from app.models.course import CourseModel
from app.models.proposal import AuditLogModel
from app.models.user import CourseMemberModel, UserModel
from app.schemas.user import (
    CourseMember,
    CourseMemberAssignment,
    CourseRole,
    User,
    UserCreateRequest,
    UserRole,
    UserUpdateRequest,
)

logger = get_logger(__name__)


def user_model_to_schema(model: UserModel) -> User:
    """Chuyển UserModel sang Pydantic schema User."""
    return User(
        id=model.id,
        username=model.username,
        full_name=model.full_name,
        email=model.email,
        don_vi=model.don_vi,
        hoc_ham_hoc_vi=model.hoc_ham_hoc_vi,
        role=UserRole(model.role),
        is_active=bool(model.is_active),
        is_demo=bool(model.is_demo),
    )


def ensure_initial_users(db: Session) -> None:
    """Khởi tạo tài khoản ban đầu khi bảng users đang rỗng:
    - Nếu SEED_DEMO_USERS=true: seed các tài khoản [DEMO] (is_demo=True).
    - Nếu SEED_DEMO_USERS=false: tuyệt đối KHÔNG seed [DEMO]; chỉ tạo admin nếu có ADMIN_USERNAME & ADMIN_PASSWORD.
    """
    if db.query(UserModel.id).first() is not None:
        return

    settings = get_settings()
    created_any = False

    admin_username = (settings.ADMIN_USERNAME or "").strip()
    admin_password = (settings.ADMIN_PASSWORD or "").strip()
    if admin_username and admin_password:
        db.add(
            UserModel(
                username=admin_username,
                password_hash=hash_password(admin_password),
                full_name="Quản trị hệ thống",
                role=UserRole.ADMIN.value,
                is_active=True,
                is_demo=False,
            )
        )
        created_any = True

    if settings.SEED_DEMO_USERS:
        demo_accounts = [
            (
                "admin_demo",
                "AdminDemo@123",
                "[DEMO] Quản trị viên Hệ thống",
                "Phòng Khảo thí & ĐBCL",
                "ThS.",
                UserRole.ADMIN.value,
            ),
            (
                "gv_demo",
                "GvDemo@123",
                "[DEMO] Giảng viên Biên soạn",
                "Khoa Công nghệ Thông tin",
                "TS.",
                UserRole.GIANG_VIEN.value,
            ),
            (
                "hd_demo",
                "HdDemo@123",
                "[DEMO] Thành viên Hội đồng",
                "Hội đồng Nghiệm thu",
                "PGS.TS.",
                UserRole.HOI_DONG.value,
            ),
        ]
        for uname, pwd, fname, don_vi, hhhv, role in demo_accounts:
            if uname == admin_username:
                continue
            db.add(
                UserModel(
                    username=uname,
                    password_hash=hash_password(pwd),
                    full_name=fname,
                    don_vi=don_vi,
                    hoc_ham_hoc_vi=hhhv,
                    role=role,
                    is_active=True,
                    is_demo=True,
                )
            )
            created_any = True

    if created_any:
        db.commit()
        logger.info("Đã khởi tạo tài khoản ban đầu cho hệ thống (seed_demo=%s).", settings.SEED_DEMO_USERS)


def authenticate_user(username: str, password: str, db: Session) -> UserModel:
    """Xác thực tài khoản đăng nhập bằng Argon2."""
    ensure_initial_users(db)

    clean_username = (username or "").strip()
    user = db.query(UserModel).filter_by(username=clean_username).first()
    if not user or not verify_password(password, user.password_hash):
        raise AQBBException(
            code="UNAUTHORIZED",
            message="Tên đăng nhập hoặc mật khẩu không chính xác.",
            status_code=401,
        )
    if not user.is_active:
        raise AQBBException(
            code="FORBIDDEN",
            message="Tài khoản đã bị vô hiệu hóa. Vui lòng liên hệ quản trị viên.",
            status_code=403,
        )
    return user


def list_users(db: Session, role: Optional[UserRole] = None, q: Optional[str] = None) -> List[User]:
    """Lấy danh sách tài khoản người dùng (có lọc theo role và từ khóa)."""
    ensure_initial_users(db)
    query = db.query(UserModel)
    if role is not None:
        query = query.filter(UserModel.role == role.value)
    if q and q.strip():
        kw = f"%{q.strip()}%"
        query = query.filter(
            or_(
                UserModel.username.ilike(kw),
                UserModel.full_name.ilike(kw),
                UserModel.email.ilike(kw),
                UserModel.don_vi.ilike(kw),
            )
        )
    records = query.order_by(UserModel.id.asc()).all()
    return [user_model_to_schema(u) for u in records]


def create_user_account(req: UserCreateRequest, db: Session, actor: str = "admin") -> User:
    """Tạo tài khoản người dùng mới."""
    existing = db.query(UserModel).filter_by(username=req.username).first()
    if existing:
        raise AQBBException(
            code="USER_CONFLICT",
            message=f"Tên đăng nhập '{req.username}' đã tồn tại.",
            status_code=409,
        )

    user = UserModel(
        username=req.username,
        password_hash=hash_password(req.password),
        full_name=req.full_name,
        email=req.email,
        don_vi=req.don_vi,
        hoc_ham_hoc_vi=req.hoc_ham_hoc_vi,
        role=req.role.value,
        is_active=True,
        is_demo=False,
    )
    db.add(user)
    db.flush()

    db.add(
        AuditLogModel(
            course_id=None,
            entity_type="user",
            entity_id=str(user.id),
            action="create_user",
            after_state={"username": user.username, "role": user.role},
            user_id=actor,
        )
    )
    db.commit()
    db.refresh(user)
    return user_model_to_schema(user)


def update_user_account(user_id: int, req: UserUpdateRequest, db: Session, actor: str = "admin") -> User:
    """Cập nhật thông tin tài khoản người dùng hoặc đặt lại mật khẩu."""
    user = db.query(UserModel).filter_by(id=user_id).first()
    if not user:
        raise EntityNotFoundException("Người dùng", str(user_id))

    before_state = {
        "full_name": user.full_name,
        "role": user.role,
        "is_active": bool(user.is_active),
    }

    if req.full_name is not None:
        user.full_name = req.full_name
    if req.email is not None:
        user.email = req.email
    if req.don_vi is not None:
        user.don_vi = req.don_vi
    if req.hoc_ham_hoc_vi is not None:
        user.hoc_ham_hoc_vi = req.hoc_ham_hoc_vi
    if req.role is not None:
        user.role = req.role.value
    if req.is_active is not None:
        user.is_active = req.is_active
    if req.reset_password is not None:
        user.password_hash = hash_password(req.reset_password)

    db.add(user)
    db.add(
        AuditLogModel(
            course_id=None,
            entity_type="user",
            entity_id=str(user.id),
            action="update_user",
            before_state=before_state,
            after_state={
                "full_name": user.full_name,
                "role": user.role,
                "is_active": bool(user.is_active),
                "password_reset": req.reset_password is not None,
            },
            user_id=actor,
        )
    )
    db.commit()
    db.refresh(user)
    return user_model_to_schema(user)


def list_course_members(course_id: int, db: Session) -> List[CourseMember]:
    """Lấy danh sách thành viên được phân công vào học phần."""
    course = db.query(CourseModel).filter_by(id=course_id).first()
    if not course:
        raise EntityNotFoundException("Học phần", str(course_id))

    rows = (
        db.query(CourseMemberModel, UserModel)
        .join(UserModel, CourseMemberModel.user_id == UserModel.id)
        .filter(CourseMemberModel.course_id == course_id)
        .order_by(CourseMemberModel.id.asc())
        .all()
    )
    return [
        CourseMember(
            id=cm.id,
            course_id=cm.course_id,
            user_id=u.id,
            username=u.username,
            full_name=u.full_name,
            don_vi=u.don_vi,
            hoc_ham_hoc_vi=u.hoc_ham_hoc_vi,
            course_role=CourseRole(cm.course_role),
        )
        for cm, u in rows
    ]


def replace_course_members(
    course_id: int,
    assignments: List[CourseMemberAssignment],
    db: Session,
    actor: str = "admin",
) -> List[CourseMember]:
    """Thay thế danh sách phân công thành viên của học phần."""
    course = db.query(CourseModel).filter_by(id=course_id).first()
    if not course:
        raise EntityNotFoundException("Học phần", str(course_id))

    requested_user_ids = {item.user_id for item in assignments}
    if requested_user_ids:
        existing_users = {
            u.id: u
            for u in db.query(UserModel).filter(UserModel.id.in_(requested_user_ids)).all()
        }
        missing_ids = sorted(requested_user_ids - set(existing_users.keys()))
        if missing_ids:
            raise AQBBException(
                code="USER_NOT_FOUND",
                message=f"Không tìm thấy người dùng với ID: {', '.join(map(str, missing_ids))}",
                status_code=404,
            )

    old_members = [
        {"user_id": m.user_id, "course_role": m.course_role}
        for m in db.query(CourseMemberModel).filter_by(course_id=course_id).all()
    ]

    db.query(CourseMemberModel).filter_by(course_id=course_id).delete()
    db.flush()

    seen_pairs = set()
    new_members_state = []
    for item in assignments:
        pair = (item.user_id, item.course_role.value)
        if pair in seen_pairs:
            continue
        seen_pairs.add(pair)
        db.add(
            CourseMemberModel(
                course_id=course_id,
                user_id=item.user_id,
                course_role=item.course_role.value,
            )
        )
        new_members_state.append({"user_id": item.user_id, "course_role": item.course_role.value})

    db.add(
        AuditLogModel(
            course_id=course_id,
            entity_type="course_member",
            entity_id=str(course_id),
            action="update_course_members",
            before_state={"members": old_members},
            after_state={"members": new_members_state},
            user_id=actor,
        )
    )
    db.commit()
    return list_course_members(course_id, db)
