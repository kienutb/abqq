"""Export all SQLAlchemy models for Base metadata registry."""

from app.models.base import TimestampMixin
from app.models.course import CourseModel, SyllabusModel
from app.models.matrix import ExamConfigModel, ModuleModel, MatrixModel
from app.models.question import QuestionModel, CriticReportModel
from app.models.proposal import EditProposalModel, AuditLogModel
from app.models.council import CouncilModel
from app.models.material import MaterialModel, MaterialChunkModel

__all__ = [
    "TimestampMixin",
    "CourseModel",
    "SyllabusModel",
    "ExamConfigModel",
    "ModuleModel",
    "MatrixModel",
    "QuestionModel",
    "CriticReportModel",
    "EditProposalModel",
    "AuditLogModel",
    "CouncilModel",
    "MaterialModel",
    "MaterialChunkModel",
]


