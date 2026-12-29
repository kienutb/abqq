"""Service importing pre-existing question banks from Word (.docx), Excel (.xlsx), CSV, JSON, and text,
and recalibrating bank and exam matrices accordingly (SPEC line 111, N10, N11, N14, N15).
"""

import csv
import io
import json
import re
from typing import Any, Dict, List, Optional, Tuple
from sqlalchemy.orm import Session

from app.core.errors import AQBBException, EntityNotFoundException
from app.core.logging import get_logger
from app.models.course import CourseModel
from app.models.matrix import ModuleModel, MatrixModel, ExamConfigModel
from app.models.proposal import AuditLogModel
from app.models.question import QuestionModel
from app.schemas.matrix import Matrix, MatrixRow, MatrixType, MatrixStatus
from app.services.authoring.id_generator import BLOOM_NAME_TO_INT
from app.services.matrix.calculator import MatrixCalculator, BLOOM_ORDER
from app.services.matrix.service import _matrix_to_model, _model_to_matrix

logger = get_logger(__name__)

BLOOM_SYNONYMS = {
    "nho": ["nho", "nhớ", "nhan biet", "nhận biết", "remember", "remembering", "1", "bậc 1", "mức 1", "level 1"],
    "hieu": ["hieu", "hiểu", "thong hieu", "thông hiểu", "understand", "understanding", "2", "bậc 2", "mức 2", "level 2"],
    "van_dung": ["van_dung", "van dung", "vận dụng", "van dung thap", "vận dụng thấp", "apply", "applying", "3", "bậc 3", "mức 3", "level 3"],
    "phan_tich": ["phan_tich", "phan tich", "phân tích", "analyze", "analyzing", "analysis", "4", "bậc 4", "mức 4", "level 4"],
    "danh_gia": ["danh_gia", "danh gia", "đánh giá", "evaluate", "evaluating", "evaluation", "5", "bậc 5", "mức 5", "level 5"],
    "sang_tao": ["sang_tao", "sang tao", "sáng tạo", "van dung cao", "vận dụng cao", "create", "creating", "synthesis", "6", "bậc 6", "mức 6", "level 6"],
}


def normalize_bloom_level(raw: Optional[str], default: str = "nho") -> str:
    """Chuẩn hóa chuỗi mức Bloom từ văn bản người dùng về 1 trong 6 mức chuẩn (bảo toàn idempotent)."""
    if not raw:
        return default
    text = raw.strip().lower()
    if text in BLOOM_SYNONYMS:
        return text

    normalized = re.sub(r"\s+", " ", text.replace("_", " ").replace("-", " ")).strip()
    underscore_cand = normalized.replace(" ", "_")
    if underscore_cand in BLOOM_SYNONYMS:
        return underscore_cand

    for std_level, syns in BLOOM_SYNONYMS.items():
        for syn in syns:
            if text == syn or normalized == syn:
                return std_level

    # Ưu tiên khớp cụm từ dài trước (ví dụ "vận dụng cao" -> sang_tao trước "vận dụng" -> van_dung)
    ranked_syns = sorted(
        ((syn, std_level) for std_level, syns in BLOOM_SYNONYMS.items() for syn in syns),
        key=lambda item: len(item[0]),
        reverse=True,
    )
    for syn, std_level in ranked_syns:
        if syn.isdigit():
            if re.search(rf"\b{re.escape(syn)}\b", normalized):
                return std_level
        elif syn in text or syn in normalized:
            return std_level

    return default


def guess_bloom_from_stem(stem: str) -> str:
    """Tự động suy đoán mức Bloom theo từ khóa sư phạm nếu file không ghi mức."""
    text = stem.lower()
    if any(k in text for k in ["thiết kế", "đề xuất", "xây dựng mô hình", "sáng tạo giải pháp", "phát triển kiến trúc"]):
        return "sang_tao"
    if any(k in text for k in ["đánh giá", "nhận xét", "thẩm định", "so sánh ưu nhược điểm", "chọn phương án tối ưu"]):
        return "danh_gia"
    if any(k in text for k in ["phân tích", "chỉ ra mối liên hệ", "mổ xẻ", "tìm nguyên nhân", "khác biệt căn bản"]):
        return "phan_tich"
    if any(k in text for k in ["tính toán", "áp dụng", "giải bài toán", "thực thi", "xác định giá trị"]):
        return "van_dung"
    if any(k in text for k in ["giải thích", "tại sao", "ý nghĩa", "bản chất", "minh họa"]):
        return "hieu"
    return "nho"


def match_module_code(raw_mod: Optional[str], stem: str, modules: List[ModuleModel]) -> str:
    """Xác định mã module (M1, M2...) tương ứng từ chuỗi ghi trong file hoặc từ khóa nội dung câu hỏi."""
    if not modules:
        return "M1"

    # 1. Thử khớp theo raw_mod nếu có
    if raw_mod:
        clean_raw = raw_mod.strip().lower()
        # Tìm xem có chứa mã như m1, m2...
        m_code = re.findall(r"\bm\d+\b", clean_raw)
        if m_code:
            code_upper = m_code[0].upper()
            if any(m.module_code == code_upper for m in modules):
                return code_upper

        # Tìm số thứ tự chương: "chương 1", "module 2", "bài 3"
        nums = re.findall(r"\b(?:chương|module|bài|phần)\s*(\d+)\b", clean_raw)
        if nums:
            idx = int(nums[0])
            if 1 <= idx <= len(modules):
                return modules[idx - 1].module_code

        # Khớp theo tên module
        for m in modules:
            m_ten = (m.ten or "").lower()
            if m_ten and (m_ten in clean_raw or clean_raw in m_ten):
                return m.module_code

    # 2. Khớp theo từ khóa trong thân câu hỏi với nội dung/tên của từng module
    stem_lower = stem.lower()
    best_mod = modules[0].module_code
    best_score = 0

    for m in modules:
        score = 0
        m_ten = (m.ten or "").lower()
        m_content = (m.noi_dung or "").lower()
        # Đếm các từ khóa xuất hiện
        words = set(re.findall(r"\w{3,}", m_ten + " " + m_content))
        for w in words:
            if w in stem_lower:
                score += 1
        if score > best_score:
            best_score = score
            best_mod = m.module_code

    return best_mod


INT_TO_BLOOM_NAME: Dict[int, str] = {
    1: "nho",
    2: "hieu",
    3: "van_dung",
    4: "phan_tich",
    5: "danh_gia",
    6: "sang_tao",
}
_QUESTION_PREFIX_RE = re.compile(r"^(?:(?:Câu|Question|Bài)\s*\d+|C\d+-\d+-\d+|\d+)\s*[:\.\-–]+\s*", flags=re.IGNORECASE)
_QUESTION_MARKER_RE = re.compile(r"^(?:(?:Câu|Question|Bài)\s*\d+|C\d+-\d+-\d+|\d+)(?=\s*[:\.\s\-–])", flags=re.IGNORECASE)


def _strip_question_prefix(text: str) -> str:
    """Loại bỏ tiền tố đánh số câu hỏi như 'Câu 1:', 'Bài 2.', 'C1-1-001:', '1.' ở đầu đề bài."""
    stripped = _QUESTION_PREFIX_RE.sub("", text.strip())
    if stripped == text.strip():
        # Fallback trường hợp chỉ có khoảng trắng sau 'Câu 1 ' không có dấu ':' hoặc '.'
        stripped = re.sub(r"^(?:Câu|Question|Bài)\s*\d+\s+", "", text.strip(), flags=re.IGNORECASE)
    return stripped.strip()


def _parse_diem_value(raw: Optional[str]) -> Optional[float]:
    """Trích xuất giá trị điểm số học từ chuỗi dạng '2,0 điểm', '1 điểm', '1.5đ'."""
    if raw is None:
        return None
    txt = str(raw).strip().replace(",", ".")
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:điểm|diem|đ|point|pts)?\b", txt, flags=re.IGNORECASE)
    if not m:
        return None
    try:
        val = float(m.group(1))
        return val if val > 0 else None
    except ValueError:
        return None


def _parse_code_metadata(code_str: Optional[str], modules: List[ModuleModel]) -> Tuple[Optional[str], Optional[str]]:
    """Suy ra module_id và bloom từ mã chuẩn C[m]-[bloom]-[seq] (vd C1-2-001 -> M1, hieu)."""
    if not code_str:
        return None, None
    m = re.match(r"^C(\d+)-(\d+)-\d+", code_str.strip(), flags=re.IGNORECASE)
    if not m:
        return None, None
    mod_idx = int(m.group(1))
    bloom_int = int(m.group(2))
    target_c = f"C{mod_idx}"
    target_m = f"M{mod_idx}"
    mod_code: Optional[str] = None
    if modules:
        for mod in modules:
            ma_kt = (getattr(mod, "ma_kien_thuc", None) or "").strip().upper()
            if ma_kt == target_c:
                mod_code = mod.module_code
                break
        if mod_code is None:
            for mod in modules:
                if (mod.module_code or "").strip().upper() == target_m:
                    mod_code = mod.module_code
                    break
        if mod_code is None and 1 <= mod_idx <= len(modules):
            mod_code = modules[mod_idx - 1].module_code
    else:
        mod_code = target_m
    bloom_name = INT_TO_BLOOM_NAME.get(bloom_int)
    return mod_code, bloom_name


