"""Thread-safe Question ID generator conforming to SPEC N14."""

import asyncio
import re
from typing import Dict
from sqlalchemy.orm import Session
from app.models.question import QuestionModel

BLOOM_NAME_TO_INT = {
    "nho": 1,
    "hieu": 2,
    "van_dung": 3,
    "phan_tich": 4,
    "danh_gia": 5,
    "sang_tao": 6,
    "1": 1,
    "2": 2,
    "3": 3,
    "4": 4,
    "5": 5,
    "6": 6,
}

# Khóa đồng bộ theo từng course_id để đảm bảo atomic sequence allocation
_course_locks: Dict[int, asyncio.Lock] = {}
_global_lock = asyncio.Lock()


async def _get_course_lock(course_id: int) -> asyncio.Lock:
    """Lấy hoặc tạo lock riêng cho từng học phần."""
    async with _global_lock:
        if course_id not in _course_locks:
            _course_locks[course_id] = asyncio.Lock()
        return _course_locks[course_id]


def _get_max_sequence_from_db(course_id: int, db: Session) -> int:
    """Truy vấn số thứ tự lớn nhất hiện có trong ngân hàng câu hỏi của học phần."""
    records = db.query(QuestionModel.ma).filter_by(course_id=course_id).all()
    max_seq = 0
    pattern = re.compile(r"^C\d+-\d+-(\d+)$")
    for (ma,) in records:
        match = pattern.match(ma)
        if match:
            seq_val = int(match.group(1))
            if seq_val > max_seq:
                max_seq = seq_val
    return max_seq


class QuestionIdAllocator:
    """Bộ cấp phát mã câu hỏi tăng dần bất biến và an toàn luồng (SPEC N14)."""

    @classmethod
    def allocate_ids_sync(
        cls,
        course_id: int,
        ma_kien_thuc: str,
        bloom_level: str,
        count: int,
        db: Session,
    ) -> list[str]:
        """Cấp phát đồng bộ danh sách mã câu hỏi liên tiếp."""
        mk = ma_kien_thuc.strip().upper()
        if not mk.startswith("C"):
            mk = f"C{mk}"

        b_norm = bloom_level.strip().lower()
        bloom_int = BLOOM_NAME_TO_INT.get(b_norm, 1)

        current_max_seq = _get_max_sequence_from_db(course_id, db)
        allocated_ids: list[str] = []
        for i in range(1, count + 1):
            seq_num = current_max_seq + i
            code = f"{mk}-{bloom_int}-{seq_num:03d}"
            allocated_ids.append(code)

        return allocated_ids

    @classmethod
    def allocate_id(cls, db: Session, course_id: int, ma_kien_thuc: str, bloom_level: str) -> str:
        """Cấp phát 1 mã duy nhất (đồng bộ)."""
        return cls.allocate_ids_sync(course_id, ma_kien_thuc, bloom_level, 1, db)[0]

    @classmethod
    async def allocate_ids(
        cls,
        course_id: int,
        ma_kien_thuc: str,
        bloom_level: str,
        count: int,
        db: Session,
    ) -> list[str]:
        """Cấp phát danh sách mã câu hỏi liên tiếp cho một nhóm câu hỏi.
        
        Format: C[m]-[bloom]-[seq:03d] (ví dụ: C1-1-001)
        """
        lock = await _get_course_lock(course_id)
        async with lock:
            return cls.allocate_ids_sync(course_id, ma_kien_thuc, bloom_level, count, db)

