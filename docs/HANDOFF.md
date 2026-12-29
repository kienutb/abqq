# Bàn giao AQBB

- **Phiên Antigravity:** Hoàn tất toàn trình **AQBB v2 (Waves 0–4 + Multi-API-Key Pool + Hard Gates 1 & 2 PASS)** — Đã phát hành lên `main`
- **Nhánh hiện tại:** `main` (đồng bộ từ `chore/multi-machine`, đã push lên `origin/main` và `origin/chore/multi-machine`)
- **Môi trường Python chuẩn:** `D:\.venvs\aqbb\Scripts\python.exe` (Python `3.13.18`, cache `D:\.uv-cache`; không tạo `.venv` mới trong repo)

---

## 1. Tổng hợp tiến độ Waves 0–4

| Mốc | Commit | Nội dung chính | Kết quả kiểm chứng |
| :--- | :--- | :--- | :--- |
| **P0.0** | `cff9f33` | Chuẩn hóa Windows, isolated pytest, Vite proxy cổng 9000 | 159/159 PASS |
| **Wave 0** | `ffa9537` | Venv `D:\.venvs\aqbb` (Python 3.13.18), chuỗi model Gemini Q-009, Alembic + SQLite PRAGMAs, đóng băng `docs/openapi.json` | 159/159 PASS |
| **Wave 1** | `62e3e38` | `AG-W1` (Auth/RBAC/CSRF, migration `0002`, Policy, Modules N17, Matrix 2D N6) + `AG-W2` (File API PDF, `gemini-embedding-2` + FAISS RAG, Critic fail-closed, Backup/Restore) | 164/164 PASS |
| **Wave 2** | `cfe34d0` | `AG-W3` (LangGraph `AsyncSqliteSaver` + `interrupt()` + Gemini Native FC + LIFO Undo) + `AG-W4` (`docxtpl` `BM-01..04`, Acceptance `BM-02->BM-03->BM-04`, metadata `"Phan Trung Kiên"`) | 164/164 PASS |
| **Wave 3** | `a31ade7`, `2335035` | `AG-QA` (`test_wave3_acceptance_qa.py`, sửa `normalize_bloom_level`) + `Codex UI-1..3` trên `feat/codex/ui-v2` (review chéo read-only: **PASS**, `0 BLOCKER`, `0 HIGH`) | 173/173 pytest, 13/13 Vitest |
| **Wave 4** | Wave 4 commit | Merge `feat/codex/ui-v2` (`8d1e488`), xóa `static/index.html`, phục vụ React SPA `frontend/dist` qua `app/main.py`, `Dockerfile` multi-stage, xử lý 1 MEDIUM + 2 LOW từ review chéo, Uvicorn SPA smoke test & E2E trên 2 mẫu thật `samples/` | **173/173 pytest**, **13/13 Vitest**, `tsc && vite build` PASS, 12/12 `.docx` mẫu thật chuẩn metadata |
| **Hard Gates 1 & 2** | Commit hiện tại | Live Gemini API E2E (pool 3 key, File API PDF, `SyllabusParser`, Embedding, Authoring + 4-layer Critic), vá lỗi batch `gemini-embedding-2` (`types.Content`) + test hồi quy, build & smoke test Docker `aqbb:v2` | **181/181 pytest**, **14/14 Vitest**, `tsc && vite build` PASS, Docker `aqbb:v2` (`776MB`) PASS |

---

## 2. Hai Hard Gate Môi trường (ĐÃ PASS — 27/12/2026)

1. **Hard Gate 1 — Live Gemini API E2E (`samples/ĐỀ CƯƠNG CHI TIẾT HỌC PHẦN - NLHDH.docx` & `samples/DE CUONG CHI TIET HOC PHAN - KTDT-DTS.pdf`) — PASS:**
   - Pool 3 API key (`round_robin`, `0` lỗi 429, tự phục hồi lỗi tạm thời `503 UNAVAILABLE` qua chuỗi fallback).
   - Gemini File API PDF upload → trích xuất `11817` ký tự / `10` bảng (`gemini-3.5-flash-lite`) → xóa file tạm `200 OK`; `SyllabusParser` live (`force_fallback=False`) trích xuất đủ CLO và module cho `ICT0093` (3 CLO, 6 module) và `ICT0045` (4 CLO, 6 module).
   - Đã vá lỗi batch embedding trong `app/services/material/embeddings.py` (bọc từng văn bản thành `types.Content(parts=[types.Part.from_text(...)])` cho `gemini-embedding-2` trên `google-genai 3.12.0`); kiểm chứng `dim=3072`, `sim(paraphrase)=0.9085 > sim(unrelated)=0.6241`, 0 cảnh báo thiếu vector.
   - Sinh câu hỏi live + 4 lớp `CriticPipeline` thật (Structural + Embedding Duplicate + Solver + Bloom): `6/6` câu đạt `approved` ngay ở vòng `0`.
