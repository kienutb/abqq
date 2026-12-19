"""Module and CLO Matcher for Material Chunks.

Tuân thủ nguyên tắc AGENTS.md Điều 5:
- Không tự suy diễn module/CLO nếu không có căn cứ rõ ràng từ nội dung.
- Các chunk không chắc chắn phải được gán needs_review = True để người dùng rà soát.
"""

import re
from typing import Dict, List, Optional, Set, Tuple
from app.models.matrix import ModuleModel
from app.services.material.extractor import RawChunk


def _normalize_text(text: str) -> str:
    """Chuẩn hóa văn bản để so khớp từ khóa."""
    return re.sub(r"\s+", " ", text.lower().strip())


def match_chunk_to_module(
    chunk: RawChunk,
    modules: List[ModuleModel],
) -> Tuple[Optional[str], List[str], bool]:
    """Phân tích nội dung chunk để tìm module phù hợp nhất.
    
    Returns:
        (module_id, clo_ids, needs_review)
    """
    if not modules:
        return None, [], True

    norm_text = _normalize_text(chunk.text)
    norm_location = _normalize_text(chunk.page_or_slide)
    
    best_module: Optional[ModuleModel] = None
    best_score = 0
    
    for mod in modules:
        score = 0
        mod_name = _normalize_text(mod.ten or "")
        mod_code = (mod.ma_kien_thuc or "").lower()   # c1, c2...
        mod_id = (mod.module_code or "").lower()      # m1, m2...
        
        # 1. Kiểm tra tiêu đề / vị trí chunk có chứa tên module hoặc chương
        if mod_name and (mod_name in norm_location or mod_name in norm_text[:200]):
            score += 10
            
        # 2. Kiểm tra mã chương / mã kiến thức trong location hoặc đầu text (e.g. "Chương 1", "C1")
        if mod.nguon_chuong:
            for ng in mod.nguon_chuong:
                norm_ng = _normalize_text(ng)
                if norm_ng in norm_location or norm_ng in norm_text[:150]:
                    score += 8

        # 3. Trùng khớp mã module / mã kiến thức
        if mod_code and re.search(rf"\b{re.escape(mod_code)}\b", norm_text[:150]):
            score += 5
        if mod_id and re.search(rf"\b{re.escape(mod_id)}\b", norm_text[:150]):
            score += 5

        # 4. Trùng khớp các từ khóa trong nội dung chi tiết của module
        if mod.noi_dung:
            keywords = [w.strip() for w in re.split(r"[,;.\n]", mod.noi_dung) if len(w.strip()) > 3]
            for kw in keywords[:10]:
                if _normalize_text(kw) in norm_text:
                    score += 2

        if score > best_score:
            best_score = score
            best_module = mod

    # Ngưỡng tin cậy tối thiểu để tự động gán module
    CONFIDENCE_THRESHOLD = 5
    if best_module and best_score >= CONFIDENCE_THRESHOLD:
        return best_module.module_code, (best_module.clo_ids or []), False
    else:
        # Nếu không vượt qua ngưỡng tin cậy, để unassigned và đánh dấu needs_review
        return None, [], True