def _extract_inline_score_and_clean(line: str) -> Tuple[str, Optional[float]]:
    """Tách điểm ghi kèm ở đầu hoặc cuối dòng đáp án/đề bài (vd 'Ý 1 (1,0 điểm): ...' hoặc '... (0.5đ)')."""
    txt = line.strip()
    # Pattern điểm trong ngoặc kèm đơn vị điểm/đ
    m_end = re.search(r"[\(\[]\s*(\d+(?:[.,]\d+)?)\s*(?:điểm|diem|đ)\s*[\)\]]\s*[:\.\-–]*\s*$", txt, flags=re.IGNORECASE)
    if m_end:
        val = _parse_diem_value(m_end.group(1))
        clean = txt[:m_end.start()].strip()
        return clean or txt, val

    m_prefix = re.match(
        r"^(?:HƯỚNG DẪN CHẤM|HUONG DAN CHAM|HD CHẤM|Ý|Y)?\s*\d*\s*[\(\[]\s*(\d+(?:[.,]\d+)?)\s*(?:điểm|diem|đ)\s*[\)\]]\s*[:\.\-–]*\s*(.+)$",
        txt,
        flags=re.IGNORECASE,
    )
    if m_prefix:
        val = _parse_diem_value(m_prefix.group(1))
        clean = m_prefix.group(2).strip()
        return clean or txt, val

    return txt, None


def _build_rubric_from_answer_entries(
    entries: List[Tuple[str, Optional[float]]],
    total_diem: Optional[float] = None,
    default_score: float = 2.0,
) -> Tuple[float, List[Dict[str, Any]], str]:
    """Tạo danh sách rubric huong_dan_cham và văn bản giải thích chuẩn từ các dòng đáp án."""
    cleaned_entries: List[Tuple[str, Optional[float]]] = []
    for raw_text, explicit_score in entries:
        txt = (raw_text or "").strip()
        if not txt:
            continue
        clean_txt, inline_score = _extract_inline_score_and_clean(txt)
        score = explicit_score if explicit_score is not None else inline_score
        # Bỏ tiêu đề đáp án (kể cả khi dính liền số thứ tự như 'HƯỚNG DẪN CHẤM1. ...')
        # và tiền tố đánh số ('1.', 'Ý 1:', '2)', ...) để giữ nội dung chuẩn xác.
        body = re.sub(
            r"^(?:HƯỚNG\s*DẪN\s*CHẤM|HUONG\s*DAN\s*CHAM|HD\s*CHẤM|ĐÁP\s*ÁN(?:\s*/\s*HƯỚNG\s*DẪN\s*CHẤM)?|DAP\s*AN|TRẢ\s*LỜI)\s*[:\-–\n\r]*\s*",
            "",
            clean_txt,
            flags=re.IGNORECASE,
        ).strip()
        if not body and score is None:
            continue
        body = re.sub(
            r"^(?:(?:Ý|Y)\s*\d+\s*[:\.\)\-–]\s*|\d{1,2}\s*(?:\.\s*(?=\D)|[\)\:]\s*))",
            "",
            body or clean_txt,
            flags=re.IGNORECASE,
        ).strip()
        clean_body = body or clean_txt
        cleaned_entries.append((clean_body, score))

    if not cleaned_entries:
        final_total = float(total_diem if (total_diem and total_diem > 0) else default_score)
        return final_total, [], ""

    known_scores = [s for _, s in cleaned_entries if s is not None and s > 0]
    unknown_count = sum(1 for _, s in cleaned_entries if s is None or s <= 0)

    if total_diem is not None and total_diem > 0:
        final_total = round(float(total_diem), 2)
    elif known_scores and unknown_count == 0:
        final_total = round(sum(known_scores), 2)
    else:
        final_total = float(default_score)

    rubric: List[Dict[str, Any]] = []
    if unknown_count == 0:
        # Tất cả dòng đã có điểm -> kiểm tra cân đối với final_total
        sum_known = round(sum(s for _, s in cleaned_entries if s), 2)
        for idx, (txt, sc) in enumerate(cleaned_entries, 1):
            rubric.append({"y": idx, "noi_dung": txt, "diem": round(float(sc), 2)})
        if abs(sum_known - final_total) > 0.05:
            # Nếu tổng các ý khác total_diem ở dòng đầu, điều chỉnh tỷ lệ giữ tổng khớp final_total
            if sum_known > 0:
                running = 0.0
                for i in range(len(rubric) - 1):
                    scaled = round(rubric[i]["diem"] * final_total / sum_known, 2)
                    scaled = max(0.1, scaled)
                    rubric[i]["diem"] = scaled
                    running += scaled
                rubric[-1]["diem"] = round(max(0.1, final_total - running), 2)
    else:
        known_sum = sum(s for _, s in cleaned_entries if s is not None and s > 0)
        rem = max(0.0, final_total - known_sum)
        if rem <= 0 and unknown_count > 0:
            # Tổng điểm đã khai báo vượt quá final_total hoặc chưa có tổng: chia lại từ final_total
            each = round(final_total / len(cleaned_entries), 2)
            running = 0.0
            for idx, (txt, _) in enumerate(cleaned_entries, 1):
                if idx < len(cleaned_entries):
                    d = each
                    running += d
                else:
                    d = round(max(0.05, final_total - running), 2)
                rubric.append({"y": idx, "noi_dung": txt, "diem": d})
        else:
            each_unknown = round(rem / unknown_count, 2)
            used_unknown = 0
            unknown_seen = 0
            for idx, (txt, sc) in enumerate(cleaned_entries, 1):
                if sc is not None and sc > 0:
                    d = round(float(sc), 2)
                else:
                    unknown_seen += 1
                    if unknown_seen < unknown_count:
                        d = each_unknown
                        used_unknown += d
                    else:
                        d = round(max(0.05, rem - used_unknown), 2)
                rubric.append({"y": idx, "noi_dung": txt, "diem": d})

    explain_text = "\n".join(txt for txt, _ in cleaned_entries)
    return final_total, rubric, explain_text


_RUBRIC_ROW_RE = re.compile(
    r"^(?:HƯỚNG\s*DẪN\s*CHẤM|HUONG\s*DAN\s*CHAM|HD\s*CHẤM|ĐÁP\s*ÁN(?:\s*/\s*HƯỚNG\s*DẪN\s*CHẤM)?|DAP\s*AN|TRẢ\s*LỜI|GỢI\s*Ý)\b",
    flags=re.IGNORECASE,
)
_EXPLICIT_Q_RE = re.compile(
    r"^(?:(?:Câu|Question|Bài)\s*\d+|C\d+-\d+-\d+)(?=\s*[:\.\s\-–])",
    flags=re.IGNORECASE,
)


def _detect_table_columns(headers: List[str]) -> Dict[str, int]:
    """Nhận diện vị trí các cột phổ biến từ dòng tiêu đề bảng Word/Excel/CSV."""
    cols = {
        "code": -1,
        "stem": -1,
        "score": -1,
        "a": -1,
        "b": -1,
        "c": -1,
        "d": -1,
        "ans": -1,
        "bloom": -1,
        "mod": -1,
        "explain": -1,
        "type": -1,
    }
    for idx, h in enumerate(headers):
        h_low = (h or "").strip().lower()
        if not h_low or len(h_low) > 45:
            continue
        if any(k in h_low for k in ["mã câu", "ma cau", "mã số", "code", "question id"]) or h_low in ["mã", "ma", "id"]:
            cols["code"] = idx
        elif any(k in h_low for k in ["nội dung", "câu hỏi", "đề bài", "stem", "noi dung", "question"]):
            cols["stem"] = idx
        elif any(k in h_low for k in ["điểm", "diem", "score", "point", "thang điểm"]):
            cols["score"] = idx
        elif h_low in ["a", "phương án a", "đáp án a", "option a"]:
            cols["a"] = idx
        elif h_low in ["b", "phương án b", "đáp án b", "option b"]:
            cols["b"] = idx
        elif h_low in ["c", "phương án c", "đáp án c", "option c"]:
            cols["c"] = idx
        elif h_low in ["d", "phương án d", "đáp án d", "option d"]:
            cols["d"] = idx
        elif any(k in h_low for k in ["hướng dẫn chấm", "huong dan cham", "rubric", "giải thích", "giai thich", "ghi chú", "explanation"]):
            cols["explain"] = idx
        elif any(k in h_low for k in ["đáp án đúng", "dap an", "answer", "key", "đáp án"]):
            cols["ans"] = idx
        elif any(k in h_low for k in ["mức độ", "bloom", "cấp độ", "level"]):
            cols["bloom"] = idx
        elif any(k in h_low for k in ["chương", "module", "bài", "môn"]):
            cols["mod"] = idx
        elif any(k in h_low for k in ["loại", "loai", "type"]):
            cols["type"] = idx
    return cols


