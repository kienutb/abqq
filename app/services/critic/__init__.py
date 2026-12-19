"""Critic and Auto-Repair package for AQBB."""

from app.services.critic.bloom_evaluator import BloomEvaluator
from app.services.critic.duplicate import DuplicateDetector, calculate_cosine_similarity
from app.services.critic.pipeline import CriticPipeline, save_critic_result_to_db
from app.services.critic.repairer import AutoRepairer
from app.services.critic.solver import IndependentSolver
from app.services.critic.structural import validate_question_structure

__all__ = [
    "CriticPipeline",
    "IndependentSolver",
    "DuplicateDetector",
    "calculate_cosine_similarity",
    "BloomEvaluator",
    "validate_question_structure",
    "AutoRepairer",
    "save_critic_result_to_db",
]

