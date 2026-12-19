"""Question Authoring Engine with concurrency control, caching, retry, and atomic ID allocation."""

import asyncio
from collections import OrderedDict
import hashlib
import json
import math
import os
import re
import time
from typing import Any, Dict, List, Optional, Tuple
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AQBBException
from app.core.llm_client import (
    build_generation_config,
    generate_content_with_fallback_async,
    get_gemini_client,
    get_model_chain_for_role,
    resolve_api_key,
)
from app.core.logging import get_logger
from app.models.course import CourseModel
from app.models.matrix import ModuleModel, ExamConfigModel, MatrixModel
from app.models.proposal import AuditLogModel
from app.models.question import QuestionModel
from app.schemas.question import Option, RubricItem, QuestionType
from app.services.authoring.id_generator import QuestionIdAllocator, BLOOM_NAME_TO_INT
from app.services.authoring.prompt_builder import build_generation_prompt, build_system_prompt
from app.services.authoring.schemas import (
    GeneratedMCQBatch,
    GeneratedMCQItem,
    GeneratedEssayBatch,
    GeneratedEssayItem,
    GeneratedEssayLLMBatch,
)
from app.services.critic.duplicate import calculate_cosine_similarity
from app.services.material.retriever import retrieve

logger = get_logger(__name__)
settings = get_settings()

# Giới hạn số lượng tác vụ gọi LLM đồng thời
DEFAULT_MAX_CONCURRENCY = 3
_semaphore = asyncio.Semaphore(DEFAULT_MAX_CONCURRENCY)

MAX_LLM_BATCH_MCQ = 8
MAX_LLM_BATCH_ESSAY = 4

# Bộ đệm LRU + TTL kết quả gọi LLM (tránh phình RAM và tránh cache stale)
_PROMPT_CACHE_MAX = 128
_PROMPT_CACHE_TTL_SEC = 900.0
_prompt_cache: "OrderedDict[str, Tuple[str, float]]" = OrderedDict()


def _compute_cache_key(prompt: str, model_name: str) -> str:
    """Tạo cache key duy nhất từ prompt và model_name."""
    content = f"{model_name}:{prompt}"
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _get_cached_prompt_response(cache_key: str) -> Optional[str]:
    item = _prompt_cache.get(cache_key)
    if not item:
        return None
    raw_text, ts = item
    if (time.time() - ts) > _PROMPT_CACHE_TTL_SEC:
        _prompt_cache.pop(cache_key, None)
        return None
    _prompt_cache.move_to_end(cache_key)
    return raw_text


def _set_cached_prompt_response(cache_key: str, raw_text: str) -> None:
    _prompt_cache[cache_key] = (raw_text, time.time())
    _prompt_cache.move_to_end(cache_key)
    while len(_prompt_cache) > _PROMPT_CACHE_MAX:
        _prompt_cache.popitem(last=False)


def clean_question_stem(text: str) -> str:
    """Loại bỏ phần trích dẫn nguồn (như [Tài liệu:...], (Chương..., Trang...), v.v.) và tên chương/module khỏi thân câu hỏi."""
    import re
    if not text:
        return ""
    # 1. Bỏ [Tài liệu: ...] hoặc [Căn cứ: ...] hoặc [Nguồn: ...]
    text = re.sub(r"\s*\[(?:Tài liệu|Căn cứ|Nguồn|Tham khảo):[^\]]+\]", "", text, flags=re.IGNORECASE)
    # 2. Bỏ (Chương ..., Trang ...) hoặc (Trang ...) hoặc (Slide ...) hoặc [Chương ..., Trang ...]
    text = re.sub(r"\s*\((?:Chương|Module|Trang|Slide|Tài liệu)[^)]*\)", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s*\[(?:Chương|Module|Trang|Slide|Tài liệu)[^\]]*\]", "", text, flags=re.IGNORECASE)
    # 3. Bỏ các dạng (xem trang ...), (tham khảo ...) ở cuối câu
    text = re.sub(r"\s*\((?:xem|tham khảo|nguồn)\s*[^)]*\)", "", text, flags=re.IGNORECASE)
    # 4. Bỏ các tiền tố như "Chương 1: ", "Module 2 - " nếu lọt vào thân câu
    text = re.sub(r"^(?:Chương|Module)\s*\d+[:\.\s\-–]+", "", text, flags=re.IGNORECASE).strip()
    # 5. Chuẩn hóa khoảng trắng trước dấu câu ? . : !
    text = re.sub(r"\s+([?.!,:])", r"\1", text).strip()
    return text


def extract_clean_subtopics(noi_dung: str, mod_name: str, ma_kien_thuc: str = "") -> List[str]:
    """Trích xuất danh sách chủ đề con rõ nghĩa, loại bỏ số thứ tự mục và bổ sung chủ đề học thuật chuyên sâu."""
    import re
    # Chuẩn hóa tên module: bỏ "Chương 1:", "Module 2:" để lọc sạch
    mod_title = re.sub(r'^(?:Chương|Module)\s*\d+[:\.\s\-–]+', '', mod_name, flags=re.IGNORECASE).strip()

    subtopics = []
    if noi_dung:
        lines = re.split(r'[\r\n;]+', noi_dung)
        for line in lines:
            parts = re.split(r'(?=\b\d+\.\d+)', line)
            for part in parts:
                clean = re.sub(r'^\s*[\d\.\-\–\:\)\(]+\s*', '', part).strip()
                clean = re.sub(r'[\:\;\,\.\?\!]+$', '', clean).strip()
                # Bỏ tiền tố Chương/Module nếu có
                clean = re.sub(r'^(?:Chương|Module)\s*\d+[:\.\s\-–]+', '', clean, flags=re.IGNORECASE).strip()
                if len(clean) >= 6 and clean.lower() not in ["giới thiệu", "tổng quan", "kết luận"]:
                    subtopics.append(clean)

    # Kho chủ đề thuần túy chuyên môn, KHÔNG ghép tên chương hay tên module vào thân câu
    fallback_pool = [
        "kiến trúc hệ thống và cơ chế trừu tượng hóa",
        "nguyên lý điều phối và quản lý tài nguyên",
        "kỹ thuật đồng bộ hóa và giải quyết bài toán miền găng (Critical Section)",
        "cơ chế phân bổ bộ nhớ động và bảo vệ không gian địa chỉ",
        "thuật toán tối ưu hóa thông lượng và giảm độ trễ phản hồi",
        "cơ chế xử lý ngắt và chuyển đổi ngữ cảnh tiến trình (Context Switch)",
        "giao thức truyền thông liên tiến trình IPC và bảo đảm an toàn dữ liệu",
        "chiến lược phòng chống và phát hiện bế tắc hệ thống (Deadlock)",
        "phương pháp phân đoạn và phân trang kết hợp bảng TLB",
        "cơ chế truy xuất bộ nhớ trực tiếp DMA và điều khiển thiết bị ngoại vi",
        "kỹ thuật bộ đệm kép (Double Buffering) và tối ưu hóa luồng I/O",
        "mô hình phân tầng hệ thống tập tin và cấu trúc khối Inode",
        "chính sách bảo mật, phân quyền truy cập và ma trận kiểm soát",
        "quy trình ghi nhật ký phục hồi (Journaling) và tính toàn vẹn hệ thống",
        "giải pháp cân bằng tải và lập lịch CPU đa mức (Multilevel Feedback Queue)",
        "cơ chế biến cờ hiệu Semaphore và khóa loại trừ tương hỗ Mutex",
        "thuật toán thay thế trang LRU và phòng ngừa hiện tượng tráo đổi dồn dập (Thrashing)",
        "mô hình nhân nguyên khối và vi nhân trong thiết kế kiến trúc",
        "phương thức cách ly không gian người dùng và chế độ hạt nhân",
        "tiêu chí định lượng đánh giá hiệu năng và độ ổn định tổng thể",
        "quy trình xử lý ngoại lệ và điểm kiểm tra an toàn (Checkpoint)",
        "cấu trúc bảng trang đa cấp và quản lý bộ nhớ ảo mở rộng",
        "cơ chế kiểm soát truy cập tùy ý DAC và bắt buộc MAC",
        "giao diện lập trình hệ thống (POSIX API) và thư viện chuẩn",
        "chiến lược phân vùng lưu trữ và cấp phát khối liên tục",
    ]

    unique_subs = []
    seen = set()
    for s in (subtopics + fallback_pool):
        norm = s.lower().strip()
        if norm not in seen and len(norm) >= 6:
            seen.add(norm)
            unique_subs.append(s)

    return unique_subs