def _looks_like_header_row(raw_cells: List[str]) -> bool:
    """Phân biệt dòng tiêu đề bảng với dòng dữ liệu câu hỏi (tránh nuốt mất câu đầu ở bảng nối tiếp không tiêu đề)."""
    cleaned = [re.sub(r"\s+", " ", (c or "")).strip() for c in raw_cells]
    if not any(cleaned):
        return False
    for raw_c, c in zip(raw_cells, cleaned):
        if not c:
            continue
        if len(c) > 60 or "\n" in (raw_c or "").strip():
            return False
        if re.match(r"^C\d+-\d+-\d+\b", c, flags=re.IGNORECASE):
            return False
        if _EXPLICIT_Q_RE.match(c) or re.match(r"^(?:HƯỚNG\s*DẪN\s*CHẤM|HUONG\s*DAN\s*CHAM)\s*\d+[\.\):]", c, flags=re.IGNORECASE):
            return False
        if re.search(r"\d+(?:[,\.]\d+)?\s*(?:điểm|diem|đ)\b", c, flags=re.IGNORECASE):
            return False
    cols = _detect_table_columns([c.lower() for c in cleaned])
    return any(cols[k] != -1 for k in ("code", "stem", "score", "a", "ans"))


def _infer_headers_from_rows(sample_rows: List[List[str]]) -> List[str]:
    """Tự suy luận tên cột nếu bảng Word/Excel không có dòng tiêu đề."""
    if not sample_rows:
        return []
    ncols = max(len(r) for r in sample_rows)
    inferred = [""] * ncols
    code_col = -1
    score_col = -1
    max_len_per_col = [0] * ncols

    for r in sample_rows[:8]:
        for idx, val in enumerate(r):
            txt = re.sub(r"\s+", " ", (val or "")).strip()
            if not txt:
                continue
            max_len_per_col[idx] = max(max_len_per_col[idx], len(txt))
            if code_col == -1 and re.match(r"^C\d+-\d+-\d+\b", txt, flags=re.IGNORECASE):
                code_col = idx
            elif score_col == -1 and re.search(r"\d+(?:[,\.]\d+)?\s*(?:điểm|diem|đ)\b", txt, flags=re.IGNORECASE):
                score_col = idx

    if code_col != -1:
        inferred[code_col] = "mã câu hỏi"
    if score_col != -1 and score_col != code_col:
        inferred[score_col] = "điểm"

    stem_candidates = [i for i in range(ncols) if i not in (code_col, score_col) and max_len_per_col[i] > 0]
    if stem_candidates:
        stem_col = max(stem_candidates, key=lambda i: max_len_per_col[i])
        inferred[stem_col] = "nội dung"
    return inferred


def _extract_headers_and_data_rows(
    all_rows: List[List[str]],
    fallback_headers: Optional[List[str]] = None,
) -> Tuple[List[str], List[List[str]], Optional[List[str]]]:
    """Tách header và danh sách dòng dữ liệu; hỗ trợ cả bảng thiếu header hoặc bảng nối tiếp câu thứ 2 trở đi."""
    if not all_rows:
        return [], [], fallback_headers
    row0 = all_rows[0]
    if _looks_like_header_row(row0):
        headers = [re.sub(r"\s+", " ", (c or "")).strip().lower() for c in row0]
        return headers, all_rows[1:], headers
    if fallback_headers and len(fallback_headers) == len(row0):
        return fallback_headers, all_rows, fallback_headers
    inferred = _infer_headers_from_rows(all_rows)
    return inferred, all_rows, fallback_headers


def _split_stem_and_inline_mcq(text: str) -> Tuple[str, List[Dict[str, str]]]:
    """Tách thân câu và 4 phương án A-D nếu viết chung trong 1 ô (mẫu Mau_TracNghiem.docx)."""
    opt_matches = list(re.finditer(r"(?:^|\n)\s*([A-D])[\.\:\)]\s*([^\n\r]+)", text))
    if len(opt_matches) >= 4:
        stem = text[:opt_matches[0].start()].strip()
        opts = [{"key": m.group(1).upper(), "text": m.group(2).strip()} for m in opt_matches[:4]]
        return stem, opts
    return text, []


