"""Central API router mounting all route modules with global auth enforcement."""

from fastapi import APIRouter, Depends
from app.core.security import get_current_user
from app.api.routes import (
    acceptance,
    agent_chat,
    agent_proposals,
    audit,
    auth,
    backup,
    bank,
    council,
    critic,
    dashboard,
    exam_policy,
    export,
    health,
    llm_keys,
    material,
    matrix,
    modules,
    questions,
    syllabus,
    users,
)

api_router = APIRouter()

# Public routes (health & auth login; auth/logout & auth/me tự áp dụng get_current_user)
api_router.include_router(health.router)
api_router.include_router(auth.router)

# Protected routes (yêu cầu đăng nhập + kiểm tra CSRF khi dùng cookie)
_AUTH_DEPS = [Depends(get_current_user)]

api_router.include_router(users.router, dependencies=_AUTH_DEPS)
api_router.include_router(llm_keys.router, dependencies=_AUTH_DEPS)
api_router.include_router(dashboard.router, dependencies=_AUTH_DEPS)
api_router.include_router(syllabus.router, dependencies=_AUTH_DEPS)
api_router.include_router(exam_policy.router, dependencies=_AUTH_DEPS)
api_router.include_router(modules.router, dependencies=_AUTH_DEPS)
api_router.include_router(matrix.router, dependencies=_AUTH_DEPS)
api_router.include_router(council.router, dependencies=_AUTH_DEPS)
api_router.include_router(material.router, dependencies=_AUTH_DEPS)
api_router.include_router(questions.router, dependencies=_AUTH_DEPS)
api_router.include_router(critic.router, dependencies=_AUTH_DEPS)
api_router.include_router(bank.router, dependencies=_AUTH_DEPS)
api_router.include_router(export.router, dependencies=_AUTH_DEPS)
api_router.include_router(agent_proposals.router, dependencies=_AUTH_DEPS)
api_router.include_router(agent_chat.router, dependencies=_AUTH_DEPS)
api_router.include_router(backup.router, dependencies=_AUTH_DEPS)
api_router.include_router(acceptance.router, dependencies=_AUTH_DEPS)
api_router.include_router(audit.router, dependencies=_AUTH_DEPS)
