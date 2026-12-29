import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Sparkles, UploadCloud } from "lucide-react";
import { Editor, Info, Load, useApp, useRead, useSend, type Row } from "../ui";
import { FormAiAssistModal, FormImportModal } from "./FormImportControls";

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

export function RevisionReportSection({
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
  const [importOpen, setImportOpen] = useState(false);
  const [aiOpen, setAiOpen] = useState(false);
  const [draftMeta, setDraftMeta] = useState<{
    source: string;
    notes: string[];
  } | null>(null);

  useEffect(() => {
    setRows(data?.items || []);
    setNgayKy(data?.ngay_ky || "");
    setDraftMeta(null);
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
        {write && !approved && (
          <div className="flex flex-wrap gap-2">
            {action("Khởi tạo từ góp ý BM-02 và BM-03", "init-from-reviews")}
            <button type="button" onClick={() => setImportOpen(true)}>
              <UploadCloud size={15} />
              Tải tệp BM-04 có sẵn
            </button>
            <button type="button" onClick={() => setAiOpen(true)}>
              <Sparkles size={15} />
              AI hỗ trợ giải trình
            </button>
          </div>
        )}
      </div>

      {draftMeta && (
        <div className="draftBanner" role="status">
          <div>
            <strong>{draftMeta.source} (chưa lưu)</strong>
            {draftMeta.notes.length > 0 && (
              <ul className="mt-1 list-disc pl-5 text-sm">
                {draftMeta.notes.map((n, i) => (
                  <li key={i}>{n}</li>
                ))}
              </ul>
            )}
          </div>
          <button
            type="button"
            onClick={() => {
              setRows(data?.items || []);
              setNgayKy(data?.ngay_ky || "");
              setDraftMeta(null);
            }}
          >
            Khôi phục bản đã lưu
          </button>
        </div>
      )}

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

      {importOpen && (
        <FormImportModal
          title="Tải tệp BM-04 (.docx, .pdf)"
          path={path + "/parse-file"}
          close={() => setImportOpen(false)}
          onParsed={(res) => {
            setRows(res.data?.items || []);
            setNgayKy(res.data?.ngay_ky || "");
            setDraftMeta({
              source:
                "Bản nháp từ tệp " +
                res.filename +
                " (" +
                res.extraction_mode +
                ")",
              notes: res.warnings || [],
            });
          }}
        />
      )}
      {aiOpen && (
        <FormAiAssistModal
          formType="bm04"
          courseBase={base}
          currentData={{ items: rows, ngay_ky: ngayKy || null }}
          close={() => setAiOpen(false)}
          onSuggested={(res) => {
            if (Array.isArray(res.data?.items)) setRows(res.data.items);
            if (res.data?.ngay_ky) setNgayKy(res.data.ngay_ky);
            setDraftMeta({
              source: "Gợi ý chỉnh sửa từ AI",
              notes: res.notes || [],
            });
          }}
        />
      )}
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
    secretary = chair || (review && roles.includes("thu_ky")),
    canManageReviews = review || write,
    canEditMinutesBase = secretary || write,
    [importTarget, setImportTarget] = useState<{
      formType: "bm02" | "bm03";
      reviewId?: number | "new";
      multiple?: boolean;
      path: string;
      title: string;
    } | null>(null),
    [aiTarget, setAiTarget] = useState<{
      formType: "bm02" | "bm03";
      reviewId?: number | "new" | string;
      currentData: Row;
    } | null>(null),
    [pendingReviews, setPendingReviews] = useState<
      Array<{
        uid: string;
        ver: number;
        filename: string;
        data: Row;
        source: string;
        notes: string[];
      }>
    >([]),
    [pendingLive, setPendingLive] = useState<Record<string, Row>>({}),
    [savingAllPending, setSavingAllPending] = useState(false),
    [newReviewDraft, setNewReviewDraft] = useState<{
      ver: number;
      data: Row;
      source: string;
      notes: string[];
    } | null>(null),
    [newReviewOpen, setNewReviewOpen] = useState(false),
    [newReviewLive, setNewReviewLive] = useState<Row>({}),
    [reviewDrafts, setReviewDrafts] = useState<
      Record<number, { ver: number; data: Row; source: string; notes: string[] }>
    >({}),
    [reviewLive, setReviewLive] = useState<Record<number, Row>>({}),
    [minutesDraft, setMinutesDraft] = useState<{
      ver: number;
      data: Row;
      source: string;
      notes: string[];
    } | null>(null),
    [minutesLive, setMinutesLive] = useState<Row>({});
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
              <>
                <section className="mb-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <h2 className="mb-1">Nhập hồ sơ nghiệm thu có sẵn</h2>
                      <small>
                        Tải lên phiếu nhận xét BM-02 (1 hoặc nhiều bản) và biên
                        bản họp BM-03 để hệ thống trích xuất sẵn vào biểu mẫu,
                        kiểm tra rồi mới lưu.
                      </small>
                    </div>
                    <div className="flex flex-wrap gap-2">
                      {canManageReviews && (
                        <>
                          <button
                            type="button"
                            className="primary"
                            onClick={() => {
                              set({ tab: "reviews" });
                              setImportTarget({
                                formType: "bm02",
                                reviewId: "new",
                                multiple: true,
                                path: base + "/acceptance/reviews/parse-file",
                                title:
                                  "Tải tệp BM-02 (1 hoặc nhiều bản .docx, .pdf)",
                              });
                            }}
                          >
                            <UploadCloud size={15} />
                            Tải tệp BM-02 (1 hoặc nhiều bản)
                          </button>
                          <button
                            type="button"
                            onClick={() => {
                              set({ tab: "minutes" });
                              setImportTarget({
                                formType: "bm03",
                                path: base + "/acceptance/minutes/parse-file",
                                title: "Tải tệp BM-03 (.docx, .pdf)",
                              });
                            }}
                          >
                            <UploadCloud size={15} />
                            Tải tệp BM-03 có sẵn
                          </button>
                        </>
                      )}
                      <Link className="btnLink" to={base + "/revision"}>
                        Chuyển sang Bước Chỉnh sửa →
                      </Link>
                    </div>
                  </div>
                </section>
                <Editor
                  type="CouncilInfo"
                  initial={data || {}}
                  disabled={!write}
                  path={path}
                />
              </>
            );
          if (tab === "reviews")
            return (
              <>
                {canManageReviews && (
                  <div className="mb-3 flex flex-wrap gap-2">
                    <button
                      type="button"
                      className="primary"
                      onClick={() =>
                        setImportTarget({
                          formType: "bm02",
                          reviewId: "new",
                          multiple: true,
                          path: path + "/parse-file",
                          title: "Tải tệp BM-02 (1 hoặc nhiều bản .docx, .pdf)",
                        })
                      }
                    >
                      <UploadCloud size={15} />
                      Tải tệp BM-02 (1 hoặc nhiều bản)
                    </button>
                  </div>
                )}

                {pendingReviews.length > 0 && (
                  <section>
                    <div className="draftBanner" role="status">
                      <div>
                        <strong>
                          Đang chờ lưu {pendingReviews.length} phiếu nhận xét
                          BM-02 (chưa lưu vào CSDL)
                        </strong>
                        <p>
                          Kiểm tra và chỉnh sửa từng phiếu bên dưới rồi bấm{" "}
                          <strong>Lưu nháp</strong> từng phiếu hoặc{" "}
                          <strong>
                            Lưu tất cả {pendingReviews.length} phiếu nháp
                          </strong>
                          .
                        </p>
                      </div>
                      <div className="flex flex-wrap gap-2">
                        <button
                          type="button"
                          className="primary"
                          disabled={savingAllPending || m.isPending}
                          onClick={async () => {
                            setSavingAllPending(true);
                            try {
                              for (const item of pendingReviews) {
                                const payload =
                                  pendingLive[item.uid] || item.data || {};
                                await m.mutateAsync({
                                  path,
                                  method: "POST",
                                  data: payload,
                                });
                              }
                              setPendingReviews([]);
                              setPendingLive({});
                            } finally {
                              setSavingAllPending(false);
                            }
                          }}
                        >
                          {savingAllPending
                            ? "Đang lưu…"
                            : `Lưu tất cả ${pendingReviews.length} phiếu nháp`}
                        </button>
                        <button
                          type="button"
                          disabled={savingAllPending}
                          onClick={() => {
                            setPendingReviews([]);
                            setPendingLive({});
                          }}
                        >
                          Hủy tất cả
                        </button>
                      </div>
                    </div>
                    {pendingReviews.map((item, idx) => (
                      <section key={item.uid} className="mb-3">
                        <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
                          <div>
                            <h2 className="mb-0">
                              Bản nháp #{idx + 1} ·{" "}
                              {item.data?.reviewer_name || item.filename}
                            </h2>
                            <small>{item.source}</small>
                          </div>
                          <div className="flex flex-wrap gap-1">
                            <button
                              type="button"
                              onClick={() =>
                                setAiTarget({
                                  formType: "bm02",
                                  reviewId: item.uid,
                                  currentData:
                                    pendingLive[item.uid] || item.data,
                                })
                              }
                            >
                              <Sparkles size={15} />
                              AI hỗ trợ chỉnh sửa
                            </button>
                            <button
                              type="button"
                              onClick={() => {
                                setPendingReviews((prev) =>
                                  prev.filter((p) => p.uid !== item.uid),
                                );
                                setPendingLive((prev) => {
                                  const next = { ...prev };
                                  delete next[item.uid];
                                  return next;
                                });
                              }}
                            >
                              Bỏ phiếu này
                            </button>
                          </div>
                        </div>
                        <Editor
                          key={item.uid + "-" + item.ver}
                          type="CouncilReviewCreateRequest"
                          initial={item.data}
                          path={path}
                          method="POST"
                          submit="Lưu nháp"
                          onChange={(val) =>
                            setPendingLive((prev) => ({
                              ...prev,
                              [item.uid]: val,
                            }))
                          }
                          done={() => {
                            setPendingReviews((prev) =>
                              prev.filter((p) => p.uid !== item.uid),
                            );
                            setPendingLive((prev) => {
                              const next = { ...prev };
                              delete next[item.uid];
                              return next;
                            });
                          }}
                        />
                      </section>
                    ))}
                  </section>
                )}

                {canManageReviews && (
                  <details
                    open={newReviewOpen}
                    onToggle={(e) =>
                      setNewReviewOpen((e.currentTarget as HTMLDetailsElement).open)
                    }
                  >
                    <summary>Tạo phiếu nhận xét</summary>
                    <div className="mb-3 flex flex-wrap gap-2">
                      <button
                        type="button"
                        onClick={() =>
                          setImportTarget({
                            formType: "bm02",
                            reviewId: "new",
                            multiple: true,
                            path: path + "/parse-file",
                            title: "Tải tệp BM-02 (1 hoặc nhiều bản .docx, .pdf)",
                          })
                        }
                      >
                        <UploadCloud size={15} />
                        Tải tệp BM-02 có sẵn
                      </button>
                      <button
                        type="button"
                        onClick={() =>
                          setAiTarget({
                            formType: "bm02",
                            reviewId: "new",
                            currentData: newReviewLive,
                          })
                        }
                      >
                        <Sparkles size={15} />
                        AI hỗ trợ chỉnh sửa
                      </button>
                    </div>
                    {newReviewDraft && (
                      <div className="draftBanner" role="status">
                        <div>
                          <strong>{newReviewDraft.source} (chưa lưu)</strong>
                          {newReviewDraft.notes.length > 0 && (
                            <ul className="mt-1 list-disc pl-5 text-sm">
                              {newReviewDraft.notes.map((n, i) => (
                                <li key={i}>{n}</li>
                              ))}
                            </ul>
                          )}
                        </div>
                        <button
                          type="button"
                          onClick={() => {
                            setNewReviewDraft(null);
                            setNewReviewLive({});
                          }}
                        >
                          Xóa bản nhập
                        </button>
                      </div>
                    )}
                    <Editor
                      key={"new-" + (newReviewDraft?.ver ?? 0)}
                      type="CouncilReviewCreateRequest"
                      initial={newReviewDraft?.data || {}}
                      path={path}
                      method="POST"
                      submit="Lưu nháp"
                      onChange={setNewReviewLive}
                      done={() => {
                        setNewReviewDraft(null);
                        setNewReviewLive({});
                        setNewReviewOpen(false);
                      }}
                    />
                  </details>
                )}
                {!data.length && "Chưa có phiếu nhận xét"}
                {data.map((x: Row) => {
                  const can =
                    x.trang_thai === "draft" &&
                    (admin ||
                      (canManageReviews && x.reviewer_user_id === user.id));
                  const rd = reviewDrafts[x.id];
                  return (
                    <section key={x.id}>
                      <h2>
                        {x.reviewer_name} · Tổng điểm{" "}
                        {rd?.data?.tong_diem ?? x.tong_diem}
                      </h2>
                      <span className="chip">
                        {x.trang_thai === "submitted" ? "Đã nộp" : "Nháp"}
                      </span>
                      {can ? (
                        <>
                          <div className="my-2 flex flex-wrap gap-2">
                            <button
                              type="button"
                              onClick={() =>
                                setImportTarget({
                                  formType: "bm02",
                                  reviewId: x.id,
                                  path: path + "/parse-file",
                                  title: "Tải tệp BM-02 (.docx, .pdf)",
                                })
                              }
                            >
                              <UploadCloud size={15} />
                              Tải tệp BM-02
                            </button>
                            <button
                              type="button"
                              onClick={() =>
                                setAiTarget({
                                  formType: "bm02",
                                  reviewId: x.id,
                                  currentData: reviewLive[x.id] || rd?.data || x,
                                })
                              }
                            >
                              <Sparkles size={15} />
                              AI hỗ trợ chỉnh sửa
                            </button>
                          </div>
                          {rd && (
                            <div className="draftBanner" role="status">
                              <div>
                                <strong>{rd.source} (chưa lưu)</strong>
                                {rd.notes.length > 0 && (
                                  <ul className="mt-1 list-disc pl-5 text-sm">
                                    {rd.notes.map((n, i) => (
                                      <li key={i}>{n}</li>
                                    ))}
                                  </ul>
                                )}
                              </div>
                              <button
                                type="button"
                                onClick={() =>
                                  setReviewDrafts((prev) => {
                                    const next = { ...prev };
                                    delete next[x.id];
                                    return next;
                                  })
                                }
                              >
                                Khôi phục bản đã lưu
                              </button>
                            </div>
                          )}
                          <Editor
                            key={x.id + "-" + (rd?.ver ?? 0)}
                            type="CouncilReviewCreateRequest"
                            path={path + "/" + x.id}
                            initial={rd?.data || x}
                            onChange={(val) =>
                              setReviewLive((prev) => ({ ...prev, [x.id]: val }))
                            }
                            done={() =>
                              setReviewDrafts((prev) => {
                                const next = { ...prev };
                                delete next[x.id];
                                return next;
                              })
                            }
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
            const edit = canEditMinutesBase && data?.trang_thai !== "finalized";
            return (
              <section>
                <h2>
                  Tổng điểm trung bình ·{" "}
                  {minutesDraft?.data?.tong_diem_tb ??
                    data?.tong_diem_tb ??
                    "—"}
                </h2>
                <p>Số phiếu đã dùng · {data?.source_review_count ?? "—"}</p>
                {edit && (
                  <div className="my-2 flex flex-wrap gap-2">
                    {action("Tính trung bình từ phiếu đã nộp", "compute-averages")}
                    <button
                      type="button"
                      onClick={() =>
                        setImportTarget({
                          formType: "bm03",
                          path: path + "/parse-file",
                          title: "Tải tệp BM-03 (.docx, .pdf)",
                        })
                      }
                    >
                      <UploadCloud size={15} />
                      Tải tệp BM-03 có sẵn
                    </button>
                    <button
                      type="button"
                      onClick={() =>
                        setAiTarget({
                          formType: "bm03",
                          currentData:
                            Object.keys(minutesLive).length > 0
                              ? minutesLive
                              : minutesDraft?.data || data || {},
                        })
                      }
                    >
                      <Sparkles size={15} />
                      AI hỗ trợ chỉnh sửa
                    </button>
                  </div>
                )}
                {minutesDraft && (
                  <div className="draftBanner" role="status">
                    <div>
                      <strong>{minutesDraft.source} (chưa lưu)</strong>
                      {minutesDraft.notes.length > 0 && (
                        <ul className="mt-1 list-disc pl-5 text-sm">
                          {minutesDraft.notes.map((n, i) => (
                            <li key={i}>{n}</li>
                          ))}
                        </ul>
                      )}
                    </div>
                    <button
                      type="button"
                      onClick={() => {
                        setMinutesDraft(null);
                        setMinutesLive({});
                      }}
                    >
                      Khôi phục bản đã lưu
                    </button>
                  </div>
                )}
                <Editor
                  key={
                    (data?.updated_at || "new") +
                    "-" +
                    (minutesDraft?.ver ?? 0)
                  }
                  path={path}
                  type="CouncilMinutesUpdateRequest"
                  initial={minutesDraft?.data || data || {}}
                  disabled={!edit}
                  onChange={setMinutesLive}
                  done={() => {
                    setMinutesDraft(null);
                    setMinutesLive({});
                  }}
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

      {importTarget && (
        <FormImportModal
          title={importTarget.title}
          path={importTarget.path}
          multiple={importTarget.multiple}
          close={() => setImportTarget(null)}
          onParsedMany={(results) => {
            if (importTarget.formType === "bm02" && results.length > 1) {
              const now = Date.now();
              const items = results.map((res, idx) => ({
                uid: `bm02-${now}-${idx}`,
                ver: 1,
                filename: res.filename,
                data: res.data || {},
                source: `Tệp ${res.filename} (${res.extraction_mode})`,
                notes: res.warnings || [],
              }));
              setPendingReviews((prev) => [...prev, ...items]);
              setPendingLive((prev) => {
                const next = { ...prev };
                for (const it of items) next[it.uid] = it.data;
                return next;
              });
            }
          }}
          onParsed={(res) => {
            const meta = {
              source:
                "Bản nháp từ tệp " +
                res.filename +
                " (" +
                res.extraction_mode +
                ")",
              notes: res.warnings || [],
            };
            if (importTarget.formType === "bm02") {
              if (importTarget.reviewId === "new") {
                setNewReviewOpen(true);
                setNewReviewDraft((prev) => ({
                  ver: (prev?.ver ?? 0) + 1,
                  data: res.data || {},
                  ...meta,
                }));
                setNewReviewLive(res.data || {});
              } else if (typeof importTarget.reviewId === "number") {
                const rid = importTarget.reviewId;
                setReviewDrafts((prev) => ({
                  ...prev,
                  [rid]: {
                    ver: (prev[rid]?.ver ?? 0) + 1,
                    data: res.data || {},
                    ...meta,
                  },
                }));
                setReviewLive((prev) => ({ ...prev, [rid]: res.data || {} }));
              }
            } else {
              setMinutesDraft((prev) => ({
                ver: (prev?.ver ?? 0) + 1,
                data: res.data || {},
                ...meta,
              }));
              setMinutesLive(res.data || {});
            }
          }}
        />
      )}

      {aiTarget && (
        <FormAiAssistModal
          formType={aiTarget.formType}
          courseBase={base}
          currentData={aiTarget.currentData}
          close={() => setAiTarget(null)}
          onSuggested={(res) => {
            const meta = {
              source: "Gợi ý chỉnh sửa từ AI",
              notes: res.notes || [],
            };
            if (aiTarget.formType === "bm02") {
              if (aiTarget.reviewId === "new") {
                setNewReviewOpen(true);
                setNewReviewDraft((prev) => ({
                  ver: (prev?.ver ?? 0) + 1,
                  data: res.data || {},
                  ...meta,
                }));
                setNewReviewLive(res.data || {});
              } else if (typeof aiTarget.reviewId === "string") {
                const uid = aiTarget.reviewId;
                setPendingReviews((prev) =>
                  prev.map((it) =>
                    it.uid === uid
                      ? {
                          ...it,
                          ver: it.ver + 1,
                          data: res.data || {},
                          source: meta.source,
                          notes: meta.notes,
                        }
                      : it,
                  ),
                );
                setPendingLive((prev) => ({ ...prev, [uid]: res.data || {} }));
              } else if (typeof aiTarget.reviewId === "number") {
                const rid = aiTarget.reviewId;
                setReviewDrafts((prev) => ({
                  ...prev,
                  [rid]: {
                    ver: (prev[rid]?.ver ?? 0) + 1,
                    data: res.data || {},
                    ...meta,
                  },
                }));
                setReviewLive((prev) => ({ ...prev, [rid]: res.data || {} }));
              }
            } else {
              setMinutesDraft((prev) => ({
                ver: (prev?.ver ?? 0) + 1,
                data: res.data || {},
                ...meta,
              }));
              setMinutesLive(res.data || {});
            }
          }}
        />
      )}
    </>
  );
}
