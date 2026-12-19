"""Prompt builder for Question Generation conforming to Bloom, CLO, and School Standards."""

from typing import List, Optional
from app.schemas.question import QuestionType

BLOOM_PEDAGOGICAL_GUIDELINES = {
    "nho": (
        "Mức 1 - NHỚ (Remembering):\n"
        "- Yêu cầu sinh viên nhận diện, nhắc lại các khái niệm, định nghĩa, công thức, ký hiệu hoặc sự kiện cơ bản.\n"
        "- Động từ tham chiếu: Định nghĩa, liệt kê, nêu tên, nhận dạng, chọn, phát biểu."
    ),
    "hieu": (
        "Mức 2 - HIỂU (Understanding):\n"
        "- Yêu cầu sinh viên giải thích được ý nghĩa, diễn giải bằng lời của mình, phân biệt các khái niệm hoặc đưa ra ví dụ minh họa.\n"
        "- Động từ tham chiếu: Giải thích, phân biệt, diễn giải, tóm tắt, so sánh đơn giản, minh họa."
    ),
    "van_dung": (
        "Mức 3 - VẬN DỤNG (Applying):\n"
        "- Yêu cầu sinh viên áp dụng quy tắc, công thức, phương pháp đã học vào giải quyết một bài toán, tình huống hoặc kịch bản cụ thể.\n"
        "- Động từ tham chiếu: Tính toán, giải, áp dụng, vận hành, thực thi, viết đoạn mã."
    ),
    "phan_tich": (
        "Mức 4 - PHÂN TÍCH (Analyzing):\n"
        "- Yêu cầu sinh viên chia nhỏ vấn đề thành các thành phần, phân tích cấu trúc, tìm lỗi sai, hoặc so sánh phân tích ưu nhược điểm kỹ thuật.\n"
        "- Động từ tham chiếu: Phân tích, suy luận, đối chiếu, kiểm tra lỗi, phân loại, mổ xẻ cấu trúc."
    ),
    "danh_gia": (
        "Mức 5 - ĐÁNH GIÁ (Evaluating):\n"
        "- Yêu cầu sinh viên đưa ra nhận định, đánh giá tính hiệu quả, lựa chọn giải pháp tối ưu trong các phương án kỹ thuật và biện luận thuyết phục.\n"
        "- Động từ tham chiếu: Đánh giá, thẩm định, phản biện, chọn lựa giải pháp tối ưu, chấm điểm, phê bình."
    ),
    "sang_tao": (
        "Mức 6 - SÁNG TẠO (Creating):\n"
        "- Yêu cầu sinh viên thiết kế, đề xuất kiến trúc mới, tổng hợp giải pháp hoặc cải tiến quy trình để giải quyết bài toán phức tạp.\n"
        "- Động từ tham chiếu: Thiết kế, đề xuất, sáng tạo, xây dựng mô hình, tổng hợp, cải tiến."
    ),
}


def build_system_prompt() -> str:
    return (
        "Bạn là Giảng viên Đại học cao cấp chuyên gia thiết kế đề thi và câu hỏi đánh giá theo chuẩn giáo dục đại học.\n"
        "Nhiệm vụ của bạn là sinh câu hỏi thi chất lượng cao, đúng chuẩn sư phạm, bám sát ma trận Bloom và chuẩn đầu ra (CLO).\n"
        "Mọi câu hỏi phải hoàn toàn bằng TIẾNG VIỆT chuẩn mực, rõ ràng, không mắc lỗi ngữ pháp hay từ ngữ mơ hồ."
    )


