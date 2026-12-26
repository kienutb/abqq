"""Thread-safe & transaction-safe Question ID generator conforming to SPEC N14."""

import asyncio
import re
import threading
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

# Khóa đồng bộ theo từng course_id (cả asyncio lẫn threading) để đảm bảo atomic sequence allocation
_course_locks: Dict[int, asyncio.Lock] = {}
_global_lock = asyncio.Lock()
_sync_course_locks: Dict[int, threading.Lock] = {}
_sync_global_lock = threading.Lock()
_CODE_SEQ_RE = re.compile(r"^C\d+-\d+-(\d+)$", re.IGNORECASE)


def _get_sync_course_lock(course_id: int) -> threading.Lock:
    with _sync_global_lock:
        if course_id not in _sync_course_locks:
            _sync_course_locks[course_id] = threading.Lock()
        return _sync_course_locks[course_id]


async def _get_course_lock(course_id: int) -> asyncio.Lock:
    """Lấy hoặc tạo async lock riêng cho từng học phần."""
    async with _global_lock:
        if course_id not in _course_locks:
            _course_locks[course_id] = asyncio.Lock()
        return _course_locks[course_id]


def _get_max_sequence_from_db(course_id: int, db: Session) -> int:
    """Truy vấn số thứ tự lớn nhất hiện có trong DB và các bản ghi chưa flush của session hiện tại."""
    max_seq = 0

    records = db.query(QuestionModel.ma).filter_by(course_id=course_id).all()
    for (ma,) in records:
        if not ma:
            continue
        match = _CODE_SEQ_RE.match(str(ma).strip())
        if match:
            seq_val = int(match.group(1))
            if seq_val > max_seq:
                max_seq = seq_val

    # Kiểm tra thêm các đối tượng mới vừa add vào session nhưng chưa commit/flush
    for obj in getattr(db, "new", ()):
        if isinstance(obj, QuestionModel) and obj.course_id == course_id and obj.ma:
            match = _CODE_SEQ_RE.match(str(obj.ma).strip())
            if match:
                seq_val = int(match.group(1))
                if seq_val > max_seq:
                    max_seq = seq_val

    return max_seq


class QuestionIdAllocator:
    """Bộ cấp phát mã câu hỏi tăng dần bất biến và an toàn luồng (SPEC N14)."""

    @classmethod
    def _resolve_bloom_int(cls, bloom_level: str) -> int:
        b_norm = str(bloom_level).strip().lower()
        if b_norm in BLOOM_NAME_TO_INT:
            val = BLOOM_NAME_TO_INT[b_norm]
            if 1 <= val <= 6:
                return val
        raise ValueError(f"Mức Bloom không hợp lệ cho mã câu hỏi (yêu cầu 1..6): {bloom_level}")

    @classmethod
    def allocate_ids_sync(
        cls,
        course_id: int,
        ma_kien_thuc: str,
        bloom_level: str,
        count: int,
        db: Session,
    ) -> list[str]:
        """Cấp phát đồng bộ danh sách mã câu hỏi liên tiếp, an toàn đa luồng."""
        if count <= 0:
            return []

        mk = ma_kien_thuc.strip().upper()
        if not mk.startswith("C"):
            mk = f"C{mk}"

        bloom_int = cls._resolve_bloom_int(bloom_level)

        sync_lock = _get_sync_course_lock(course_id)
        with sync_lock:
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