def _parse_tabular_rows(
    headers: List[str],
    rows: List[List[str]],
    modules: List[ModuleModel],
    default_essay_type: str = "tu_luan",
    default_score: float = 2.0,
) -> List[Dict[str, Any]]:
    """Phân tích bảng câu hỏi từ Word table, Excel hoặc CSV; hỗ trợ cả trắc nghiệm lẫn mẫu tự luận/vấn đáp nhiều dòng."""
    if not rows:
        return []

    cols = _detect_table_columns(headers)
    if cols["stem"] == -1:
        # Nếu bảng không có header chuẩn: đoán cột 1 hoặc cột 2 nếu cột 0 là STT rỗng
        if len(headers) >= 4 and (not headers[0] or "stt" in headers[0]):
            cols["stem"] = 2 if cols["code"] == 1 else 1
        elif len(headers) > 1:
            cols["stem"] = 1
        else:
            cols["stem"] = 0

    has_mcq_cols = cols["a"] != -1
    has_code_col = cols["code"] != -1

    # Kiểm tra xem có phải bảng dạng Tự luận/Vấn đáp đa dòng theo mẫu Mau_TuLuan_VanDap.docx không:
    # Điều kiện: Không có cột A-D, có cột Mã câu hỏi (hoặc cột Điểm), và các ô Nội dung không chứa A./B./C./D. inline
    if not has_mcq_cols and (has_code_col or cols["score"] != -1) and cols["ans"] == -1:
        # Gom nhóm các hàng liên tiếp theo Mã câu hỏi (dòng đầu = đề bài, các dòng sau = đáp án)
        groups: List[Dict[str, Any]] = []
        current: Optional[Dict[str, Any]] = None

        for r in rows:
            col_stem = cols["stem"]
            if col_stem >= len(r):
                continue
            stem_raw = (r[col_stem] or "").strip()
            if not stem_raw or stem_raw.lower() in ["nội dung", "câu hỏi", "đề bài"]:
                continue

            code_val = re.sub(r"\s+", " ", (r[cols["code"]] or "")).strip() if (has_code_col and cols["code"] < len(r)) else ""
            score_val = _parse_diem_value(r[cols["score"]]) if (cols["score"] != -1 and cols["score"] < len(r)) else None
            raw_bloom = (r[cols["bloom"]] or "").strip() if (cols["bloom"] != -1 and cols["bloom"] < len(r)) else ""
            raw_mod = (r[cols["mod"]] or "").strip() if (cols["mod"] != -1 and cols["mod"] < len(r)) else ""
            raw_explain = (r[cols["explain"]] or "").strip() if (cols["explain"] != -1 and cols["explain"] < len(r)) else ""
            raw_type = (r[cols["type"]] or "").strip().lower() if (cols["type"] != -1 and cols["type"] < len(r)) else ""

            is_rubric_row = bool(_RUBRIC_ROW_RE.match(stem_raw))
            is_new_question = False
            if current is None:
                is_new_question = True
            elif has_code_col:
                if code_val and code_val != current["code"]:
                    is_new_question = True
                elif not code_val and not is_rubric_row and _EXPLICIT_Q_RE.match(stem_raw):
                    # Khi cột Mã câu hỏi tồn tại nhưng các dòng đáp án để trống mã (vd 2. ..., 3. ...),
                    # chỉ tách câu mới khi gặp tiền tố câu hỏi tường minh ('Câu 2:', 'C3-1-003:')
                    is_new_question = True
            else:
                # Không có cột mã: dòng mới nếu có tiền tố Câu/Bài/Mã câu;
                # không tách nhầm các ý đáp án đánh số (2., 3., ...) thuộc HƯỚNG DẪN CHẤM
                if is_rubric_row:
                    is_new_question = False
                elif _EXPLICIT_Q_RE.match(stem_raw):
                    is_new_question = True
                elif _QUESTION_MARKER_RE.match(stem_raw):
                    ans_sum = sum(s for _, s in current["answer_rows"] if s is not None)
                    q_diem = current.get("diem")
                    if current.get("in_rubric") and ((q_diem and ans_sum + 1e-6 < q_diem) or score_val is None):
                        is_new_question = False
                    else:
                        is_new_question = True

            if is_new_question:
                current = {
                    "code": code_val,
                    "stem": stem_raw,
                    "diem": score_val,
                    "bloom": raw_bloom,
                    "mod": raw_mod,
                    "explain_col": raw_explain,
                    "type": raw_type,
                    "in_rubric": False,
                    "answer_rows": [],
                }
                groups.append(current)
            else:
                if is_rubric_row:
                    current["in_rubric"] = True
                current["answer_rows"].append((stem_raw, score_val))

        if groups:
            extracted: List[Dict[str, Any]] = []
            for grp in groups:
                raw_stem = grp["stem"]
                # Kiểm tra nhỡ trong bảng trắc nghiệm kiểu Mau_TracNghiem có cột Mã + Nội dung nhưng thiếu cột A-D thì inline
                stem_split, inline_opts = _split_stem_and_inline_mcq(raw_stem)
                stem_clean = _strip_question_prefix(stem_split)
                stem_clean, inline_stem_score = _extract_inline_score_and_clean(stem_clean)

                code_mod, code_bloom = _parse_code_metadata(grp["code"], modules)
                raw_bloom = grp["bloom"]
                bloom_val = normalize_bloom_level(
                    raw_bloom,
                    default=(code_bloom or guess_bloom_from_stem(stem_clean)),
                )
                mod_id = match_module_code(grp["mod"], stem_clean, modules) if grp["mod"] else (
                    code_mod or match_module_code(None, stem_clean, modules)
                )

                if len(inline_opts) == 4:
                    extracted.append({
                        "source_code": grp["code"] or None,
                        "noi_dung": stem_clean,
                        "phuong_an": inline_opts,
                        "dap_an_dung": "A",
                        "giai_thich": grp["explain_col"],
                        "bloom": bloom_val,
                        "module_id": mod_id,
                        "loai": "trac_nghiem",
                    })
                    continue

                # Câu tự luận / vấn đáp: dòng đầu là đề bài, các dòng sau là đáp án
                answer_entries: List[Tuple[str, Optional[float]]] = list(grp["answer_rows"])
                # Nếu không có hàng con phía sau trong bảng, kiểm tra cột giải thích/đáp án hoặc xuống dòng bên trong chính ô đầu
                if not answer_entries and grp["explain_col"]:
                    for line in grp["explain_col"].split("\n"):
                        if line.strip():
                            answer_entries.append((line.strip(), None))
                elif not answer_entries and "\n" in raw_stem:
                    lines = [l.strip() for l in raw_stem.split("\n") if l.strip()]
                    if len(lines) >= 2:
                        # Chỉ tách nếu dòng 0 không phải tiêu đề ngắn và dòng sau giống đáp án (hoặc có 'Đáp án:')
                        ans_idx = -1
                        for k_idx, l_txt in enumerate(lines):
                            if k_idx > 0 and re.match(r"^(?:Đáp án|Trả lời|Hướng dẫn chấm|HD chấm|Gợi ý)[:\s]+", l_txt, flags=re.IGNORECASE):
                                ans_idx = k_idx
                                break
                        if ans_idx != -1:
                            stem_clean = _strip_question_prefix("\n".join(lines[:ans_idx]))
                            first_ans = re.sub(r"^(?:Đáp án|Trả lời|Hướng dẫn chấm|HD chấm|Gợi ý)[:\s]+", "", lines[ans_idx], flags=re.IGNORECASE).strip()
                            if first_ans:
                                answer_entries.append((first_ans, None))
                            for l_txt in lines[ans_idx + 1:]:
                                answer_entries.append((l_txt, None))

                q_diem = grp["diem"] or inline_stem_score
                final_diem, rubric, explain_text = _build_rubric_from_answer_entries(
                    answer_entries,
                    total_diem=q_diem,
                    default_score=default_score,
                )

                loai_q = default_essay_type
                if "vấn đáp" in grp["type"] or "van_dap" in grp["type"]:
                    loai_q = "van_dap"
                elif "tự luận" in grp["type"] or "tu_luan" in grp["type"]:
                    loai_q = "tu_luan"

                extracted.append({
                    "source_code": grp["code"] or None,
                    "noi_dung": stem_clean,
                    "phuong_an": None,
                    "dap_an_dung": None,
                    "giai_thich": explain_text,
                    "huong_dan_cham": rubric or [{"y": 1, "noi_dung": explain_text or "Đạt yêu cầu chuyên môn.", "diem": final_diem}],
                    "diem": final_diem,
                    "bloom": bloom_val,
                    "module_id": mod_id,
                    "loai": loai_q,
                })
            return extracted

    # Bảng tiêu chuẩn từng hàng một (Trắc nghiệm có cột A-D hoặc Mau_TracNghiem với cột Đáp án)
    extracted = []
    for r in rows:
        col_stem = cols["stem"]
        if col_stem >= len(r):
            continue
        stem = (r[col_stem] or "").strip()
        if not stem or stem.lower() in ["nội dung", "câu hỏi", "đề bài"]:
            continue

        code_val = (r[cols["code"]] or "").strip() if (has_code_col and cols["code"] < len(r)) else ""
        code_mod, code_bloom = _parse_code_metadata(code_val, modules)

        opts: List[Dict[str, str]] = []
        ans_dung = "A"
        stem_for_clean = stem

        if has_mcq_cols and cols["a"] < len(r) and (r[cols["a"]] or "").strip():
            t_a = (r[cols["a"]] or "").strip()
            t_b = (r[cols["b"]] or "").strip() if (cols["b"] != -1 and cols["b"] < len(r)) else ""
            t_c = (r[cols["c"]] or "").strip() if (cols["c"] != -1 and cols["c"] < len(r)) else ""
            t_d = (r[cols["d"]] or "").strip() if (cols["d"] != -1 and cols["d"] < len(r)) else ""
            opts = [
                {"key": "A", "text": t_a},
                {"key": "B", "text": t_b},
                {"key": "C", "text": t_c},
                {"key": "D", "text": t_d},
            ]
        else:
            stem_for_clean, opts = _split_stem_and_inline_mcq(stem)

        stem_clean = _strip_question_prefix(stem_for_clean)

        raw_ans_col = (r[cols["ans"]] or "").strip() if (cols["ans"] != -1 and cols["ans"] < len(r)) else ""
        if len(opts) == 4:
            cand_ans = raw_ans_col.upper()[:1]
            ans_dung = cand_ans if cand_ans in ["A", "B", "C", "D"] else "A"

        raw_bloom = (r[cols["bloom"]] or "").strip() if (cols["bloom"] != -1 and cols["bloom"] < len(r)) else ""
        bloom_val = normalize_bloom_level(raw_bloom, default=(code_bloom or guess_bloom_from_stem(stem_clean)))

        raw_mod = (r[cols["mod"]] or "").strip() if (cols["mod"] != -1 and cols["mod"] < len(r)) else ""
        mod_id = match_module_code(raw_mod, stem_clean, modules) if raw_mod else (
            code_mod or match_module_code(None, stem_clean, modules)
        )

        explain_val = (r[cols["explain"]] or "").strip() if (cols["explain"] != -1 and cols["explain"] < len(r)) else ""
        score_val = _parse_diem_value(r[cols["score"]]) if (cols["score"] != -1 and cols["score"] < len(r)) else None

        src_code_single = re.sub(r"\s+", " ", code_val).strip() or None
        if len(opts) == 4:
            extracted.append({
                "source_code": src_code_single,
                "noi_dung": stem_clean,
                "phuong_an": opts,
                "dap_an_dung": ans_dung,
                "giai_thich": explain_val,
                "bloom": bloom_val,
                "module_id": mod_id,
                "loai": "trac_nghiem",
            })
        else:
            # Tự luận / Vấn đáp: lấy đáp án từ cột giải thích hoặc cột đáp án (nếu chứa văn bản)
            ans_text = explain_val or raw_ans_col
            ans_entries = [(line.strip(), None) for line in ans_text.split("\n") if line.strip()]
            final_diem, rubric, explain_joined = _build_rubric_from_answer_entries(
                ans_entries,
                total_diem=score_val,
                default_score=default_score,
            )
            extracted.append({
                "source_code": src_code_single,
                "noi_dung": stem_clean,
                "phuong_an": None,
                "dap_an_dung": None,
                "giai_thich": explain_joined,
                "huong_dan_cham": rubric or [{"y": 1, "noi_dung": explain_joined or "Đạt yêu cầu chuyên môn.", "diem": final_diem}],
                "diem": final_diem,
                "bloom": bloom_val,
                "module_id": mod_id,
                "loai": default_essay_type,
            })

    return extracted


def parse_docx_questions(
    file_bytes: bytes,
    modules: List[ModuleModel],
    default_essay_type: str = "tu_luan",
    default_score: float = 2.0,
) -> List[Dict[str, Any]]:
    """Phân tích file Word .docx chứa câu hỏi (hỗ trợ cả dạng bảng, nhiều bảng nối tiếp không lặp tiêu đề, và dạng văn bản đoạn)."""
    import docx
    doc = docx.Document(io.BytesIO(file_bytes))
    extracted: List[Dict[str, Any]] = []

    # 1. Kiểm tra nếu có bảng chứa câu hỏi
    if doc.tables:
        last_headers: Optional[List[str]] = None
        for table in doc.tables:
            if not table.rows:
                continue
            raw_table_rows = [[c.text.strip() for c in row.cells] for row in table.rows]
            headers, data_rows, last_headers = _extract_headers_and_data_rows(
                raw_table_rows,
                fallback_headers=last_headers,
            )
            if not data_rows:
                continue
            extracted.extend(
                _parse_tabular_rows(
                    headers=headers,
                    rows=data_rows,
                    modules=modules,
                    default_essay_type=default_essay_type,
                    default_score=default_score,
                )
            )

        if extracted:
            return extracted

    # 2. Nếu không có bảng hoặc bảng không khớp, giữ nguyên ranh giới dòng trống giữa các đoạn để phân tích văn bản
    full_text = "\n".join(p.text for p in doc.paragraphs)
    return parse_text_questions(
        full_text,
        modules,
        default_essay_type=default_essay_type,
        default_score=default_score,
    )


