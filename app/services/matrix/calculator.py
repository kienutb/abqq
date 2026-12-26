"""Pure Python deterministic Matrix Calculator using Largest Remainder (Hamilton/Hare Method).
SPEC N3, N4, N5, N6 & AGENTS.md N5: No LLM calculation, 100% deterministic code.
"""

from typing import Any, Dict, List, Optional, Tuple
from app.core.config import get_app_config
from app.core.errors import MatrixConstraintException, AQBBException
from app.schemas.common import BloomLevel
from app.schemas.matrix import Matrix, MatrixRow, MatrixType, MatrixStatus
from app.schemas.module import ModuleItem

app_config = get_app_config()

BLOOM_ORDER: List[str] = [
    BloomLevel.NHO.value,
    BloomLevel.HIEU.value,
    BloomLevel.VAN_DUNG.value,
    BloomLevel.PHAN_TICH.value,
    BloomLevel.DANH_GIA.value,
    BloomLevel.SANG_TAO.value,
]


def _largest_remainder_distribution(
    total_items: int,
    weights: List[float],
    tie_break_keys: Optional[List[Tuple]] = None
) -> List[int]:
    """Phân bổ số lượng nguyên theo thuật toán Largest Remainder (Hamilton/Hare).
    Đảm bảo tổng các phần tử nguyên đầu ra luôn bằng đúng total_items.
    """
    if total_items <= 0 or not weights:
        return [0] * len(weights)

    total_weight = sum(weights)
    if total_weight <= 0:
        # Nếu tổng trọng số = 0, chia đều
        base = total_items // len(weights)
        rem = total_items % len(weights)
        res = [base] * len(weights)
        for i in range(rem):
            res[i] += 1
        return res

    # 1. Tính hạn ngạch chính xác (Quota) và lấy phần nguyên (Floor)
    quotas = [(total_items * w) / total_weight for w in weights]
    floors = [int(q) for q in quotas]
    remainders = [q - f for q, f in zip(quotas, floors)]

    allocated_sum = sum(floors)
    discrepancy = total_items - allocated_sum

    # 2. Xử lý tie-break ổn định: sắp xếp theo phần dư giảm dần
    # tie_break_keys: danh sách khóa phụ (ví dụ index, hoặc thứ tự bloom)
    if tie_break_keys is None:
        tie_break_keys = [(i,) for i in range(len(weights))]

    # Sắp xếp các chỉ số: phần dư lớn hơn xếp trước; nếu bằng nhau thì dùng tie_break_key
    sorted_indices = sorted(
        range(len(weights)),
        key=lambda i: (remainders[i],) + tie_break_keys[i],
        reverse=True
    )

    # 3. Phân bổ phần dư (+1 câu cho top discrepancy)
    result = list(floors)
    for idx in range(min(discrepancy, len(weights))):
        result[sorted_indices[idx]] += 1

    return result


def _normalize_percentages(raw_percentages: List[float]) -> List[float]:
    """Chuẩn hóa danh sách tỷ lệ phần trăm để tổng làm tròn luôn đúng 100.0% (SPEC N4)."""
    if not raw_percentages:
        return []

    # Làm tròn 2 chữ số thập phân
    rounded = [round(p, 2) for p in raw_percentages]
    diff = round(100.0 - sum(rounded), 2)

    # Nếu có sai lệch do làm tròn (thường là ±0.01 hoặc ±0.02), bù vào phần tử có sai số lớn nhất
    if abs(diff) > 0.0001:
        errors = [abs(raw_percentages[i] - rounded[i]) for i in range(len(raw_percentages))]
        max_err_idx = errors.index(max(errors))
        rounded[max_err_idx] = round(rounded[max_err_idx] + diff, 2)

    return rounded


