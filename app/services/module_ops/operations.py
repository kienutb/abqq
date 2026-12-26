"""Deterministic module operations and validation (SPEC N17)."""

import copy
from typing import Dict, Iterable, List, Optional, Set, Tuple
from app.core.errors import AQBBException
from app.schemas.module import (
    ModuleAddOp,
    ModuleItem,
    ModuleMergeOp,
    ModuleRemoveOp,
    ModuleRenameOp,
    ModuleSplitOp,
)
from app.services.matrix.calculator import _largest_remainder_distribution


def _extract_numeric_suffix(code: str, prefix: str) -> Optional[int]:
    if not code:
        return None
    cleaned = code.strip().upper()
    if cleaned.startswith(prefix) and cleaned[len(prefix) :].isdigit():
        return int(cleaned[len(prefix) :])
    return None


def _get_next_knowledge_code(
    existing_modules: List[ModuleItem],
    historical_codes: Optional[Iterable[str]] = None,
) -> str:
    """Cấp mã kiến thức đơn điệu tăng (C1, C2, C3...), tuyệt đối không tái sử dụng mã đã xóa (SPEC N17)."""
    max_num = 0
    for m in existing_modules:
        num = _extract_numeric_suffix(m.ma_kien_thuc, "C")
        if num is not None and num > max_num:
            max_num = num
    if historical_codes:
        for code in historical_codes:
            num = _extract_numeric_suffix(code, "C")
            if num is not None and num > max_num:
                max_num = num
    return f"C{max_num + 1}"


def _get_next_module_id(
    existing_modules: List[ModuleItem],
    historical_ids: Optional[Iterable[str]] = None,
) -> str:
    """Cấp mã module đơn điệu tăng (M1, M2, M3...), tuyệt đối không tái sử dụng mã đã xóa (SPEC N17)."""
    max_num = 0
    for m in existing_modules:
        num = _extract_numeric_suffix(m.id, "M")
        if num is not None and num > max_num:
            max_num = num
    if historical_ids:
        for mid in historical_ids:
            num = _extract_numeric_suffix(mid, "M")
            if num is not None and num > max_num:
                max_num = num
    return f"M{max_num + 1}"


def validate_modules(modules: List[ModuleItem], all_clos: List[str]) -> Tuple[bool, List[str]]:
    """Kiểm tra tính hợp lệ của danh sách module theo SPEC N17:
    - Mỗi module có ít nhất một CLO và số tiết > 0.
    - Mọi CLO của học phần phải được ít nhất một module phủ (CLO coverage).
    - Không có hai module trùng tên hoặc trùng mã.
    """
    errors: List[str] = []

    if not modules:
        errors.append("Danh sách module không được rỗng.")
        return False, errors

    seen_ids: Set[str] = set()
    seen_names: Set[str] = set()
    covered_clos: Set[str] = set()

    for mod in modules:
        if mod.id in seen_ids:
            errors.append(f"Mã module bị trùng lặp: {mod.id}")
        seen_ids.add(mod.id)

        clean_name = mod.ten.strip().lower()
        if clean_name in seen_names:
            errors.append(f"Tên module bị trùng lặp: '{mod.ten}'")
        seen_names.add(clean_name)

        if mod.so_tiet <= 0:
            errors.append(f"Module {mod.id} có số tiết ({mod.so_tiet}) không hợp lệ (phải > 0).")

        if not mod.clo_ids:
            errors.append(f"Module {mod.id} chưa được gán bất kỳ CLO nào (mỗi module phải có ít nhất 1 CLO).")
        else:
            for c in mod.clo_ids:
                covered_clos.add(c)

    missing_clos = set(all_clos) - covered_clos
    if missing_clos:
        errors.append(f"Các CLO sau chưa được module nào bao phủ: {', '.join(sorted(missing_clos))}")

    return len(errors) == 0, errors


def rename_module(modules: List[ModuleItem], op: ModuleRenameOp) -> List[ModuleItem]:
    """Đổi tên module: chỉ đổi tên hiển thị, mã kiến thức giữ nguyên (SPEC N17)."""
    updated = [copy.deepcopy(m) for m in modules]
    found = False
    for m in updated:
        if m.id == op.module_id:
            m.ten = op.new_name.strip()
            found = True
            break
    if not found:
        raise AQBBException(code="MODULE_NOT_FOUND", message=f"Không tìm thấy module có mã {op.module_id}")
    return updated


