import { useEffect, useState } from "react";
import {
  KeyRound,
  Plus,
  RefreshCw,
  ShieldCheck,
  Trash2,
  Upload,
  Wrench,
} from "lucide-react";
import { Link } from "react-router-dom";
import { Load, Modal, useRead, useSend, type Row } from "../ui";

const strategyLabels: Record<string, string> = {
  round_robin: "Chia đều vòng tròn (Round-Robin)",
  failover: "Ưu tiên theo thứ tự (Failover)",
};

function StatusBadge({ item }: { item: Row }) {
  const st = item.runtime_status;
  if (st === "healthy")
    return (
      <span className="inline-block px-2 py-1 rounded-lg text-xs font-medium bg-emerald-50 text-emerald-800">
        Sẵn sàng
      </span>
    );
  if (st === "cooldown")
    return (
      <span className="inline-block px-2 py-1 rounded-lg text-xs font-medium bg-amber-50 text-amber-800">
        Tạm nghỉ · {item.cooldown_remaining_sec}s
      </span>
    );
  if (st === "invalid")
    return (
      <span className="inline-block px-2 py-1 rounded-lg text-xs font-medium bg-red-50 text-red-700">
        Lỗi key · {item.cooldown_remaining_sec}s
      </span>
    );
  return (
    <span className="inline-block px-2 py-1 rounded-lg text-xs font-medium bg-slate-100 text-slate-600">
      Đang tắt
    </span>
  );
}

