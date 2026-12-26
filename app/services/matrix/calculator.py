"""Pure Python deterministic Matrix Calculator using 2D Largest Remainder Allocation.
SPEC N3, N4, N5, N6 & AGENTS.md N5: No LLM calculation, 100% deterministic code.
"""

from collections import deque
from typing import Any, Dict, List, Optional, Tuple
from app.core.config import get_app_config
from app.core.errors import AQBBException
from app.schemas.common import BloomLevel
from app.schemas.matrix import Matrix, MatrixRow, MatrixStatus, MatrixType
from app.schemas.module import ModuleItem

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
    tie_break_keys: Optional[List[Tuple]] = None,
) -> List[int]:
    """Phân bổ số lượng nguyên theo thuật toán Largest Remainder (Hamilton/Hare).
    Đảm bảo tổng các phần tử nguyên đầu ra luôn bằng đúng total_items.
    """
    if total_items <= 0 or not weights:
        return [0] * len(weights)

    total_weight = sum(weights)
    if total_weight <= 0:
        base = total_items // len(weights)
        rem = total_items % len(weights)
        res = [base] * len(weights)
        for i in range(rem):
            res[i] += 1
        return res

    quotas = [(total_items * w) / total_weight for w in weights]
    floors = [int(q) for q in quotas]
    remainders = [q - f for q, f in zip(quotas, floors)]

    allocated_sum = sum(floors)
    discrepancy = total_items - allocated_sum

    if tie_break_keys is None:
        tie_break_keys = [(-i,) for i in range(len(weights))]

    sorted_indices = sorted(
        range(len(weights)),
        key=lambda i: (remainders[i],) + tie_break_keys[i],
        reverse=True,
    )

    result = list(floors)
    for idx in range(min(discrepancy, len(weights))):
        result[sorted_indices[idx]] += 1

    return result