def build_generation_prompt(
    module_name: str,
    module_content: str,
    clo_list: List[str],
    bloom_level: str,
    question_type: QuestionType,
    count: int,
    score_per_question: Optional[float] = None,
    context: str = "",
    existing_questions: Optional[List[str]] = None,
    strict_materials_only: bool = False,
) -> str:
    """Xây dựng user prompt chi tiết để sinh một nhóm câu hỏi cho ô ma trận."""
    bloom_key = bloom_level.lower()
    bloom_guide = BLOOM_PEDAGOGICAL_GUIDELINES.get(bloom_key, "Mức độ nhận thức chuẩn theo thang Bloom 6 mức.")

    strict_instruction = ""
    if strict_materials_only:
        strict_instruction = (
            "⚠️ YÊU CẦU BẮT BUỘC VỀ NGUỒN TRI THỨC:\n"
            "- Người dùng đã chọn chế độ: 'CHỈ LẤY THÔNG TIN TỪ TÀI LIỆU TẢI LÊN (Bài giảng, giáo trình...)'.\n"
            "- BẮT BUỘC trích xuất câu hỏi, đáp án đúng và phương án nhiễu TRỰC TIẾP từ phần NGỮ LIỆU THAM KHẢO ở dưới.\n"
            "- TUYỆT ĐỐI KHÔNG tự bịa, suy diễn hay sử dụng bất kỳ kiến thức nào nằm ngoài ngữ liệu được cung cấp.\n"
            "- Mọi câu hỏi phải có dẫn chứng cụ thể từ tài liệu tham khảo.\n\n"
        )

    type_instructions = ""
    if question_type == QuestionType.TRAC_NGHIEM:
        type_instructions = (
            "LOẠI CÂU HỎI: TRẮC NGHIỆM KHÁCH QUAN (Nhiều lựa chọn)\n"
            "- Mỗi câu hỏi gồm thân câu và CHÍNH XÁC 4 phương án A, B, C, D.\n"
            "- Chỉ có DUY NHẤT một đáp án đúng (dap_an_dung là 'A', 'B', 'C' hoặc 'D').\n"
            "- Không để lộ đáp án đúng trong thân câu.\n"
            "- Các phương án nhiễu (distractor) phải hợp lý, mang tính chuyên môn, bẫy các lỗi sai phổ biến của sinh viên.\n"
            "- Hạn chế phương án 'Cả 3 đáp án trên đều đúng' (nếu có, phải đặt ở D và gán co_dinh = ['D']).\n"
            "- Cung cấp lời giải thích (giai_thich) rõ ràng vì sao đáp án đó đúng và vì sao 3 phương án còn lại sai."
        )
    elif question_type == QuestionType.TU_LUAN or question_type == QuestionType.VAN_DAP:
        score_val = score_per_question if score_per_question else 2.0
        type_instructions = (
            f"LOẠI CÂU HỎI: TỰ LUẬN / VẤN ĐÁP (Thang điểm: {score_val} điểm)\n"
            f"- Đề bài rõ ràng, chi tiết, nêu cụ thể các yêu cầu cần giải quyết.\n"
            f"- Tổng điểm của câu (diem) phải là {score_val}.\n"
            "- BẮT BUỘC có hướng dẫn chấm (huong_dan_cham) chia thành các ý cụ thể (Ý 1, Ý 2...).\n"
            f"- QUY TẮC BẮT BUỘC: Tổng điểm thành phần của các ý chấm trong huong_dan_cham PHẢI BẰNG ĐÚNG {score_val} điểm (SPEC N16)."
        )

    context_section = ""
    if context.strip():
        context_section = f"NGỮ LIỆU THAM KHẢO:\n\"\"\"\n{context.strip()}\n\"\"\"\n"

    existing_section = ""
    if existing_questions and len(existing_questions) > 0:
        samples = "\n".join(f"- {q[:120]}..." for q in existing_questions[:15])
        existing_section = (
            "CÁC CÂU HỎI ĐÃ CÓ TRONG MODULE NÀY (TUYỆT ĐỐI KHÔNG SINH TRÙNG LẶP NỘI DUNG/Ý TƯỞNG VỚI CÁC CÂU NÀY):\n"
            f"{samples}\n\n"
        )

    clos_str = ", ".join(clo_list) if clo_list else "CLO của học phần"

    prompt = (
        f"Hãy sinh chính xác {count} câu hỏi thi theo thông số sau:\n\n"
        f"1. Module / Chương: {module_name}\n"
        f"   Nội dung cốt lõi: {module_content}\n"
        f"2. Chuẩn đầu ra (CLO) liên kết: {clos_str}\n"
        f"3. Mức nhận thức Bloom yêu cầu:\n{bloom_guide}\n\n"
        f"{type_instructions}\n\n"
        f"{strict_instruction}"
        f"{context_section}"
        f"{existing_section}"
        f"YÊU CẦU ĐẦU RA:\n"
        f"- Trả về JSON theo đúng định dạng được yêu cầu.\n"
        f"- TUYỆT ĐỐI KHÔNG chèn phần trích dẫn nguồn (như [Tài liệu:...], (Chương..., Trang...), (xem trang...), v.v.) vào trong nội dung câu hỏi (noi_dung). Thân câu hỏi phải hoàn toàn tự nhiên, chuẩn mực sư phạm như trong một đề thi chính thức.\n"
        f"- TUYỆT ĐỐI KHÔNG đưa tên của Module hoặc Chương (ví dụ: '{module_name}') vào trong nội dung câu hỏi (noi_dung). Câu hỏi phải hỏi trực tiếp về bản chất khái niệm kỹ thuật, thuật toán, cấu trúc hoặc giải pháp bài toán thực tế, không nhắc lại tên chương hay tên module.\n"
        f"- Sinh đủ chính xác {count} câu hỏi có chất lượng chuyên môn cao."
    )
    return prompt