class MatrixCalculator:
    """Bộ tính toán ma trận ngân hàng và ma trận cấu trúc đề bằng thuật toán xác định."""

    def __init__(self, bloom_distribution: Optional[Dict[str, float]] = None):
        if bloom_distribution:
            self.bloom_distribution = bloom_distribution
        else:
            bloom_cfg = app_config.bloom.get("default_distribution", {})
            self.bloom_distribution = {
                b: float(bloom_cfg.get(b, 0.0)) for b in BLOOM_ORDER
            }

    def calculate_matrix(
        self,
        matrix_type: MatrixType,
        total_questions: int,
        modules: List[ModuleItem]
    ) -> Matrix:
        """Tính toán ma trận hoàn chỉnh từ số câu tổng và danh sách modules.
        - Bước 1: Phân bổ số câu theo từng module theo tỷ lệ số tiết (Largest Remainder).
        - Bước 2: Phân bổ số câu của từng module sang 6 mức Bloom theo tỷ lệ chuẩn BM-01.
        - Bước 3: Tính toán tổng hàng, tổng cột và tỷ lệ % chuẩn hóa 100.0%.
        """
        if not modules:
            raise AQBBException(code="MODULES_EMPTY", message="Không có module nào để tính ma trận.")

        if total_questions <= 0:
            raise AQBBException(code="INVALID_TOTAL_QUESTIONS", message="Tổng số câu hỏi ma trận phải lớn hơn 0.")

        # Bước 1: Phân bổ câu hỏi cho các module (hàng)
        module_hours = [float(m.so_tiet) for m in modules]
        # Tie-break cho module: số tiết lớn hơn xếp trước, sau đó theo thứ tự ban đầu
        mod_tie_breaks = [(module_hours[i], -i) for i in range(len(modules))]
        module_question_counts = _largest_remainder_distribution(
            total_items=total_questions,
            weights=module_hours,
            tie_break_keys=mod_tie_breaks
        )

        # Bước 2: Phân bổ từng ô Module x Bloom
        bloom_weights = [self.bloom_distribution.get(b, 0.0) for b in BLOOM_ORDER]
        # Tie-break cho bloom: ưu tiên mức Bloom thứ tự trước (Nhớ -> Hiểu -> ...)
        bloom_tie_breaks = [(-idx,) for idx in range(len(BLOOM_ORDER))]

        matrix_rows: List[MatrixRow] = []
        raw_percentages: List[float] = []

        for idx, (m, mod_count) in enumerate(zip(modules, module_question_counts)):
            cell_counts = _largest_remainder_distribution(
                total_items=mod_count,
                weights=bloom_weights,
                tie_break_keys=bloom_tie_breaks
            )

            bloom_dict = {
                b: cell_counts[b_idx] for b_idx, b in enumerate(BLOOM_ORDER)
            }

            row_total = sum(cell_counts)
            raw_pct = (row_total / total_questions) * 100.0
            raw_percentages.append(raw_pct)

            matrix_rows.append(
                MatrixRow(
                    module_id=m.id,
                    clo_ids=m.clo_ids,
                    bloom=bloom_dict,
                    tong=row_total,
                    ti_le=0.0,  # Sẽ được chuẩn hóa ở Bước 3
                )
            )

        # Bước 3: Chuẩn hóa tỷ lệ % chính xác 100.0%
        normalized_pcts = _normalize_percentages(raw_percentages)
        for row, pct in zip(matrix_rows, normalized_pcts):
            row.ti_le = pct

        # Bước 4: Tính tổng các cột Bloom
        tong_cot: Dict[str, int] = {b: 0 for b in BLOOM_ORDER}
        for row in matrix_rows:
            for b in BLOOM_ORDER:
                tong_cot[b] += row.bloom[b]

        tong_cot["tong"] = sum(tong_cot[b] for b in BLOOM_ORDER)

        return Matrix(
            matrix_type=matrix_type,
            tong_cau=total_questions,
            rows=matrix_rows,
            tong_cot=tong_cot,
            ti_le_tong=100.0,
            status=MatrixStatus.DRAFT,
        )

    def recalculate_matrix(self, matrix: Matrix) -> Matrix:
        """Tính toán lại toàn bộ tổng hàng, tổng cột và tỷ lệ % sau khi người dùng sửa tay các ô."""
        total_questions = 0
        raw_percentages: List[float] = []

        # 1. Tính tổng từng hàng
        for row in matrix.rows:
            row_sum = sum(row.bloom.get(b, 0) for b in BLOOM_ORDER)
            row.tong = row_sum
            total_questions += row_sum

        if total_questions == 0:
            matrix.tong_cau = 0
            matrix.tong_cot = {b: 0 for b in BLOOM_ORDER}
            matrix.tong_cot["tong"] = 0
            matrix.ti_le_tong = 0.0
            for r in matrix.rows:
                r.ti_le = 0.0
            return matrix

        matrix.tong_cau = total_questions

        # 2. Tính tỷ lệ % và chuẩn hóa 100.0%
        for row in matrix.rows:
            raw_percentages.append((row.tong / total_questions) * 100.0)

        normalized_pcts = _normalize_percentages(raw_percentages)
        for row, pct in zip(matrix.rows, normalized_pcts):
            row.ti_le = pct

        # 3. Tính tổng từng cột
        tong_cot: Dict[str, int] = {b: 0 for b in BLOOM_ORDER}
        for row in matrix.rows:
            for b in BLOOM_ORDER:
                tong_cot[b] += row.bloom.get(b, 0)
        tong_cot["tong"] = sum(tong_cot[b] for b in BLOOM_ORDER)
        matrix.tong_cot = tong_cot
        matrix.ti_le_tong = 100.0

        return matrix

    @staticmethod
    def validate_matrix_constraints(
        bank_matrix: Matrix,
        exam_matrix: Matrix
    ) -> Tuple[bool, List[str]]:
        """Kiểm tra ràng buộc giữa hai ma trận (SPEC N3 & Skill aqbb-matrix-and-exam-policy):
        - exam_matrix không được vượt bank_matrix theo từng ô (module x bloom).
        - Tổng câu exam_matrix <= Tổng câu bank_matrix.
        """
        errors: List[str] = []

        if exam_matrix.tong_cau > bank_matrix.tong_cau:
            errors.append(
                f"Tổng số câu của exam_matrix ({exam_matrix.tong_cau}) vượt quá quy mô bank_matrix ({bank_matrix.tong_cau})."
            )

        bank_rows_map = {r.module_id: r for r in bank_matrix.rows}

        for exam_row in exam_matrix.rows:
            m_id = exam_row.module_id
            if m_id not in bank_rows_map:
                errors.append(f"Module {m_id} trong exam_matrix không tồn tại trong bank_matrix.")
                continue

            bank_row = bank_rows_map[m_id]
            for b in BLOOM_ORDER:
                e_val = exam_row.bloom.get(b, 0)
                b_val = bank_row.bloom.get(b, 0)
                if e_val > b_val:
                    errors.append(
                        f"Ô (Module {m_id}, Mức {b}) trong exam_matrix ({e_val} câu) vượt quá bank_matrix ({b_val} câu)."
                    )

        return len(errors) == 0, errors

    @classmethod
    def sync_bank_from_exam(
        cls,
        exam_matrix: Matrix,
        bank_total: Optional[int] = None,
        scale_factor: Optional[float] = None,
    ) -> Matrix:
        """Đồng bộ ma trận ngân hàng câu hỏi từ ma trận cấu trúc đề thi.
        Đảm bảo tỉ lệ % các module và các mức Bloom trong ngân hàng câu hỏi
        hoàn toàn tương ứng với ma trận đề thi.
        """
        if not exam_matrix.rows or exam_matrix.tong_cau <= 0:
            raise AQBBException(code="INVALID_EXAM_MATRIX", message="Ma trận đề thi chưa có dữ liệu hợp lệ để đồng bộ.")

        # 1. Xác định tổng số câu ngân hàng đích
        if bank_total is not None and bank_total > 0:
            target_bank = bank_total
        elif scale_factor is not None and scale_factor >= 1.0:
            target_bank = int(round(exam_matrix.tong_cau * scale_factor))
        else:
            target_bank = exam_matrix.tong_cau * 4

        # 2. Nếu target_bank chia hết cho exam_matrix.tong_cau (hệ số nguyên k)
        # thì từng ô của ngân hàng = k * từng ô của đề thi -> Tương ứng 100% không sai lệch
        if target_bank % exam_matrix.tong_cau == 0:
            k = target_bank // exam_matrix.tong_cau
            bank_rows: List[MatrixRow] = []
            raw_percentages: List[float] = []

            for row in exam_matrix.rows:
                b_dict = {b: row.bloom.get(b, 0) * k for b in BLOOM_ORDER}
                row_sum = sum(b_dict.values())
                raw_percentages.append((row_sum / target_bank) * 100.0 if target_bank > 0 else 0.0)
                bank_rows.append(
                    MatrixRow(
                        module_id=row.module_id,
                        clo_ids=list(row.clo_ids),
                        bloom=b_dict,
                        tong=row_sum,
                        ti_le=0.0,
                    )
                )

            normalized_pcts = _normalize_percentages(raw_percentages)
            for r, pct in zip(bank_rows, normalized_pcts):
                r.ti_le = pct

            tong_cot: Dict[str, int] = {b: 0 for b in BLOOM_ORDER}
            for r in bank_rows:
                for b in BLOOM_ORDER:
                    tong_cot[b] += r.bloom[b]
            tong_cot["tong"] = sum(tong_cot[b] for b in BLOOM_ORDER)

            return Matrix(
                matrix_type=MatrixType.BANK_MATRIX,
                tong_cau=target_bank,
                rows=bank_rows,
                tong_cot=tong_cot,
                ti_le_tong=100.0,
                status=MatrixStatus.DRAFT,
            )

        # 3. Nếu không chia hết nguyên, dùng thuật toán Largest Remainder phân bổ theo tỷ lệ từng ô
        cell_keys: List[Tuple[str, str]] = []
        cell_weights: List[float] = []
        for row in exam_matrix.rows:
            for b in BLOOM_ORDER:
                cell_keys.append((row.module_id, b))
                cell_weights.append(float(row.bloom.get(b, 0)))

        distributed_counts = _largest_remainder_distribution(
            total_items=target_bank,
            weights=cell_weights,
        )

        counts_map: Dict[Tuple[str, str], int] = {}
        for (m_id, b), count in zip(cell_keys, distributed_counts):
            counts_map[(m_id, b)] = count

        bank_rows = []
        raw_percentages = []
        for row in exam_matrix.rows:
            b_dict = {b: counts_map.get((row.module_id, b), 0) for b in BLOOM_ORDER}
            row_sum = sum(b_dict.values())
            raw_percentages.append((row_sum / target_bank) * 100.0 if target_bank > 0 else 0.0)
            bank_rows.append(
                MatrixRow(
                    module_id=row.module_id,
                    clo_ids=list(row.clo_ids),
                    bloom=b_dict,
                    tong=row_sum,
                    ti_le=0.0,
                )
            )

        normalized_pcts = _normalize_percentages(raw_percentages)
        for r, pct in zip(bank_rows, normalized_pcts):
            r.ti_le = pct

        tong_cot = {b: 0 for b in BLOOM_ORDER}
        for r in bank_rows:
            for b in BLOOM_ORDER:
                tong_cot[b] += r.bloom[b]
        tong_cot["tong"] = sum(tong_cot[b] for b in BLOOM_ORDER)

        return Matrix(
            matrix_type=MatrixType.BANK_MATRIX,
            tong_cau=target_bank,
            rows=bank_rows,
            tong_cot=tong_cot,
            ti_le_tong=100.0,
            status=MatrixStatus.DRAFT,
        )

    @classmethod
    def sync_exam_from_bank(
        cls,
        bank_matrix: Matrix,
        exam_total: Optional[int] = None,
    ) -> Matrix:
        """Đồng bộ ma trận cấu trúc đề thi từ ma trận ngân hàng câu hỏi."""
        if not bank_matrix.rows or bank_matrix.tong_cau <= 0:
            raise AQBBException(code="INVALID_BANK_MATRIX", message="Ma trận ngân hàng chưa có dữ liệu hợp lệ.")

        target_exam = exam_total if (exam_total and exam_total > 0) else 40

        cell_keys: List[Tuple[str, str]] = []
        cell_weights: List[float] = []
        for row in bank_matrix.rows:
            for b in BLOOM_ORDER:
                cell_keys.append((row.module_id, b))
                cell_weights.append(float(row.bloom.get(b, 0)))

        distributed_counts = _largest_remainder_distribution(
            total_items=target_exam,
            weights=cell_weights,
        )

        counts_map: Dict[Tuple[str, str], int] = {}
        for (m_id, b), count in zip(cell_keys, distributed_counts):
            counts_map[(m_id, b)] = count

        exam_rows = []
        raw_percentages = []
        for row in bank_matrix.rows:
            b_dict = {b: counts_map.get((row.module_id, b), 0) for b in BLOOM_ORDER}
            row_sum = sum(b_dict.values())
            raw_percentages.append((row_sum / target_exam) * 100.0 if target_exam > 0 else 0.0)
            exam_rows.append(
                MatrixRow(
                    module_id=row.module_id,
                    clo_ids=list(row.clo_ids),
                    bloom=b_dict,
                    tong=row_sum,
                    ti_le=0.0,
                )
            )

        normalized_pcts = _normalize_percentages(raw_percentages)
        for r, pct in zip(exam_rows, normalized_pcts):
            r.ti_le = pct

        tong_cot = {b: 0 for b in BLOOM_ORDER}
        for r in exam_rows:
            for b in BLOOM_ORDER:
                tong_cot[b] += r.bloom[b]
        tong_cot["tong"] = sum(tong_cot[b] for b in BLOOM_ORDER)

        return Matrix(
            matrix_type=MatrixType.EXAM_MATRIX,
            tong_cau=target_exam,
            rows=exam_rows,
            tong_cot=tong_cot,
            ti_le_tong=100.0,
            status=MatrixStatus.DRAFT,
        )



def recalculate_matrix_totals(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Tính toán lại toàn bộ tổng hàng và tỷ lệ % cho danh sách dictionary rows."""
    total_questions = 0
    raw_percentages: List[float] = []

    for r in rows:
        bloom_dict = r.get("bloom", {})
        row_sum = sum(bloom_dict.get(b, 0) for b in BLOOM_ORDER)
        r["tong"] = row_sum
        total_questions += row_sum

    if total_questions == 0:
        for r in rows:
            r["ti_le"] = 0.0
        return {"rows": rows, "tong_cau": 0, "ti_le_tong": 0.0}

    for r in rows:
        raw_percentages.append((r["tong"] / total_questions) * 100.0)

    normalized_pcts = _normalize_percentages(raw_percentages)
    for r, pct in zip(rows, normalized_pcts):
        r["ti_le"] = pct

    return {
        "rows": rows,
        "tong_cau": total_questions,
        "ti_le_tong": 100.0,
    }


