"""Deterministic module operations and validation (SPEC N17)."""

import copy
from typing import Dict, List, Optional, Set, Tuple
from app.core.errors import AQBBException
from app.schemas.module import (
    ModuleItem,
    ModuleRenameOp,
    ModuleAddOp,
    ModuleRemoveOp,
    ModuleSplitOp,
    ModuleMergeOp,
)


def _get_next_knowledge_code(existing_modules: List[ModuleItem]) -> str:
    """Tìm mã kiến thức kế tiếp chưa dùng (C1, C2, C3...)."""
    used_numbers = set()
    for m in existing_modules:
        if m.ma_kien_thuc.startswith("C") and m.ma_kien_thuc[1:].isdigit():
            used_numbers.add(int(m.ma_kien_thuc[1:]))
    next_num = 1
    while next_num in used_numbers:
        next_num += 1
    return f"C{next_num}"


def _get_next_module_id(existing_modules: List[ModuleItem]) -> str:
    """Tìm mã module kế tiếp chưa dùng (M1, M2, M3...)."""
    used_numbers = set()
    for m in existing_modules:
        if m.id.startswith("M") and m.id[1:].isdigit():
            used_numbers.add(int(m.id[1:]))
    next_num = 1
    while next_num in used_numbers:
        next_num += 1
    return f"M{next_num}"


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

    for idx, mod in enumerate(modules, 1):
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

    # Kiểm tra độ bao phủ CLO (CLO Coverage)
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


def add_module(modules: List[ModuleItem], op: ModuleAddOp) -> List[ModuleItem]:
    """Thêm module mới: tự động cấp mã module và mã kiến thức kế tiếp chưa dùng (SPEC N17)."""
    updated = [copy.deepcopy(m) for m in modules]
    new_id = _get_next_module_id(updated)
    new_knowledge_code = _get_next_knowledge_code(updated)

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
    approved_questions_count: int = 0
) -> List[ModuleItem]:
    """Bớt module: chỉ khi module chưa có câu approved. Số tiết được chia lại theo danh sách chỉ định."""
    if approved_questions_count > 0:
        raise AQBBException(
            code="CANNOT_REMOVE_MODULE_WITH_APPROVED_QUESTIONS",
            message=f"Không thể bớt module {op.module_id} vì đã có {approved_questions_count} câu hỏi đã duyệt. "
                    "Vui lòng chuyển các câu hỏi sang module khác hoặc lưu trữ trước.",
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

    # Chuyển CLO phụ trách sang module đích nếu được chỉ định (đảm bảo độ phủ CLO theo SPEC N17)
    if op.transfer_clos_to and target_mod.clo_ids:
        target_dest = next((m for m in remaining if m.id == op.transfer_clos_to), None)
        if target_dest is not None:
            merged_clos = list(dict.fromkeys((target_dest.clo_ids or []) + list(target_mod.clo_ids)))
            target_dest.clo_ids = merged_clos

    # Chia lại số tiết cho các module còn lại
    realloc_targets = op.reallocate_hours_to or [m.id for m in remaining]
    valid_targets = [m for m in remaining if m.id in realloc_targets] or remaining
    hours_per_target = removed_hours // len(valid_targets)
    remainder = removed_hours % len(valid_targets)

    for m in valid_targets:
        extra = hours_per_target + (1 if remainder > 0 else 0)
        m.so_tiet += extra
        if remainder > 0:
            remainder -= 1

    return remaining


def split_module(modules: List[ModuleItem], op: ModuleSplitOp) -> List[ModuleItem]:
    """Tách một module thành hai module. Module đầu giữ mã cũ, module sau nhận mã mới (SPEC N17)."""
    updated: List[ModuleItem] = []
    found = False

    for m in modules:
        if m.id == op.source_module_id:
            found = True
            # Module đầu giữ nguyên ID và mã kiến thức
            part1 = ModuleItem(
                id=m.id,
                ten=op.part1_name.strip(),
                so_tiet=op.part1_hours,
                clo_ids=op.part1_clos,
                noi_dung=op.part1_content,
                ma_kien_thuc=m.ma_kien_thuc,
                nguon_chuong=m.nguon_chuong + [f"Tách phần 1 từ {m.id}"],
            )
            # Module sau nhận mã ID và mã kiến thức mới
            next_id = _get_next_module_id(modules + [part1])
            next_code = _get_next_knowledge_code(modules + [part1])
            part2 = ModuleItem(
                id=next_id,
                ten=op.part2_name.strip(),
                so_tiet=op.part2_hours,
                clo_ids=op.part2_clos,
                noi_dung=op.part2_content,
                ma_kien_thuc=next_code,
                nguon_chuong=m.nguon_chuong + [f"Tách phần 2 từ {m.id}"],
            )
            updated.extend([part1, part2])
        else:
            updated.append(copy.deepcopy(m))

    if not found:
        raise AQBBException(code="MODULE_NOT_FOUND", message=f"Không tìm thấy module nguồn {op.source_module_id}")

    return updated


def merge_modules(modules: List[ModuleItem], op: ModuleMergeOp) -> List[ModuleItem]:
    """Gộp hai hoặc nhiều module thành một: số tiết cộng lại, CLO hợp lại, mã của module đứng đầu được giữ (SPEC N17)."""
    to_merge = [m for m in modules if m.id in op.module_ids]
    if len(to_merge) != len(op.module_ids):
        raise AQBBException(code="MODULE_NOT_FOUND", message="Một hoặc nhiều mã module cần gộp không tồn tại.")

    # Thứ tự theo danh sách module_ids yêu cầu
    ordered_merge = sorted(to_merge, key=lambda m: op.module_ids.index(m.id))
    lead_module = ordered_merge[0]

    total_hours = sum(m.so_tiet for m in ordered_merge)
    merged_clos = list(dict.fromkeys([clo for m in ordered_merge for clo in m.clo_ids]))
    merged_contents = " ; ".join([m.noi_dung for m in ordered_merge if m.noi_dung])
    merged_sources = list(dict.fromkeys([src for m in ordered_merge for src in m.nguon_chuong]))

    merged_item = ModuleItem(
        id=lead_module.id,
        ten=op.merged_name.strip(),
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

