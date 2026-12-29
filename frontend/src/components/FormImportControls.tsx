import { useState } from "react";
import { Sparkles, UploadCloud } from "lucide-react";
import { api, Failure } from "../api/client";
import { Modal, useApp, type Row } from "../ui";

const PRESETS: Record<"bm02" | "bm03" | "bm04", string[]> = {
  bm02: [
    "Chuẩn hóa văn phong nhận xét trang trọng, học thuật theo BM-NHCHT-02.",
    "Tóm tắt các điểm cần chỉnh sửa ở mục 4 từ nội dung nhận xét 2.1–2.5.",
    "Bổ sung nhận xét ngắn gọn cho các tiêu chí còn trống dựa trên CLO học phần.",
  ],
  bm03: [
    "Biên tập lại nội dung biên bản mục 6.1–6.5 mạch lạc, thống nhất với các phiếu BM-02.",
    "Tổng hợp danh sách cần chỉnh sửa ở mục 8 từ các phiếu phản biện đã nộp.",
    "Chuẩn hóa câu chữ phần kết luận theo văn phong biên bản họp hội đồng.",
  ],
  bm04: [
    "Gợi ý nội dung giải trình chuyên nghiệp cho các dòng chưa giải trình.",
    "Chuẩn hóa văn phong học thuật cột giải trình và ghi chú theo BM-NHCHT-04.",
    "Kiểm tra và gợi ý mã câu hỏi liên quan dựa trên mô tả góp ý.",
  ],
};

export function FormImportModal({
  title,
  path,
  accept = ".docx,.pdf",
  showSyncBank = false,
  multiple = false,
  close,
  onParsed,
  onParsedMany,
}: {
  title: string;
  path: string;
  accept?: string;
  showSyncBank?: boolean;
  multiple?: boolean;
  close: () => void;
  onParsed?: (result: Row) => void;
  onParsedMany?: (results: Row[]) => void;
}) {
  const { toast } = useApp();
  const [useAi, setUseAi] = useState(true);
  const [syncBank, setSyncBank] = useState(true);
  const [selectedFiles, setSelectedFiles] = useState<File[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  return (
    <Modal title={title} close={close}>
      <p className="mb-3 text-slate-600">
        {multiple
          ? "Bạn có thể chọn 1 hoặc nhiều tệp. Mỗi tệp sẽ được đọc để điền tạm vào biểu mẫu cho bạn kiểm tra và chỉnh sửa. Hệ thống "
          : "Tệp sẽ được đọc để điền tạm vào biểu mẫu cho bạn kiểm tra và chỉnh sửa. Hệ thống "}
        <strong>chưa lưu vào cơ sở dữ liệu</strong> cho đến khi bạn bấm Lưu.
      </p>
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          const fileInput = e.currentTarget.querySelector<HTMLInputElement>(
            'input[type="file"][name="file"]',
          );
          const files =
            selectedFiles.length > 0
              ? selectedFiles
              : Array.from(fileInput?.files || []);
          if (!files.length) {
            setError("Vui lòng chọn tệp .docx hoặc .pdf.");
            return;
          }
          if (files.some((f) => f.size > 20 * 1024 * 1024)) {
            setError("Mỗi tệp có kích thước tối đa là 20 MB.");
            return;
          }
          setError("");
          setLoading(true);
          try {
            const results: Row[] = [];
            for (const file of files) {
              const payload = new FormData();
              payload.set("file", file);
              payload.set("use_ai", String(useAi));
              if (showSyncBank) {
                payload.set("sync_bank_if_empty", String(syncBank));
              }
              const res = await api(path, "POST", payload);
              results.push(res);
            }
            toast(
              results.length > 1
                ? `Đã trích xuất ${results.length} tệp (chưa lưu)`
                : "Đã trích xuất dữ liệu từ tệp (chưa lưu)",
            );
            if (onParsedMany && results.length > 1) {
              onParsedMany(results);
            } else if (onParsed && results[0]) {
              onParsed(results[0]);
            } else if (onParsedMany) {
              onParsedMany(results);
            }
            close();
          } catch (err) {
            const msg =
              err instanceof Failure
                ? err.message
                : "Không thể đọc tệp tải lên. Vui lòng kiểm tra lại định dạng.";
            setError(msg);
          } finally {
            setLoading(false);
          }
        }}
      >
        <label>
          Chọn tệp biểu mẫu ({accept})
          <input
            type="file"
            name="file"
            accept={accept}
            multiple={multiple}
            onChange={(e) => setSelectedFiles(Array.from(e.target.files || []))}
          />
        </label>
        {selectedFiles.length > 0 && (
          <small className="block text-slate-600">
            Đã chọn {selectedFiles.length} tệp:{" "}
            {selectedFiles.map((f) => f.name).join(", ")}
          </small>
        )}
        <label>
          <input
            type="checkbox"
            checked={useAi}
            onChange={(e) => setUseAi(e.target.checked)}
          />
          Dùng AI hỗ trợ trích xuất &amp; điền thông tin (nếu có API key)
        </label>
        {showSyncBank && (
          <label>
            <input
              type="checkbox"
              checked={syncBank}
              onChange={(e) => setSyncBank(e.target.checked)}
            />
            Tự động gợi ý Ma trận Ngân hàng nếu tệp chỉ có Mục 5 (Đề thi)
          </label>
        )}
        <div className="mt-3 flex flex-wrap gap-2">
          <button type="submit" className="primary" disabled={loading}>
            <UploadCloud size={16} />
            {loading ? "Đang trích xuất…" : "Đọc tệp & điền vào biểu mẫu"}
          </button>
          <button type="button" onClick={close} disabled={loading}>
            Đóng
          </button>
        </div>
        {error && (
          <p role="alert" className="mt-2">
            {error}
          </p>
        )}
      </form>
    </Modal>
  );
}

