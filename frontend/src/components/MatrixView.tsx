import { useRef, useState, useEffect } from "react";
import { Download, Sparkles } from "lucide-react";
import {
  Editor,
  Load,
  Modal,
  S,
  useApp,
  useRead,
  useSend,
  label,
  type Row,
} from "../ui";
import { FormImportModal } from "./FormImportControls";

function recalcMatrix(matrix: Row): Row {
  const bloomKeys: string[] = S.BloomLevel.enum;
  const rows: Row[] = (matrix?.rows || []).map((r: Row) => {
    const tong = bloomKeys.reduce(
      (s, b) => s + Math.max(0, Number(r.bloom?.[b] ?? 0) || 0),
      0,
    );
    return { ...r, tong };
  });
  const tongCau = rows.reduce((s, r) => s + r.tong, 0);
  const tongCot: Record<string, number> = {};
  for (const b of bloomKeys) {
    tongCot[b] = rows.reduce(
      (s, r) => s + Math.max(0, Number(r.bloom?.[b] ?? 0) || 0),
      0,
    );
  }
  const withPct = rows.map((r) => ({
    ...r,
    ti_le: tongCau > 0 ? Math.round((r.tong / tongCau) * 1000) / 10 : 0,
  }));
  return {
    ...matrix,
    rows: withPct,
    tong_cot: tongCot,
    tong_cau: tongCau,
    ti_le_tong: tongCau > 0 ? 100 : 0,
  };
}

