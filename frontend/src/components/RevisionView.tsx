import { useState } from "react";
import { Link } from "react-router-dom";
import {
  Archive,
  Download,
  Eye,
  GitCompare,
  History,
  RotateCcw,
  Save,
  ShieldCheck,
} from "lucide-react";
import { api } from "../api/client";
import { Load, Modal, useApp, useRead, useSend, type Row } from "../ui";
import { RevisionReportSection } from "./Council";
import RevisionQuestionsSection from "./RevisionQuestionsSection";

function formatVal(val: unknown): string {
  if (val === null || val === undefined) return "—";
  if (typeof val === "boolean") return val ? "Có" : "Không";
  if (typeof val === "string") return val.length > 220 ? val.slice(0, 220) + "…" : val || "(trống)";
  try {
    const s = JSON.stringify(val);
    return s.length > 220 ? s.slice(0, 220) + "…" : s;
  } catch {
    return String(val);
  }
}

function formatTime(raw?: string): string {
  if (!raw) return "—";
  const d = new Date(raw.endsWith("Z") || raw.includes("+") ? raw : raw + "Z");
  if (Number.isNaN(d.getTime())) return raw;
  return d.toLocaleString("vi-VN");
}

function downloadJson(filename: string, obj: unknown) {
  const blob = new Blob([JSON.stringify(obj, null, 2)], {
    type: "application/json;charset=utf-8",
  });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function DiffSummary({ diff }: { diff: Row | null | undefined }) {
  if (!diff) {
    return <small>Chưa có bản dữ liệu trước chỉnh sửa để đối chiếu.</small>;
  }
  const s = diff.stats || {};
  const modified: Row[] = diff.questions_modified || [];
  const added: Row[] = diff.questions_added || [];
  const archived: Row[] = diff.questions_removed_or_archived || [];
  const matChanges: Row[] = diff.matrix_changes || [];
  const cfgChanges: Row[] = diff.exam_config_changes || [];
  const bm04Diff = diff.bm04_diff || {};

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap gap-2">
        <span className="chip">Câu đã sửa: {s.modified_count ?? 0}</span>
        <span className="chip">Câu thêm mới: {s.added_count ?? 0}</span>
        <span className="chip">Câu lưu trữ/gỡ: {s.archived_count ?? 0}</span>
        <span className="chip">Ô ma trận đổi: {s.matrix_change_count ?? 0}</span>
        <span className="chip">
          Chính sách thi đổi: {s.exam_config_change_count ?? 0}
        </span>
        <span className="chip">
          BM-04: {bm04Diff.after_resolved ?? 0}/{bm04Diff.after_total ?? 0} mục đã giải trình
        </span>
      </div>

      {!diff.has_changes && (
        <p className="text-sm text-slate-600 m-0">
          Hiện tại chưa có thay đổi nào so với bản dữ liệu trước chỉnh sửa.
        </p>
      )}

      {modified.length > 0 && (
        <div className="overflow-auto">
          <h3 className="text-sm font-semibold mb-1">
            Chi tiết câu hỏi đã chỉnh sửa ({modified.length})
          </h3>
          <table className="diffTable">
            <thead>
              <tr>
                <th>Mã câu</th>
                <th>Trường thay đổi</th>
                <th>Trước chỉnh sửa</th>
                <th>Sau chỉnh sửa</th>
              </tr>
            </thead>
            <tbody>
              {modified.flatMap((q: Row) =>
                (q.changes || []).map((ch: Row, idx: number) => (
                  <tr key={q.ma + "-" + ch.field + "-" + idx}>
                    <td className="font-mono text-xs">{q.ma}</td>
                    <td>{ch.label || ch.field}</td>
                    <td className="diffBefore">{formatVal(ch.before)}</td>
                    <td className="diffAfter">{formatVal(ch.after)}</td>
                  </tr>
                )),
              )}
            </tbody>
          </table>
        </div>
      )}

      {matChanges.length > 0 && (
        <div className="overflow-auto">
          <h3 className="text-sm font-semibold mb-1">
            Thay đổi ma trận ({matChanges.length})
          </h3>
          <table className="diffTable">
            <thead>
              <tr>
                <th>Loại ma trận</th>
                <th>Vị trí</th>
                <th>Trước chỉnh sửa</th>
                <th>Sau chỉnh sửa</th>
              </tr>
            </thead>
            <tbody>
              {matChanges.map((mc: Row, idx: number) => (
                <tr key={mc.matrix_type + "-" + mc.target + "-" + idx}>
                  <td>
                    {mc.matrix_type === "exam_matrix"
                      ? "Ma trận đề thi"
                      : "Ma trận ngân hàng"}
                  </td>
                  <td>{mc.target}</td>
                  <td className="diffBefore">{formatVal(mc.before)}</td>
                  <td className="diffAfter">{formatVal(mc.after)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {cfgChanges.length > 0 && (
        <div className="overflow-auto">
          <h3 className="text-sm font-semibold mb-1">
            Thay đổi chính sách thi ({cfgChanges.length})
          </h3>
          <table className="diffTable">
            <thead>
              <tr>
                <th>Mục</th>
                <th>Trước chỉnh sửa</th>
                <th>Sau chỉnh sửa</th>
              </tr>
            </thead>
            <tbody>
              {cfgChanges.map((cc: Row, idx: number) => (
                <tr key={cc.field + "-" + idx}>
                  <td>{cc.label || cc.field}</td>
                  <td className="diffBefore">{formatVal(cc.before)}</td>
                  <td className="diffAfter">{formatVal(cc.after)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {added.length > 0 && (
        <div>
          <h3 className="text-sm font-semibold mb-1">
            Câu hỏi thêm mới ({added.length})
          </h3>
          <ul className="list-disc pl-5 text-sm">
            {added.map((q: Row) => (
              <li key={q.ma}>
                <strong className="font-mono">{q.ma}</strong> ({q.module_id} ·{" "}
                {q.bloom}): {formatVal(q.noi_dung)}
              </li>
            ))}
          </ul>
        </div>
      )}

      {archived.length > 0 && (
        <div>
          <h3 className="text-sm font-semibold mb-1">
            Câu hỏi đã lưu trữ / gỡ bỏ ({archived.length})
          </h3>
          <ul className="list-disc pl-5 text-sm">
            {archived.map((q: Row) => (
              <li key={q.ma}>
                <strong className="font-mono">{q.ma}</strong>:{" "}
                {q.reason === "archived" ? "Đã lưu trữ" : "Đã gỡ"} ·{" "}
                {formatVal(q.noi_dung)}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

export default function RevisionView() {
  const { base, admin, write, review, roles, toast } = useApp();
  const chair = admin || (review && roles.includes("chu_tich"));
  const snapPath = base + "/acceptance/snapshots";
  const reportPath = base + "/acceptance/revision-report";

  const snapQuery = useRead(snapPath);
  const reportQuery = useRead(reportPath);
  const m = useSend();

  const [label, setLabel] = useState("");
  const [summary, setSummary] = useState("");
  const [detailSnap, setDetailSnap] = useState<Row | null>(null);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [restoreTarget, setRestoreTarget] = useState<Row | null>(null);

  const reportAction = (name: string, suffix: string) => (
    <button
      disabled={m.isPending}
      onClick={() => m.mutate({ path: reportPath + "/" + suffix })}
    >
      {name}
    </button>
  );

  async function openDetail(id: number) {
    setLoadingDetail(true);
    try {
      const full = await api(snapPath + "/" + id);
      setDetailSnap(full);
    } catch (e: any) {
      toast(e?.message || "Không tải được chi tiết bản lưu.");
    } finally {
      setLoadingDetail(false);
    }
  }

  async function downloadSnapshot(id: number, fallbackName: string) {
    try {
      const full = await api(snapPath + "/" + id);
      downloadJson(fallbackName, full);
      toast("Đã tải tệp JSON bản lưu");
    } catch (e: any) {
      toast(e?.message || "Không tải được tệp bản lưu.");
    }
  }

  return (
    <div className="space-y-5">
      <Load q={snapQuery}>
        {(ov: Row) => {
          const pre: Row | null = ov?.pre_revision || null;
          const checkpoints: Row[] = ov?.checkpoints || [];
          const liveDiff: Row | null = ov?.live_diff || null;
          const curr = ov?.current_counts || {};
          return (
            <>
              <section>
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <h2 className="mb-1 flex items-center gap-2">
                      <ShieldCheck size={18} />
                      Dữ liệu trước chỉnh sửa
                    </h2>
                    {pre ? (
                      <>
                        <p className="m-0 text-sm">
                          Đã chốt <strong>{pre.label}</strong> lúc{" "}
                          <strong>{formatTime(pre.created_at)}</strong> bởi{" "}
                          <strong>{pre.created_by}</strong>.
                        </p>
                        <div className="mt-2 flex flex-wrap gap-2">
                          <span className="chip">
                            Câu hỏi gốc: {pre.counts?.total_questions ?? 0}
                          </span>
                          <span className="chip">
                            Đã duyệt: {pre.counts?.approved_questions ?? 0}
                          </span>
                          <span className="chip">
                            Ma trận đề: {pre.counts?.matrix_exam_total ?? 0} câu
                          </span>
                          <span className="chip">
                            Ma trận NH: {pre.counts?.matrix_bank_total ?? 0} câu
                          </span>
                        </div>
                      </>
                    ) : (
                      <p className="m-0 text-sm text-slate-600">
                        Chưa chốt bản chụp trước chỉnh sửa. Hệ thống sẽ tự động
                        lưu bản gốc khi bạn khởi tạo/lưu BM-04, áp dụng đề xuất
                        sửa hoặc bấm nút chốt bên cạnh. (Hiện tại:{" "}
                        {curr.total_questions ?? 0} câu hỏi, ma trận đề{" "}
                        {curr.matrix_exam_total ?? 0} câu, ma trận NH{" "}
                        {curr.matrix_bank_total ?? 0} câu).
                      </p>
                    )}
                  </div>
                  <div className="flex flex-wrap gap-2">
                    {pre ? (
                      <>
                        <button
                          type="button"
                          disabled={loadingDetail}
                          onClick={() => openDetail(pre.id)}
                        >
                          <Eye size={15} />
                          Xem dữ liệu gốc
                        </button>
                        <button
                          type="button"
                          onClick={() =>
                            downloadSnapshot(
                              pre.id,
                              `truoc-chinh-sua-${pre.course_id}.json`,
                            )
                          }
                        >
                          <Download size={15} />
                          Tải bản trước chỉnh sửa (.json)
                        </button>
                        {write && (
                          <button
                            type="button"
                            onClick={() => setRestoreTarget(pre)}
                          >
                            <RotateCcw size={15} />
                            Khôi phục về trước chỉnh sửa
                          </button>
                        )}
                      </>
                    ) : (
                      write && (
                        <button
                          type="button"
                          className="primary"
                          disabled={m.isPending}
                          onClick={() =>
                            m.mutate({
                              path: snapPath + "/baseline",
                              method: "POST",
                              data: {
                                label: "Dữ liệu trước chỉnh sửa sau nghiệm thu",
                                summary:
                                  "Chụp nguyên trạng ngân hàng câu hỏi, ma trận và chính sách thi trước khi chỉnh sửa.",
                              },
                            })
                          }
                        >
                          <Archive size={15} />
                          Chốt bản dữ liệu trước chỉnh sửa
                        </button>
                      )
                    )}
                  </div>
                </div>
              </section>

              <RevisionQuestionsSection />

              <section>
                <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
                  <div>
                    <h2 className="mb-1 flex items-center gap-2">
                      <GitCompare size={18} />
                      Đối chiếu thay đổi &amp; Lưu đợt chỉnh sửa
                    </h2>
                    <small>
                      So sánh tự động dữ liệu trước chỉnh sửa với trạng thái
                      hiện tại (tính toán xác định trên máy chủ).
                    </small>
                  </div>
                  <div className="flex flex-wrap gap-2">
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
                            String((curr.approved_questions ?? 0) > 0),
                          method: "GET",
                          file: "DanhSachCauHoi_DapAn.docx",
                        })
                      }
                    >
                      <Download size={15} />
                      Xuất Danh sách câu hỏi và đáp án (.docx)
                    </button>
                    <Link className="btnLink" to={base + "/bank"}>
                      Mở Ngân hàng câu hỏi
                    </Link>
                    <Link className="btnLink" to={base + "/matrix"}>
                      Mở Ma trận
                    </Link>
                  </div>
                </div>

                <DiffSummary diff={liveDiff} />

                {write && (
                  <form
                    className="mt-4 pt-4 border-t border-slate-200 flex flex-wrap items-end gap-3"
                    onSubmit={(e) => {
                      e.preventDefault();
                      m.mutate(
                        {
                          path: snapPath + "/checkpoint",
                          method: "POST",
                          data: {
                            label: label.trim() || null,
                            summary: summary.trim(),
                          },
                        },
                        {
                          onSuccess: () => {
                            setLabel("");
                            setSummary("");
                          },
                        },
                      );
                    }}
                  >
                    <label className="my-0 min-w-[220px] flex-1">
                      Tên đợt chỉnh sửa
                      <input
                        value={label}
                        onChange={(e) => setLabel(e.target.value)}
                        placeholder="VD: Chỉnh sửa theo góp ý phản biện đợt 1"
                      />
                    </label>
                    <label className="my-0 min-w-[260px] flex-[2]">
                      Tóm tắt các chỉnh sửa
                      <input
                        value={summary}
                        onChange={(e) => setSummary(e.target.value)}
                        placeholder="Ghi chú ngắn nội dung đã sửa để dễ tra cứu về sau"
                      />
                    </label>
                    <button
                      type="submit"
                      className="primary"
                      disabled={m.isPending}
                    >
                      <Save size={15} />
                      {m.isPending ? "Đang lưu…" : "Lưu đợt chỉnh sửa"}
                    </button>
                  </form>
                )}
              </section>

              <section>
                <h2 className="mb-2 flex items-center gap-2">
                  <History size={18} />
                  Các đợt chỉnh sửa đã lưu ({checkpoints.length})
                </h2>
                {checkpoints.length === 0 ? (
                  <p className="m-0 text-sm text-slate-600">
                    Chưa có đợt chỉnh sửa nào được lưu. Sau khi chỉnh sửa câu
                    hỏi, ma trận hoặc giải trình BM-04, hãy bấm{" "}
                    <strong>Lưu đợt chỉnh sửa</strong> để lưu vết đầy đủ.
                  </p>
                ) : (
                  <div className="overflow-auto">
                    <table className="diffTable">
                      <thead>
                        <tr>
                          <th>Đợt</th>
                          <th>Tên / Ghi chú</th>
                          <th>Thay đổi so với gốc</th>
                          <th>Thời gian &amp; Người lưu</th>
                          <th>Thao tác</th>
                        </tr>
                      </thead>
                      <tbody>
                        {checkpoints.map((cp: Row) => {
                          const st = cp.diff_summary || {};
                          return (
                            <tr key={cp.id}>
                              <td className="font-semibold">
                                #{cp.revision_number}
                              </td>
                              <td>
                                <div>
                                  <strong>{cp.label}</strong>
                                </div>
                                {cp.summary && <small>{cp.summary}</small>}
                              </td>
                              <td>
                                <small>
                                  Sửa {st.modified_count ?? 0} câu · Thêm{" "}
                                  {st.added_count ?? 0} · Lưu trữ{" "}
                                  {st.archived_count ?? 0} · Ma trận{" "}
                                  {st.matrix_change_count ?? 0}
                                </small>
                              </td>
                              <td>
                                <div>{formatTime(cp.created_at)}</div>
                                <small>{cp.created_by}</small>
                              </td>
                              <td>
                                <div className="flex flex-wrap gap-1">
                                  <button
                                    type="button"
                                    disabled={loadingDetail}
                                    onClick={() => openDetail(cp.id)}
                                  >
                                    <Eye size={14} />
                                    Xem chi tiết
                                  </button>
                                  <button
                                    type="button"
                                    onClick={() =>
                                      downloadSnapshot(
                                        cp.id,
                                        `chinh-sua-dot-${cp.revision_number}-hp-${cp.course_id}.json`,
                                      )
                                    }
                                  >
                                    <Download size={14} />
                                    Tải JSON
                                  </button>
                                  {write && (
                                    <button
                                      type="button"
                                      onClick={() => setRestoreTarget(cp)}
                                    >
                                      <RotateCcw size={14} />
                                      Khôi phục
                                    </button>
                                  )}
                                </div>
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                )}
              </section>
            </>
          );
        }}
      </Load>

      <Load q={reportQuery}>
        {(reportData: Row | null) => (
          <RevisionReportSection
            data={reportData}
            path={reportPath}
            write={write}
            chair={chair}
            action={reportAction}
          />
        )}
      </Load>

      {detailSnap && (
        <Modal
          title={"Chi tiết bản lưu: " + detailSnap.label}
          close={() => setDetailSnap(null)}
        >
          <div className="space-y-3">
            <div className="flex flex-wrap gap-2">
              <span className="chip">
                Loại:{" "}
                {detailSnap.snapshot_type === "pre_revision"
                  ? "Trước chỉnh sửa"
                  : `Đợt chỉnh sửa #${detailSnap.revision_number}`}
              </span>
              <span className="chip">
                Thời gian: {formatTime(detailSnap.created_at)}
              </span>
              <span className="chip">Người lưu: {detailSnap.created_by}</span>
              <span className="chip">
                Tổng câu: {detailSnap.counts?.total_questions ?? 0}
              </span>
            </div>
            {detailSnap.summary && <p className="text-sm">{detailSnap.summary}</p>}
            {detailSnap.diff_from_baseline && (
              <DiffSummary diff={detailSnap.diff_from_baseline} />
            )}
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() =>
                  downloadJson(
                    `${detailSnap.snapshot_type}-${detailSnap.revision_number}.json`,
                    detailSnap,
                  )
                }
              >
                <Download size={15} />
                Tải đầy đủ JSON
              </button>
              <button type="button" onClick={() => setDetailSnap(null)}>
                Đóng
              </button>
            </div>
          </div>
        </Modal>
      )}

      {restoreTarget && (
        <Modal
          title="Xác nhận khôi phục bản lưu"
          close={() => setRestoreTarget(null)}
        >
          <p className="text-sm">
            Bạn sắp khôi phục ngân hàng câu hỏi, ma trận, chính sách thi và nội
            dung giải trình BM-04 (nếu chưa duyệt) về bản{" "}
            <strong>{restoreTarget.label}</strong> (lưu lúc{" "}
            {formatTime(restoreTarget.created_at)}).
          </p>
          <p className="text-sm text-slate-600">
            Hệ thống sẽ tự động lưu lại một bản sao lưu an toàn của trạng thái
            hiện tại trước khi khôi phục. Các câu hỏi phát sinh thêm sau bản lưu
            sẽ chuyển sang trạng thái lưu trữ (không xóa vật lý).
          </p>
          <div className="flex justify-end gap-2 mt-4">
            <button type="button" onClick={() => setRestoreTarget(null)}>
              Hủy
            </button>
            <button
              type="button"
              className="primary"
              disabled={m.isPending}
              onClick={() =>
                m.mutate(
                  {
                    path: snapPath + "/" + restoreTarget.id + "/restore",
                    method: "POST",
                  },
                  {
                    onSuccess: () => setRestoreTarget(null),
                  },
                )
              }
            >
              {m.isPending ? "Đang khôi phục…" : "Xác nhận khôi phục"}
            </button>
          </div>
        </Modal>
      )}
    </div>
  );
}
