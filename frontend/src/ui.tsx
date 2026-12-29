import {
  createContext,
  useContext,
  useState,
  useRef,
  useEffect,
  type ReactNode,
} from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { X } from "lucide-react";
import { api, Failure } from "./api/client";
import schema from "./schema.json";
export type Row = Record<string, any>;
export const S: Row = schema;
export const Context = createContext<Row>({});
export const useApp = () => useContext(Context);
export function useRead(path: string) {
  return useQuery({
    queryKey: [path],
    enabled: !!path,
    queryFn: () => api(path),
  });
}
export function useSend() {
  const client = useQueryClient(),
    { toast } = useApp();
  return useMutation({
    mutationFn: ({
      path,
      method = "POST",
      data,
      file,
    }: {
      path: string;
      method?: string;
      data?: unknown;
      file?: string;
    }) => api(path, method, data, file),
    onSuccess: (_, v) => {
      toast(v.file ? "Đã tải tệp" : "Thao tác thành công");
      if (!v.file)
        client.invalidateQueries({
          predicate: (q) => q.queryKey[0] != "/auth/me",
        });
    },
    onError: (e: Failure) =>
      toast(e.message + (e.correlation ? " · " + e.correlation : "")),
  });
}
export function Load({
  q,
  children,
}: {
  q: Row;
  children: (v: any) => ReactNode;
}) {
  return q.error ? (
    <p role="alert">
      {q.error.message}
      <button onClick={() => q.refetch()}>Thử lại</button>
    </p>
  ) : q.isPending ? (
    <p role="status">Đang tải…</p>
  ) : (
    children(q.data)
  );
}
export function Modal({
  title,
  close,
  children,
}: {
  title: string;
  close: () => void;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const d = ref.current!;
    d.showModal();
    return () => d.close();
  }, []);
  return (
    <dialog
      className={
        title === "Trợ lý AI" ? "mr-0 h-screen max-h-screen rounded-none" : ""
      }
      ref={ref}
      role="dialog"
      aria-label={title}
      onCancel={close}
    >
      <button className="float-right" aria-label="Đóng" onClick={close}>
        <X size={16} />
      </button>
      <h2>{title}</h2>
      {children}
    </dialog>
  );
}
const names: Record<string, string> = {
  id: "Mã",
  new_name: "Tên mới",
  module_id: "Module",
  module_ids: "Module cần gộp",
  source_module_id: "Module nguồn",
  new_module_id: "Module đích",
  new_clo_ids: "CLO mới",
  parts: "Phần",
  question_action: "Xử lý câu hỏi",
  move_questions_to: "Chuyển câu đến",
  confirm_unlock_questions: "Xác nhận mở khóa câu hỏi",
  reallocate_hours_mode: "Cách phân bổ số tiết",
  reallocate_hours_to: "Module nhận tiết",
  transfer_clos_to: "Module nhận CLO",
  manual_hours: "Số tiết phân bổ",
  preserve_existing_matrix: "Giữ ma trận hiện tại",
  merged_name: "Tên sau gộp",
  merged_noi_dung: "Nội dung sau gộp",
  block: "Chặn nếu có câu",
  move: "Chuyển",
  archive: "Lưu trữ",
  proportional: "Theo tỷ lệ",
  manual: "Thủ công",
  hinh_thuc: "Hình thức thi",
  thang_diem: "Thang điểm",
  quy_mo_ngan_hang: "Quy mô ngân hàng",
  ly_do_ngoai_le: "Lý do ngoại lệ",
  tai_lieu_duoc_su_dung: "Tài liệu được sử dụng (Điều 24.2)",
  so_cau_moi_de: "Số câu mỗi đề",
  diem_tong: "Tổng điểm",
  diem_moi_cau: "Điểm mỗi câu",
  chuan_bi_phut: "Phút chuẩn bị",
  tra_loi_phut: "Phút trả lời",
  so_cau_moi_phieu: "Số câu mỗi phiếu",
  bloom_distribution: "Phân bổ Bloom",
  pending_review: "Chờ duyệt",
  nho: "Nhớ",
  hieu: "Hiểu",
  van_dung: "Vận dụng",
  phan_tich: "Phân tích",
  danh_gia: "Đánh giá",
  sang_tao: "Sáng tạo",
  query: "Nội dung truy xuất",
  top_k: "Số đoạn tối đa",
  bloom_level: "Mức Bloom",
  bloom: "Mức Bloom",
  question_type: "Dạng câu",
  count: "Số câu",
  score_per_question: "Điểm mỗi câu",
  status: "Trạng thái",
  loai: "Loại",
  is_locked: "Trạng thái khóa",
  true: "Đã khóa",
  false: "Chưa khóa",
  page_size: "Số dòng mỗi trang",
  flagged: "Cần xem xét",
  archived: "Đã lưu trữ",
  repaired: "Đã sửa",
  phuong_an: "Phương án",
  dap_an_dung: "Đáp án đúng",
  co_dinh: "Phương án cố định",
  giai_thich: "Giải thích",
  loai_cau: "Loại câu",
  huong_dan_cham: "Hướng dẫn chấm",
  diem: "Điểm",
  key: "Ký hiệu",
  text: "Nội dung",
  y: "Ý",
  criteria_failures: "Số câu chưa đạt theo tiêu chí",
  dap_an_hop_ly: "Đáp án hợp lý",
  khong_trung: "Không trùng",
  dung_bloom: "Đúng Bloom",
  cau_truc: "Cấu trúc",
  skipped_locked: "Bỏ qua do khóa",
  approved_count: "Đã duyệt",
  flagged_count: "Cần xem xét",
  total_processed: "Đã xử lý",
  draft_count: "Bản nháp",
  repaired_count: "Đã sửa",
  archived_count: "Lưu trữ",
  total_planned: "Kế hoạch",
  total_actual: "Thực tế",
  total_actual_approved: "Đã duyệt",
  completion_rate: "Tiến độ (%)",
  rows: "Theo module",
  cells: "Theo ô",
  planned: "Kế hoạch",
  actual: "Thực tế",
  course_id: "Ngân hàng câu hỏi",
  pass: "Đạt",
  ly_do: "Lý do",
  giang_vien_bien_soan: "Giảng viên biên soạn",
  ho_ten: "Họ tên",
  uy_vien_phan_bien: "Ủy viên phản biện",
  so_quyet_dinh: "Số quyết định",
  ngay_quyet_dinh: "Ngày quyết định",
  ngay_nghiem_thu: "Ngày nghiệm thu",
  dia_diem: "Địa điểm",
  reviewer_name: "Người nhận xét",
  reviewer_unit: "Đơn vị",
  reviewer_role_label: "Vai trò hội đồng",
  noi_dung_chinh_sua: "Nội dung chỉnh sửa",
  danh_gia_chung: "Đánh giá chung",
  dat: "Đạt",
  dat_can_chinh_sua: "Đạt, cần chỉnh sửa",
  khong_dat: "Không đạt",
  ngay_ky: "Ngày ký",
  thoi_gian_hop: "Thời gian họp",
  is_manual_override: "Điều chỉnh điểm trung bình thủ công",
  override_reason: "Lý do điều chỉnh",
  ket_luan: "Kết luận",
  nghiem_thu: "Nghiệm thu",
  nghiem_thu_sau_chinh_sua: "Nghiệm thu sau chỉnh sửa",
  huy_bo: "Hủy bỏ",
  items: "Dòng giải trình",
  tt: "Thứ tự",
  y_kien_hoi_dong: "Ý kiến hội đồng",
  y_kien_giai_trinh: "Ý kiến giải trình",
  ghi_chu: "Ghi chú",
  bm01_verification: "Kiểm tra BM-01",
  questions_verification: "Kiểm tra câu hỏi",
  missing_items: "Nội dung còn thiếu",
  ma_tran: "Ma trận",
  ngan_hang: "Ngân hàng",
  ca_hai: "Ma trận và ngân hàng",
  pending: "Chờ xác nhận",
  applied: "Đã áp dụng",
  rejected: "Đã hủy",
  undone: "Đã hoàn tác",
  username: "Tên đăng nhập",
  password: "Mật khẩu",
  reset_password: "Mật khẩu mới",
  full_name: "Họ và tên",
  role: "Vai trò",
  is_active: "Đang hoạt động",
  user_id: "Người dùng",
  course_role: "Vai trò ngân hàng",
  members: "Phân công",
  version_label: "Nhãn phiên bản",
  ma_hoc_phan: "Mã học phần",
  ten_hoc_phan: "Tên học phần",
  so_tin_chi: "Số tín chỉ",
  doi_tuong: "Đối tượng",
  hinh_thuc_thi: "Hình thức thi",
  thoi_gian_thi_phut: "Thời gian thi (phút)",
  clos: "Chuẩn đầu ra",
  modules: "Các module",
  ten: "Tên",
  noi_dung: "Nội dung",
  so_tiet: "Số tiết",
  clo_ids: "CLO",
  ma_kien_thuc: "Mã kiến thức",
  nguon_chuong: "Nguồn chương",
  giang_vien: "Giảng viên",
  hoi_dong: "Hội đồng",
  admin: "Quản trị viên",
  chu_tich: "Chủ tịch",
  chu_tri: "Chủ trì",
  bien_soan: "Biên soạn",
  phan_bien: "Phản biện",
  thu_ky: "Thư ký",
  uy_vien: "Ủy viên",
  don_vi: "Đơn vị",
  hoc_ham_hoc_vi: "Học hàm, học vị",
  trac_nghiem: "Trắc nghiệm",
  tu_luan: "Tự luận",
  van_dap: "Vấn đáp",
  tn_ket_hop_tl: "Trắc nghiệm kết hợp tự luận",
  total_courses: "Ngân hàng câu hỏi",
  total_questions: "Câu hỏi",
  total_approved_questions: "Câu đã duyệt",
  total_matrices: "Ma trận",
  total_proposals: "Đề xuất",
  total_audits: "Nhật ký",
  draft: "Bản nháp",
  approved: "Đã duyệt",
  reason: "Lý do",
};
export const label = (k: string) =>
  Object.prototype.hasOwnProperty.call(names, k)
    ? names[k]
    : String(k)
        .replace(/^nhan_xet_(\d)_/, "Nhận xét $1.")
        .replace(/^diem_tb_tc/, "Điểm trung bình tiêu chí ")
        .replace(/^diem_tc/, "Điểm tiêu chí ")
        .replace(/_/g, " ");