def _allocate_2d_exact(
    row_targets: List[int],
    col_targets: List[int],
) -> List[List[int]]:
    """Phân bổ 2D giữ nguyên tuyệt đối cả tổng hàng (row_targets) và tổng cột (col_targets)
    bằng thuật toán Min-Cost Flow trên phần dư thập phân của kỳ vọng (R[i]*C[j]/T).
    Khắc phục triệt để lỗi N6 bị triệt tiêu các mức Bloom thấp (Phân tích, Đánh giá, Sáng tạo).
    """
    n_rows = len(row_targets)
    n_cols = len(col_targets)
    if n_rows == 0 or n_cols == 0:
        return []

    total = sum(row_targets)
    if total <= 0:
        return [[0] * n_cols for _ in range(n_rows)]

    grid = [[0] * n_cols for _ in range(n_rows)]
    frac = [[0.0] * n_cols for _ in range(n_rows)]
    for i in range(n_rows):
        for j in range(n_cols):
            q = (row_targets[i] * col_targets[j]) / total
            fl = int(q)
            grid[i][j] = fl
            frac[i][j] = q - fl

    row_rem = [row_targets[i] - sum(grid[i]) for i in range(n_rows)]
    col_rem = [col_targets[j] - sum(grid[i][j] for i in range(n_rows)) for j in range(n_cols)]
    needed = sum(row_rem)
    if needed <= 0:
        return grid

    # Xây dựng mạng Min-Cost Max-Flow (SRC -> Rows -> Cols -> SNK)
    src = 0
    row_offset = 1
    col_offset = 1 + n_rows
    snk = 1 + n_rows + n_cols
    num_nodes = snk + 1

    adj: List[List[int]] = [[] for _ in range(num_nodes)]
    edges: List[List[int]] = []  # [to, rev_idx, cap, cost]

    def add_edge(u: int, v: int, cap: int, cost: int) -> int:
        idx_fwd = len(edges)
        idx_rev = idx_fwd + 1
        edges.append([v, idx_rev, cap, cost])
        adj[u].append(idx_fwd)
        edges.append([u, idx_fwd, 0, -cost])
        adj[v].append(idx_rev)
        return idx_fwd

    for i in range(n_rows):
        if row_rem[i] > 0:
            add_edge(src, row_offset + i, row_rem[i], 0)

    for j in range(n_cols):
        if col_rem[j] > 0:
            add_edge(col_offset + j, snk, col_rem[j], 0)

    cell_edge_map: Dict[Tuple[int, int], List[int]] = {}
    for i in range(n_rows):
        if row_rem[i] <= 0:
            continue
        for j in range(n_cols):
            if col_rem[j] <= 0:
                continue
            if frac[i][j] > 1e-12:
                # Chi phí âm tỷ lệ thuận với phần dư để ưu tiên ô có phần dư lớn nhất
                cost = -int(round(frac[i][j] * 1_000_000)) + (i * 100 + j)
                e_idx = add_edge(row_offset + i, col_offset + j, 1, cost)
                cell_edge_map.setdefault((i, j), []).append(e_idx)

    # Cạnh dự phòng chi phí cao chỉ dùng khi làm tròn float tạo thiếu hụt biên
    for i in range(n_rows):
        if row_rem[i] <= 0:
            continue
        for j in range(n_cols):
            if col_rem[j] <= 0:
                continue
            e_idx = add_edge(row_offset + i, col_offset + j, max(row_rem[i], col_rem[j]), 10_000_000 + i * 100 + j)
            cell_edge_map.setdefault((i, j), []).append(e_idx)

    inf = 10**18
    flow_pushed = 0
    while flow_pushed < needed:
        dist = [inf] * num_nodes
        parent_node = [-1] * num_nodes
        parent_edge = [-1] * num_nodes
        in_queue = [False] * num_nodes

        dist[src] = 0
        q: deque[int] = deque([src])
        in_queue[src] = True

        while q:
            u = q.popleft()
            in_queue[u] = False
            for e_idx in adj[u]:
                v, _, cap, cost = edges[e_idx]
                if cap > 0 and dist[u] + cost < dist[v]:
                    dist[v] = dist[u] + cost
                    parent_node[v] = u
                    parent_edge[v] = e_idx
                    if not in_queue[v]:
                        q.append(v)
                        in_queue[v] = True

        if dist[snk] >= inf:
            break

        # Đẩy 1 đơn vị luồng trên đường tăng ngắn nhất
        push = needed - flow_pushed
        curr = snk
        while curr != src:
            e_idx = parent_edge[curr]
            push = min(push, edges[e_idx][2])
            curr = parent_node[curr]

        curr = snk
        while curr != src:
            e_idx = parent_edge[curr]
            rev_idx = edges[e_idx][1]
            edges[e_idx][2] -= push
            edges[rev_idx][2] += push
            curr = parent_node[curr]

        flow_pushed += push

    for (i, j), e_indices in cell_edge_map.items():
        for e_idx in e_indices:
            rev_idx = edges[e_idx][1]
            used_flow = edges[rev_idx][2]
            if used_flow > 0:
                grid[i][j] += used_flow

    return grid


def _normalize_percentages(raw_percentages: List[float]) -> List[float]:
    """Chuẩn hóa danh sách tỷ lệ phần trăm để tổng làm tròn luôn đúng 100.0% (SPEC N4)."""
    if not raw_percentages:
        return []

    rounded = [round(p, 2) for p in raw_percentages]
    diff = round(100.0 - sum(rounded), 2)

    if abs(diff) > 0.0001:
        errors = [abs(raw_percentages[i] - rounded[i]) for i in range(len(raw_percentages))]
        max_err_idx = errors.index(max(errors))
        rounded[max_err_idx] = round(rounded[max_err_idx] + diff, 2)

    return rounded


def _default_bloom_distribution() -> Dict[str, float]:
    bloom_cfg = (get_app_config().bloom or {}).get("default_distribution", {})
    return {b: float(bloom_cfg.get(b, 0.0)) for b in BLOOM_ORDER}