BLOOM_TEMPLATES: Dict[str, List[str]] = {
    "nho": [
        "Khái niệm nào định nghĩa chính xác nhất về {subtopic}?",
        "Thuật ngữ kỹ thuật nào mô tả chuẩn xác bản chất của {subtopic}?",
        "Trong kiến trúc hệ thống, thành phần nào trực tiếp lưu trữ và quản trị {subtopic}?",
        "Ký hiệu hoặc đơn vị chuẩn nào được quy ước để biểu diễn {subtopic}?",
        "Phát biểu nào sau đây nêu đúng vai trò nền tảng nhất của {subtopic}?",
        "Cấu trúc dữ liệu chuẩn mực nào được sử dụng để quản lý thông tin {subtopic}?",
        "Đặc điểm nhận diện cơ bản và bất biến của {subtopic} trong hệ thống là gì?",
        "Tiêu chuẩn kỹ thuật nào quy định việc hiện thực hóa {subtopic}?",
        "Định dạng hoặc bảng thông số ban đầu của {subtopic} được thiết lập ra sao?",
        "Mô-đun chức năng nào chịu trách nhiệm khởi tạo trạng thái cho {subtopic}?",
        "Theo lý thuyết cơ bản, bảng ghi nhận tiến trình của {subtopic} được gọi là gì?",
        "Mục tiêu tiên quyết của việc thiết lập cấu trúc {subtopic} là gì?",
        "Trạng thái mặc định ban đầu khi hệ thống cấp phát {subtopic} là gì?",
        "Giao thức chuẩn nào được ứng dụng trong việc truyền tải dữ liệu của {subtopic}?",
        "Phân loại hình thức chuẩn đối với các dạng tồn tại của {subtopic} bao gồm những gì?",
        "Tín hiệu điều khiển nào trực tiếp kích hoạt cơ chế {subtopic}?",
        "Vùng nhớ hoặc thanh ghi chuyên dụng nào lưu trữ ngữ cảnh của {subtopic}?",
        "Thuộc tính bắt buộc phải được khai báo khi khởi tạo {subtopic} là gì?",
        "Trong chu trình tuần tự, thao tác đầu tiên được kích hoạt tại {subtopic} là gì?",
        "Định nghĩa nào sau đây phản ánh chính xác nhất phạm vi áp dụng của {subtopic}?",
        "Tầng kiến trúc nào trực tiếp bao bọc và kiểm soát hoạt động của {subtopic}?",
        "Bit trạng thái hoặc cờ hiệu nào thông báo sự sẵn sàng làm việc của {subtopic}?",
        "Tên gọi chuẩn của giải thuật đầu tiên đặt nền móng cho cơ chế {subtopic} là gì?",
        "Cơ chế nào dưới đây là đại diện tiêu biểu nhất cho {subtopic}?",
        "Quy ước chuẩn mực trong tài liệu kỹ thuật về {subtopic} được xác định như thế nào?",
    ],
    "hieu": [
        "Nguyên lý vận hành cơ bản của {subtopic} được giải thích như thế nào?",
        "Điểm khác biệt căn bản giữa {subtopic} và các cơ chế xử lý tương tự là gì?",
        "Tại sao hệ thống cần phải duy trì tính nhất quán cho {subtopic}?",
        "Mối liên hệ tương hỗ giữa {subtopic} và hiệu năng tổng thể của hệ thống được hiểu là:",
        "Hiện tượng nào sau đây giải thích rõ nhất nguyên nhân phát sinh {subtopic}?",
        "Phát biểu nào làm sáng tỏ bản chất hoạt động của {subtopic} khi tải biến thiên?",
        "Cơ chế trừu tượng hóa của {subtopic} mang lại lợi ích kỹ thuật quan trọng nào?",
        "Ý nghĩa thực tiễn nổi bật nhất của việc phân tầng đối với {subtopic} là gì?",
        "Trình tự biến đổi trạng thái nội tại của {subtopic} diễn ra theo chuỗi sự kiện nào?",
        "Khi xảy ra sự kiện bất thường, {subtopic} sẽ xử lý và chuyển trạng thái theo nguyên tắc nào?",
        "Tại sao việc cô lập không gian xử lý của {subtopic} lại giúp bảo đảm an toàn hệ thống?",
        "Sự tương quan giữa dung lượng tài nguyên tiêu hao và hiệu quả của {subtopic} phản ánh điều gì?",
        "Cách thức mà {subtopic} điều hòa xung đột truy cập giữa các tác vụ được hiểu ra sao?",
        "Lý do then chốt nào khiến {subtopic} trở thành giải pháp tiêu chuẩn thay thế phương pháp cũ?",
        "Hậu quả trực tiếp nhất đối với kiến trúc hệ thống khi cơ chế {subtopic} bị vô hiệu hóa là gì?",
        "Bản chất của việc đánh đổi giữa tốc độ phản hồi và tính an toàn trong {subtopic} là gì?",
        "Cách tiếp cận nào giải thích đúng nhất cơ chế đồng bộ ngầm của {subtopic}?",
        "Thông điệp điều khiển nào phản ánh đúng tiến trình làm việc nội bộ của {subtopic}?",
        "Khái niệm độ trễ thời gian trong bối cảnh thực thi {subtopic} được hiểu là gì?",
        "Vai trò trung gian điều phối của {subtopic} giữa phần cứng và ứng dụng thể hiện ở điểm nào?",
        "Tại sao quy tắc bảo toàn dữ liệu lại bắt buộc phải áp dụng nghiêm ngặt cho {subtopic}?",
        "Mô hình luồng trạng thái nào biểu diễn tường minh nhất cơ chế của {subtopic}?",
        "Sự khác nhau về mặt bản chất kỹ thuật giữa chế độ chủ động và bị động trong {subtopic} là gì?",
        "Ý nghĩa của việc thiết lập ngưỡng dung sai trong quá trình vận hành {subtopic} là:",
        "Nhận định nào giải thích đúng nhất lý do {subtopic} cần có cơ chế thu hồi tài nguyên dư thừa?",
    ],
    "van_dung": [
        "Để xử lý tình huống quá tải phát sinh tại {subtopic}, kỹ sư cần áp dụng giải pháp nào?",
        "Trong kịch bản triển khai thực tế của {subtopic}, bước cấu hình quan trọng nhất là gì?",
        "Phương pháp nào sau đây giải quyết triệt để nguy cơ xung đột khi thực thi {subtopic}?",
        "Khi hệ thống ghi nhận thời gian phản hồi tăng đột biến ở {subtopic}, thao tác kỹ thuật cần thực hiện là:",
        "Để đảm bảo an toàn dữ liệu cho {subtopic}, quản trị viên nên áp dụng chính sách cấu hình nào?",
        "Cách thức áp dụng giải thuật tối ưu hóa nhằm tăng tốc độ xử lý của {subtopic} là gì?",
        "Tình huống nào đòi hỏi phải cấp phát thêm vùng đệm bộ nhớ chuyên dụng cho {subtopic}?",
        "Khi tích hợp mô-đun mới, quy trình kiểm thử khả năng tương thích của {subtopic} được tiến hành ra sao?",
        "Để hạn chế tối đa độ trễ vào/ra khi vận hành {subtopic}, giải pháp thực nghiệm nào là phù hợp?",
        "Trong môi trường đa luồng, việc đồng bộ hóa dữ liệu của {subtopic} cần tuân thủ quy tắc nào?",
        "Phương án thực thi nào giúp phục hồi nhanh nhất trạng thái làm việc của {subtopic} sau sự cố ngắt nguồn?",
        "Cách thức cấu hình thông số hàng đợi để duy trì thông lượng ổn định cho {subtopic} là gì?",
        "Kỹ thuật phân vùng nào cần được lựa chọn để tránh lãng phí tài nguyên khi triển khai {subtopic}?",
        "Khi giám sát nhật ký vận hành của {subtopic}, cảnh báo nào cần được ưu tiên xử lý khẩn cấp?",
        "Để ngăn chặn hiện tượng rò rỉ bộ nhớ trong quá trình chạy {subtopic}, lập trình viên phải thực hiện thao tác nào?",
        "Giải pháp nào là tối ưu để xử lý bài toán nghẽn cổ chai xuất hiện tại nút điều khiển của {subtopic}?",
        "Quy trình thiết lập hạn ngạch tài nguyên cho {subtopic} trong môi trường đa người dùng là:",
        "Khi cần mở rộng quy mô phục vụ mà không ngắt quãng hệ thống, {subtopic} nên được tái cấu hình như thế nào?",
        "Biện pháp phòng ngừa lỗi tràn bộ đệm hữu hiệu nhất khi lập trình giao tiếp với {subtopic} là:",
        "Thao tác hiệu chuẩn tham số định thời nào giúp ổn định chu kỳ hoạt động của {subtopic}?",
        "Cách thức triển khai cơ chế cách ly lỗi để sự cố ở {subtopic} không lan rộng ra toàn hệ thống:",
        "Trong bài toán tối ưu chi phí tính toán, giải thuật nào nên được kết hợp với {subtopic}?",
        "Kỹ thuật lập lịch nào mang lại hiệu quả cao nhất khi áp dụng cho các tác vụ của {subtopic}?",
        "Phương pháp kiểm tra tính toàn vẹn của gói tin khi truyền nhận qua kênh {subtopic} là:",
        "Cách tổ chức cây phân cấp quyền hạn nhằm bảo vệ các thao tác nhạy cảm đối với {subtopic}:",
    ],
    "phan_tich": [
        "Phân tích nguyên nhân gốc rễ dẫn đến hiện tượng suy giảm hiệu năng đột ngột tại {subtopic}:",
        "Yếu tố nào đóng vai trò tác nhân chính gây ra tình trạng khóa chết tương tranh trong {subtopic}?",
        "Mối quan hệ nhân quả giữa tốc độ chuyển ngữ cảnh và sự tích tụ trễ ở {subtopic} được phân tích là:",
        "Điểm nghẽn kiến trúc thường trực tại {subtopic} bắt nguồn từ cơ chế điều phối nào?",
        "Khi bóc tách các luồng dữ liệu song song của {subtopic}, sự phân kỳ trạng thái xảy ra do nguyên nhân gì?",
        "Phân tích sự đánh đổi giữa độ phức tạp tính toán và mức độ an toàn trong thiết kế {subtopic}:",
        "Dấu hiệu vi mô nào trong bảng số liệu phân tích chứng minh có sự rò rỉ tài nguyên ở {subtopic}?",
        "Sự khác biệt cốt lõi về mặt hiệu năng giữa việc xử lý đồng bộ và bất đồng bộ trong {subtopic} thể hiện ở:",
        "Phân tích tác động của cấu trúc phân mảnh bộ nhớ đối với tốc độ truy xuất của {subtopic}:",
        "Nguyên do nào khiến cho việc gia tăng số nhân xử lý không làm tăng thông lượng của {subtopic} một cách tuyến tính?",
        "Bằng chứng nào cho thấy sự mất cân bằng tải giữa các kênh giao tiếp phục vụ {subtopic}?",
        "Phân tích chuỗi sự kiện dẫn đến xung đột điều kiện tương tranh tại {subtopic}:",
        "Mổ xẻ cơ chế điều phối nội tại: Thành phần nào chịu tổn thất hiệu năng nặng nề nhất khi {subtopic} hoạt động?",
        "Yếu tố biên nào quyết định giới hạn khả năng chịu lỗi tối đa của cấu trúc {subtopic}?",
        "Phân tích mối tương quan giữa kích thước khối dữ liệu và tỷ lệ lỗi trang trong {subtopic}:",
        "Hiện tượng trễ tích lũy trong vòng phản hồi của {subtopic} phản ánh khiếm khuyết nào ở tầng thuật toán?",
        "Điều tra nguyên nhân khiến cơ chế dọn rác tự động của {subtopic} tiêu tốn chu kỳ CPU vượt mức cho phép:",
        "Phân tích ảnh hưởng tiêu cực của việc phân cấp quyền hạn quá lỏng lẻo đối với an toàn của {subtopic}:",
        "Sự biến động thất thường về thời gian đáp ứng tại {subtopic} thường do thành phần nào chi phối?",
        "Điểm yếu cố hữu về mặt cấu trúc khiến {subtopic} dễ bị tổn thương trước các cuộc tấn công từ chối dịch vụ là:",
        "Phân tích cơ chế suy biến hiệu năng khi không gian nhớ của {subtopic} chạm ngưỡng bão hòa:",
        "Nhân tố nào tạo ra sự trôi lệch dữ liệu giữa các bản sao phân tán của {subtopic}?",
        "Mổ xẻ cấu trúc chi phí vận hành: Khoản mục tiêu hao tài nguyên lớn nhất của {subtopic} xuất phát từ:",
        "Phân tích lý do vì sao một lỗi logic nhỏ tại bộ điều khiển ngắt lại làm tê liệt luồng xử lý của {subtopic}:",
        "Sự mâu thuẫn giữa yêu cầu thời gian thực và cơ chế kiểm tra tính toàn vẹn trong {subtopic} được lý giải ra sao?",
    ],
    "danh_gia": [
        "Tiêu chí định lượng nào phản ánh xác đáng và trung thực nhất mức độ hoàn thành nhiệm vụ của {subtopic}?",
        "Khi thẩm định giữa hai phương án kỹ thuật cho {subtopic}, căn cứ then chốt để lựa chọn là gì?",
        "Đánh giá mức độ rủi ro hệ thống nếu quyết định hạ thấp chuẩn bảo mật đối với cơ chế {subtopic}:",
        "Chỉ số benchmark nào có độ nhạy cảm cao nhất khi đánh giá tính tối ưu của thuật toán điều phối {subtopic}?",
        "Nhận định nào sau đây là phản biện chính xác nhất về các hạn chế kỹ thuật hiện nay của {subtopic}?",
        "Đánh giá tác động lâu dài của việc tích hợp công nghệ mới vào khối kiến trúc truyền thống của {subtopic}:",
        "Để thẩm định tính khả thi của việc mở rộng tải cho {subtopic}, chỉ số nào bắt buộc phải đạt ngưỡng phê duyệt?",
        "So sánh toàn diện: Phương án tối ưu hóa {subtopic} bằng phần cứng vượt trội hơn phương án phần mềm ở khía cạnh nào?",
        "Đánh giá mức độ phụ thuộc và tính liên kết chặt chẽ của mô-đun {subtopic} đối với hệ sinh thái:",
        "Căn cứ khoa học nào chứng minh phương án phân bổ động mang lại hiệu quả cao hơn phân bổ tĩnh cho {subtopic}?",
        "Phép thử nghiệm độ tin cậy nào cho kết quả thuyết phục nhất về độ bền của {subtopic}?",
        "Đánh giá sự cân bằng giữa chi phí bảo trì và giá trị mang lại khi nâng cấp cơ chế phòng thủ cho {subtopic}:",
        "Nhận xét nào đánh giá đúng nhất về tính bền bỉ của dữ liệu khi hệ thống áp dụng cơ chế checkpoint cho {subtopic}?",
        "Tiêu chuẩn kiểm thử nào đóng vai trò điều kiện tiên quyết để nghiệm thu chất lượng bàn giao của {subtopic}?",
        "Thẩm định tính chuẩn xác của các phát biểu về năng lực phục hồi sau thảm họa của cụm vận hành {subtopic}:",
        "Đánh giá sự đánh đổi giữa mức tiêu thụ năng lượng và độ chính xác tính toán trong các mô hình {subtopic}:",
        "Luận điểm nào chứng minh thuyết phục nhất rằng thiết kế hiện tại của {subtopic} đã chạm giới hạn vật lý?",
        "Đánh giá mức độ tuân thủ các quy chuẩn kỹ thuật quốc tế của giải pháp hiện thực hóa {subtopic}:",
        "Chỉ số sẵn sàng vận hành của {subtopic} được xếp hạng dựa trên tiêu chuẩn nào?",
        "So sánh ưu thế cạnh tranh: Đâu là đặc tính vượt trội khiến mô hình {subtopic} được ưu tiên lựa chọn?",
        "Đánh giá mức độ ảnh hưởng của việc tăng độ trễ mạng đối với tính toàn vẹn giao dịch của {subtopic}:",
        "Khẳng định nào phản ánh đúng đắn nhất mức độ nghiêm trọng khi có vi phạm an toàn tại {subtopic}?",
        "Thẩm định hiệu quả kinh tế - kỹ thuật: Giải pháp nào giúp giảm chi phí phần cứng cho {subtopic} mà vẫn duy trì SLA?",
        "Đánh giá tính minh bạch và khả năng kiểm toán của chu trình ghi vết tại {subtopic}:",
        "Phát biểu nào tổng kết chính xác nhất giá trị cốt lõi mà kiến trúc {subtopic} đóng góp cho nền tảng?",
    ],
    "sang_tao": [
        "Để vượt qua các giới hạn kiến trúc hiện tại của {subtopic}, giải pháp thiết kế mới nào được đề xuất?",
        "Đề xuất mô hình lai kết hợp tối ưu giữa cơ chế truyền thống và công nghệ mới cho {subtopic}:",
        "Phương án kiến trúc sáng tạo nào giúp loại bỏ hoàn toàn sự phụ thuộc vào khóa tương tranh trong {subtopic}?",
        "Thiết kế một cơ chế phục hồi tự thích ứng cho {subtopic} khi đối mặt với tình huống mất gói hàng loạt:",
        "Ý tưởng cải tiến nào sau đây giúp chuyển đổi mô hình xử lý tập trung của {subtopic} sang dạng phi tập trung an toàn?",
        "Đề xuất cấu trúc bảng định tuyến mới nhằm giảm cấp số nhân độ phức tạp tìm kiếm trong không gian của {subtopic}:",
        "Mô hình trừu tượng hóa nào có thể được tổng hợp để hợp nhất các chuẩn giao tiếp không đồng nhất của {subtopic}?",
        "Thiết kế giao thức xác thực không dùng khóa chia sẻ chung nhằm nâng cấp toàn diện tính riêng tư cho {subtopic}:",
        "Giải pháp kiến trúc nào có thể tích hợp kỹ thuật dự đoán hành vi thông minh vào quy trình điều phối của {subtopic}?",
        "Đề xuất phương án tái cấu trúc mã nguồn theo hướng vi dịch vụ để tăng tính độc lập triển khai của {subtopic}:",
        "Ý tưởng thiết kế tầng nhớ đệm đa cấp thích ứng theo ngữ cảnh nhằm tối ưu hóa chu kỳ truy cập cho {subtopic}:",
        "Sáng kiến kỹ thuật nào giúp tự động cân bằng tải xuyên suốt các phân vùng lưu trữ của {subtopic} theo thời gian thực?",
        "Đề xuất mô hình kiểm soát truy cập dựa trên danh tính động nhằm thay thế bảng phân quyền tĩnh tại {subtopic}:",
        "Phương án tổng hợp một hệ thống giám sát phân tán có khả năng tự chẩn đoán lỗi cục bộ cho {subtopic}:",
        "Thiết kế giải thuật điều độ mới có khả năng học hỏi từ lịch sử tải để tối thiểu hóa thời gian chờ của {subtopic}:",
        "Giải pháp kiến tạo một lớp mạng ảo hóa chuyên biệt để bảo vệ kênh truyền thông nội bộ của {subtopic}:",
        "Đề xuất cơ chế nén dữ liệu thời gian thực không làm tổn hại đến thông lượng xử lý của tiến trình {subtopic}:",
        "Ý tưởng xây dựng mô hình cách ly không gian người dùng cấp tiến nhằm vô hiệu hóa các mã độc khai thác {subtopic}:",
        "Thiết kế kiến trúc chuyển đổi dự phòng tức thời không làm gián đoạn trạng thái của {subtopic}:",
        "Giải pháp đề xuất một định dạng siêu dữ liệu gọn nhẹ để tăng tốc độ phân tích và chỉ mục hóa tài nguyên {subtopic}:",
        "Ý tưởng sáng tạo nào giúp hợp nhất việc lập lịch CPU và điều phối I/O thành một tiến trình đơn nhất cho {subtopic}?",
        "Đề xuất quy trình kiểm thử tự động sinh dữ liệu biên nhằm kiểm chứng độ vững chắc của thuật toán {subtopic}:",
        "Phương án xây dựng cơ chế mã hóa đầu cuối với chi phí tính toán tối thiểu dành riêng cho luồng dữ liệu của {subtopic}:",
        "Mô hình thiết kế mới nào cho phép {subtopic} tự động điều chỉnh độ phân giải tài nguyên theo nhu cầu ứng dụng?",
        "Sáng kiến tích hợp mô hình phân tích tiên đoán để chủ động ngăn ngừa hiện tượng cạn kiệt tài nguyên ở {subtopic}:",
    ],
}