export default function AdminLlmKeys() {
  const q = useRead("/admin/llm-keys");
  const m = useSend();
  const [modal, setModal] = useState<"" | "create" | "bulk">("");
  const [editing, setEditing] = useState<Row>();
  const [deleting, setDeleting] = useState<Row>();
  const [testResult, setTestResult] = useState<Row>();

  const [strategy, setStrategy] = useState("round_robin");
  const [cooldown, setCooldown] = useState(60);
  const [maxCooldown, setMaxCooldown] = useState(600);

  useEffect(() => {
    if (q.data) {
      setStrategy(q.data.strategy || "round_robin");
      setCooldown(q.data.cooldown_sec ?? 60);
      setMaxCooldown(q.data.max_cooldown_sec ?? 600);
    }
  }, [q.data]);

  return (
    <Load q={q}>
      {(data) => (
        <>
          <div className="flex flex-wrap items-center justify-between gap-2 mb-4">
            <h1 className="mb-0 flex items-center gap-2">
              <KeyRound className="text-indigo-600" />
              Cấu hình quay vòng Gemini API Key
            </h1>
            <div className="flex flex-wrap gap-1">
              <Link to="/admin/users">Tài khoản &amp; phân công</Link>
              <Link to="/admin/llm-keys" className="active">
                API Key Gemini
              </Link>
            </div>
          </div>

          <div className="grid grid-cols-2 lg:grid-cols-4 gap-x-4">
            <section>
              <small>Key đang bật</small>
              <strong className="block text-3xl text-indigo-700 mt-1">
                {data.total_active_keys}
              </strong>
            </section>
            <section>
              <small>Key sẵn sàng</small>
              <strong className="block text-3xl text-emerald-700 mt-1">
                {data.healthy_keys}
              </strong>
            </section>
            <section>
              <small>Key từ biến môi trường</small>
              <strong className="block text-3xl text-slate-700 mt-1">
                {data.env_key_count}
              </strong>
            </section>
            <section>
              <small>Chiến lược hiện tại</small>
              <strong className="block text-base text-indigo-700 mt-2">
                {strategyLabels[data.strategy] || data.strategy}
              </strong>
            </section>
          </div>

          <section>
            <h2>Chiến lược quay vòng &amp; Cooldown</h2>
            <p className="text-slate-600 mb-3">
              Hệ thống mã hóa toàn bộ API key bằng Fernet trước khi lưu SQLite
              và tự động che sạch khỏi log. Khi một key gặp lỗi giới hạn tốc độ
              (429), hệ thống chuyển ngay sang key sẵn sàng tiếp theo trên cùng
              model ưu tiên.
            </p>
            <form
              className="fields"
              onSubmit={(e) => {
                e.preventDefault();
                m.mutate({
                  path: "/admin/llm-keys/settings",
                  method: "PUT",
                  data: {
                    strategy,
                    cooldown_sec: Number(cooldown),
                    max_cooldown_sec: Number(maxCooldown),
                  },
                });
              }}
            >
              <label>
                Chiến lược quay vòng
                <select
                  aria-label="Chiến lược quay vòng"
                  value={strategy}
                  onChange={(e) => setStrategy(e.target.value)}
                >
                  <option value="round_robin">
                    Chia đều vòng tròn (Round-Robin)
                  </option>
                  <option value="failover">
                    Ưu tiên theo thứ tự (Failover)
                  </option>
                </select>
              </label>
              <label>
                Thời gian tạm nghỉ khi 429 (giây)
                <input
                  type="number"
                  min={5}
                  max={3600}
                  required
                  value={cooldown}
                  onChange={(e) => setCooldown(Number(e.target.value))}
                />
              </label>
              <label>
                Trần backoff tối đa (giây)
                <input
                  type="number"
                  min={10}
                  max={7200}
                  required
                  value={maxCooldown}
                  onChange={(e) => setMaxCooldown(Number(e.target.value))}
                />
              </label>
              <div className="flex flex-wrap items-end gap-2 my-2">
                <button
                  type="submit"
                  className="primary"
                  disabled={m.isPending}
                >
                  Lưu cấu hình quay vòng
                </button>
                <button
                  type="button"
                  disabled={m.isPending}
                  onClick={() =>
                    m.mutate({ path: "/admin/llm-keys/reset-all-cooldowns" })
                  }
                >
                  <RefreshCw size={15} />
                  Đặt lại toàn bộ trạng thái nghỉ
                </button>
              </div>
            </form>
          </section>

          {testResult && (
            <section
              role="status"
              className={
                testResult.ok
                  ? "border-emerald-300 bg-emerald-50/40"
                  : "border-red-300 bg-red-50/40"
              }
            >
              <div className="flex items-center justify-between gap-2">
                <strong>
                  Kiểm tra key “{testResult.label}”:{" "}
                  {testResult.ok ? "Thành công" : "Thất bại"}
                </strong>
                <button type="button" onClick={() => setTestResult(undefined)}>
                  Đóng thông báo
                </button>
              </div>
              <p className="mt-1 text-slate-700">{testResult.message}</p>
            </section>
          )}

          <section>
            <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
              <h2 className="mb-0">Danh sách API Key trong Pool</h2>
              <div className="flex flex-wrap">
                <button
                  type="button"
                  className="primary"
                  onClick={() => setModal("create")}
                >
                  <Plus size={16} />
                  Thêm API Key
                </button>
                <button type="button" onClick={() => setModal("bulk")}>
                  <Upload size={16} />
                  Nhập hàng loạt
                </button>
              </div>
            </div>

            {!data.keys?.length ? (
              <p className="text-slate-500">
                Chưa có Gemini API key nào được cấu hình. Nhấn “Thêm API Key”
                hoặc “Nhập hàng loạt” để bắt đầu.
              </p>
            ) : (
              <div className="overflow-auto">
                <table>
                  <thead>
                    <tr>
                      <th>Nhãn &amp; Ghi chú</th>
                      <th>Mã rút gọn</th>
                      <th>Nguồn</th>
                      <th>Ưu tiên</th>
                      <th>Trạng thái</th>
                      <th>Thống kê gọi</th>
                      <th>Thao tác</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.keys.map((item: Row) => (
                      <tr key={item.slot_id}>
                        <td>
                          <strong>{item.label}</strong>
                          {item.notes && (
                            <small className="block">{item.notes}</small>
                          )}
                          {item.last_error && (
                            <small className="block text-red-700">
                              Lỗi gần nhất: {item.last_error}
                            </small>
                          )}
                        </td>
                        <td>
                          <code className="text-xs bg-slate-100 px-2 py-1 rounded">
                            {item.masked_preview}
                          </code>
                        </td>
                        <td>
                          <span className="chip">
                            {item.source === "db" ? "Quản trị DB" : ".env"}
                          </span>
                        </td>
                        <td>{item.priority}</td>
                        <td>
                          <StatusBadge item={item} />
                        </td>
                        <td>
                          <small className="block">
                            OK: {item.total_success}/{item.total_requests} ·
                            429: {item.total_429} · Lỗi: {item.total_errors}
                          </small>
                        </td>
                        <td>
                          {item.source === "db" ? (
                            <div className="flex flex-wrap">
                              <button
                                type="button"
                                disabled={m.isPending}
                                onClick={() =>
                                  m.mutate(
                                    {
                                      path:
                                        "/admin/llm-keys/" + item.id + "/test",
                                    },
                                    { onSuccess: (r) => setTestResult(r) },
                                  )
                                }
                              >
                                <ShieldCheck size={15} />
                                Kiểm tra
                              </button>
                              <button
                                type="button"
                                disabled={m.isPending}
                                onClick={() =>
                                  m.mutate({
                                    path: "/admin/llm-keys/" + item.id,
                                    method: "PUT",
                                    data: { is_active: !item.is_active },
                                  })
                                }
                              >
                                {item.is_active ? "Tạm tắt" : "Bật lại"}
                              </button>
                              <button
                                type="button"
                                onClick={() => setEditing(item)}
                              >
                                <Wrench size={15} />
                                Sửa
                              </button>
                              {(item.runtime_status === "cooldown" ||
                                item.runtime_status === "invalid") && (
                                <button
                                  type="button"
                                  disabled={m.isPending}
                                  onClick={() =>
                                    m.mutate({
                                      path:
                                        "/admin/llm-keys/" +
                                        item.id +
                                        "/reset-cooldown",
                                    })
                                  }
                                >
                                  <RefreshCw size={15} />
                                  Reset
                                </button>
                              )}
                              <button
                                type="button"
                                className="text-red-700"
                                onClick={() => setDeleting(item)}
                              >
                                <Trash2 size={15} />
                                Xóa
                              </button>
                            </div>
                          ) : (
                            <small>Cấu hình qua .env</small>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          {modal === "create" && (
            <Modal title="Thêm Gemini API Key mới" close={() => setModal("")}>
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  const f = new FormData(e.currentTarget);
                  m.mutate(
                    {
                      path: "/admin/llm-keys",
                      data: {
                        label: String(f.get("label") || "").trim(),
                        api_key: String(f.get("api_key") || "").trim(),
                        priority: Number(f.get("priority") || 100),
                        is_active: f.has("is_active"),
                        notes: String(f.get("notes") || "").trim() || null,
                      },
                    },
                    { onSuccess: () => setModal("") },
                  );
                }}
              >
                <label>
                  Tên gợi nhớ (nhãn)
                  <input
                    name="label"
                    required
                    placeholder="Ví dụ: Key Khoa CNTT #1"
                  />
                </label>
                <label>
                  Gemini API Key (được mã hóa trước khi lưu)
                  <input
                    name="api_key"
                    type="password"
                    required
                    minLength={10}
                    autoComplete="off"
                    placeholder="AIza..."
                  />
                </label>
                <label>
                  Độ ưu tiên (số nhỏ ưu tiên trước)
                  <input
                    name="priority"
                    type="number"
                    min={1}
                    max={9999}
                    defaultValue={100}
                  />
                </label>
                <label>
                  Ghi chú
                  <input
                    name="notes"
                    placeholder="Tài khoản Google Cloud / hạn mức"
                  />
                </label>
                <label className="flex-row items-center gap-2">
                  <input type="checkbox" name="is_active" defaultChecked />
                  Kích hoạt ngay sau khi thêm
                </label>
                <button
                  type="submit"
                  className="primary"
                  disabled={m.isPending}
                >
                  Lưu API Key
                </button>
                {m.error && <p role="alert">{m.error.message}</p>}
              </form>
            </Modal>
          )}

          {modal === "bulk" && (
            <Modal
              title="Nhập hàng loạt Gemini API Key"
              close={() => setModal("")}
            >
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  const f = new FormData(e.currentTarget);
                  m.mutate(
                    {
                      path: "/admin/llm-keys/bulk",
                      data: {
                        raw_keys: String(f.get("raw_keys") || ""),
                        label_prefix:
                          String(f.get("label_prefix") || "Gemini Key").trim() ||
                          "Gemini Key",
                        starting_priority: Number(
                          f.get("starting_priority") || 100,
                        ),
                      },
                    },
                    { onSuccess: () => setModal("") },
                  );
                }}
              >
                <p className="text-slate-600 mb-2">
                  Dán mỗi dòng 1 key (hoặc định dạng <code>Nhãn: AIza...</code>,
                  hoặc phân tách bằng dấu phẩy). Các key trùng lặp sẽ tự động bỏ
                  qua.
                </p>
                <label>
                  Tiền tố nhãn tự động
                  <input
                    name="label_prefix"
                    defaultValue="Gemini Key"
                    required
                  />
                </label>
                <label>
                  Độ ưu tiên khởi điểm
                  <input
                    name="starting_priority"
                    type="number"
                    min={1}
                    max={9999}
                    defaultValue={100}
                  />
                </label>
                <label>
                  Danh sách API Key
                  <textarea
                    name="raw_keys"
                    rows={6}
                    required
                    minLength={10}
                    placeholder={"Key Chính: AIza...\nKey Dự phòng: AIza..."}
                  />
                </label>
                <button
                  type="submit"
                  className="primary"
                  disabled={m.isPending}
                >
                  Nhập vào Pool
                </button>
                {m.error && <p role="alert">{m.error.message}</p>}
              </form>
            </Modal>
          )}

          {editing && (
            <Modal
              title={"Cập nhật API Key · " + editing.label}
              close={() => setEditing(undefined)}
            >
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  const f = new FormData(e.currentTarget);
                  const newKey = String(f.get("api_key") || "").trim();
                  const payload: Row = {
                    label: String(f.get("label") || "").trim(),
                    priority: Number(f.get("priority") || editing.priority),
                    is_active: f.has("is_active"),
                    notes: String(f.get("notes") || "").trim(),
                  };
                  if (newKey) payload.api_key = newKey;
                  m.mutate(
                    {
                      path: "/admin/llm-keys/" + editing.id,
                      method: "PUT",
                      data: payload,
                    },
                    { onSuccess: () => setEditing(undefined) },
                  );
                }}
              >
                <label>
                  Tên gợi nhớ
                  <input
                    name="label"
                    defaultValue={editing.label}
                    required
                  />
                </label>
                <label>
                  Thay thế giá trị API Key (để trống nếu giữ nguyên{" "}
                  {editing.masked_preview})
                  <input
                    name="api_key"
                    type="password"
                    autoComplete="off"
                    placeholder="Nhập key mới nếu muốn xoay key..."
                  />
                </label>
                <label>
                  Độ ưu tiên
                  <input
                    name="priority"
                    type="number"
                    min={1}
                    max={9999}
                    defaultValue={editing.priority}
                  />
                </label>
                <label>
                  Ghi chú
                  <input name="notes" defaultValue={editing.notes || ""} />
                </label>
                <label className="flex-row items-center gap-2">
                  <input
                    type="checkbox"
                    name="is_active"
                    defaultChecked={!!editing.is_active}
                  />
                  Đang kích hoạt
                </label>
                <button
                  type="submit"
                  className="primary"
                  disabled={m.isPending}
                >
                  Lưu thay đổi
                </button>
                {m.error && <p role="alert">{m.error.message}</p>}
              </form>
            </Modal>
          )}

          {deleting && (
            <Modal
              title="Xóa Gemini API Key"
              close={() => setDeleting(undefined)}
            >
              <p className="mb-3">
                Bạn chắc chắn muốn xóa key <strong>{deleting.label}</strong> (
                <code>{deleting.masked_preview}</code>) khỏi hệ thống?
              </p>
              <button
                type="button"
                className="primary bg-red-600 hover:bg-red-700"
                disabled={m.isPending}
                onClick={() =>
                  m.mutate(
                    {
                      path: "/admin/llm-keys/" + deleting.id,
                      method: "DELETE",
                    },
                    { onSuccess: () => setDeleting(undefined) },
                  )
                }
              >
                Xác nhận xóa
              </button>
            </Modal>
          )}
        </>
      )}
    </Load>
  );
}
