"""Central API router mounting all route modules."""

from fastapi import APIRouter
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
    material,
    matrix,
    modules,
    questions,
    syllabus,
    users,
)

api_router = APIRouter()

# Mount auth & user management routes (v2)
api_router.include_router(auth.router)
api_router.include_router(users.router)

# Mount health routes
api_router.include_router(health.router)

# Mount dashboard routes
api_router.include_router(dashboard.router)

# Mount syllabus routes
api_router.include_router(syllabus.router)

# Mount exam policy routes
api_router.include_router(exam_policy.router)

# Mount module management routes
api_router.include_router(modules.router)

# Mount matrix routes
api_router.include_router(matrix.router)

# Mount council routes
api_router.include_router(council.router)

# Mount material routes (Prompt 06 RAG)
api_router.include_router(material.router)

# Mount question routes (Prompt 07 Question Generator)
api_router.include_router(questions.router)

# Mount critic routes (Prompt 08 Critic & Auto-Repair)
api_router.include_router(critic.router)

# Mount bank management routes (Prompt 09 Bank Management)
api_router.include_router(bank.router)

# Mount document export routes (Prompt 10 Word Document Export)
api_router.include_router(export.router)

# Mount agent proposals routes (Prompt 11 Edit Proposals & Agent Tools)
api_router.include_router(agent_proposals.router)

# Mount agent chat routes (Prompt 12 AI Edit Agent & Chat)
api_router.include_router(agent_chat.router)

# Mount backup & restore routes (Prompt 13 Backup & Restore)
api_router.include_router(backup.router)

# Mount acceptance & audit log routes (v2)
api_router.include_router(acceptance.router)
api_router.include_router(audit.router)