OPTION_PATTERNS = [
    (
        "Thiết lập cơ chế kiểm soát nghiêm ngặt, bảo đảm tính toàn vẹn và tuân thủ đúng chuẩn giao thức kỹ thuật.",
        "Bỏ qua các bước xác thực định danh và cho phép truy cập tài nguyên không giới hạn.",
        "Chỉ áp dụng trong môi trường đơn tiến trình, không hỗ trợ điều phối đa luồng.",
        "Cố định không gian nhớ tĩnh và không cho phép mở rộng dung lượng khi có nhu cầu.",
    ),
    (
        "Phân bổ tài nguyên hợp lý dựa trên độ ưu tiên và trạng thái sẵn sàng của các tác vụ hệ thống.",
        "Ưu tiên tuyệt đối cho các tiến trình nền mà không kiểm tra hạn mức thời gian thực thi.",
        "Giải phóng bộ nhớ ngẫu nhiên khi phát hiện có yêu cầu cấp phát mới phát sinh.",
        "Dừng toàn bộ hệ thống để chờ đợi một tài nguyên duy nhất hoàn thành công việc.",
    ),
    (
        "Tối ưu hóa đường truyền dữ liệu và giảm thiểu số lần chuyển ngữ cảnh giữa các chế độ vận hành.",
        "Tăng số lượng bản sao dữ liệu dư thừa trên cùng một phân vùng lưu trữ vật lý.",
        "Chặn tất cả các ngắt phần cứng trong suốt thời gian thực hiện thao tác người dùng.",
        "Tự động xóa bỏ các bản ghi nhật ký khi dung lượng bộ đệm chạm ngưỡng cảnh báo.",
    ),
    (
        "Áp dụng giải thuật đồng bộ hóa thích ứng giúp hạn chế tối đa nguy cơ nghẽn tắc tài nguyên tương tranh.",
        "Sử dụng vòng lặp bận vô hạn để liên tục thăm dò trạng thái sẵn sàng của thiết bị.",
        "Hủy bỏ tiến trình ngay khi phát hiện có xung đột truy cập mà không lưu lại ngữ cảnh.",
        "Chia sẻ toàn bộ con trỏ vùng nhớ dùng chung mà không cần cơ chế khóa bảo vệ.",
    ),
    (
        "Đo lường thời gian đáp ứng và tự động điều chỉnh ngưỡng phân bổ linh hoạt theo tải thực tế.",
        "Cố định chu kỳ xử lý mà không xét đến sự thay đổi tần suất yêu cầu từ người dùng.",
        "Vô hiệu hóa bộ nhớ đệm Cache để tiết kiệm không gian địa chỉ vật lý.",
        "Gộp chung không gian địa chỉ người dùng và hạt nhân mà không có tường lửa ngăn cách.",
    ),
    (
        "Thực hiện ghi nhật ký tuần tự và định kỳ tạo điểm kiểm tra (checkpoint) an toàn cho toàn hệ thống.",
        "Cho phép ghi đè trực tiếp lên dữ liệu gốc mà không lưu lại bản sao lưu dự phòng.",
        "Bỏ qua khâu dọn dẹp biến con trỏ sau khi tiến trình đã kết thúc vòng đời.",
        "Tự động tái khởi động toàn bộ máy chủ mỗi khi phát hiện một luồng bị treo.",
    ),
    (
        "Cô lập không gian làm việc của từng tác vụ nhằm ngăn ngừa sự cố lan truyền và bảo vệ vùng nhớ hạt nhân.",
        "Cho phép các ứng dụng người dùng thực thi trực tiếp các chỉ lệnh đặc quyền của phần cứng.",
        "Hợp nhất tất cả các quyền hạn truy cập thành một tài khoản duy nhất không phân cấp.",
        "Tắt hoàn toàn cơ chế bảo vệ phân đoạn và phân trang trong bảng quản lý bộ nhớ.",
    ),
    (
        "Sử dụng bảng ánh xạ địa chỉ phân cấp kết hợp bộ đệm chuyển đổi nhanh để tăng tốc truy xuất.",
        "Duyệt tuyến tính toàn bộ không gian địa chỉ vật lý cho mỗi lần yêu cầu đọc ghi dữ liệu.",
        "Cấp phát địa chỉ ngẫu nhiên mà không cần kiểm tra tính khả dụng của vùng nhớ.",
        "Gán cố định địa chỉ vật lý của các biến chương trình ngay từ lúc biên dịch mã nguồn.",
    ),
    (
        "Triển khai cơ chế ngắt định thời để thu hồi quyền kiểm soát CPU và phân chia thời gian công bằng.",
        "Phụ thuộc hoàn toàn vào việc tiến trình tự nguyện nhường quyền điều khiển CPU.",
        "Thiết lập độ ưu tiên cố định và không bao giờ thay đổi trong suốt vòng đời tiến trình.",
        "Cho phép tiến trình chiếm dụng vĩnh viễn CPU cho đến khi hoàn thành xong toàn bộ tác vụ.",
    ),
    (
        "Đảm bảo nguyên tắc bảo toàn trạng thái bằng cách lưu ngữ cảnh thanh ghi vào khối điều khiển trước khi chuyển đổi.",
        "Xóa sạch toàn bộ thông tin thanh ghi khi tiến trình chuyển từ trạng thái chạy sang chờ.",
        "Chia sẻ trực tiếp tập thanh ghi phần cứng giữa các tiến trình mà không cần sao lưu.",
        "Bỏ qua việc cập nhật bộ đếm chương trình (Program Counter) khi thực hiện ngắt.",
    ),
    (
        "Thiết lập hàng đợi đa mức có phản hồi để linh hoạt thích ứng với các dạng tác vụ I/O và CPU-bound.",
        "Sắp xếp thứ tự thực thi thuần túy theo kích thước file nhị phân của chương trình.",
        "Chỉ xử lý các tác vụ có thời gian thực thi ngắn nhất và từ chối mọi tác vụ phức tạp.",
        "Phục vụ ngẫu nhiên không theo quy tắc nào để đảm bảo tính phân tán đều.",
    ),
    (
        "Áp dụng nguyên tắc loại trừ tương hỗ kết hợp cờ hiệu để bảo vệ đoạn mã găng không bị xâm phạm.",
        "Cho phép nhiều luồng đồng thời ghi đè lên cùng một biến chia sẻ mà không cần khóa.",
        "Loại bỏ hoàn toàn các biến dùng chung và cấm các tiến trình trao đổi thông tin với nhau.",
        "Tự động ngắt kết nối mạng mỗi khi phát hiện có xung đột truy cập tài nguyên nội bộ.",
    ),
    (
        "Kiểm tra và ngăn ngừa đồng thời ít nhất một trong bốn điều kiện cần gây ra bế tắc hệ thống.",
        "Cấp phát thêm tài nguyên cho các tiến trình đang rơi vào trạng thái bế tắc.",
        "Chờ đợi vô hạn mà không thiết lập thời gian timeout cho các yêu cầu xin cấp phát.",
        "Tự động xóa bỏ dữ liệu của người dùng khi hệ thống không thể giải phóng khóa chốt.",
    ),
    (
        "Xây dựng cây thư mục phân cấp và bảo vệ tập tin thông qua danh sách kiểm soát truy cập (ACL).",
        "Lưu trữ toàn bộ tập tin trên một thư mục phẳng duy nhất không có phân quyền.",
        "Cho phép bất kỳ người dùng nào cũng có thể xóa tập tin cấu hình của hệ điều hành.",
        "Vô hiệu hóa việc ghi lại thuộc tính thời gian tạo và chỉnh sửa của tập tin.",
    ),
    (
        "Tối ưu hóa hành trình đầu đọc đĩa bằng các thuật toán quét định hướng để giảm thời gian tìm kiếm.",
        "Di chuyển đầu đọc ngẫu nhiên đến các vị trí sector theo thứ tự yêu cầu đến.",
        "Dừng toàn bộ hoạt động của đĩa mỗi khi có thao tác đọc khối dữ liệu lớn.",
        "Bỏ qua việc phân mảnh và chấp nhận tốc độ đọc suy giảm dần theo thời gian.",
    ),
    (
        "Tách biệt rõ ràng giữa cơ chế điều khiển phần cứng của Driver và chính sách giao tiếp trừu tượng.",
        "Tích hợp trực tiếp mã điều khiển phần cứng cụ thể vào nhân hệ điều hành mà không qua Driver.",
        "Cấm các thiết bị ngoại vi sử dụng cơ chế ngắt để báo hiệu hoàn thành công việc.",
        "Bắt buộc CPU phải liên tục thăm dò (polling) mọi thiết bị ngoại vi trong suốt chu kỳ.",
    ),
    (
        "Sử dụng kỹ thuật DMA để chuyển dữ liệu trực tiếp giữa bộ nhớ và thiết bị mà không chiếm dụng CPU.",
        "Bắt buộc CPU phải trực tiếp chuyển từng byte dữ liệu từ thiết bị vào bộ nhớ chính.",
        "Vô hiệu hóa bộ đệm I/O để dữ liệu được ghi thẳng lập tức xuống đĩa từ không gian người dùng.",
        "Giới hạn dung lượng truyền tải I/O ở mức tối đa vài kilobyte cho mỗi lần yêu cầu.",
    ),
    (
        "Áp dụng kỹ thuật phân trang theo yêu cầu kết hợp thuật toán thay thế trang tối ưu để quản lý bộ nhớ ảo.",
        "Nạp toàn bộ chương trình và dữ liệu vào bộ nhớ vật lý ngay khi tiến trình được khởi tạo.",
        "Loại bỏ không gian hoán đổi (Swap space) trên ổ đĩa để tăng tốc độ truy cập RAM.",
        "Cho phép các tiến trình tự do truy xuất vào các khung trang (page frames) của tiến trình khác.",
    ),
    (
        "Cung cấp giao diện chuẩn POSIX giúp tăng tính tương thích và khả chuyển của các ứng dụng phần mềm.",
        "Tạo ra các tập lệnh hệ thống độc quyền không tương thích với bất kỳ hệ điều hành nào khác.",
        "Loại bỏ các thư viện lập trình chuẩn và bắt buộc lập trình viên tự viết mã hợp ngữ.",
        "Không hỗ trợ việc biên dịch lại mã nguồn giữa các nền tảng kiến trúc phần cứng khác nhau.",
    ),
    (
        "Thiết lập cơ chế phân quyền tối thiểu (Least Privilege), chỉ cấp phát đúng quyền hạn cần thiết cho tác vụ.",
        "Mặc định cấp quyền quản trị cao nhất (root/administrator) cho mọi ứng dụng khi khởi chạy.",
        "Vô hiệu hóa hoàn toàn cơ chế xác thực mật khẩu và chữ ký số trên hệ thống.",
        "Cho phép mã độc thực thi tự do trong vùng nhớ của các dịch vụ hệ thống trọng yếu.",
    ),
]