def add_module(
    modules: List[ModuleItem],
    op: ModuleAddOp,
    historical_c_codes: Optional[Iterable[str]] = None,
    historical_m_ids: Optional[Iterable[str]] = None,
) -> List[ModuleItem]:
    """Thêm module mới: tự động cấp mã module và mã kiến thức kế tiếp đơn điệu tăng (SPEC N17)."""
    updated = [copy.deepcopy(m) for m in modules]
    new_id = _get_next_module_id(updated, historical_ids=historical_m_ids)
    new_knowledge_code = _get_next_knowledge_code(updated, historical_codes=historical_c_codes)

    new_item = ModuleItem(
        id=new_id,
        ten=op.ten.strip(),
        so_tiet=op.so_tiet,
        clo_ids=op.clo_ids,
        noi_dung=op.noi_dung,
        ma_kien_thuc=new_knowledge_code,
        nguon_chuong=[f"Thêm mới ({op.ten.strip()})"],
    )
    updated.append(new_item)
    return updated


def remove_module(
    modules: List[ModuleItem],
    op: ModuleRemoveOp,
    approved_questions_count: int = 0,
) -> List[ModuleItem]:
    """Bớt module: chỉ khi module chưa có câu approved.
    Số tiết của module bị bớt mặc định được chia lại theo tỉ lệ số tiết hiện có (Largest Remainder),
    hoặc giảng viên chỉnh thủ công khi reallocate_hours_mode='manual' (SPEC N17).
    """
    if approved_questions_count > 0:
        raise AQBBException(
            code="CANNOT_REMOVE_MODULE_WITH_APPROVED_QUESTIONS",
            message=(
                f"Không thể bớt module {op.module_id} vì đã có {approved_questions_count} câu hỏi đã duyệt. "
                "Vui lòng chuyển các câu hỏi sang module khác hoặc lưu trữ trước."
            ),
            status_code=400,
        )

    target_idx = None
    for idx, m in enumerate(modules):
        if m.id == op.module_id:
            target_idx = idx
            break

    if target_idx is None:
        raise AQBBException(code="MODULE_NOT_FOUND", message=f"Không tìm thấy module {op.module_id}")

    target_mod = modules[target_idx]
    removed_hours = target_mod.so_tiet
    remaining = [copy.deepcopy(m) for idx, m in enumerate(modules) if idx != target_idx]

    if not remaining:
        raise AQBBException(code="CANNOT_EMPTY_MODULES", message="Không thể xóa module cuối cùng của học phần.")

    if op.transfer_clos_to and target_mod.clo_ids:
        target_dest = next((m for m in remaining if m.id == op.transfer_clos_to), None)
        if target_dest is not None:
            merged_clos = list(dict.fromkeys((target_dest.clo_ids or []) + list(target_mod.clo_ids)))
            target_dest.clo_ids = merged_clos

    mode = (op.reallocate_hours_mode or "proportional").strip().lower()
    if mode not in {"proportional", "manual"}:
        raise AQBBException(
            code="INVALID_REALLOCATE_MODE",
            message=f"Chế độ chia lại số tiết không hợp lệ: '{op.reallocate_hours_mode}'.",
            status_code=400,
        )

    realloc_targets = op.reallocate_hours_to or [m.id for m in remaining]
    valid_targets = [m for m in remaining if m.id in realloc_targets] or remaining

    if mode == "manual" and op.manual_hours is not None:
        remaining_map = {m.id: m for m in remaining}
        for mid, delta in op.manual_hours.items():
            if mid not in remaining_map:
                raise AQBBException(
                    code="MODULE_NOT_FOUND",
                    message=f"Module nhận số tiết '{mid}' không tồn tại trong các module còn lại.",
                    status_code=400,
                )
            if int(delta) < 0:
                raise AQBBException(
                    code="INVALID_HOURS_REALLOCATION",
                    message=f"Số tiết cộng thêm cho module {mid} không được âm.",
                    status_code=400,
                )
            remaining_map[mid].so_tiet += int(delta)
    else:
        weights = [float(m.so_tiet) for m in valid_targets]
        tie_breaks = [(float(m.so_tiet), -i) for i, m in enumerate(valid_targets)]
        allocations = _largest_remainder_distribution(
            total_items=removed_hours,
            weights=weights,
            tie_break_keys=tie_breaks,
        )
        for m, extra in zip(valid_targets, allocations):
            m.so_tiet += extra

    return remaining