class MatrixCalculator:
    """Bộ tính toán ma trận ngân hàng và ma trận cấu trúc đề bằng thuật toán 2D Largest Remainder."""

    def __init__(self, bloom_distribution: Optional[Dict[str, float]] = None):
        if bloom_distribution:
            self.bloom_distribution = {b: float(bloom_distribution.get(b, 0.0)) for b in BLOOM_ORDER}
        else:
            self.bloom_distribution = _default_bloom_distribution()

    def calculate_matrix(
        self,
        matrix_type: MatrixType,
        total_questions: int,
        modules: List[ModuleItem],
    ) -> Matrix:
        """Tính toán ma trận hoàn chỉnh bảo toàn ĐỒNG THỜI tổng từng module (theo số tiết)
        và tổng từng cột Bloom (theo phân bổ N6).
        """
        if not modules:
            raise AQBBException(code="MODULES_EMPTY", message="Không có module nào để tính ma trận.")

        if total_questions <= 0:
            raise AQBBException(code="INVALID_TOTAL_QUESTIONS", message="Tổng số câu hỏi ma trận phải lớn hơn 0.")

        # Bước 1: Tổng câu mục tiêu từng module theo số tiết
        module_hours = [float(m.so_tiet) for m in modules]
        mod_tie_breaks = [(module_hours[i], -i) for i in range(len(modules))]
        row_targets = _largest_remainder_distribution(
            total_items=total_questions,
            weights=module_hours,
            tie_break_keys=mod_tie_breaks,
        )

        # Bước 2: Tổng câu mục tiêu từng cột Bloom theo N6
        bloom_weights = [self.bloom_distribution.get(b, 0.0) for b in BLOOM_ORDER]
        bloom_tie_breaks = [(-idx,) for idx in range(len(BLOOM_ORDER))]
        col_targets = _largest_remainder_distribution(
            total_items=total_questions,
            weights=bloom_weights,
            tie_break_keys=bloom_tie_breaks,
        )

        # Bước 3: Phân bổ 2D chính xác giữ nguyên cả row_targets và col_targets
        grid = _allocate_2d_exact(row_targets, col_targets)

        matrix_rows: List[MatrixRow] = []
        raw_percentages: List[float] = []
        for idx, m in enumerate(modules):
            bloom_dict = {b: grid[idx][b_idx] for b_idx, b in enumerate(BLOOM_ORDER)}
            row_total = sum(bloom_dict.values())
            raw_percentages.append((row_total / total_questions) * 100.0)
            matrix_rows.append(
                MatrixRow(
                    module_id=m.id,
                    ten_module=m.ten,
                    ma_kien_thuc=m.ma_kien_thuc,
                    clo_ids=list(m.clo_ids or []),
                    bloom=bloom_dict,
                    tong=row_total,
                    ti_le=0.0,
                )
            )

        normalized_pcts = _normalize_percentages(raw_percentages)
        for row, pct in zip(matrix_rows, normalized_pcts):
            row.ti_le = pct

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

        for row in matrix.rows:
            row_sum = sum(int(row.bloom.get(b, 0) or 0) for b in BLOOM_ORDER)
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

        for row in matrix.rows:
            raw_percentages.append((row.tong / total_questions) * 100.0)

        normalized_pcts = _normalize_percentages(raw_percentages)
        for row, pct in zip(matrix.rows, normalized_pcts):
            row.ti_le = pct

        tong_cot: Dict[str, int] = {b: 0 for b in BLOOM_ORDER}
        for row in matrix.rows:
            for b in BLOOM_ORDER:
                tong_cot[b] += int(row.bloom.get(b, 0) or 0)
        tong_cot["tong"] = sum(tong_cot[b] for b in BLOOM_ORDER)
        matrix.tong_cot = tong_cot
        matrix.ti_le_tong = 100.0

        return matrix

    @staticmethod
    def validate_matrix_constraints(
        bank_matrix: Matrix,
        exam_matrix: Matrix,
    ) -> Tuple[bool, List[str]]:
        """Kiểm tra ràng buộc giữa hai ma trận (SPEC N3):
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
        bloom_distribution: Optional[Dict[str, float]] = None,
    ) -> Matrix:
        """Đồng bộ ma trận ngân hàng câu hỏi từ ma trận đề thi:
        - Nếu chia hết nguyên k: bank = k * exam (tương ứng 100%).
        - Nếu không chia hết nguyên (vd 150 vs 40) và bank_total >= exam_total:
          đặt nền bank >= exam cho từng ô, sau đó phân bổ phần dư bằng 2D Largest Remainder
          theo N6 Bloom và tỷ lệ module -> đảm bảo 100% exam <= bank từng ô VÀ giữ chuẩn N6!
        """
        if not exam_matrix.rows or exam_matrix.tong_cau <= 0:
            raise AQBBException(code="INVALID_EXAM_MATRIX", message="Ma trận đề thi chưa có dữ liệu hợp lệ để đồng bộ.")

        if bank_total is not None and bank_total > 0:
            target_bank = int(bank_total)
        elif scale_factor is not None and scale_factor >= 1.0:
            target_bank = int(round(exam_matrix.tong_cau * scale_factor))
        else:
            target_bank = exam_matrix.tong_cau * 4

        # Trường hợp chia hết nguyên k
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
                        ten_module=row.ten_module,
                        ma_kien_thuc=row.ma_kien_thuc,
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

        dist = bloom_distribution or _default_bloom_distribution()
        bloom_weights = [float(dist.get(b, 0.0)) for b in BLOOM_ORDER]
        if sum(bloom_weights) <= 0:
            bloom_weights = [float(exam_matrix.tong_cot.get(b, 0)) for b in BLOOM_ORDER]

        row_weights = [float(r.tong) for r in exam_matrix.rows]
        if sum(row_weights) <= 0:
            row_weights = [1.0] * len(exam_matrix.rows)

        if target_bank >= exam_matrix.tong_cau:
            extra_total = target_bank - exam_matrix.tong_cau
            ideal_rows = _largest_remainder_distribution(
                target_bank,
                row_weights,
                tie_break_keys=[(row_weights[i], -i) for i in range(len(row_weights))],
            )
            ideal_cols = _largest_remainder_distribution(
                target_bank,
                bloom_weights,
                tie_break_keys=[(-j,) for j in range(len(BLOOM_ORDER))],
            )

            exam_rows_sum = [int(r.tong) for r in exam_matrix.rows]
            exam_cols_sum = [sum(int(r.bloom.get(b, 0)) for r in exam_matrix.rows) for b in BLOOM_ORDER]

            row_deficits = [float(max(0, ideal_rows[i] - exam_rows_sum[i])) for i in range(len(exam_matrix.rows))]
            col_deficits = [float(max(0, ideal_cols[j] - exam_cols_sum[j])) for j in range(len(BLOOM_ORDER))]

            extra_rows = _largest_remainder_distribution(
                extra_total,
                row_deficits if sum(row_deficits) > 0 else row_weights,
                tie_break_keys=[(row_weights[i], -i) for i in range(len(row_weights))],
            )
            extra_cols = _largest_remainder_distribution(
                extra_total,
                col_deficits if sum(col_deficits) > 0 else bloom_weights,
                tie_break_keys=[(-j,) for j in range(len(BLOOM_ORDER))],
            )
            extra_grid = _allocate_2d_exact(extra_rows, extra_cols)

            bank_rows = []
            raw_percentages = []
            for idx, row in enumerate(exam_matrix.rows):
                b_dict = {
                    b: int(row.bloom.get(b, 0)) + extra_grid[idx][b_idx]
                    for b_idx, b in enumerate(BLOOM_ORDER)
                }
                row_sum = sum(b_dict.values())
                raw_percentages.append((row_sum / target_bank) * 100.0 if target_bank > 0 else 0.0)
                bank_rows.append(
                    MatrixRow(
                        module_id=row.module_id,
                        ten_module=row.ten_module,
                        ma_kien_thuc=row.ma_kien_thuc,
                        clo_ids=list(row.clo_ids),
                        bloom=b_dict,
                        tong=row_sum,
                        ti_le=0.0,
                    )
                )
        else:
            target_rows = _largest_remainder_distribution(target_bank, row_weights)
            target_cols = _largest_remainder_distribution(target_bank, bloom_weights)
            grid = _allocate_2d_exact(target_rows, target_cols)
            bank_rows = []
            raw_percentages = []
            for idx, row in enumerate(exam_matrix.rows):
                b_dict = {b: grid[idx][b_idx] for b_idx, b in enumerate(BLOOM_ORDER)}
                row_sum = sum(b_dict.values())
                raw_percentages.append((row_sum / target_bank) * 100.0 if target_bank > 0 else 0.0)
                bank_rows.append(
                    MatrixRow(
                        module_id=row.module_id,
                        ten_module=row.ten_module,
                        ma_kien_thuc=row.ma_kien_thuc,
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
        bloom_distribution: Optional[Dict[str, float]] = None,
    ) -> Matrix:
        """Đồng bộ ma trận cấu trúc đề thi từ ma trận ngân hàng câu hỏi bằng 2D Largest Remainder."""
        if not bank_matrix.rows or bank_matrix.tong_cau <= 0:
            raise AQBBException(code="INVALID_BANK_MATRIX", message="Ma trận ngân hàng chưa có dữ liệu hợp lệ.")

        target_exam = exam_total if (exam_total and exam_total > 0) else 40
        row_weights = [float(r.tong) for r in bank_matrix.rows]
        dist = bloom_distribution or _default_bloom_distribution()
        col_weights = [float(bank_matrix.tong_cot.get(b, 0)) for b in BLOOM_ORDER]
        if sum(col_weights) <= 0:
            col_weights = [float(dist.get(b, 0.0)) for b in BLOOM_ORDER]

        row_targets = _largest_remainder_distribution(
            target_exam,
            row_weights,
            tie_break_keys=[(row_weights[i], -i) for i in range(len(row_weights))],
        )
        col_targets = _largest_remainder_distribution(
            target_exam,
            col_weights,
            tie_break_keys=[(-j,) for j in range(len(BLOOM_ORDER))],
        )
        grid = _allocate_2d_exact(row_targets, col_targets)

        exam_rows = []
        raw_percentages = []
        for idx, row in enumerate(bank_matrix.rows):
            b_dict = {b: grid[idx][b_idx] for b_idx, b in enumerate(BLOOM_ORDER)}
            row_sum = sum(b_dict.values())
            raw_percentages.append((row_sum / target_exam) * 100.0 if target_exam > 0 else 0.0)
            exam_rows.append(
                MatrixRow(
                    module_id=row.module_id,
                    ten_module=row.ten_module,
                    ma_kien_thuc=row.ma_kien_thuc,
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
    """Tính toán lại toàn bộ tổng hàng, tổng cột (tong_cot) và tỷ lệ % cho danh sách dictionary rows."""
    total_questions = 0
    raw_percentages: List[float] = []

    for r in rows:
        bloom_dict = r.get("bloom", {})
        row_sum = sum(int(bloom_dict.get(b, 0) or 0) for b in BLOOM_ORDER)
        r["tong"] = row_sum
        r.setdefault("ten_module", r.get("ten_module") or "")
        r.setdefault("ma_kien_thuc", r.get("ma_kien_thuc") or "")
        total_questions += row_sum

    tong_cot: Dict[str, int] = {b: 0 for b in BLOOM_ORDER}
    for r in rows:
        bloom_dict = r.get("bloom", {})
        for b in BLOOM_ORDER:
            tong_cot[b] += int(bloom_dict.get(b, 0) or 0)
    tong_cot["tong"] = sum(tong_cot[b] for b in BLOOM_ORDER)

    if total_questions == 0:
        for r in rows:
            r["ti_le"] = 0.0
        return {"rows": rows, "tong_cau": 0, "tong_cot": tong_cot, "ti_le_tong": 0.0}

    for r in rows:
        raw_percentages.append((r["tong"] / total_questions) * 100.0)

    normalized_pcts = _normalize_percentages(raw_percentages)
    for r, pct in zip(rows, normalized_pcts):
        r["ti_le"] = pct

    return {
        "rows": rows,
        "tong_cau": total_questions,
        "tong_cot": tong_cot,
        "ti_le_tong": 100.0,
    }