def parse_excel_questions(
    file_bytes: bytes,
    modules: List[ModuleModel],
    default_essay_type: str = "tu_luan",
    default_score: float = 2.0,
) -> List[Dict[str, Any]]:
    """Phân tích file Excel .xlsx chứa câu hỏi."""
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(file_bytes), data_only=True)
    sheet = wb.active

    rows = list(sheet.iter_rows(values_only=True))
    if not rows:
        return []

    str_rows = [[str(c).strip() if c is not None else "" for c in r] for r in rows]
    headers, data_rows, _ = _extract_headers_and_data_rows(str_rows)
    if not data_rows:
        return []
    return _parse_tabular_rows(
        headers=headers,
        rows=data_rows,
        modules=modules,
        default_essay_type=default_essay_type,
        default_score=default_score,
    )


def parse_csv_questions(
    file_bytes: bytes,
    modules: List[ModuleModel],
    default_essay_type: str = "tu_luan",
    default_score: float = 2.0,
) -> List[Dict[str, Any]]:
    """Phân tích file CSV câu hỏi."""
    text = ""
    for enc in ["utf-8-sig", "utf-8", "cp1258", "latin-1"]:
        try:
            text = file_bytes.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if not text:
        text = file_bytes.decode("utf-8", errors="ignore")

    reader = csv.reader(io.StringIO(text))
    rows = list(reader)
    if not rows:
        return []

    str_rows = [[c.strip() for c in r] for r in rows]
    headers, data_rows, _ = _extract_headers_and_data_rows(str_rows)
    if not data_rows:
        return []
    return _parse_tabular_rows(
        headers=headers,
        rows=data_rows,
        modules=modules,
        default_essay_type=default_essay_type,
        default_score=default_score,
    )


def parse_json_questions(
    file_bytes: bytes,
    modules: List[ModuleModel],
    default_essay_type: str = "tu_luan",
    default_score: float = 2.0,
) -> List[Dict[str, Any]]:
    """Phân tích file JSON danh sách câu hỏi."""
    text = file_bytes.decode("utf-8", errors="ignore")
    data = json.loads(text)
    items = data if isinstance(data, list) else data.get("questions", data.get("items", []))

    extracted = []
    for it in items:
        stem = it.get("noi_dung") or it.get("question") or it.get("stem") or ""
        if not stem:
            continue
        stem_clean = _strip_question_prefix(stem)

        opts = it.get("phuong_an") or it.get("options")
        if isinstance(opts, dict):
            opts = [{"key": k.upper(), "text": str(v)} for k, v in opts.items()]

        ans = str(it.get("dap_an_dung") or it.get("answer") or "A").strip().upper()[:1]
        raw_bloom = str(it.get("bloom") or it.get("level") or "")
        bloom_val = normalize_bloom_level(raw_bloom, default=guess_bloom_from_stem(stem_clean))
        raw_mod = str(it.get("module_id") or it.get("module") or it.get("chapter") or "")
        mod_id = match_module_code(raw_mod, stem_clean, modules)

        is_mcq = bool(opts)
        loai_q = it.get("loai") or ("trac_nghiem" if is_mcq else default_essay_type)
        giai_thich = it.get("giai_thich") or it.get("explanation") or ""
        rubric = it.get("huong_dan_cham")
        diem_val = float(it.get("diem", default_score)) if not is_mcq else None

        if not is_mcq and not rubric:
            ans_entries = [(line.strip(), None) for line in giai_thich.split("\n") if line.strip()]
            diem_val, rubric, giai_thich = _build_rubric_from_answer_entries(
                ans_entries,
                total_diem=diem_val,
                default_score=default_score,
            )

        src_code = str(it.get("ma") or it.get("source_code") or it.get("code") or "").strip() or None
        raw_co_dinh = it.get("co_dinh")
        if isinstance(raw_co_dinh, list):
            co_dinh_val = [str(x).strip().upper() for x in raw_co_dinh if str(x).strip()]
        elif isinstance(raw_co_dinh, str) and raw_co_dinh.strip():
            co_dinh_val = [x.strip().upper() for x in re.split(r"[,;\s]+", raw_co_dinh) if x.strip()]
        else:
            co_dinh_val = []

        extracted.append({
            "source_code": src_code,
            "noi_dung": stem_clean,
            "phuong_an": opts,
            "dap_an_dung": ans if is_mcq else None,
            "co_dinh": co_dinh_val if is_mcq and co_dinh_val else None,
            "giai_thich": giai_thich,
            "huong_dan_cham": rubric if not is_mcq else None,
            "bloom": bloom_val,
            "module_id": mod_id,
            "loai": loai_q,
            "diem": diem_val,
        })
    return extracted


def _split_text_blocks(text: str) -> List[str]:
    """Tách văn bản thành từng khối câu hỏi; ưu tiên tiền tố Câu/Bài/Mã câu để tránh cắt nhầm các ý 1., 2. trong đáp án."""
    explicit_pat = r"(?:Câu\s*\d+|Question\s*\d+|Bài\s*\d+|C\d+-\d+-\d+)"
    if re.search(rf"(?:^|\n)\s*{explicit_pat}[:\.\s]", text.strip(), flags=re.IGNORECASE):
        split_pat = rf"(?:\r?\n|^)\s*(?={explicit_pat}[:\.\s])"
    else:
        split_pat = rf"(?:\r?\n|^)\s*(?=(?:{explicit_pat}|\b\d+\.)[:\.\s])"

    numbered_blocks = re.split(split_pat, text.strip(), flags=re.IGNORECASE)
    numbered_blocks = [b.strip() for b in numbered_blocks if b and b.strip()]

    # Kiểm tra xem thực sự có ít nhất 1 khối bắt đầu bằng dấu mốc đánh số hay không
    has_marker = any(
        re.match(r"^(?:Câu\s*\d+|Question\s*\d+|Bài\s*\d+|C\d+-\d+-\d+|\d+\.)[:\.\s]", b, flags=re.IGNORECASE)
        for b in numbered_blocks
    )
    if has_marker:
        return numbered_blocks

    # Nếu không đánh số Câu 1/2..., tách theo dòng trống giữa các cụm (dòng đầu đề bài + các dòng sau đáp án)
    para_blocks = [b.strip() for b in re.split(r"\r?\n\s*\r?\n+", text.strip()) if b and b.strip()]
    return para_blocks if len(para_blocks) > 1 else numbered_blocks


