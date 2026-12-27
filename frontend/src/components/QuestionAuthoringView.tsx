import { useState, type ReactNode } from "react";
import {
  Editor,
  Info,
  Load,
  S,
  useApp,
  useRead,
  useSend,
  label,
  type Row,
} from "../ui";
import { Upload } from "./MatrixView";
export function Question({ q, children }: { q: Row; children?: ReactNode }) {
  return (
    <section className="question">
      <h2>
        {q.ma} <span className="chip">{q.status && label(q.status)}</span>
        {q.is_locked && " · Đã khóa"}
      </h2>
      <small>
        {q.module_id} · {q.bloom && label(q.bloom)} · {q.clo_ids?.join(", ")} ·{" "}
        {q.loai_cau ?? ""}
      </small>
      <p className="my-3 whitespace-pre-wrap">{q.noi_dung}</p>
      {q.phuong_an?.map((o: Row) => (
        <p
          key={o.key}
          className={
            q.dap_an_dung === o.key ? "text-emerald-700 font-medium" : ""
          }
        >
          {o.key}. {o.text}
        </p>
      ))}
      {q.co_dinh?.length > 0 && (
        <span className="chip">Cố định · {q.co_dinh.join(", ")}</span>
      )}
      {q.dap_an_dung && <p>Đáp án {q.dap_an_dung}</p>}
      <p>{q.giai_thich}</p>
      {q.diem != null && (
        <>
          <strong>{q.diem} điểm</strong>
          <Info value={q.huong_dan_cham} />
        </>
      )}
      {q.source_refs?.length > 0 && (
        <details>
          <summary>Nguồn</summary>
          <Info value={q.source_refs} />
        </details>
      )}
      {q.critic && (
        <details>
          <summary>Thẩm định</summary>
          <Info value={q.critic} />
        </details>
      )}
      {children}
    </section>
  );
}
export default function Author() {
  const { base, write, state } = useApp(),
    path = base + "/questions",
    q = useRead(path),
    p = useRead(path + "/progress"),
    [upload, set] = useState(false),
    [mode, change] = useState("auto"),
    m = useSend();
  return (
    <>
      <section>
        <h2>Tiến độ ngân hàng</h2>
        <Load q={p}>
          {(x) =>
            !x.rows?.length ? (
              "Chưa có dữ liệu ma trận."
            ) : (
              <>
                <div className="completion">
                  <strong>
                    {x.total_actual} / {x.total_planned} câu
                  </strong>
                  <span>{x.total_actual_approved} đã duyệt</span>
                  <progress
                    max="100"
                    value={x.completion_rate}
                    aria-label="Tiến độ ngân hàng"
                  />
                  <b>{x.completion_rate}%</b>
                </div>
                <details>
                  <summary>Tiến độ từng ô</summary>
                  <small>
                    Mỗi ô hiển thị số câu đã sinh trên kế hoạch và số câu đã
                    duyệt.
                  </small>
                  <table>
                    <thead>
                      <tr>
                        <th>Module</th>
                        {S.BloomLevel.enum.map((b: string) => (
                          <th key={b}>{label(b)}</th>
                        ))}
                        <th>Tổng</th>
                      </tr>
                    </thead>
                    <tbody>
                      {x.rows.map((r: Row) => (
                        <tr key={r.module_id}>
                          <th>{r.module_id}</th>
                          {S.BloomLevel.enum.map((b: string) => (
                            <td key={b}>
                              {r.actual[b] ?? 0} / {r.planned[b] ?? 0}
                              <small className="block">
                                {r.approved[b] ?? 0} đã duyệt
                              </small>
                            </td>
                          ))}
                          <td>
                            {r.total_actual} / {r.total_planned}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </details>
              </>
            )
          }
        </Load>
      </section>
      {write && (
        <section className="generate">
          <h2>Thiết lập sinh câu hỏi</h2>
          <label>
            Nguồn
            <select onChange={(e) => change(e.target.value)}>
              <option value="auto">Tự động</option>
              <option value="materials_only">Chỉ tài liệu đã tải</option>
            </select>
          </label>
          <Editor
            type="GenerateCellRequest"
            options={{
              module_id: state.syllabus?.modules?.map((x: Row) => x.id),
              bloom_level: S.BloomLevel.enum,
              question_type: S.QuestionType.enum,
            }}
            fixed={{ source_mode: mode }}
            omit={["source_mode"]}
            path={path + "/generate-cell"}
            method="POST"
            submit="Sinh theo ô"
          />
          <p>
            Hệ thống lưu nháp và chạy thẩm định. Các bản nháp hiện có được giữ
            lại.
          </p>
          <button
            disabled={m.isPending}
            onClick={() =>
              m.mutate({
                path: path + "/generate-bank",
                data: {
                  source_mode: mode,
                  run_critic: true,
                  archive_existing_drafts: false,
                },
              })
            }
          >
            Sinh toàn ngân hàng
          </button>
          <button onClick={() => set(true)}>Nhập ngân hàng</button>
          <button
            onClick={() => m.mutate({ path: path + "/recalibrate-matrices" })}
          >
            Hiệu chỉnh ma trận theo ngân hàng
          </button>
          {upload && (
            <Upload
              path={path + "/upload"}
              flag="replace_existing"
              close={() => set(false)}
            />
          )}
          {m.data && <Info value={m.data} />}
        </section>
      )}
      <Load q={q}>
        {(rows) =>
          rows.length
            ? rows.map((x: Row) => <Question key={x.id} q={x} />)
            : "Chưa có câu hỏi"
        }
      </Load>
    </>
  );
}
