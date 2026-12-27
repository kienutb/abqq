import { useRef, useState, useEffect } from "react";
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
  const { base, write, review, state } = useApp(),
    path = base + "/matrix",
    q = useRead(path),
    m = useSend(),
    [modal, set] = useState(""),
    [sync, toggle] = useState(true),
    close = () => set("");
  return (
    <Load q={q}>
      {(v) => {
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
            </fieldset>
            <div className="grid grid-cols-1 gap-1">
              {["exam_matrix", "bank_matrix"].map((k, i) => (
                <section key={k}>
                  <h2>{i ? "Mục 6 · Ngân hàng" : "Mục 5 · Đề thi"}</h2>
                  {!v[k] ? (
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
                        {v[k].rows.map((r: Row) => (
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
                                  v.exam_matrix?.rows.find(
                                    (x: Row) => x.module_id === r.module_id,
                                  )?.bloom[b] >
                                  v.bank_matrix?.rows.find(
                                    (x: Row) => x.module_id === r.module_id,
                                  )?.bloom[b]
                                    ? "bg-red-100"
                                    : ""
                                }
                              >
                                {edit ? (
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
                            <td key={b}>{v[k].tong_cot?.[b]}</td>
                          ))}
                          <td>{v[k].tong_cau}</td>
                          <td>{v[k].ti_le_tong}</td>
                        </tr>
                      </tbody>
                    </table>
                  )}
                </section>
              ))}
            </div>
            {modal === "upload" && (
              <Upload
                path={path + "/upload-bm01"}
                flag="sync_bank_if_empty"
                close={close}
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