def parse_text_questions(
    text: str,
    modules: List[ModuleModel],
    default_essay_type: str = "tu_luan",
    default_score: float = 2.0,
) -> List[Dict[str, Any]]:
    """Phân tích văn bản thô dạng đề thi: hỗ trợ trắc nghiệm A-D và tự luận/vấn đáp (dòng đầu đề bài, các dòng sau là đáp án)."""
    extracted: List[Dict[str, Any]] = []
    blocks = _split_text_blocks(text)

    for block in blocks:
        block = block.strip()
        if not block:
            continue

        # Tìm các phương án A, B, C, D
        opt_matches = list(re.finditer(r"(?:^|\n)\s*([A-D])[\.\:\)]\s*([^\n\r]+)", block))

        if len(opt_matches) >= 4:
            # Câu trắc nghiệm
            stem = block[:opt_matches[0].start()].strip()
            stem_clean = _strip_question_prefix(stem)

            opts = []
            for m in opt_matches[:4]:
                opts.append({"key": m.group(1).upper(), "text": m.group(2).strip()})

            ans_match = re.search(r"(?:Đáp án|Đ/A|Answer|Key)[\:\s]+([A-D])", block, flags=re.IGNORECASE)
            ans = ans_match.group(1).upper() if ans_match else "A"

            exp_match = re.search(r"(?:Giải thích|Ghi chú|Explanation)[\:\s]+([^\n\r]+)", block, flags=re.IGNORECASE)
            explain = exp_match.group(1).strip() if exp_match else ""

            bloom_match = re.search(r"(?:Mức độ|Bloom|Cấp độ)[\:\s]+([^\n\r]+)", block, flags=re.IGNORECASE)
            raw_bloom = bloom_match.group(1).strip() if bloom_match else ""
            bloom_val = normalize_bloom_level(raw_bloom, default=guess_bloom_from_stem(stem_clean))

            mod_match = re.search(r"(?:Chương|Module|Bài)[\:\s]+([^\n\r]+)", block, flags=re.IGNORECASE)
            raw_mod = mod_match.group(1).strip() if mod_match else ""
            mod_id = match_module_code(raw_mod, stem_clean, modules)

            extracted.append({
                "noi_dung": stem_clean,
                "phuong_an": opts,
                "dap_an_dung": ans,
                "giai_thich": explain,
                "bloom": bloom_val,
                "module_id": mod_id,
                "loai": "trac_nghiem",
            })
        else:
            # Câu tự luận hoặc vấn đáp: dòng đầu là đề bài (câu hỏi), các dòng sau là đáp án
            raw_lines = [l.strip() for l in block.split("\n") if l.strip()]
            if not raw_lines:
                continue

            # Tách các dòng metadata (Mức độ, Module, Điểm, Loại) ra khỏi nội dung đề bài & đáp án
            raw_bloom = ""
            raw_mod = ""
            explicit_diem: Optional[float] = None
            explicit_type = default_essay_type
            content_lines: List[str] = []

            for idx_l, l in enumerate(raw_lines):
                if idx_l > 0 and re.match(r"^(?:Mức độ|Bloom|Cấp độ)\s*:", l, flags=re.IGNORECASE):
                    raw_bloom = re.sub(r"^(?:Mức độ|Bloom|Cấp độ)\s*:\s*", "", l, flags=re.IGNORECASE).strip()
                    continue
                if idx_l > 0 and re.match(r"^(?:Chương|Module|Bài)\s*:", l, flags=re.IGNORECASE):
                    raw_mod = re.sub(r"^(?:Chương|Module|Bài)\s*:\s*", "", l, flags=re.IGNORECASE).strip()
                    continue
                if idx_l > 0 and re.match(r"^(?:Điểm|Thang điểm|Score)\s*:", l, flags=re.IGNORECASE):
                    explicit_diem = _parse_diem_value(l) or explicit_diem
                    continue
                if idx_l > 0 and re.match(r"^(?:Loại|Hình thức)\s*:", l, flags=re.IGNORECASE):
                    t_low = l.lower()
                    if "vấn đáp" in t_low or "van_dap" in t_low:
                        explicit_type = "van_dap"
                    elif "tự luận" in t_low or "tu_luan" in t_low:
                        explicit_type = "tu_luan"
                    continue
                content_lines.append(l)

            if not content_lines:
                continue

            first_line = content_lines[0]
            is_explicit_q = bool(_QUESTION_MARKER_RE.match(first_line))
            is_action_prompt = any(
                first_line.lower().startswith(kw)
                for kw in ["hãy", "trình bày", "phân tích", "giải thích", "chứng minh", "nêu", "viết", "thiết kế", "cho ", "tính ", "so sánh"]
            ) or first_line.endswith("?")
            is_title = any(kw in first_line.lower() for kw in ["ngân hàng", "đề thi", "kết thúc học phần", "thời gian làm bài", "mã đề"])

            # Cho phép nhận block không đánh số nếu có dòng đầu là câu hỏi/đề bài và các dòng sau là đáp án
            has_answer_lines = len(content_lines) >= 2
            if not is_title and (is_explicit_q or is_action_prompt or has_answer_lines):
                # Kiểm tra nếu có nhãn tường minh phân tách Đáp án / Hướng dẫn chấm ở giữa
                marker_idx = -1
                for k_idx, l_txt in enumerate(content_lines):
                    if k_idx > 0 and re.match(r"^(?:Đáp án|Trả lời|Hướng dẫn chấm|HD chấm|Gợi ý trả lời|Gợi ý)[:\s]*", l_txt, flags=re.IGNORECASE):
                        marker_idx = k_idx
                        break

                if marker_idx != -1:
                    stem_raw = "\n".join(content_lines[:marker_idx])
                    first_ans = re.sub(r"^(?:Đáp án|Trả lời|Hướng dẫn chấm|HD chấm|Gợi ý trả lời|Gợi ý)[:\s]*", "", content_lines[marker_idx], flags=re.IGNORECASE).strip()
                    answer_lines = ([first_ans] if first_ans else []) + content_lines[marker_idx + 1:]
                else:
                    # Quy tắc chuẩn theo yêu cầu: Dòng đầu là đề bài (câu hỏi), các dòng sau là đáp án
                    stem_raw = content_lines[0]
                    answer_lines = content_lines[1:]

                # Bắt mã câu hỏi nếu dòng đầu có C1-1-001
                code_match = re.match(r"^(C\d+-\d+-\d+)\b", stem_raw, flags=re.IGNORECASE)
                code_str = code_match.group(1) if code_match else None
                code_mod, code_bloom = _parse_code_metadata(code_str, modules)

                stem_clean = _strip_question_prefix(stem_raw)
                stem_clean, inline_stem_score = _extract_inline_score_and_clean(stem_clean)

                if len(stem_clean) >= 8:
                    bloom_val = normalize_bloom_level(
                        raw_bloom,
                        default=(code_bloom or guess_bloom_from_stem(stem_clean)),
                    )
                    mod_id = match_module_code(raw_mod, stem_clean, modules) if raw_mod else (
                        code_mod or match_module_code(None, stem_clean, modules)
                    )
                    ans_entries = [(line, None) for line in answer_lines]
                    final_diem, rubric, explain_text = _build_rubric_from_answer_entries(
                        ans_entries,
                        total_diem=explicit_diem or inline_stem_score,
                        default_score=default_score,
                    )

                    extracted.append({
                        "source_code": code_str,
                        "noi_dung": stem_clean,
                        "phuong_an": None,
                        "dap_an_dung": None,
                        "giai_thich": explain_text,
                        "huong_dan_cham": rubric or ([{"y": 1, "noi_dung": explain_text, "diem": final_diem}] if explain_text else [{"y": 1, "noi_dung": "Đạt yêu cầu chuyên môn.", "diem": final_diem}]),
                        "diem": final_diem,
                        "bloom": bloom_val,
                        "module_id": mod_id,
                        "loai": explicit_type,
                    })

    return extracted