2. **Hard Gate 2 — Docker Image Build & Container Smoke Test — PASS:**
   - Build thành công multi-stage image `aqbb:v2` (`776MB`, `node:22-alpine` + `python:3.13-slim`, kèm bản vá `embeddings.py`).
   - Smoke test container trên cổng `9000`: `/api/v1/health` `200 OK` (`database: healthy`, `faiss_available: true`), `/health` `200 OK`, SPA `/` và `/courses/1/council` `200 OK`, `/api/v1/nonexistent-docker-smoke` trả `404 NOT_FOUND` chuẩn `ApiErrorEnvelope`; container đã dừng và dọn sạch.
   - Lệnh kiểm tra lại khi cần:
     ```powershell
     docker build -t aqbb:v2 .
     docker run -d --rm -p 9000:9000 --name aqbb-smoke aqbb:v2
     Invoke-RestMethod http://127.0.0.1:9000/api/v1/health
     docker stop aqbb-smoke
     ```

---

## 3. Ghi chú vận hành nhanh trên Windows

- Khởi động hệ thống trọn bộ (Backend FastAPI + React SPA `frontend/dist` trên cổng `9000`): chạy `.\run.bat`.
- Cấu hình nhiều Gemini API key để quay vòng tự động: điền `GEMINI_API_KEYS=key1,key2,...` trong `.env` **hoặc** đăng nhập quyền `admin` vào trang **API Key** (`/admin/llm-keys`) để thêm đơn/nhập hàng loạt (mã hóa Fernet trong SQLite), kiểm tra kết nối và chọn chiến lược `round_robin` / `failover`.
- Chạy kiểm thử toàn hệ thống offline: chạy `.\test.bat` (React `tsc && vite build` + `14/14` Vitest + `181/181` Python pytest).
- Worktree tạm `D:\coding\aqbb\.worktrees\codex-ui` đã được dọn sạch sau khi merge hoàn tất.

- Sơ đồ [kiến trúc, khởi động Windows và quy trình nghiệp vụ](aqbb-flow.html) trên nhánh main.

---

## 4. Cập nhật mới nhất (29/12/2026)

- Đã hợp nhất toàn bộ phần việc trên máy nhà sau `31ffa52` (`0004_course_multi_version` → `0006_revision_targets`, Form Importer BM-02..04, Revision Snapshots & Targets, `docs/aqbb-flow.html`) lên `main`.
- Đã vá an toàn `PRAGMA foreign_keys=OFF/ON` trong `alembic/versions/0004_course_multi_version.py`, cô lập thư mục xuất `data/banks/<mã_học_phần>_NH<id>/`, và chuyển Dashboard/topbar/sidebar/admin sang ngữ nghĩa **Ngân hàng câu hỏi thi** kèm `version_label`.
- Schema hiện tại trên `data/aqbb.db`: **`0006_revision_targets (head)`** (`23` bảng, giữ nguyên 4 bản ghi ngân hàng, 3 tài khoản demo và 2 Gemini API key).
- **Rà soát AI & Đối chiếu file câu hỏi ở bước Chỉnh sửa (29/12/2026):** Đã chuyển `syllabus.py` sang async File API/parser, đồng bộ chặn Prompt Injection cho `ai_suggest_question_revision` & `ai_assist_acceptance_form`, bổ sung `revision_targets`/`revision_snapshots_count` cho `advisors.py`, và thêm `POST /acceptance/revision-questions/compare-file` kèm modal `CompareQuestionsFileModal` (không tự ghi đè DB). Đồng bộ OpenAPI (`122` paths, `136` schemas); kiểm thử đạt **220/220 pytest + 38/38 Vitest**.

## Phối hợp Codex và Antigravity · Trợ lý theo công đoạn

Codex giữ quyền sửa worktree D:\coding\aqbb\.worktrees\codex-ui trên nhánh feat/codex/stage-assistants, nền 31ffa52. Thay đổi hiện ở working tree. Bản main chưa có tính năng này. test.bat đạt 187 bài Python và build, Vitest đạt 22 bài. Chưa đánh giá chất lượng trả lời Gemini thật.

