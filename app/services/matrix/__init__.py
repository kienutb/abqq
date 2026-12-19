"""Matrix calculation and management package."""

from app.services.matrix.calculator import MatrixCalculator
from app.services.matrix.service import (
    generate_matrices_for_course,
    get_matrices_for_course,
    update_cell_value,
    approve_matrices,
)

__all__ = [
    "MatrixCalculator",
    "generate_matrices_for_course",
    "get_matrices_for_course",
    "update_cell_value",
    "approve_matrices",
]