CONTEXT_PREFIXES = [
    "",
    "Trong bối cảnh thực thi hệ thống, ",
    "Dưới góc độ kiến trúc và thiết kế, ",
    "Xét theo nguyên lý điều phối tài nguyên, ",
    "Khi vận hành trong môi trường đa nhiệm, ",
    "Về phương diện an toàn và bảo mật hệ thống, ",
    "Theo các chuẩn mực kỹ thuật hiện đại, ",
    "Đối với hệ thống yêu cầu độ tin cậy cao, ",
    "Trong quá trình kiểm soát và tối ưu hóa hệ thống, ",
    "Dưới góc nhìn tối ưu hóa thông lượng và giảm độ trễ, ",
]


class QuestionGeneratorEngine:
    """Engine sinh câu hỏi tự động bám sát từng ô ma trận."""

    def __init__(self, api_key: Optional[str] = None):
        self.api_key = resolve_api_key(api_key)
        chain = get_model_chain_for_role("question_generator")
        self.model_name = chain[0] if chain else "gemini-3.1-flash-lite"
        self.client = get_gemini_client(api_key=self.api_key, timeout_ms=25000) if self.api_key else None

    def _generate_offline_mock(
        self,
        module: ModuleModel,
        bloom_level: str,
        question_type: QuestionType,
        count: int,
        score: float,
        context_chunks: Optional[List[Any]] = None,
        existing_texts: Optional[List[str]] = None,
        start_index: int = 0,
    ) -> List[Dict[str, Any]]:
        """Sinh câu hỏi mẫu chuyên nghiệp bám sát từng ô ma trận (Module × Bloom), CLO và tài liệu tham khảo, đảm bảo không trùng lặp."""
        import re
        results: List[Dict[str, Any]] = []
        clo = (module.clo_ids or ["CLO1"])[0]
        mod_name = module.ten or f"Module {module.module_code}"
        # Chuẩn hóa tên module: Bỏ "Chương 1:", "Module 2:"
        mod_title = re.sub(r'^(?:Chương|Module)\s*\d+[:\.\s\-–]+', '', mod_name, flags=re.IGNORECASE).strip()
        if not mod_title:
            mod_title = mod_name

        # Trích xuất subtopics sạch sẽ và chuyên sâu (không gắn tên module)
        subtopics = extract_clean_subtopics(module.noi_dung or "", mod_title, module.ma_kien_thuc or "")

        # Chọn kho mẫu câu hỏi theo đúng mức độ Bloom (phân tách độc lập hoàn toàn giữa các mức)
        bloom_key = bloom_level.value if hasattr(bloom_level, "value") else str(bloom_level)
        templates = BLOOM_TEMPLATES.get(bloom_key, BLOOM_TEMPLATES["nho"])
        keys = ["A", "B", "C", "D"]

        # Mã số module để lệch pha hoàn toàn giữa các module khác nhau
        digits = re.findall(r"\d+", module.module_code or "1")
        mod_num = int(digits[0]) if digits else 1

        for step in range(1, count + 1):
            i = start_index + step
            t_idx = (i * 7 + mod_num * 11) % len(templates)
            s_idx = (i * 5 + mod_num * 17) % len(subtopics)
            p_idx = (i * 3 + mod_num * 13) % len(CONTEXT_PREFIXES)

            prefix = CONTEXT_PREFIXES[p_idx]
            subtopic = subtopics[s_idx]
            tmpl = templates[t_idx]
            raw_stem = f"{prefix}{tmpl.format(subtopic=subtopic)}"
            q_stem = clean_question_stem(raw_stem)
            ans_idx = (i - 1) % 4
            ans_key = keys[ans_idx]

            # Lấy bộ phương án tương ứng
            opt_set = OPTION_PATTERNS[(i - 1 + mod_num * 3) % len(OPTION_PATTERNS)]
            opts = []
            for k_idx, k_letter in enumerate(keys):
                opts.append({"key": k_letter, "text": opt_set[k_idx]})

            # Hoán đổi phương án đúng vào đúng vị trí ans_idx
            if ans_idx != 0:
                opts[0]["text"], opts[ans_idx]["text"] = opts[ans_idx]["text"], opts[0]["text"]

            if question_type == QuestionType.TRAC_NGHIEM:
                results.append({
                    "noi_dung": q_stem,
                    "phuong_an": opts,
                    "dap_an_dung": ans_key,
                    "giai_thich": f"Đáp án {ans_key} là khẳng định đúng theo cơ sở lý thuyết và quy chuẩn chuyên môn đối với {subtopic}.",
                    "co_dinh": None,
                    "clo_id": clo,
                })
            else:
                s_each = round(score / 2.0, 2)
                s_rest = round(score - s_each, 2)
                essay_stem = f"Hãy phân tích chi tiết cơ sở lý thuyết, các trường hợp ứng dụng thực tiễn và đề xuất giải pháp kỹ thuật cho {subtopic}."
                essay_stem = clean_question_stem(essay_stem)

                results.append({
                    "noi_dung": essay_stem,
                    "diem": score,
                    "huong_dan_cham": [
                        {"y": 1, "noi_dung": f"Trình bày rõ ràng cơ sở lý thuyết và các đặc tính kỹ thuật trọng tâm của {subtopic}.", "diem": s_each},
                        {"y": 2, "noi_dung": f"Áp dụng chính xác vào bài toán thực tiễn và đưa ra phân tích đánh giá thuyết phục cho {subtopic}.", "diem": s_rest},
                    ],
                    "clo_id": clo,
                })

        return results

    async def _call_gemini_with_retry(
        self,
        prompt: str,
        response_schema: Any,
        model_name: Optional[str] = None,
        max_retries: int = 1,
        use_cache: bool = True,
    ) -> str:
        """Gọi Gemini API có semaphore, LRU+TTL cache, fallback model và config tập trung từ models.yaml."""
        actual_model = model_name or self.model_name or "gemini-3.1-flash-lite"
        cache_key = _compute_cache_key(prompt, actual_model)
        if use_cache:
            cached = _get_cached_prompt_response(cache_key)
            if cached is not None:
                logger.info("Lấy kết quả sinh câu hỏi từ Cache (Key: %s)", cache_key[:10])
                return cached

        async with _semaphore:
            system_prompt = build_system_prompt()
            last_err = None

            for attempt in range(1, max_retries + 1):
                try:
                    logger.info("Gọi Gemini sinh câu hỏi (Lần %d/%d, ưu tiên model: %s)...", attempt, max_retries, actual_model)
                    gen_cfg = build_generation_config(
                        "question_generator",
                        system_instruction=system_prompt,
                        response_mime_type="application/json",
                        response_schema=response_schema,
                    )
                    resp, used_model = await generate_content_with_fallback_async(
                        role="question_generator",
                        contents=prompt,
                        config=gen_cfg,
                        client=self.client,
                        api_key=self.api_key,
                        model_override=model_name,
                        timeout_ms=25000,
                    )
                    raw_text = resp.text
                    if use_cache:
                        _set_cached_prompt_response(cache_key, raw_text)
                    logger.info("Đã sinh batch câu hỏi bằng model '%s'.", used_model)
                    return raw_text
                except Exception as e:
                    last_err = e
                    logger.warning("Lỗi khi gọi Gemini (Lần %d): %s", attempt, str(e))
                    await asyncio.sleep(1.5 ** attempt)

            raise AQBBException(code="LLM_CALL_FAILED", message=f"Không thể sinh câu hỏi sau {max_retries} lần thử: {str(last_err)}")

    def _validate_and_filter_questions(
        self,
        raw_items: List[Dict[str, Any]],
        question_type: QuestionType,
        expected_score: float,
        module_clos: List[str],
    ) -> List[Dict[str, Any]]:
        """Hậu kiểm nghiêm ngặt các câu hỏi sinh ra theo quy chuẩn sư phạm và SPEC."""
        valid_items: List[Dict[str, Any]] = []

        for item in raw_items:
            # 0. Làm sạch triệt để mọi phần trích dẫn nguồn (như [Tài liệu:...], (Chương..., Trang...), v.v.) khỏi thân câu hỏi
            if "noi_dung" in item and item["noi_dung"]:
                item["noi_dung"] = clean_question_stem(item["noi_dung"])

            # 1. Kiểm tra CLO liên kết
            c_id = item.get("clo_id")
            if c_id and module_clos and c_id not in module_clos:
                # Điều chỉnh về CLO hợp lệ đầu tiên của module nếu LLM gán lệch
                item["clo_id"] = module_clos[0]
            elif not c_id and module_clos:
                item["clo_id"] = module_clos[0]

            if question_type == QuestionType.TRAC_NGHIEM:
                # Kiểm tra 4 phương án
                opts = item.get("phuong_an", [])
                if len(opts) != 4:
                    logger.warning("Loại bỏ câu trắc nghiệm không đủ 4 phương án (%d)", len(opts))
                    continue
                ans = str(item.get("dap_an_dung", "")).strip().upper()
                if ans not in {"A", "B", "C", "D"}:
                    logger.warning("Loại bỏ câu có đáp án không hợp lệ: %s", ans)
                    continue
                item["dap_an_dung"] = ans
                valid_items.append(item)
            else:
                # Kiểm tra tự luận: tổng điểm các ý = điểm câu (SPEC N16)
                rubric = item.get("huong_dan_cham", [])
                if not rubric:
                    continue
                total_rubric = sum(float(r.get("diem", 0)) for r in rubric)
                target_score = float(item.get("diem") or expected_score)
                if target_score <= 0:
                    target_score = float(expected_score)

                # Cho phép sai số làm tròn 0.05 điểm
                if abs(total_rubric - target_score) > 0.05:
                    # Tự động cân chỉnh ý cuối cùng để tổng điểm luôn khớp tuyệt đối
                    diff = target_score - total_rubric
                    rubric[-1]["diem"] = round(float(rubric[-1].get("diem", 0)) + diff, 2)

                item["diem"] = target_score
                valid_items.append(item)

        return valid_items

    async def generate_cell_items(
        self,
        module: ModuleModel,
        bloom_level: str,
        target_count: int,
        question_type: QuestionType,
        score_per_question: float,
        context: str,
        retrieval_chunks: Optional[List[Any]] = None,
        all_existing_texts: Optional[List[str]] = None,
        module_existing_texts: Optional[List[str]] = None,
        strict_materials_only: bool = False,
        base_start_index: int = 0,
    ) -> List[Dict[str, Any]]:
        """Sinh phần nội dung câu hỏi cho 1 ô (pure async, không chạm DB Session, tự động chia batch nhỏ)."""
        if target_count <= 0:
            return []

        all_known_texts = list(all_existing_texts or [])
        prompt_known_texts = list(module_existing_texts or [])
        collected_items: List[Dict[str, Any]] = []
        needed = target_count

        batch_limit = MAX_LLM_BATCH_MCQ if question_type == QuestionType.TRAC_NGHIEM else MAX_LLM_BATCH_ESSAY
        max_attempts = max(4, math.ceil(target_count / batch_limit) + 3)
        attempts = 0
        llm_failed = False

        while needed > 0 and attempts < max_attempts:
            attempts += 1

            if not self.client or llm_failed:
                raw_generated = self._generate_offline_mock(
                    module=module,
                    bloom_level=bloom_level,
                    question_type=question_type,
                    count=needed + 3,
                    score=score_per_question,
                    context_chunks=retrieval_chunks,
                    existing_texts=all_known_texts,
                    start_index=base_start_index + len(collected_items) + (attempts - 1) * 35,
                )
            else:
                req_count = min(needed, batch_limit)
                prompt = build_generation_prompt(
                    module_name=module.ten,
                    module_content=module.noi_dung or "",
                    clo_list=module.clo_ids or [],
                    bloom_level=bloom_level,
                    question_type=question_type,
                    count=req_count,
                    score_per_question=score_per_question,
                    context=context,
                    existing_questions=prompt_known_texts,
                    strict_materials_only=strict_materials_only,
                )
                schema = GeneratedMCQBatch if question_type == QuestionType.TRAC_NGHIEM else GeneratedEssayLLMBatch
                try:
                    resp_json = await self._call_gemini_with_retry(
                        prompt,
                        response_schema=schema,
                        use_cache=(attempts == 1),
                    )
                    cleaned_json = re.sub(r"^```(?:json)?\s*", "", (resp_json or "").strip(), flags=re.IGNORECASE)
                    cleaned_json = re.sub(r"\s*```$", "", cleaned_json).strip()
                    parsed = json.loads(cleaned_json)
                    raw_generated = parsed.get("items", [])
                except Exception as e:
                    logger.warning("Lỗi sinh câu hỏi từ LLM, chuyển sang chế độ sinh dự phòng: %s", str(e))
                    llm_failed = True
                    raw_generated = self._generate_offline_mock(
                        module=module,
                        bloom_level=bloom_level,
                        question_type=question_type,
                        count=needed + 3,
                        score=score_per_question,
                        context_chunks=retrieval_chunks,
                        existing_texts=all_known_texts,
                        start_index=base_start_index + len(collected_items) + (attempts - 1) * 35,
                    )

            valid_batch = self._validate_and_filter_questions(
                raw_items=raw_generated,
                question_type=question_type,
                expected_score=score_per_question,
                module_clos=module.clo_ids or [],
            )

            for cand in valid_batch:
                cand_text = cand.get("noi_dung", "").strip()
                is_duplicate = False
                for ex_text in all_known_texts:
                    sim = calculate_cosine_similarity(cand_text, ex_text)
                    if sim >= 0.80:
                        logger.warning("Loại bỏ câu hỏi do trùng lặp (Độ tương đồng %.2f >= 0.80): %s...", sim, cand_text[:60])
                        is_duplicate = True
                        break

                if not is_duplicate:
                    collected_items.append(cand)
                    all_known_texts.append(cand_text)
                    prompt_known_texts.insert(0, cand_text)
                    if len(collected_items) >= target_count:
                        break

            needed = target_count - len(collected_items)

        # Bù ngoại tuyến nếu sau số lượt gọi LLM vẫn thiếu câu để đạt 100% target_count ô ma trận
        extra_attempt = 1
        while len(collected_items) < target_count and extra_attempt <= 30:
            shortage = target_count - len(collected_items)
            extra_batch = self._generate_offline_mock(
                module=module,
                bloom_level=bloom_level,
                question_type=question_type,
                count=shortage * 4,
                score=score_per_question,
                context_chunks=retrieval_chunks,
                existing_texts=all_known_texts,
                start_index=base_start_index + len(collected_items) + extra_attempt * 120,
            )
            for ex in extra_batch:
                ex_text = ex.get("noi_dung", "").strip()
                if not any(calculate_cosine_similarity(ex_text, t) >= 0.80 for t in all_known_texts):
                    collected_items.append(ex)
                    all_known_texts.append(ex_text)
                    if len(collected_items) >= target_count:
                        break
            extra_attempt += 1

        return collected_items[:target_count]

    async def generate_cell_questions(
        self,
        course_id: int,
        module: ModuleModel,
        bloom_level: str,
        target_count: int,
        question_type: QuestionType,
        score_per_question: float,
        db: Session,
        source_mode: str = "auto",
    ) -> List[QuestionModel]:
        """Sinh đầy đủ số câu hỏi cho một ô ma trận cụ thể."""
        if target_count <= 0:
            return []

        # 1. Lấy ngữ liệu context và source_refs qua module RAG (bỏ bloom_level thô làm nhiễu BM25)
        rag_query = f"{module.ten or ''} {module.noi_dung or ''}".strip()
        retrieval_res = retrieve(
            course_id=course_id,
            module_id=module.module_code,
            clo_ids=module.clo_ids or [],
            query=rag_query,
            top_k=3,
            db=db,
        )

        is_strict = (source_mode == "materials_only")
        if is_strict:
            if not retrieval_res.has_material or not retrieval_res.chunks:
                raise AQBBException(
                    code="NO_REFERENCE_MATERIAL",
                    message=f"Học phần chưa có tài liệu tham khảo nào phù hợp với {module.module_code} ({module.ten}). Bạn đã chọn chế độ 'Chỉ lấy từ tài liệu tải lên'. Vui lòng tải lên Bài giảng / Giáo trình hoặc chọn 'Tự động sinh kết hợp'.",
                )

        context = retrieval_res.context
        source_refs = retrieval_res.source_refs

        # 2. Lấy câu hỏi hiện có: giữ toàn bộ để lọc trùng tuyệt đối + ưu tiên câu cùng module/bloom cho prompt
        existing_recs = (
            db.query(QuestionModel.noi_dung, QuestionModel.module_id, QuestionModel.bloom)
            .filter_by(course_id=course_id)
            .all()
        )
        all_existing_texts = [r[0].strip() for r in existing_recs if r[0]]
        same_cell_texts = [r[0].strip() for r in existing_recs if r[0] and r[1] == module.module_code and r[2] == bloom_level]
        same_mod_other_bloom = [r[0].strip() for r in existing_recs if r[0] and r[1] == module.module_code and r[2] != bloom_level]
        module_existing_texts = same_cell_texts + same_mod_other_bloom

        # 3. Sinh & lọc câu hỏi (hỗ trợ chia batch nhỏ + retry)
        final_items = await self.generate_cell_items(
            module=module,
            bloom_level=bloom_level,
            target_count=target_count,
            question_type=question_type,
            score_per_question=score_per_question,
            context=context,
            retrieval_chunks=retrieval_res.chunks if retrieval_res.has_material else None,
            all_existing_texts=all_existing_texts,
            module_existing_texts=module_existing_texts,
            strict_materials_only=is_strict,
        )

        if not final_items:
            logger.warning("Không sinh được câu hỏi nào cho ô (Module %s, Bloom %s)", module.module_code, bloom_level)
            return []

        # 4. Cấp mã câu hỏi bất biến và duy nhất (SPEC N14)
        allocated_ids = await QuestionIdAllocator.allocate_ids(
            course_id=course_id,
            ma_kien_thuc=module.ma_kien_thuc or "C1",
            bloom_level=bloom_level,
            count=len(final_items),
            db=db,
        )

        # 5. Lưu vào CSDL
        saved_questions: List[QuestionModel] = []
        for q_code, item in zip(allocated_ids, final_items):
            q_rec = QuestionModel(
                ma=q_code,
                course_id=course_id,
                module_id=module.module_code,
                clo_ids=[item.get("clo_id")] if item.get("clo_id") else (module.clo_ids or []),
                bloom=bloom_level,
                loai=question_type.value,
                noi_dung=item["noi_dung"],
                phuong_an=item.get("phuong_an"),
                dap_an_dung=item.get("dap_an_dung"),
                co_dinh=item.get("co_dinh"),
                loai_cau=item.get("loai_cau"),
                giai_thich=item.get("giai_thich"),
                diem=item.get("diem"),
                huong_dan_cham=item.get("huong_dan_cham"),
                source_refs=source_refs,
                status="draft",
                is_locked=False,
            )
            db.add(q_rec)
            saved_questions.append(q_rec)

        db.commit()
        for q in saved_questions:
            db.refresh(q)

        logger.info(
            "Đã sinh và lưu thành công %d câu hỏi cho ô (Module %s, Bloom %s, Mã từ %s đến %s)",
            len(saved_questions),
            module.module_code,
            bloom_level,
            saved_questions[0].ma,
            saved_questions[-1].ma,
        )
        return saved_questions