**Phần đề nghị AG kiểm thử độc lập** — Dùng dữ liệu mẫu, chỉ thao tác trên giao diện thử nghiệm. Không sửa worktree, không dùng dữ liệu vận hành. Ghi lại kích thước màn hình, các bước, mong đợi, thực tế và mức ảnh hưởng.

1. Gửi ở Đề cương, chuyển sang BM-03 khi đang chờ, quay lại Đề cương. Phản hồi chỉ thuộc hội thoại ban đầu.
2. Chuyển qua Hội đồng và BM-02, BM-03, BM-04. Kiểm tra tên, gợi ý và lịch sử riêng từng bước. Mở cùng bước ở học phần khác rồi đổi tài khoản để kiểm tra cách ly.
3. Đặt câu hỏi ở BM-04, sau đó bấm Nhờ AI đề xuất sửa. Kiểm tra bản xem trước đúng mục và hủy. Dữ liệu gốc phải giữ nguyên. Kiểm tra tương tự với câu được chọn ở Thẩm định.
4. Thử lỗi dịch vụ và mở hội thoại mới trên màn hình 390 px. Kiểm tra khả năng thử lại, nội dung và bố cục.

AG CLI đã tư vấn bốn kịch bản UX từ mô tả giả định, chưa đọc mã hay trực tiếp kiểm thử ứng dụng. Codex đã bổ sung kiểm thử giữ nháp và nhận phản hồi đến muộn khi mở lại trợ lý. Bản nháp tư vấn nằm trong bộ nhớ phiên, mất khi tải lại trang hoặc đăng xuất.

### Kết quả phối hợp kiểm thử

AG đã thiết kế thêm ba tình huống và rà soát bằng chứng mô phỏng. Codex kiểm chứng bằng test.bat với 187/187 bài Python, 22/22 bài giao diện và build đạt. Giao diện giữ riêng nháp từng góp ý BM-04, giữ lựa chọn câu ban đầu và hiển thị đúng phản hồi khi hai yêu cầu hoàn thành ngược thứ tự. Khi tải lại trang, nháp trong bộ nhớ sẽ mất.

Theo đề nghị của AG, bài kiểm thử API đọc lại báo cáo hai lần sau khi hết hạn cache ORM. Mục 1 đã giải trình, mục 2 giữ nguyên cả sau khi hoàn tác mục 1. Bài giao diện dùng MSW kiểm tra nhãn sau hai lần khởi tạo ứng dụng mới. Chưa chạy liền mạch trình duyệt với Gemini thật.

### Kiểm tra 13 trợ lý

`tests/test_stage_advisors.py::test_all_thirteen_stage_routes` gọi API cho 11 bước tư vấn, Ma trận và Ngân hàng. Kiểm tra từng bước có gọi lớp mô hình, có phản hồi, đúng lịch sử và không tạo đề xuất cho câu hỏi tra cứu. SQLite nghiệp vụ dùng bộ nhớ, checkpoint dùng tmp_path. Đã chạy giả lập thành công. Chưa kiểm tra độ chính xác nội dung từ Gemini thật.

Chỉ chạy thật trong môi trường thử nghiệm tách biệt đã cấp biến GEMINI_API_KEY riêng. Đặt DATABASE_URL, DATA_DIR, UPLOAD_DIR và BANKS_DIR tới vị trí thử nghiệm tạm trước khi khởi động pytest. Bật AQBB_LIVE_STAGE_TEST=1 cho riêng tiến trình pytest, chọn đúng bài trên với tùy chọn -q --tb=short --show-capture=no. Không bật cờ cho toàn bộ bộ kiểm thử. Mỗi lượt có thể tiêu hao hạn mức, kể cả khi mô hình gọi công cụ hoặc thử lại.

### Kiểm chứng Chrome với FastAPI

Codex chạy kịch bản tạm bằng Playwright trên Chrome, bản build frontend/dist, Uvicorn và SQLite riêng. AG đề xuất tiêu chí phục hồi lỗi và tách phiên, không truy cập mã nguồn. Phản hồi Gemini được giả lập. 13 công đoạn có 13 mã hội thoại khác nhau, trả đúng vai trò và không tràn ngang khung chat ở 390 và 1380 px. Sau lỗi 503 giả lập, nội dung nhập vẫn còn, gửi lại thành công và tải lại không nhân đôi tin nhắn.