def recalibrate_matrices_from_bank(course_id: int, db: Session, user_id: str = "giang_vien") -> Dict[str, Any]:
    """Hiệu chỉnh lại các ma trận (bank_matrix và exam_matrix) theo ngân hàng câu hỏi thực tế trong CSDL (SPEC N3 & N10)."""
    course = db.query(CourseModel).filter_by(id=course_id).first()
    if not course:
        raise EntityNotFoundException("Học phần", str(course_id))

    modules = db.query(ModuleModel).filter_by(course_id=course_id).order_by(ModuleModel.id).all()
    if not modules:
        raise AQBBException(code="NO_MODULES", message="Học phần chưa có module nào.")

    questions = (
        db.query(QuestionModel)
        .filter(QuestionModel.course_id == course_id, QuestionModel.status != "archived")
        .all()
    )
    if not questions:
        raise AQBBException(code="EMPTY_BANK", message="Học phần chưa có câu hỏi nào để hiệu chỉnh ma trận.")

    # 1. Thống kê số lượng câu hỏi thực tế theo từng ô (module_id, bloom)
    actual_counts: Dict[str, Dict[str, int]] = {}
    for m in modules:
        actual_counts[m.module_code] = {b: 0 for b in BLOOM_ORDER}

    for q in questions:
        m_id = q.module_id
        b = q.bloom
        if m_id not in actual_counts:
            actual_counts[m_id] = {bl: 0 for bl in BLOOM_ORDER}
        if b not in actual_counts[m_id]:
            actual_counts[m_id][b] = 0
        actual_counts[m_id][b] += 1

    total_bank_count = len(questions)

    # 2. Cập nhật Ma trận Ngân hàng (bank_matrix)
    bank_rec = db.query(MatrixModel).filter_by(course_id=course_id, matrix_type="bank_matrix").first()
    if not bank_rec:
        bank_rec = MatrixModel(course_id=course_id, matrix_type="bank_matrix")

    bank_rows = []
    for m in modules:
        bloom_dict = actual_counts.get(m.module_code, {b: 0 for b in BLOOM_ORDER})
        bank_rows.append(MatrixRow(
            module_id=m.module_code,
            clo_ids=m.clo_ids or [],
            bloom=bloom_dict,
            tong=sum(bloom_dict.values()),
            ti_le=0.0
        ))

    bank_matrix = Matrix(
        matrix_type=MatrixType.BANK_MATRIX,
        tong_cau=total_bank_count,
        rows=bank_rows,
        status=MatrixStatus.APPROVED
    )
    calc = MatrixCalculator()
    bank_matrix = calc.recalculate_matrix(bank_matrix)
    _matrix_to_model(course_id, bank_matrix, bank_rec)
    db.add(bank_rec)

    # 3. Cập nhật quy mô ngân hàng trong ExamConfigModel (tự khởi tạo nếu học phần mới chưa có)
    config = db.query(ExamConfigModel).filter_by(course_id=course_id).first()
    if not config:
        try:
            from app.services.ingestion.service import get_syllabus_by_course_id
            from app.services.policy.engine import propose_exam_policy

            syllabus = get_syllabus_by_course_id(course_id, db)
            proposed, _ = propose_exam_policy(syllabus)
            config = ExamConfigModel(
                course_id=course_id,
                hinh_thuc=proposed.hinh_thuc.value,
                thoi_gian_lam_bai_phut=proposed.thoi_gian_lam_bai_phut,
                thang_diem=proposed.thang_diem,
                trac_nghiem=proposed.trac_nghiem.model_dump() if proposed.trac_nghiem else None,
                tu_luan=proposed.tu_luan.model_dump() if proposed.tu_luan else None,
                van_dap=proposed.van_dap.model_dump() if proposed.van_dap else None,
                quy_mo_ngan_hang=proposed.quy_mo_ngan_hang.model_dump(),
                tai_lieu_duoc_su_dung=proposed.tai_lieu_duoc_su_dung,
                nguon=proposed.nguon,
                ly_do_ngoai_le=proposed.ly_do_ngoai_le,
                is_confirmed=1,
            )
            db.add(config)
            db.flush()
        except Exception:
            config = None
    if config:
        tn_cnt = sum(1 for q in questions if q.loai == "trac_nghiem")
        tl_cnt = sum(1 for q in questions if q.loai == "tu_luan")
        vd_cnt = sum(1 for q in questions if q.loai == "van_dap")
        thang = float(config.thang_diem or 10.0)

        if tn_cnt > 0 and tl_cnt > 0:
            config.hinh_thuc = "tn_ket_hop_tl"
            prev_tn = (config.trac_nghiem or {}).get("so_cau_moi_de", 20)
            prev_tl = (config.tu_luan or {}).get("so_cau_moi_de", 2)
            tn_exam = max(1, min(int(prev_tn), tn_cnt, 200))
            tl_exam = max(1, min(int(prev_tl), tl_cnt, 20))
            config.trac_nghiem = {"so_cau_moi_de": tn_exam, "diem_tong": round(thang * 0.4, 2)}
            config.tu_luan = {"so_cau_moi_de": tl_exam, "diem_moi_cau": round((thang * 0.6) / tl_exam, 2)}
            config.van_dap = None
            scale = {"trac_nghiem": tn_cnt, "tu_luan": tl_cnt, "van_dap": 0, "tong_cau": total_bank_count}
        elif tn_cnt > 0:
            config.hinh_thuc = "trac_nghiem"
            prev_tn = (config.trac_nghiem or {}).get("so_cau_moi_de", 40)
            tn_exam = max(1, min(int(prev_tn), tn_cnt, 200))
            config.trac_nghiem = {"so_cau_moi_de": tn_exam, "diem_tong": thang}
            config.tu_luan = None
            config.van_dap = None
            scale = {"trac_nghiem": tn_cnt, "tu_luan": 0, "van_dap": 0, "tong_cau": total_bank_count}
        elif tl_cnt > 0:
            config.hinh_thuc = "tu_luan"
            prev_tl = (config.tu_luan or {}).get("so_cau_moi_de", 5)
            tl_exam = max(1, min(int(prev_tl), tl_cnt, 20))
            config.tu_luan = {"so_cau_moi_de": tl_exam, "diem_moi_cau": round(thang / tl_exam, 2)}
            config.trac_nghiem = None
            config.van_dap = None
            scale = {"trac_nghiem": 0, "tu_luan": tl_cnt, "van_dap": 0, "tong_cau": total_bank_count}
        elif vd_cnt > 0:
            config.hinh_thuc = "van_dap"
            prev_vd = (config.van_dap or {}).get("so_cau_moi_phieu", 2)
            vd_exam = max(1, min(int(prev_vd), vd_cnt, 10))
            config.van_dap = {
                "chuan_bi_phut": int((config.van_dap or {}).get("chuan_bi_phut", 15)),
                "tra_loi_phut": int((config.van_dap or {}).get("tra_loi_phut", 10)),
                "so_cau_moi_phieu": vd_exam,
            }
            config.trac_nghiem = None
            config.tu_luan = None
            scale = {"trac_nghiem": 0, "tu_luan": 0, "van_dap": vd_cnt, "tong_cau": total_bank_count}
        else:
            scale = dict(config.quy_mo_ngan_hang or {})
            scale["tong_cau"] = total_bank_count
        config.quy_mo_ngan_hang = scale
        db.add(config)

    # 4. Hiệu chỉnh Ma trận Đề thi (exam_matrix)
    exam_target_total = 40
    if config:
        if config.hinh_thuc == "tu_luan":
            exam_target_total = (config.tu_luan or {}).get("so_cau_moi_de", 5)
        elif config.hinh_thuc == "van_dap":
            exam_target_total = (config.van_dap or {}).get("so_cau_moi_phieu", 2)
        else:
            exam_target_total = (config.trac_nghiem or {}).get("so_cau_moi_de", 40)

    # Đảm bảo số câu đề thi không vượt quá ngân hàng
    exam_target_total = min(exam_target_total, total_bank_count)

    raw_exam_cells: Dict[str, Dict[str, int]] = {}
    for m in modules:
        raw_exam_cells[m.module_code] = {}
        for b in BLOOM_ORDER:
            b_val = actual_counts.get(m.module_code, {}).get(b, 0)
            if total_bank_count > 0:
                e_val = int(round((b_val / total_bank_count) * exam_target_total))
            else:
                e_val = 0
            e_val = min(e_val, b_val)
            raw_exam_cells[m.module_code][b] = e_val

    # Cân đối sai số làm tròn để tổng đề thi khớp đúng exam_target_total
    current_exam_sum = sum(sum(cells.values()) for cells in raw_exam_cells.values())
    diff = exam_target_total - current_exam_sum

    if diff > 0:
        for m in modules:
            if diff <= 0:
                break
            for b in BLOOM_ORDER:
                b_val = actual_counts.get(m.module_code, {}).get(b, 0)
                e_val = raw_exam_cells[m.module_code][b]
                if b_val > e_val:
                    raw_exam_cells[m.module_code][b] += 1
                    diff -= 1
                    if diff <= 0:
                        break
    elif diff < 0:
        for m in reversed(modules):
            if diff >= 0:
                break
            for b in reversed(BLOOM_ORDER):
                if raw_exam_cells[m.module_code][b] > 0:
                    raw_exam_cells[m.module_code][b] -= 1
                    diff += 1
                    if diff >= 0:
                        break

    exam_rows = []
    for m in modules:
        exam_rows.append(MatrixRow(
            module_id=m.module_code,
            clo_ids=m.clo_ids or [],
            bloom=raw_exam_cells[m.module_code],
            tong=sum(raw_exam_cells[m.module_code].values()),
            ti_le=0.0
        ))

    exam_matrix = Matrix(
        matrix_type=MatrixType.EXAM_MATRIX,
        tong_cau=exam_target_total,
        rows=exam_rows,
        status=MatrixStatus.APPROVED
    )
    exam_matrix = calc.recalculate_matrix(exam_matrix)

    exam_rec = db.query(MatrixModel).filter_by(course_id=course_id, matrix_type="exam_matrix").first()
    if not exam_rec:
        exam_rec = MatrixModel(course_id=course_id, matrix_type="exam_matrix")
    _matrix_to_model(course_id, exam_matrix, exam_rec)
    db.add(exam_rec)

    # 5. Ghi Audit Log truy vết
    audit = AuditLogModel(
        course_id=course_id,
        entity_type="matrices",
        entity_id=str(course_id),
        action="recalibrate_matrices_from_bank",
        after_state={
            "bank_total": total_bank_count,
            "exam_total": exam_target_total,
            "modules_count": len(modules),
        },
        user_id=user_id,
    )
    db.add(audit)
    db.commit()

    return {
        "bank_total": total_bank_count,
        "exam_total": exam_target_total,
        "distribution": actual_counts,
        "bank_matrix": _model_to_matrix(bank_rec).model_dump(),
        "exam_matrix": _model_to_matrix(exam_rec).model_dump(),
    }


def parse_question_bank_bytes(
    filename: str,
    file_bytes: bytes,
    modules: List[ModuleModel],
    default_essay_type: str = "tu_luan",
    default_score: float = 2.0,
) -> List[Dict[str, Any]]:
    """Phân tích tệp danh sách câu hỏi (.docx, .xlsx, .csv, .json, .txt) mà không ghi vào CSDL."""
    fn = (filename or "").lower()
    raw_questions: List[Dict[str, Any]] = []

    if fn.endswith(".docx"):
        raw_questions = parse_docx_questions(file_bytes, modules, default_essay_type=default_essay_type, default_score=default_score)
    elif fn.endswith(".xlsx"):
        raw_questions = parse_excel_questions(file_bytes, modules, default_essay_type=default_essay_type, default_score=default_score)
    elif fn.endswith(".csv"):
        raw_questions = parse_csv_questions(file_bytes, modules, default_essay_type=default_essay_type, default_score=default_score)
    elif fn.endswith(".json"):
        raw_questions = parse_json_questions(file_bytes, modules, default_essay_type=default_essay_type, default_score=default_score)
    elif fn.endswith(".txt"):
        text = file_bytes.decode("utf-8", errors="ignore")
        raw_questions = parse_text_questions(text, modules, default_essay_type=default_essay_type, default_score=default_score)
    else:
        raise AQBBException(
            code="UNSUPPORTED_BANK_FILE",
            message=f"Định dạng tệp '{filename}' không được hỗ trợ. Vui lòng tải lên tệp Word (.docx), Excel (.xlsx), CSV, JSON hoặc Text (.txt).",
            status_code=400,
        )

    if not raw_questions:
        raise AQBBException(
            code="EMPTY_BANK_FILE",
            message=f"Không trích xuất được câu hỏi nào từ tệp '{filename}'. Vui lòng kiểm tra lại cấu trúc tệp.",
            status_code=400,
        )
    return raw_questions