def split_module(
    modules: List[ModuleItem],
    op: ModuleSplitOp,
    historical_c_codes: Optional[Iterable[str]] = None,
    historical_m_ids: Optional[Iterable[str]] = None,
) -> List[ModuleItem]:
    """Tách một module thành 2 hoặc nhiều module.
    Phần đầu giữ mã cũ, các phần sau nhận mã module và mã kiến thức đơn điệu tăng mới (SPEC N17).
    """
    parts = op.parts or []
    if len(parts) < 2:
        raise AQBBException(
            code="INVALID_SPLIT_PARTS",
            message="Tách module phải tạo ra ít nhất 2 phần.",
            status_code=400,
        )

    updated: List[ModuleItem] = []
    found = False
    c_history = list(historical_c_codes or [])
    m_history = list(historical_m_ids or [])

    for m in modules:
        if m.id == op.source_module_id:
            found = True
            created_parts: List[ModuleItem] = []
            for p_idx, part in enumerate(parts):
                if p_idx == 0:
                    new_id = m.id
                    new_code = m.ma_kien_thuc
                else:
                    pool = modules + created_parts
                    new_id = _get_next_module_id(pool, historical_ids=m_history)
                    new_code = _get_next_knowledge_code(pool, historical_codes=c_history)
                    m_history.append(new_id)
                    c_history.append(new_code)

                created_parts.append(
                    ModuleItem(
                        id=new_id,
                        ten=part.ten.strip(),
                        so_tiet=part.so_tiet,
                        clo_ids=list(part.clo_ids),
                        noi_dung=part.noi_dung,
                        ma_kien_thuc=new_code,
                        nguon_chuong=list(m.nguon_chuong) + [f"Tách phần {p_idx + 1} từ {m.id}"],
                    )
                )
            updated.extend(created_parts)
        else:
            updated.append(copy.deepcopy(m))

    if not found:
        raise AQBBException(code="MODULE_NOT_FOUND", message=f"Không tìm thấy module nguồn {op.source_module_id}")

    return updated


def merge_modules(modules: List[ModuleItem], op: ModuleMergeOp) -> List[ModuleItem]:
    """Gộp hai hoặc nhiều module thành một: số tiết cộng lại, CLO hợp lại, mã của module đầu được giữ (SPEC N17)."""
    to_merge = [m for m in modules if m.id in op.module_ids]
    if len(to_merge) != len(set(op.module_ids)) or len(to_merge) < 2:
        raise AQBBException(code="MODULE_NOT_FOUND", message="Một hoặc nhiều mã module cần gộp không tồn tại.")

    ordered_merge = sorted(to_merge, key=lambda m: op.module_ids.index(m.id))
    lead_module = ordered_merge[0]

    total_hours = sum(m.so_tiet for m in ordered_merge)
    merged_clos = list(dict.fromkeys([clo for m in ordered_merge for clo in m.clo_ids]))
    merged_contents = (
        op.merged_noi_dung.strip()
        if op.merged_noi_dung is not None
        else " ; ".join([m.noi_dung for m in ordered_merge if m.noi_dung])
    )
    merged_sources = list(dict.fromkeys([src for m in ordered_merge for src in m.nguon_chuong]))
    merged_name = (op.merged_name or "").strip() or " + ".join(m.ten for m in ordered_merge)

    merged_item = ModuleItem(
        id=lead_module.id,
        ten=merged_name,
        so_tiet=total_hours,
        clo_ids=merged_clos,
        noi_dung=merged_contents,
        ma_kien_thuc=lead_module.ma_kien_thuc,
        nguon_chuong=merged_sources + [f"Gộp từ {', '.join(op.module_ids)}"],
    )

    updated: List[ModuleItem] = []
    lead_inserted = False
    for m in modules:
        if m.id in op.module_ids:
            if not lead_inserted:
                updated.append(merged_item)
                lead_inserted = True
        else:
            updated.append(copy.deepcopy(m))

    return updated
