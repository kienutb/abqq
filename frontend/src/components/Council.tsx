import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Sparkles } from "lucide-react";
import { Editor, Info, Load, useApp, useRead, useSend, type Row } from "../ui";

const tabs: Row = {
  council: "Thông tin hội đồng",
  reviews: "BM-02 · Nhận xét",
  minutes: "BM-03 · Biên bản",
  "revision-report": "BM-04 · Giải trình",
};

const statusBadgeMap: Record<string, { label: string; cls: string }> = {
  resolved: {
    label: "Đã giải trình",
    cls: "bg-emerald-50 text-emerald-800",
  },
  in_progress: {
    label: "Đang xử lý",
    cls: "bg-amber-50 text-amber-800",
  },
  open: {
    label: "Chưa xử lý",
    cls: "bg-slate-100 text-slate-700",
  },
};

function RevisionReportSection({
  data,
  path,
  write,
  chair,
  action,
}: {
  data: Row | null;
  path: string;
  write: boolean;
  chair: boolean;
  action: (name: string, suffix: string) => JSX.Element;
}) {
  const { base, openAssistant } = useApp();
  const m = useSend();
  const proposalsQuery = useRead(write ? base + "/proposals" : "");
  const [rows, setRows] = useState<Row[]>(data?.items || []);
  const [ngayKy, setNgayKy] = useState<string>(data?.ngay_ky || "");
  const [linkProposalMap, setLinkProposalMap] = useState<
    Record<number, string>
  >({});

  useEffect(() => {
    setRows(data?.items || []);
    setNgayKy(data?.ngay_ky || "");
  }, [data?.updated_at, data?.items?.length]);

  const approved = data?.trang_thai_duyet === "approved";
  const disabled = !write || approved;
  const resolvedCount = rows.filter((r) => r.status === "resolved").length;

  const proposals: Row[] = (proposalsQuery.data || []).filter((p: Row) =>
    ["applied", "pending"].includes(p.trang_thai),
  );

  function updateRow(idx: number, patch: Row) {
    setRows((prev) => prev.map((r, i) => (i === idx ? { ...r, ...patch } : r)));
  }

  return (
    <section>
      <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
        <div>
          <h2 className="mb-1">
            Báo cáo chỉnh sửa sau nghiệm thu (BM-NHCHT-04)
          </h2>
          <small>
            Tiến độ giải trình:{" "}
            <strong>
              {resolvedCount}/{rows.length}
            </strong>{" "}
            mục · Đồng bộ góp ý mới vẫn giữ nguyên giải trình bạn đã nhập.
          </small>
        </div>
        {write &&
          !approved &&
          action("Khởi tạo từ góp ý BM-02 và BM-03", "init-from-reviews")}
      </div>

      <form
        onSubmit={(e) => {
          e.preventDefault();
          m.mutate({
            path,
            method: "PUT",
            data: {
              items: rows.map((r, i) => ({
                tt: Number(r.tt) || i + 1,
                y_kien_hoi_dong: String(r.y_kien_hoi_dong || ""),
                y_kien_giai_trinh: String(r.y_kien_giai_trinh || ""),
                ghi_chu: String(r.ghi_chu || ""),
                related_question_mas: Array.isArray(r.related_question_mas)
                  ? r.related_question_mas
                  : [],
                linked_proposal_ids: Array.isArray(r.linked_proposal_ids)
                  ? r.linked_proposal_ids
                  : [],
                status: r.status || "open",
              })),
              ngay_ky: ngayKy || null,
            },
          });
        }}
      >
        <fieldset disabled={disabled || m.isPending}>
          <div className="overflow-auto">
            <table className="reportTable">
              <thead>
                <tr>
                  <th>TT</th>
                  <th>Ý kiến hội đồng &amp; Câu liên quan</th>
                  <th>Giải trình &amp; Chỉnh sửa</th>
                  <th>Ghi chú &amp; Đề xuất AI</th>
                  <th>Hỗ trợ sửa</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r, i) => {
                  const st =
                    statusBadgeMap[r.status] ||
                    (String(r.y_kien_giai_trinh || "").trim()
                      ? statusBadgeMap.resolved
                      : statusBadgeMap.open);
                  const related: string[] = Array.isArray(
                    r.related_question_mas,
                  )
                    ? r.related_question_mas
                    : [];
                  const linkedProps: string[] = Array.isArray(
                    r.linked_proposal_ids,
                  )
                    ? r.linked_proposal_ids
                    : [];
                  const ttNum = Number(r.tt) || i + 1;
                  return (
                    <tr key={i}>
                      <td data-title="Thứ tự" className="align-top">
                        <input
                          className="w-16"
                          type="number"
                          required
                          min={1}
                          aria-label="Thứ tự"
                          value={r.tt ?? i + 1}
                          onChange={(e) =>
                            updateRow(i, { tt: Number(e.target.value) })
                          }
                        />
                        <span
                          className={
                            "mt-1 inline-block rounded-lg px-2 py-1 text-xs font-medium " +
                            st.cls
                          }
                        >
                          {st.label}
                        </span>
                      </td>
                      <td
                        data-title="Ý kiến hội đồng"
                        className="align-top min-w-[220px]"
                      >
                        <textarea
                          className="w-full"
                          required
                          aria-label="Ý kiến hội đồng"
                          value={r.y_kien_hoi_dong ?? ""}
                          onChange={(e) =>
                            updateRow(i, { y_kien_hoi_dong: e.target.value })
                          }
                        />
                        {related.length > 0 && (
                          <div className="mt-1 flex flex-wrap gap-1">
                            {related.map((ma) => (
                              <Link
                                key={ma}
                                to={
                                  base + "/bank?query=" + encodeURIComponent(ma)
                                }
                                className="rounded-lg bg-indigo-50 px-2 py-1 text-xs text-indigo-700"
                              >
                                Câu {ma}
                              </Link>
                            ))}
                          </div>
                        )}
                      </td>
                      <td
                        data-title="Giải trình và chỉnh sửa"
                        className="align-top min-w-[220px]"
                      >
                        <textarea
                          className="w-full"
                          aria-label="Ý kiến giải trình"
                          value={r.y_kien_giai_trinh ?? ""}
                          onChange={(e) =>
                            updateRow(i, { y_kien_giai_trinh: e.target.value })
                          }
                        />
                      </td>
                      <td
                        data-title="Ghi chú và đề xuất AI"
                        className="align-top min-w-[160px]"
                      >
                        <textarea
                          className="w-full"
                          aria-label="Ghi chú"
                          value={r.ghi_chu ?? ""}
                          onChange={(e) =>
                            updateRow(i, { ghi_chu: e.target.value })
                          }
                        />
                        {linkedProps.length > 0 && (
                          <div className="mt-1 flex flex-wrap gap-1">
                            {linkedProps.map((pid) => (
                              <span key={pid} className="chip">
                                {pid}
                              </span>
                            ))}
                          </div>
                        )}
                      </td>
                      <td data-title="Hỗ trợ sửa" className="align-top">
                        {!disabled && (
                          <div className="flex flex-col gap-1">
                            <button
                              type="button"
                              onClick={() =>
                                openAssistant?.({
                                  text:
                                    "Chỉnh sửa theo góp ý Hội đồng (BM-04 mục #" +
                                    ttNum +
                                    "): " +
                                    String(r.y_kien_hoi_dong || ""),
                                  mode: related.length ? "bank" : "auto",
                                  questionMas: related,
                                  revisionItemTt: ttNum,
                                  revisionLabel: r.y_kien_hoi_dong,
                                })
                              }
                            >
                              <Sparkles size={14} />
                              Nhờ AI đề xuất sửa
                            </button>
                            {proposals.length > 0 && data && (
                              <div className="flex flex-wrap items-center gap-1">
                                <select
                                  aria-label={"Chọn Proposal cho mục " + ttNum}
                                  className="max-w-[150px] text-xs"
                                  value={linkProposalMap[ttNum] || ""}
                                  onChange={(e) =>
                                    setLinkProposalMap((prev) => ({
                                      ...prev,
                                      [ttNum]: e.target.value,
                                    }))
                                  }
                                >
                                  <option value="">Gắn Proposal…</option>
                                  {proposals.map((p: Row) => (
                                    <option key={p.id} value={p.id}>
                                      {p.id} · {p.lenh_goc?.slice(0, 28)}
                                    </option>
                                  ))}
                                </select>
                                {linkProposalMap[ttNum] && (
                                  <button
                                    type="button"
                                    onClick={() =>
                                      m.mutate(
                                        {
                                          path: path + "/link-proposal",
                                          data: {
                                            item_tt: ttNum,
                                            proposal_id: linkProposalMap[ttNum],
                                            auto_fill_explanation: true,
                                          },
                                        },
                                        {
                                          onSuccess: () =>
                                            setLinkProposalMap((prev) => ({
                                              ...prev,
                                              [ttNum]: "",
                                            })),
                                        },
                                      )
                                    }
                                  >
                                    Gắn
                                  </button>
                                )}
                              </div>
                            )}
                            <button
                              type="button"
                              onClick={() =>
                                setRows((prev) =>
                                  prev.filter((_, j) => j !== i),
                                )
                              }
                            >
                              Bỏ dòng
                            </button>
                          </div>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          {!disabled && (
            <div className="mt-3 flex flex-wrap items-end gap-3">
              <button
                type="button"
                onClick={() =>
                  setRows((prev) => [
                    ...prev,
                    {
                      tt:
                        Math.max(0, ...prev.map((r) => Number(r.tt) || 0)) + 1,
                      y_kien_hoi_dong: "",
                      y_kien_giai_trinh: "",
                      ghi_chu: "",
                      related_question_mas: [],
                      linked_proposal_ids: [],
                      status: "open",
                    },
                  ])
                }
              >
                Thêm dòng giải trình
              </button>
              <label className="my-0">
                Ngày ký
                <input
                  value={ngayKy}
                  onChange={(e) => setNgayKy(e.target.value)}
                  placeholder="2026-12-27"
                />
              </label>
              <button type="submit" className="primary">
                {m.isPending ? "Đang lưu…" : "Lưu"}
              </button>
            </div>
          )}
          {m.error && <p role="alert">{m.error.message}</p>}
        </fieldset>
      </form>

      {chair && data && !approved && action("Duyệt báo cáo đã lưu", "approve")}
      {approved && <span className="chip">Đã duyệt</span>}
    </section>
  );
}

export default function Council() {
  const { base, user, admin, write, review, roles } = useApp(),
    [params, set] = useSearchParams(),
    tab = Object.keys(tabs).find((k) => k === params.get("tab")) || "council",
    path = base + (tab === "council" ? "/" : "/acceptance/") + tab,
    q = useRead(path),
    m = useSend(),
    chair = admin || (review && roles.includes("chu_tich")),
    secretary = chair || (review && roles.includes("thu_ky"));
  const action = (name: string, suffix: string) => (
    <button
      disabled={m.isPending}
      onClick={() => m.mutate({ path: path + "/" + suffix })}
    >
      {name}
    </button>
  );
  return (
    <>
      <section className="tabs">
        {Object.keys(tabs).map((k) => (
          <button
            key={k}
            aria-pressed={k === tab}
            className={k === tab ? "active" : ""}
            onClick={() => set({ tab: k })}
          >
            {tabs[k]}
          </button>
        ))}
      </section>
      <Load q={q} key={tab}>
        {(data) => {
          if (tab === "council")
            return (
              <Editor
                type="CouncilInfo"
                initial={data || {}}
                disabled={!write}
                path={path}
              />
            );
          if (tab === "reviews")
            return (
              <>
                {review && (
                  <details>
                    <summary>Tạo phiếu nhận xét</summary>
                    <Editor
                      type="CouncilReviewCreateRequest"
                      path={path}
                      method="POST"
                      submit="Lưu nháp"
                    />
                  </details>
                )}
                {!data.length && "Chưa có phiếu nhận xét"}
                {data.map((x: Row) => {
                  const can =
                    x.trang_thai === "draft" &&
                    (admin || (review && x.reviewer_user_id === user.id));
                  return (
                    <section key={x.id}>
                      <h2>
                        {x.reviewer_name} · Tổng điểm {x.tong_diem}
                      </h2>
                      <span className="chip">
                        {x.trang_thai === "submitted" ? "Đã nộp" : "Nháp"}
                      </span>
                      {can ? (
                        <>
                          <Editor
                            type="CouncilReviewCreateRequest"
                            path={path + "/" + x.id}
                            initial={x}
                          />
                          {action("Nộp bản đã lưu", x.id + "/submit")}
                        </>
                      ) : (
                        <Info value={x} />
                      )}
                    </section>
                  );
                })}
              </>
            );
          if (tab === "minutes") {
            const edit = secretary && data?.trang_thai !== "finalized";
            return (
              <section>
                <h2>Tổng điểm trung bình · {data?.tong_diem_tb ?? "—"}</h2>
                <p>Số phiếu đã dùng · {data?.source_review_count ?? "—"}</p>
                {edit &&
                  action("Tính trung bình từ phiếu đã nộp", "compute-averages")}
                <Editor
                  key={data?.updated_at || "new"}
                  path={path}
                  type="CouncilMinutesUpdateRequest"
                  initial={data || {}}
                  disabled={!edit}
                />
                {chair &&
                  edit &&
                  data &&
                  action("Chốt biên bản đã lưu", "finalize")}
                {!edit && data?.trang_thai === "finalized" && "Đã chốt"}
              </section>
            );
          }
          return (
            <RevisionReportSection
              data={data}
              path={path}
              write={write}
              chair={chair}
              action={action}
            />
          );
        }}
      </Load>
    </>
  );
}