export function Upload({
  path,
  flag,
  close,
  multiple = false,
}: {
  path: string;
  flag?: string;
  close: () => void;
  multiple?: boolean;
}) {
  const m = useSend(),
    [error, set] = useState("");
  return (
    <Modal title="Tải tệp lên" close={close}>
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          const f = new FormData(e.currentTarget),
            files = f.getAll("file") as File[];
          if (files.some((x) => x.size > 30 * 1024 * 1024)) {
            set("Mỗi tệp tối đa 30 MB");
            return;
          }
          try {
            for (const file of files) {
              const data = new FormData();
              data.set("file", file);
              if (flag) data.set(flag, String(f.has(flag)));
              await m.mutateAsync({ path, data });
            }
            close();
          } catch {
            set("Kiểm tra tệp và thử lại.");
          }
        }}
      >
        <input type="file" required multiple={multiple} name="file" />
        {flag && (
          <label>
            <input type="checkbox" name={flag} />
            {flag === "replace_existing"
              ? "Thay ngân hàng hiện có"
              : "Đồng bộ ngân hàng nếu trống"}
          </label>
        )}
        <button disabled={m.isPending}>Tải lên</button>
        {error}
        {m.error?.message}
      </form>
    </Modal>
  );
}
function Cell({
  value,
  data,
  track,
}: {
  value: number;
  data: Row;
  track: (key: string, pending: boolean) => void;
}) {
  const { base } = useApp(),
    m = useSend(),
    timer = useRef<number>(),
    [v, set] = useState(String(value));
  const key = [data.matrix_type, data.module_id, data.bloom_level].join("/");
  const editing = useRef(false);
  useEffect(() => {
    if (!editing.current) set(String(value));
  }, [value]);
  useEffect(() => () => clearTimeout(timer.current), []);
  return (
    <>
      <input
        className="w-16"
        aria-label={
          data.matrix_type + " " + data.module_id + " " + data.bloom_level
        }
        type="number"
        min="0"
        value={v}
        disabled={m.isPending}
        onChange={(e) => {
          const x = e.target.value;
          set(x);
          editing.current = true;
          track(key, true);
          clearTimeout(timer.current);
          if (x && e.target.validity.valid)
            timer.current = window.setTimeout(
              () =>
                m.mutate(
                  {
                    path: base + "/matrix/cell",
                    method: "PUT",
                    data: { ...data, new_value: Number(x) },
                  },
                  {
                    onSuccess: () => {
                      editing.current = false;
                      track(key, false);
                    },
                  },
                ),
              450,
            );
        }}
      />
      {m.error && <span role="alert">{m.error.message}</span>}
      {editing.current && !m.isPending && (
        <button
          type="button"
          onClick={() => {
            clearTimeout(timer.current);
            editing.current = false;
            set(String(value));
            track(key, false);
            m.reset();
          }}
        >
          Hoàn lại
        </button>
      )}
    </>
  );
}
export default function Matrix() {
  const [changes, update] = useState<Set<string>>(new Set());
  function track(key: string, pending: boolean) {
    update((old) => {
      const next = new Set(old);
      if (pending) next.add(key);
      else next.delete(key);
      return next;
    });
  }
  const { base, write, review, state, openAssistant } = useApp(),
    path = base + "/matrix",
    q = useRead(path),
    m = useSend(),
    [modal, set] = useState(""),
    [sync, toggle] = useState(true),
    [draft, setDraft] = useState<Row | null>(null),
    close = () => set("");

  function updateDraftCell(
    matrixKey: "exam_matrix" | "bank_matrix",
    moduleId: string,
    bloomLevel: string,
    newVal: number,
  ) {
    setDraft((prev) => {
      if (!prev) return prev;
      const safeVal = Math.max(0, Number.isFinite(newVal) ? Math.floor(newVal) : 0);
      const nextMat = recalcMatrix({
        ...prev[matrixKey],
        rows: (prev[matrixKey]?.rows || []).map((r: Row) =>
          r.module_id === moduleId
            ? { ...r, bloom: { ...r.bloom, [bloomLevel]: safeVal } }
            : r,
        ),
      });
      return { ...prev, [matrixKey]: nextMat };
    });
  }

  return (
    <Load q={q}>
      {(v) => {
        const displayData = draft || v;
        const status =
            v.bank_matrix?.status || v.exam_matrix?.status || "draft",
          edit = write && status === "draft",
          post = (action: string, data?: Row) =>
            !changes.size &&
            !m.isPending &&
            m.mutate({ path: path + "/" + action, data });
        return (
          <>
            <fieldset
              disabled={changes.size > 0 || m.isPending}
              className="matrixActions"
            >
              {changes.size > 0 && (
                <p role="status">
                  Còn {changes.size} ô chưa lưu. Hãy đợi lưu xong hoặc hoàn lại
                  ô vừa sửa trước khi gửi duyệt.
                </p>
              )}
              <span className="chip">{label(status)}</span>
              {edit && (
                <>
                  <button onClick={() => post("generate", {})}>
                    Tạo ma trận
                  </button>
                  <button onClick={() => set("upload")}>Nhập BM-01</button>
                  <button onClick={() => set("bloom")}>Phân bổ Bloom</button>
                  <label className="inline">
                    <input
                      type="checkbox"
                      checked={sync}
                      onChange={(e) => toggle(e.target.checked)}
                    />{" "}
                    Tự đồng bộ
                  </label>
                  <button
                    onClick={() => post("sync", { direction: "exam_to_bank" })}
                  >
                    Đề → Ngân hàng
                  </button>
                  <button
                    onClick={() => post("sync", { direction: "bank_to_exam" })}
                  >
                    Ngân hàng → Đề
                  </button>
                  <button
                    className="primary"
                    disabled={
                      !!draft ||
                      changes.size > 0 ||
                      m.isPending ||
                      !v.bank_matrix ||
                      !v.exam_matrix
                    }
                    onClick={() => post("submit-review")}
                  >
                    Gửi duyệt
                  </button>
                </>
              )}
              {review && status === "pending_review" && (
                <>
                  <button onClick={() => post("approve")}>Duyệt ma trận</button>
                  <button onClick={() => set("reject")}>Từ chối</button>
                </>
              )}
              {v.exam_matrix && (
                <button
                  type="button"
                  disabled={m.isPending}
                  onClick={() =>
                    m.mutate({
                      path: base + "/export/bm01",
                      method: "GET",
                      file: "BM-NHCHT-01.docx",
                    })
                  }
                >
                  <Download size={15} />
                  Xuất Hồ sơ BM-NHCHT-01 (.docx)
                </button>
              )}
            </fieldset>

            {draft && (
              <div className="draftBanner" role="status">
                <div>
                  <strong>
                    Bản nháp từ tệp {draft.filename} (chưa lưu vào CSDL)
                  </strong>
                  <p>
                    Chế độ trích xuất: {draft.extraction_mode}. Hãy kiểm tra và
                    chỉnh sửa các ô bên dưới trước khi bấm{" "}
                    <strong>Lưu ma trận</strong>.
                  </p>
                  {Array.isArray(draft.warnings) &&
                    draft.warnings.length > 0 && (
                      <ul className="mt-1 list-disc pl-5 text-sm">
                        {draft.warnings.map((w: string, i: number) => (
                          <li key={i}>{w}</li>
                        ))}
                      </ul>
                    )}
                </div>
                <div className="flex flex-wrap gap-2">
                  <button
                    type="button"
                    className="primary"
                    disabled={m.isPending}
                    onClick={() =>
                      m.mutate(
                        {
                          path: path + "/save",
                          method: "PUT",
                          data: {
                            exam_rows: draft.exam_matrix?.rows || [],
                            bank_rows: draft.bank_matrix?.rows || [],
                            approve: false,
                          },
                        },
                        { onSuccess: () => setDraft(null) },
                      )
                    }
                  >
                    {m.isPending ? "Đang lưu…" : "Lưu ma trận"}
                  </button>
                  <button
                    type="button"
                    onClick={() =>
                      openAssistant?.({
                        text:
                          "Kiểm tra giúp tôi ma trận BM-01 vừa nhập từ tệp " +
                          draft.filename +
                          " (đảm bảo cân đối Bloom và Đề ≤ Ngân hàng).",
                        mode: "matrix",
                      })
                    }
                  >
                    <Sparkles size={15} />
                    Nhờ AI hỗ trợ
                  </button>
                  <button
                    type="button"
                    disabled={m.isPending}
                    onClick={() => setDraft(null)}
                  >
                    Hủy bản nhập
                  </button>
                </div>
              </div>
            )}

            <div className="grid grid-cols-1 gap-1">
              {(["exam_matrix", "bank_matrix"] as const).map((k, i) => (
                <section key={k}>
                  <h2>{i ? "Mục 6 · Ngân hàng" : "Mục 5 · Đề thi"}</h2>
                  {!displayData[k] ? (
                    "Chưa tạo ma trận"
                  ) : (
                    <table>
                      <thead>
                        <tr>
                          <th>Module</th>
                          {S.BloomLevel.enum.map((b: string) => (
                            <th key={b}>{label(b)}</th>
                          ))}
                          <th>Tổng</th>
                          <th>%</th>
                        </tr>
                      </thead>
                      <tbody>
                        {displayData[k].rows.map((r: Row) => (
                          <tr key={r.module_id}>
                            <td>
                              {state.syllabus?.modules?.find(
                                (x: Row) => x.id === r.module_id,
                              )?.ten ||
                                r.ten_module ||
                                r.module_id}
                            </td>
                            {S.BloomLevel.enum.map((b: string) => (
                              <td
                                key={b}
                                className={
                                  displayData.exam_matrix?.rows.find(
                                    (x: Row) => x.module_id === r.module_id,
                                  )?.bloom[b] >
                                  displayData.bank_matrix?.rows.find(
                                    (x: Row) => x.module_id === r.module_id,
                                  )?.bloom[b]
                                    ? "bg-red-100"
                                    : ""
                                }
                              >
                                {draft ? (
                                  <input
                                    className="w-16"
                                    type="number"
                                    min="0"
                                    aria-label={
                                      k + " " + r.module_id + " " + b
                                    }
                                    value={r.bloom[b] ?? 0}
                                    onChange={(e) =>
                                      updateDraftCell(
                                        k,
                                        r.module_id,
                                        b,
                                        Number(e.target.value),
                                      )
                                    }
                                  />
                                ) : edit ? (
                                  <Cell
                                    track={track}
                                    value={r.bloom[b] ?? 0}
                                    data={{
                                      matrix_type: k,
                                      module_id: r.module_id,
                                      bloom_level: b,
                                      auto_sync: sync,
                                    }}
                                  />
                                ) : (
                                  r.bloom[b]
                                )}
                              </td>
                            ))}
                            <td>{r.tong}</td>
                            <td>{r.ti_le}</td>
                          </tr>
                        ))}
                        <tr>
                          <th>Tổng</th>
                          {S.BloomLevel.enum.map((b: string) => (
                            <td key={b}>{displayData[k].tong_cot?.[b]}</td>
                          ))}
                          <td>{displayData[k].tong_cau}</td>
                          <td>{displayData[k].ti_le_tong}</td>
                        </tr>
                      </tbody>
                    </table>
                  )}
                </section>
              ))}
            </div>
            {modal === "upload" && (
              <FormImportModal
                title="Nhập biểu mẫu BM-01 (.docx, .pdf)"
                path={path + "/parse-bm01"}
                accept=".docx,.pdf"
                showSyncBank={true}
                close={close}
                onParsed={(res) =>
                  setDraft({
                    filename: res.filename,
                    extraction_mode: res.extraction_mode,
                    warnings: res.warnings || [],
                    exam_matrix: recalcMatrix(res.exam_matrix),
                    bank_matrix: recalcMatrix(res.bank_matrix),
                  })
                }
              />
            )}
            {modal === "reject" && (
              <Modal title="Từ chối ma trận" close={close}>
                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    m.mutate(
                      {
                        path: path + "/reject",
                        data: Object.fromEntries(new FormData(e.currentTarget)),
                      },
                      { onSuccess: close },
                    );
                  }}
                >
                  <label>
                    Lý do
                    <input name="reason" required pattern={".*\\S.*"} />
                  </label>
                  <button>Gửi lý do</button>
                  {m.error?.message}
                </form>
              </Modal>
            )}
            {modal === "bloom" && (
              <Modal title="Phân bổ Bloom" close={close}>
                <Editor
                  type="BloomDistributionRequest"
                  path={path + "/bloom-distribution"}
                  initial={{ bloom_distribution: v.bloom_distribution }}
                  done={close}
                />
              </Modal>
            )}
          </>
        );
      }}
    </Load>
  );
}
