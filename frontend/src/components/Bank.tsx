import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Download } from "lucide-react";
import {
  Editor,
  Info,
  Load,
  Modal,
  S,
  label,
  useApp,
  useRead,
  useSend,
  type Row,
} from "../ui";
import { Question } from "./QuestionAuthoringView";
function Actual({ v }: { v: Row }) {
  const levels: string[] = S.BloomLevel.enum;
  return (
    <table>
      <thead>
        <tr>
          <th>Mục 6 thực tế</th>
          {levels.map((x) => (
            <th key={x}>{label(x)}</th>
          ))}
          <th>Tổng</th>
          <th>Tỷ lệ</th>
        </tr>
      </thead>
      <tbody>
        {[
          ...v.rows,
          {
            ten_module: "Tổng cộng",
            bloom: v.col_totals,
            tong: v.col_totals.tong,
            ti_le: v.total_percent,
          },
        ].map((r) => (
          <tr key={r.module_id || "total"}>
            <th>{r.ten_module}</th>
            {levels.map((x) => (
              <td key={x}>{r.bloom[x]}</td>
            ))}
            <td>{r.tong}</td>
            <td>{r.ti_le?.toFixed(1)}%</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
const titles: Row = {
  approve: "Duyệt",
  reject: "Từ chối",
  archive: "Lưu trữ",
  restore: "Khôi phục",
  lock: "Khóa",
  unlock: "Mở khóa",
  "reassign-module": "Chuyển module",
  edit: "Sửa câu hỏi",
  manual: "Sửa và thẩm định lại",
};
function Actions({ q, critic }: { q: Row; critic: boolean }) {
  const { base, write, admin, review, roles, state } = useApp(),
    [act, set] = useState(""),
    m = useSend(),
    close = () => set(""),
    code = encodeURIComponent(q.ma),
    path =
      act === "manual"
        ? base + "/critic/questions/" + code + "/manual-edit"
        : base + "/bank/questions/" + code + (act === "edit" ? "" : "/" + act);
  const actions = q.is_locked
    ? !critic && (admin || (review && roles.includes("chu_tich")))
      ? ["unlock"]
      : []
    : q.status === "archived"
      ? write && !critic
        ? ["restore"]
        : []
      : critic
        ? write
          ? ["manual"]
          : []
        : [
            ...(write ? ["edit", "archive", "reassign-module"] : []),
            "approve",
            ...(review ? ["reject"] : []),
            ...(review || roles.includes("chu_tri") ? ["lock"] : []),
          ];
  const type: Row = {
    edit: "UpdateQuestionRequest",
    manual: "ManualEditRequest",
    reject: "RejectQuestionRequest",
    unlock: "UnlockQuestionRequest",
    "reassign-module": "ReassignModuleRequest",
  };
  return (
    <>
      {actions.map((x) => (
        <button key={x} onClick={() => set(x)}>
          {titles[x]}
        </button>
      ))}
      {act && (
        <Modal close={close} title={titles[act] + " · " + q.ma}>
          {type[act] ? (
            <Editor
              type={type[act]}
              initial={q}
              path={path}
              method={act === "edit" ? "PUT" : "POST"}
              options={{
                new_module_id: state.syllabus?.modules?.map((x: Row) => x.id),
                new_clo_ids: state.syllabus?.clos?.map((x: Row) => x.id),
                bloom: S.BloomLevel.enum,
              }}
              omit={[
                "status",
                ...(q.loai === "trac_nghiem"
                  ? ["huong_dan_cham", "diem"]
                  : ["phuong_an", "dap_an_dung", "co_dinh"]),
              ]}
              done={close}
            />
          ) : (
            <>
              <button
                disabled={m.isPending}
                onClick={() => m.mutate({ path }, { onSuccess: close })}
              >
                Xác nhận
              </button>
              {m.error?.message}
            </>
          )}
        </Modal>
      )}
    </>
  );
}
export default function Bank() {
  const { base, write, selected, select, state, page } = useApp(),
    critic = page === "critic",
    audit = page === "audit",
    [p, set] = useSearchParams(),
    m = useSend(),
    [dup, show] = useState(false),
    duplicates = useRead(dup ? base + "/questions/duplicates" : ""),
    q = useRead(base + (audit ? "/audit-logs?" : "/bank/questions?") + p),
    summary = useRead(
      audit ? "" : base + (critic ? "/critic/summary" : "/bank/actual-matrix"),
    );
  const filters: Row = audit
    ? {}
    : {
        module_id: state.syllabus?.modules?.map((x: Row) => x.id) || [],
        bloom: S.BloomLevel.enum,
        status: S.QuestionStatus.enum,
        loai: S.QuestionType.enum,
        is_locked: ["true", "false"],
        page_size: ["10", "20", "50", "100"],
      };
  const go = (n: number) => {
      p.set("page", String(n));
      set(p);
    },
    key = audit ? "entity_type" : "query";
  return (
    <>
      {!audit && (
        <section>
          <Load q={summary}>
            {(v) => (critic ? <Info value={v} /> : <Actual v={v} />)}
          </Load>
        </section>
      )}
      <section>
        <form
          className="filters"
          key={p.toString()}
          onSubmit={(e) => {
            e.preventDefault();
            const params = new URLSearchParams();
            new FormData(e.currentTarget).forEach((v, k) => {
              if (v) params.set(k, String(v));
            });
            params.set("page", "1");
            set(params);
          }}
        >
          <input
            placeholder={audit ? "Loại đối tượng" : "Tìm câu hỏi"}
            name={key}
            defaultValue={p.get(key) || ""}
          />
          {Object.entries(filters).map(([k, list]) => (
            <select
              key={k}
              name={k}
              aria-label={label(k)}
              defaultValue={p.get(k) || ""}
            >
              <option value="">{label(k)}</option>
              {list.map((x: string) => (
                <option value={x} key={x}>
                  {label(x)}
                </option>
              ))}
            </select>
          ))}
          <button className="primary">Lọc</button>
        </form>
        {!audit && (
          <>
            {write &&
              (critic ? (
                <button
                  disabled={m.isPending}
                  onClick={() =>
                    m.mutate({
                      path: base + "/critic/run",
                      data: selected.length ? selected : null,
                    })
                  }
                >
                  Thẩm định lại {selected.length || "các câu cần kiểm tra"}
                </button>
              ) : (
                <button
                  disabled={m.isPending}
                  onClick={() => m.mutate({ path: base + "/bank/replenish" })}
                >
                  Sinh bù
                </button>
              ))}
            <button onClick={() => show(!dup)}>Kiểm tra trùng lặp</button>
            {!critic && (
              <>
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
                <button
                  type="button"
                  disabled={m.isPending}
                  onClick={() =>
                    m.mutate({
                      path:
                        base +
                        "/export/questions?only_approved=" +
                        String((summary.data?.col_totals?.tong ?? 0) > 0),
                      method: "GET",
                      file: "DanhSachCauHoi_DapAn.docx",
                    })
                  }
                >
                  <Download size={15} />
                  Xuất Danh sách câu hỏi và đáp án (.docx)
                </button>
              </>
            )}
            {selected.length > 0 && (
              <button onClick={() => select([])}>
                Bỏ chọn {selected.length} câu
              </button>
            )}
            {dup && (
              <Load q={duplicates}>{(v) => <Info value={v.pairs} />}</Load>
            )}
            {m.data && <Info value={m.data} />}
          </>
        )}
      </section>
      <Load q={q}>
        {(data) => (
          <>
            {!data.items.length && (
              <section className="empty">
                <h2>Không có kết quả</h2>
                {p.size > 0 ? (
                  <button onClick={() => set({})}>Xóa bộ lọc</button>
                ) : audit ? (
                  "Nhật ký sẽ xuất hiện khi học phần có hoạt động."
                ) : (
                  "Chưa có câu hỏi trong học phần này."
                )}
              </section>
            )}
            {data.items.map((x: Row) =>
              audit ? (
                <section key={x.id}>
                  <details>
                    <summary>
                      {x.created_at} · {x.entity_type} · {x.action}
                    </summary>
                    <Info value={x} />
                  </details>
                </section>
              ) : (
                <Question key={x.ma} q={x}>
                  <label className="inline-flex flex-row">
                    <input
                      type="checkbox"
                      checked={selected.includes(x.ma)}
                      onChange={(e) =>
                        select(
                          e.target.checked
                            ? [...selected, x.ma]
                            : selected.filter((s: string) => s !== x.ma),
                        )
                      }
                    />
                    Chọn {x.ma}
                  </label>
                  <Actions q={x} critic={critic} />
                </Question>
              ),
            )}
            {(data.total > data.page_size || data.page > 1) && (
              <div className="pager">
                <button
                  disabled={data.page <= 1}
                  onClick={() => go(data.page - 1)}
                >
                  Trước
                </button>
                Trang {data.page} · {data.total} mục
                <button
                  disabled={data.page * data.page_size >= data.total}
                  onClick={() => go(data.page + 1)}
                >
                  Sau
                </button>
              </div>
            )}
          </>
        )}
      </Load>
    </>
  );
}
