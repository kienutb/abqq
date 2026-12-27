"""Authentication, user bootstrap, and course member management services."""

from app.services.auth.service import (
    authenticate_user,
    create_user_account,
    ensure_initial_users,
    list_course_members,
    list_users,
    replace_course_members,
    update_user_account,
    user_model_to_schema,
)
from app.services.auth.bootstrap import bootstrap_admin_user

__all__ = [
    "authenticate_user",
    "bootstrap_admin_user",
    "create_user_account",
    "ensure_initial_users",
    "list_course_members",
    "list_users",
    "replace_course_members",
    "update_user_account",
    "user_model_to_schema",
]