export function FormAiAssistModal({
  formType,
  courseBase,
  currentData,
  close,
  onSuggested,
}: {
  formType: "bm02" | "bm03" | "bm04";
  courseBase: string;
  currentData: Row;
  close: () => void;
  onSuggested: (result: Row) => void;
}) {
  const { toast } = useApp();
  const [instruction, setInstruction] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  return (
    <Modal title={"AI hỗ trợ biểu mẫu " + formType.toUpperCase()} close={close}>
      <p className="mb-3 text-slate-600">
        AI sẽ gợi ý chỉnh sửa dựa trên dữ liệu hiện có trên biểu mẫu. Kết quả
        chỉ điền vào bản nháp để bạn xem lại trước khi bấm Lưu.
      </p>
      <div className="mb-3 flex flex-wrap gap-1">
        {PRESETS[formType].map((p) => (
          <button
            key={p}
            type="button"
            onClick={() => setInstruction(p)}
            className="text-xs"
          >
            {p}
          </button>
        ))}
      </div>
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          const trimmed = instruction.trim();
          if (trimmed.length < 2) {
            setError("Vui lòng nhập yêu cầu cần AI hỗ trợ.");
            return;
          }
          setError("");
          setLoading(true);
          try {
            const res = await api(courseBase + "/acceptance/ai-assist", "POST", {
              form_type: formType,
              current_data: currentData || {},
              instruction: trimmed,
            });
            toast("AI đã gợi ý nội dung (chưa lưu)");
            onSuggested(res);
            close();
          } catch (err) {
            const msg =
              err instanceof Failure
                ? err.message
                : "AI tạm thời không khả dụng. Vui lòng thử lại sau.";
            setError(msg);
          } finally {
            setLoading(false);
          }
        }}
      >
        <label>
          Yêu cầu AI hỗ trợ chỉnh sửa
          <textarea
            value={instruction}
            onChange={(e) => setInstruction(e.target.value)}
            placeholder="Ví dụ: Chuẩn hóa câu chữ nhận xét mục 2.1–2.5 và tóm tắt các điểm cần sửa ở mục 4..."
            required
          />
        </label>
        <div className="mt-3 flex flex-wrap gap-2">
          <button type="submit" className="primary" disabled={loading}>
            <Sparkles size={16} />
            {loading ? "AI đang xử lý…" : "Gợi ý chỉnh sửa"}
          </button>
          <button type="button" onClick={close} disabled={loading}>
            Đóng
          </button>
        </div>
        {error && (
          <p role="alert" className="mt-2">
            {error}
          </p>
        )}
      </form>
    </Modal>
  );
}