Lần đầu còn 13 mã hội thoại trong sessionStorage sau đăng xuất. Đã sửa để xóa mã hội thoại và lựa chọn câu AQBB trong tab khi đăng xuất hoặc hết phiên. Chạy lại với hai giảng viên mẫu trên cùng học phần đạt yêu cầu. Không có mã hội thoại còn lại sau đăng xuất, người thứ hai không thấy nháp hoặc tin nhắn của người thứ nhất. Đã kiểm tra thêm hai tab Chrome chung cookie. Đăng xuất ở tab đầu đóng trợ lý, xóa mã phiên và chuyển tab thứ hai về đăng nhập. Đăng nhập tài khoản khác đồng bộ về trang tổng quan, không thấy nháp hoặc lịch sử cũ ở tab thứ hai. Đồng bộ giữa các tab cần BroadcastChannel. Gemini thật chưa được kiểm chứng.

### Giao dịch BM-04 và đề xuất

Trước khi sửa, gắn mục không tồn tại trả 404 nhưng phiên bản ngân hàng tăng từ 1 lên 2. Đã chuyển liên kết và hoàn tác liên quan vào cùng giao dịch SQLAlchemy với đề xuất. Cả đường dẫn trực tiếp và LangGraph đều được kiểm thử trên SQLite tạm. Hai lần gắn sai không thay đổi dữ liệu. Thử lại đúng mục chỉ tăng một phiên bản. Lỗi mô phỏng khi hoàn tác giữ nguyên trạng thái đã áp dụng. AG CLI chỉ thiết kế ca thử từ mô tả giả định qua phiên riêng.

Kết quả cuối đợt này đạt 188/188 Python, 23/23 Vitest và build. Chạy lại Vitest sau khi dọn sessionStorage giữa các bài không còn cảnh báo MSW. Gemini thật chưa được kiểm thử.

### Chạy phối hợp với AG CLI trên Windows

Chạy `coordinate-ag.bat` từ thư mục dự án để khởi động một lượt. Lệnh dùng môi trường Python của AQBB, chạy `test.bat` với Gemini thật tắt và kiểm tra `git diff --check`. Sau đó, một phiên `agy` riêng trong thư mục tạm nhận mô tả giả định cố định, số bài đạt cùng trạng thái kiểm thử và kiểm tra diff. Không đưa mã nguồn, tệp hay nhật ký vào lời nhắc. Phiên AG tương tác của người dùng vẫn hoạt động riêng.

Báo cáo lưu tại `logs/ag-qa-*.txt` và được Git bỏ qua. Mã thoát 0 cho biết kiểm tra cục bộ đạt và AG đã phản hồi, 1 là lỗi kiểm tra cục bộ, 2 là thiếu phản hồi AG sau khi các kiểm tra cục bộ đạt. Dấu hỏi thay cho số bài khi định dạng đầu ra không nhận dạng được. Kiểm tra `agy` trên PATH, đăng nhập và hạn mức nếu nhận mã 2. Phản hồi AG chỉ là đề xuất ca thử. Lệnh không thực thi nội dung trả về, không tự commit, push hay merge.

Đã chạy được quy trình phối hợp với AG CLI. Lượt thành công ghi nhận 192 bài Python và 23 bài giao diện. Ca bổ sung về gửi lại sau 503 đã nâng kết quả Vitest riêng lên 24/24. Đề xuất của AG về đổi công đoạn được bao phủ bởi các ca giữ nháp và phản hồi chậm. Ca Gemini thật vẫn cần cấu hình thử nghiệm riêng.

### Chạy khi mã thay đổi

Lịch Codex “Kiểm thử AQBB cùng AG” đang tạm dừng. Trong phiên làm việc, chạy ngay `coordinate-ag.bat` để kiểm thử và nhận đề xuất của AG. Lệnh `coordinate-ag.bat --if-changed` so sánh nội dung mã, kiểm thử và cấu hình chọn lọc với dấu vết cục bộ trong `logs/ag-qa-passed.sha256`. Chỉ đánh dấu sau khi các kiểm tra đạt, AG đã trả lời và mã không đổi trong lúc chạy. Lượt không đổi trả SKIP. Lệnh kết thúc sau khi nhận phản hồi hoặc hết thời gian chờ.

### Lỗi đến muộn khi đổi công đoạn

Trước khi sửa, lỗi 503 của Đề cương xuất hiện trên BM-03 dưới dạng thông báo toàn cục. Nay yêu cầu chat lưu lỗi và bản nháp vào đúng hội thoại trong bộ nhớ phiên. Chỉ làm mới lịch sử liên quan và danh sách đề xuất khi cần. Khi đóng và quay lại Đề cương, giảng viên có thể gửi lại yêu cầu. Lỗi và nháp không được lưu qua tải lại trang.