def import_bank_questions(
    course_id: int,
    filename: str,
    file_bytes: bytes,
    replace_existing: bool,
    db: Session,
    recalibrate_matrices: bool = True,
    user_id: str = "giang_vien",
) -> Dict[str, Any]:
    """Quy trình toàn diện nạp ngân hàng câu hỏi từ file và hiệu chỉnh lại ma trận (nếu recalibrate_matrices=True)."""
    course = db.query(CourseModel).filter_by(id=course_id).first()
    if not course:
        raise EntityNotFoundException("Học phần", str(course_id))

    modules = db.query(ModuleModel).filter_by(course_id=course_id).order_by(ModuleModel.id).all()
    if not modules:
        raise AQBBException(code="NO_MODULES", message="Học phần chưa có module nào.")

    # Xác định loại câu và điểm mặc định theo chính sách thi hiện tại của học phần
    config = db.query(ExamConfigModel).filter_by(course_id=course_id).first()
    default_essay_type = "van_dap" if (config and config.hinh_thuc == "van_dap") else "tu_luan"
    default_score = 2.0
    if config:
        if config.hinh_thuc == "tu_luan" and config.tu_luan:
            default_score = float(config.tu_luan.get("diem_moi_cau", 2.0))
        elif config.hinh_thuc == "van_dap" and config.van_dap:
            so_phieu = max(1, int(config.van_dap.get("so_cau_moi_phieu") or config.van_dap.get("so_cau_hoi") or 2))
            default_score = round(float(config.thang_diem or 10.0) / so_phieu, 2)

    raw_questions = parse_question_bank_bytes(
        filename=filename,
        file_bytes=file_bytes,
        modules=modules,
        default_essay_type=default_essay_type,
        default_score=default_score,
    )

    # 1. Lưu trữ mềm các câu hỏi chưa khóa cũ nếu chọn replace_existing (không xóa vật lý, giữ mã bất biến N14/N21)
    if replace_existing:
        for old_q in db.query(QuestionModel).filter_by(course_id=course_id, is_locked=False).all():
            if old_q.status != "archived":
                old_q.status = "archived"
        db.commit()

    # 2. Cấp mã định danh tuần tự toàn ngân hàng (N14: tuyệt đối không reset theo từng ô)
    existing_qs = db.query(QuestionModel).filter_by(course_id=course_id).all()
    used_codes = {q.ma.strip().upper() for q in existing_qs if q.ma}
    seq_pattern = re.compile(r"^C\d+-\d+-(\d+)$", re.IGNORECASE)
    global_max_seq = 0
    for q in existing_qs:
        if q.ma:
            m_seq = seq_pattern.match(q.ma.strip())
            if m_seq:
                global_max_seq = max(global_max_seq, int(m_seq.group(1)))

    saved_questions: List[QuestionModel] = []
    mod_code_to_mod = {m.module_code: m for m in modules}

    for item in raw_questions:
        mod_id = item.get("module_id") or modules[0].module_code
        if mod_id not in mod_code_to_mod:
            mod_id = modules[0].module_code

        mod_obj = mod_code_to_mod[mod_id]
        clo_id = (mod_obj.clo_ids or ["CLO1"])[0]

        b_name = normalize_bloom_level(str(item.get("bloom") or ""), default="nho")
        b_val = BLOOM_NAME_TO_INT.get(b_name, 1)

        digits = re.findall(r"\d+", (getattr(mod_obj, "ma_kien_thuc", None) or mod_id))
        m_num = int(digits[0]) if digits else 1

        src_code = (item.get("source_code") or "").strip().upper()
        if src_code and seq_pattern.match(src_code) and src_code not in used_codes:
            ma_cau = src_code
            used_codes.add(ma_cau)
            m_src_seq = seq_pattern.match(src_code)
            if m_src_seq:
                global_max_seq = max(global_max_seq, int(m_src_seq.group(1)))
        else:
            global_max_seq += 1
            ma_cau = f"C{m_num}-{b_val}-{global_max_seq:03d}"
            while ma_cau.upper() in used_codes:
                global_max_seq += 1
                ma_cau = f"C{m_num}-{b_val}-{global_max_seq:03d}"
            used_codes.add(ma_cau.upper())

        loai_q = item.get("loai", "trac_nghiem")
        diem_q = item.get("diem")
        rubric_q = item.get("huong_dan_cham")
        if loai_q in {"tu_luan", "van_dap"}:
            target_d = float(diem_q if (diem_q and float(diem_q) > 0) else default_score)
            if not rubric_q:
                rubric_q = [{"y": 1, "noi_dung": "Đạt yêu cầu chuyên môn.", "diem": target_d}]
            else:
                rubric_q = [r for r in rubric_q if float(r.get("diem", 0) or 0) > 0]
                if not rubric_q:
                    rubric_q = [{"y": 1, "noi_dung": "Đạt yêu cầu chuyên môn.", "diem": target_d}]
            diem_q = target_d

        q_model = QuestionModel(
            ma=ma_cau,
            course_id=course_id,
            module_id=mod_id,
            clo_ids=[clo_id],
            bloom=b_name,
            loai=loai_q,
            noi_dung=item["noi_dung"],
            phuong_an=item.get("phuong_an"),
            dap_an_dung=item.get("dap_an_dung"),
            co_dinh=item.get("co_dinh"),
            giai_thich=item.get("giai_thich"),
            diem=diem_q,
            huong_dan_cham=rubric_q,
            source_refs=["uploaded_bank"],
            status="approved",
            is_locked=True,  # Khóa câu hỏi tải lên để bảo vệ tính toàn vẹn
        )
        db.add(q_model)
        saved_questions.append(q_model)

    db.commit()

    # 3. Hiệu chỉnh lại các ma trận theo ngân hàng câu hỏi vừa upload (hoặc giữ nguyên ma trận BM-01 nếu đã tải kèm)
    bank_rec = db.query(MatrixModel).filter_by(course_id=course_id, matrix_type="bank_matrix").first()
    exam_rec = db.query(MatrixModel).filter_by(course_id=course_id, matrix_type="exam_matrix").first()

    if recalibrate_matrices or not bank_rec or not exam_rec:
        recal_result = recalibrate_matrices_from_bank(course_id, db, user_id=user_id)
        msg = (
            f"Đã nạp thành công {len(saved_questions)} câu hỏi từ tệp '{filename}' "
            "và tự động hiệu chỉnh lại Ma trận Ngân hàng & Ma trận Đề thi!"
        )
    else:
        all_qs = (
            db.query(QuestionModel)
            .filter(QuestionModel.course_id == course_id, QuestionModel.status != "archived")
            .all()
        )
        actual_counts: Dict[str, Dict[str, int]] = {
            m.module_code: {b: 0 for b in BLOOM_ORDER} for m in modules
        }
        for q in all_qs:
            actual_counts.setdefault(q.module_id, {b: 0 for b in BLOOM_ORDER})
            actual_counts[q.module_id][q.bloom] = actual_counts[q.module_id].get(q.bloom, 0) + 1

        recal_result = {
            "bank_total": bank_rec.tong_cau or len(all_qs),
            "exam_total": exam_rec.tong_cau or 0,
            "distribution": actual_counts,
            "bank_matrix": _model_to_matrix(bank_rec).model_dump(),
            "exam_matrix": _model_to_matrix(exam_rec).model_dump(),
        }
        msg = (
            f"Đã nạp thành công {len(saved_questions)} câu hỏi từ tệp '{filename}' "
            "(giữ nguyên cấu trúc Ma trận BM-NHCHT-01 đã tải lên)!"
        )

    # 4. Ghi Audit Log
    audit = AuditLogModel(
        course_id=course_id,
        entity_type="question_bank",
        entity_id=str(course_id),
        action="import_question_bank",
        after_state={
            "filename": filename,
            "imported_count": len(saved_questions),
            "replace_existing": replace_existing,
            "recalibrate_matrices": recalibrate_matrices,
            "new_bank_total": recal_result["bank_total"],
            "new_exam_total": recal_result["exam_total"],
        },
        user_id=user_id,
    )
    db.add(audit)
    db.commit()

    return {
        "success": True,
        "message": msg,
        "imported_count": len(saved_questions),
        "recalibration": recal_result,
    }