export function Info({ value: v }: { value: any }): ReactNode {
  if (v == null || v === "") return "—";
  if (typeof v === "boolean") return v ? "Có" : "Không";
  if (typeof v !== "object")
    return (
      <span className="whitespace-pre-wrap break-words">
        {typeof v === "string" && Object.hasOwnProperty.call(names, v)
          ? label(v)
          : String(v)}
      </span>
    );
  return Object.keys(v).length ? (
    <div className="pl-3 border-l">
      {Object.entries(v).map(([k, x]) => (
        <div className="my-1" key={k}>
          {!Array.isArray(v) && <small>{label(k)} · </small>}
          <Info value={x} />
        </div>
      ))}
    </div>
  ) : (
    "Chưa có dữ liệu"
  );
}
function resolve(p: Row): Row {
  return p.$ref
    ? S[p.$ref.split("/").pop()]
    : p.anyOf
      ? resolve(p.anyOf[0])
      : p;
}
export function Fields({
  type,
  value,
  set,
  options = {},
  omit = [],
}: {
  type: string;
  value: Row;
  set: (v: Row) => void;
  options?: Row;
  omit?: string[];
}) {
  return (
    <div className="fields">
      {Object.entries<Row>(S[type].properties).map(([k, raw]) => {
        if (
          type === "CouncilMinutesUpdateRequest" &&
          !value.is_manual_override &&
          k === "override_reason"
        )
          return null;
        if ([...omit, "warnings", "is_confirmed", "nguon"].includes(k))
          return null;
        const p = resolve(raw),
          v = value[k] ?? raw.default,
          change = (x: any) => set({ ...value, [k]: x }),
          required =
            k === "reason" ||
            k === "override_reason" ||
            S[type].required?.includes(k),
          choices = options[k] || p.enum;
        const sub = (x: Row, update: (v: Row) => void, t: string) => (
          <Fields type={t} value={x || {}} set={update} options={options} />
        );
        if (type === "RevisionReportUpdateRequest" && k === "items") {
          const rows: Row[] = v || [];
          return (
            <div className="wide overflow-auto" key={k}>
              <table>
                <thead>
                  <tr>
                    {[
                      "tt",
                      "y_kien_hoi_dong",
                      "y_kien_giai_trinh",
                      "ghi_chu",
                    ].map((n) => (
                      <th key={n}>{label(n)}</th>
                    ))}
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r, i) => (
                    <tr key={i}>
                      {[
                        "tt",
                        "y_kien_hoi_dong",
                        "y_kien_giai_trinh",
                        "ghi_chu",
                      ].map((n) => {
                        const setCell = (x: string) =>
                          change(
                            rows.map((old, j) =>
                              i === j
                                ? { ...old, [n]: n === "tt" ? Number(x) : x }
                                : old,
                            ),
                          );
                        return (
                          <td key={n}>
                            {n === "tt" ? (
                              <input
                                className="w-16"
                                type="number"
                                required
                                min="1"
                                aria-label={label(n)}
                                value={r[n] ?? ""}
                                onChange={(e) => setCell(e.target.value)}
                              />
                            ) : (
                              <textarea
                                required={n === "y_kien_hoi_dong"}
                                aria-label={label(n)}
                                value={r[n] ?? ""}
                                onChange={(e) => setCell(e.target.value)}
                              />
                            )}
                          </td>
                        );
                      })}
                      <td>
                        <button
                          type="button"
                          onClick={() => change(rows.filter((_, j) => j !== i))}
                        >
                          Bỏ dòng
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <button
                type="button"
                onClick={() =>
                  change([
                    ...rows,
                    { tt: Math.max(0, ...rows.map((r) => r.tt || 0)) + 1 },
                  ])
                }
              >
                Thêm dòng giải trình
              </button>
            </div>
          );
        }
        if (k === "bloom_distribution" || k === "manual_hours")
          return (
            <fieldset key={k} className="wide">
              <legend>{label(k)}</legend>
              {(k === "bloom_distribution"
                ? S.BloomLevel.enum
                : options.module_id || []
              ).map((b: string) => (
                <label key={b}>
                  {label(b)}
                  <input
                    type="number"
                    min="0"
                    step={k === "manual_hours" ? 1 : "any"}
                    value={v?.[b] ?? ""}
                    onChange={(e) =>
                      change({
                        ...v,
                        [b]:
                          e.target.value === ""
                            ? undefined
                            : Number(e.target.value),
                      })
                    }
                  />
                </label>
              ))}
            </fieldset>
          );
        if (p.type === "object" && p.title)
          return (
            <fieldset key={k} className="wide">
              <legend>{label(k)}</legend>
              {sub(v, change, p.title)}
              {!required && v && (
                <button type="button" onClick={() => change(null)}>
                  Bỏ thông tin
                </button>
              )}
            </fieldset>
          );
        if (p.type === "array") {
          const a: any[] = v || [],
            item = resolve(p.items);
          return (
            <fieldset key={k} className="wide">
              <legend>{label(k)}</legend>
              {choices ? (
                choices.map((x: string) => (
                  <button
                    type="button"
                    key={x}
                    aria-pressed={a.includes(x)}
                    className={a.includes(x) ? "primary" : ""}
                    onClick={() =>
                      change(
                        a.includes(x) ? a.filter((y) => y !== x) : [...a, x],
                      )
                    }
                  >
                    {x}
                  </button>
                ))
              ) : (
                <>
                  {a.map((x, i) => {
                    const update = (y: any) =>
                      change(a.map((z, j) => (i === j ? y : z)));
                    return (
                      <section key={i}>
                        {item.title ? (
                          sub(x, update, item.title)
                        ) : (
                          <input
                            value={x}
                            onChange={(e) => update(e.target.value)}
                          />
                        )}
                        <button
                          type="button"
                          onClick={() => change(a.filter((_, j) => i !== j))}
                        >
                          Bỏ dòng
                        </button>
                      </section>
                    );
                  })}
                  <button
                    type="button"
                    onClick={() => change([...a, item.title ? {} : ""])}
                  >
                    Thêm{" "}
                    {k === "modules"
                      ? "module"
                      : k === "clos"
                        ? "chuẩn đầu ra"
                        : label(k).toLocaleLowerCase("vi")}
                  </button>
                </>
              )}
            </fieldset>
          );
        }
        const numeric = ["integer", "number"].includes(p.type);
        return (
          <label key={k}>
            {label(k)}
            {p.maximum != null ? " (tối đa " + p.maximum + ")" : ""}
            {choices ? (
              <select
                required={required}
                value={v ?? ""}
                onChange={(e) =>
                  change(
                    e.target.value
                      ? numeric
                        ? Number(e.target.value)
                        : e.target.value
                      : undefined,
                  )
                }
              >
                <option value="">Chọn…</option>
                {choices.map((x: any) => (
                  <option key={x.id ?? x} value={x.id ?? x}>
                    {x.full_name || label(String(x))}
                  </option>
                ))}
              </select>
            ) : p.type === "boolean" ? (
              <input
                type="checkbox"
                checked={!!v}
                onChange={(e) => change(e.target.checked)}
              />
            ) : p.type === "object" ? (
              <textarea
                defaultValue={JSON.stringify(v)}
                onChange={(e) => {
                  try {
                    change(JSON.parse(e.target.value));
                    e.target.setCustomValidity("");
                  } catch {
                    e.target.setCustomValidity("Nhập đối tượng JSON hợp lệ");
                  }
                }}
              />
            ) : /^(noi_dung|nhan_xet|y_kien|giai_thich|text)/.test(k) ? (
              <textarea
                required={required}
                value={v ?? ""}
                onChange={(e) => change(e.target.value)}
              />
            ) : (
              <input
                pattern={
                  k === "reason" || k === "override_reason"
                    ? ".*\\S.*"
                    : undefined
                }
                minLength={p.minLength}
                maxLength={p.maxLength}
                type={
                  numeric
                    ? "number"
                    : k.includes("password")
                      ? "password"
                      : "text"
                }
                required={required}
                readOnly={k.startsWith("diem_tb_") && !value.is_manual_override}
                step={p.type === "integer" ? 1 : "any"}
                min={p.minimum}
                max={p.maximum}
                value={v ?? ""}
                onChange={(e) =>
                  change(
                    numeric
                      ? e.target.value === ""
                        ? undefined
                        : Number(e.target.value)
                      : e.target.value,
                  )
                }
              />
            )}
          </label>
        );
      })}
    </div>
  );
}
export function Editor({
  type,
  initial = {},
  fixed = {},
  path,
  method = "PUT",
  done,
  options,
  omit,
  submit = "Lưu",
  disabled = false,
  onChange,
}: {
  type: string;
  initial?: Row;
  fixed?: Row;
  path: string;
  method?: string;
  done?: (v: any) => void;
  options?: Row;
  omit?: string[];
  submit?: string;
  disabled?: boolean;
  onChange?: (value: Row) => void;
}) {
  const [v, set] = useState<Row>(() =>
      Object.fromEntries(
        Object.entries(initial).filter(
          ([k]) => k in S[type].properties && !omit?.includes(k),
        ),
      ),
    ),
    m = useSend();
  function update(next: Row) {
    set(next);
    onChange?.(next);
  }
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        const payload = { ...v, ...fixed };
        if (type === "CouncilMinutesUpdateRequest" && !v.is_manual_override)
          for (const k of Object.keys(payload))
            if (k.startsWith("diem_tb_")) delete payload[k];
        m.mutate({ path, method, data: payload }, { onSuccess: done });
      }}
    >
      <fieldset disabled={disabled || m.isPending}>
        <Fields
          type={type}
          value={v}
          set={update}
          options={options}
          omit={omit}
        />
        {!disabled && (
          <button className="primary">
            {m.isPending ? "Đang lưu…" : submit}
          </button>
        )}
        {m.error && <p role="alert">{m.error.message}</p>}
      </fieldset>
    </form>
  );
}