Đã xác nhận bằng Vitest và Chrome với FastAPI, SQLite tạm và Gemini giả lập. Trình duyệt giữ phản hồi 503 cho đến khi đã chuyển sang BM-03 và nhập nháp. BM-03 không hiển thị lỗi của Đề cương. Chuyển qua lại giữ đúng nháp và thông báo. Các ca 13 công đoạn, hai tab và đổi tài khoản đều đạt.

### Đồng bộ BM-04 sau hoàn tác và xung đột giữa các bản xem trước

Chrome, FastAPI và SQLite tạm đã chạy luồng mở trợ lý từ BM-04, xác nhận đề xuất, tải lại, hoàn tác, sửa ghi chú mục khác, lưu và tải lại. Gemini và Critic dùng phản hồi mẫu. Kiểm thử API bao gồm hai đề xuất cùng gắn vào một dòng thủ công và hoàn tác theo thứ tự ngược. Đồng bộ lại không sinh dòng trùng. Sau hoàn tác, lưu mục khác không tự đóng góp ý đã mở lại. Chỉ gỡ phần cuối giải trình còn nguyên văn khi có nhật ký xác nhận phần đó do hệ thống thêm vào đúng số mục. Giữ nội dung cũ nếu thiếu bằng chứng.

AG CLI đề xuất kiểm tra hai bản xem trước cùng câu. Ca kiểm thử đã tái hiện ghi đè bằng hai yêu cầu áp dụng nối tiếp. Backend so khớp giá trị các trường câu hỏi đã xem trước và trả 409 STALE_PROPOSAL nếu không còn khớp. Không bổ sung trạng thái hết hạn hoặc tự hủy đề xuất. Đã kiểm tra thêm hai bản xem trước sửa cùng ô ma trận. Kiểm thử đồng thời trên SQLite được ghi ở phần tiếp theo.

### Xác nhận cuối đợt kiểm thử bản xem trước

Kiểm tra ô ma trận theo loại ma trận, module và mức Bloom cho set_cell và move_between_cells. Thử cùng ô, cột độc lập, khác loại ma trận và thay đổi đích trước khi chuyển. Không áp dụng quy tắc này cho các lệnh tạo lại toàn bộ ma trận. coordinate-ag.bat đạt 197 pytest và 25 Vitest. AG CLI trả lời sau khi chạy lại bằng lệnh điều phối. Hai ưu tiên do AG nêu gồm xác nhận và hoàn tác, giữ nháp khi chuyển trợ lý đã được kiểm tra với Gemini giả lập.

### Hai kết nối SQLite xác nhận đồng thời

AG đề xuất ba ca thử xác nhận cùng đề xuất, xác nhận hai đề xuất khác nhau sửa cùng câu, và thử lại khi SQLite đang bận. Codex tái hiện cả ba trên SQLite tạm chế độ WAL. Bổ sung hai ca xác nhận cùng lúc với hủy và hoàn tác trùng. Kiểm thử dùng hai kết nối và hai luồng đồng bộ ở cùng thời điểm đọc hoặc ghi, sau đó kiểm tra trạng thái cuối qua phiên mới.

Backend kiểm tra phiên bản ngân hàng và trạng thái chờ trong cùng câu lệnh ghi trước khi chạy công cụ. Hủy và hoàn tác cũng kiểm tra trạng thái khi ghi. Hoàn tác kiểm tra thêm quy tắc đề xuất mới nhất. Không thay đổi schema. Lỗi khóa ghi khi bắt đầu thao tác trả 409 BANK_BUSY. Nếu điều kiện ghi không còn đúng, trả 409 PROPOSAL_CONFLICT. Thử lại sau khi tải lại dữ liệu. Kiểm thử dịch vụ không bao gồm hai trình duyệt chạy LangGraph đồng thời. Chrome một phiên đã kiểm tra BM-04 từ xác nhận, tải lại, hoàn tác đến lưu ghi chú mục khác.

### Tích hợp với main fac48d5

Trang Chỉnh sửa dùng chung trợ lý Giải trình BM-04. Đã cập nhật kiểm thử tiêu đề tổng quan ngân hàng câu hỏi thi. Build thành công, 37 Vitest và 217 pytest offline đạt. Chưa gọi Gemini thật.
