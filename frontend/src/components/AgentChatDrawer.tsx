import { api, Failure } from "../api/client";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { MessagesSquare } from "lucide-react";
import {
  Info,
  Load,
  Modal,
  label,
  useApp,
  useRead,
  useSend,
  type Row,
} from "../ui";
import type { components } from "../types";
type Proposal = components["schemas"]["EditProposal"];
export function latest(rows: Proposal[]) {
  return rows
    .filter((p) => p.trang_thai === "applied" && p.applied_at)
    .sort((a, b) => Date.parse(b.applied_at!) - Date.parse(a.applied_at!))[0]
    ?.id;
}
function Card({
  p,
  last,
  revise,
  revisionItemTt,
  onApplied,
}: {
  p: Proposal;
  last?: Proposal["id"];
  revise: (s: string) => void;
  revisionItemTt?: number;
  onApplied?: () => void;
}) {
  const { base, write } = useApp(),
    [confirm, set] = useState(false),
    m = useSend();
  function send(action: string, large = false) {
    if (action === "apply" && p.requires_large_batch_confirm && !large) {
      set(true);
      return;
    }
    const applyBody: Row = { confirm_large_batch: large };
    if (revisionItemTt != null) applyBody.revision_item_tt = revisionItemTt;
    m.mutate(
      {
        path: base + "/proposals/" + p.id + "/" + action,
        data: action === "apply" ? applyBody : undefined,
      },
      {
        onSuccess: () => {
          set(false);
          if (action === "apply" && onApplied) onApplied();
        },
        onError: (e) => {
          if (e.code === "LARGE_BATCH_CONFIRM_REQUIRED") set(true);
        },
      },
    );
  }
  return (
    <section>
      <h2>{p.lenh_goc}</h2>
      <small>
        {label(p.pham_vi)} · {label(p.trang_thai || "pending")} · {p.applied_at}
      </small>
      {p.diff?.ma_tran?.map((r: Row, i: number) => (
        <div
          key={i}
          className={
            r.matrix_type === "exam_matrix"
              ? "bg-indigo-50 p-2"
              : "bg-emerald-50 p-2"
          }
        >
          {r.matrix_type === "exam_matrix" ? "Đề thi" : "Ngân hàng"} ·{" "}
          {r.module_id} · {label(r.bloom)} · {r.truoc} → {r.sau} ({r.thay_doi})
        </div>
      ))}
      {p.diff?.cau_hoi?.map((x) => (
        <div key={x.ma}>
          <strong>{x.ma}</strong>
          <div className="fields">
            <div>
              Trước
              <Info value={x.truoc} />
            </div>
            <div>
              Sau
              <Info value={x.sau} />
            </div>
          </div>
        </div>
      ))}
      {p.critic && (
        <span className="chip">
          Đạt {p.critic.dat} · Không đạt {p.critic.khong_dat}
        </span>
      )}
      {p.canh_bao?.map((x) => (
        <p key={x}>{x}</p>
      ))}
      {write && p.trang_thai === "pending" && (
        <>
          <button disabled={m.isPending} onClick={() => send("apply")}>
            Áp dụng
          </button>
          <button onClick={() => revise(p.lenh_goc)}>Sửa lại</button>
          <button disabled={m.isPending} onClick={() => send("reject")}>
            Hủy
          </button>
        </>
      )}
      {write && p.trang_thai === "applied" && (
        <button
          disabled={last !== p.id || m.isPending}
          onClick={() => send("undo")}
        >
          Hoàn tác
        </button>
      )}
      {confirm && (
        <Modal title="Xác nhận thay đổi hàng loạt" close={() => set(false)}>
          <p>
            Đề xuất ảnh hưởng đến {p.affected_question_count} câu. Kiểm tra bản
            so sánh trước khi tiếp tục.
          </p>
          <button disabled={m.isPending} onClick={() => send("apply", true)}>
            Xác nhận áp dụng
          </button>
        </Modal>
      )}
      {m.error?.message}
    </section>
  );
}
const titles: Record<string, string> = {
  syllabus: "Đề cương",
  policy: "Chính sách thi",
  matrix: "Ma trận",
  materials: "Tài liệu",
  questions: "Biên soạn",
  critic: "Thẩm định",
  bank: "Ngân hàng",
  council: "Hội đồng",
  reviews: "Phiếu nhận xét BM-02",
  minutes: "Biên bản BM-03",
  "revision-report": "Giải trình BM-04",
  export: "Xuất bản",
  audit: "Nhật ký",
};
function Chat({
  stage,
  mode,
  request,
}: {
  stage: string;
  mode: string;
  request?: Row;
}) {
  const { base, user, write, selected, clearAssistantRequest, openAssistant } =
      useApp(),
    key =
      ["aqbb", user.id, base, stage, mode, request?.revisionItemTt ?? ""].join(
        ":",
      ) +
      (request?.questionMas?.length
        ? ":" + JSON.stringify(request.questionMas)
        : ""),
    client = useQueryClient(),
    threadKey = ["assistant", key],
    // Keep drafts in memory until logout. Only persist the conversation ID.
    initialThread = () => ({
      cid: sessionStorage.getItem(key) || "",
      draft: String(request?.text ?? ""),
      error: "",
      pending: false,
    }),
    { data: thread } = useQuery({
      queryKey: threadKey,
      enabled: false,
      gcTime: Infinity,
      queryFn: initialThread,
      initialData: initialThread,
    }),
    { cid, pending } = thread,
    edit = ["matrix", "bank", "auto"].includes(mode),
    codes: string[] =
      request?.questionMas ??
      (["critic", "bank"].includes(mode) ? selected : []),
    [history, tab] = useState(!write),
    [localText, setLocalText] = useState<string | null>(null),
    text: string = localText ?? thread.draft,
    set = (value: string) => {
      setLocalText(value);
      client.setQueryData(threadKey, { ...thread, draft: value });
    },
    m = useMutation({
      mutationFn: (message: string) =>
        api(
          base +
            "/agent/" +
            (["bank", "matrix"].includes(mode) ? mode + "/" : "") +
            "chat",
          "POST",
          {
            message,
            agent_type: mode,
            selected_question_mas: codes,
            conversation_id: cid || null,
          },
        ),
    }),
    agents = useRead(base + "/agent/agents"),
    proposals = useRead(base + "/proposals"),
    messages = useRead(
      cid
        ? base + "/agent/history?conversation_id=" + encodeURIComponent(cid)
        : "",
    );

  const lastProposal = m.data?.proposal ?? messages.data?.at(-1)?.proposal;
  const activeRevisionTt: number | undefined = request?.revisionItemTt;
  const profile = edit
    ? agents.data?.agents?.find((a: Row) => a.type === mode)
    : agents.data?.advisors?.[mode];
  const suggestions: string[] = Array.from(
    new Set<string>([
      ...(m.data?.suggestions || []),
      ...(profile?.quick_commands || []),
    ]),
  );
  const revise = (s: string) => {
    if (!edit) {
      openAssistant({ text: s, mode: "auto", stage });
      return;
    }
    set(s);
    tab(false);
  };
  const card = (p: Proposal) => (
    <Card
      key={p.id}
      p={p}
      last={latest(proposals.data || [])}
      revise={revise}
      revisionItemTt={activeRevisionTt}
      onApplied={() => {
        if (activeRevisionTt != null && clearAssistantRequest) {
          clearAssistantRequest();
        }
      }}
    />
  );
  return (
    <>
      <div className="advisorIntro">
        <strong>{request ? "Đề xuất chỉnh sửa" : titles[stage]}</strong>
        <span className="chip">
          {edit ? "Xem trước và xác nhận" : "Chỉ tư vấn"}
        </span>
        {write ? (
          <p>
            {profile?.description ||
              (edit
                ? "Kiểm tra bản so sánh trước khi áp dụng."
                : "Dùng dữ liệu đã lưu của công đoạn này.")}
          </p>
        ) : (
          <p>Vai trò hiện tại được xem lịch sử đề xuất học phần.</p>
        )}
        {write && mode === "critic" && codes.length > 0 && (
          <button
            type="button"
            onClick={() =>
              openAssistant({
                stage,
                mode: "bank",
                questionMas: codes.slice(0, 5),
                text: "Đề xuất sửa các câu đã chọn dựa trên lỗi thẩm định. Giữ nguyên mã câu.",
              })
            }
          >
            Nhờ trợ lý ngân hàng đề xuất sửa
          </button>
        )}
        {request && !activeRevisionTt && (
          <button onClick={clearAssistantRequest}>Về trợ lý công đoạn</button>
        )}
      </div>
      <button
        disabled={!write}
        aria-pressed={!history}
        className={!history ? "active" : ""}
        onClick={() => tab(false)}
      >
        Hội thoại
      </button>
      <button
        aria-pressed={history}
        className={history ? "active" : ""}
        onClick={() => tab(true)}
      >
        Lịch sử đề xuất
      </button>
      {activeRevisionTt != null && (
        <div className="my-2 rounded-xl border border-indigo-200 bg-indigo-50 px-3 py-2 text-xs text-indigo-900 flex flex-wrap items-center justify-between gap-2">
          <span>
            Đang xử lý góp ý <strong>BM-04 mục #{activeRevisionTt}</strong> —
            khi áp dụng đề xuất, hệ thống sẽ tự điền giải trình vào BM-04.
          </span>
          <button
            type="button"
            onClick={() => clearAssistantRequest?.()}
            className="text-xs"
          >
            Bỏ gắn mục BM-04
          </button>
        </div>
      )}
      {history ? (
        <>
          <p className="my-3 text-slate-600">Tất cả đề xuất của học phần</p>
          <Load q={proposals}>
            {(list) => (list.length ? list.map(card) : "Chưa có đề xuất")}
          </Load>
        </>
      ) : (
        <>
          {cid && (
            <button
              disabled={pending}
              onClick={() => {
                sessionStorage.removeItem(key);
                client.setQueryData(threadKey, {
                  ...thread,
                  cid: "",
                  error: "",
                  draft: "",
                });
                m.reset();
                setLocalText("");
              }}
            >
              Hội thoại mới
            </button>
          )}
          {codes.length > 0 && (
            <p className="chip">
              Đã chọn · {codes.join(", ")}
              {mode === "critic" && codes.length > 5
                ? " (chỉ xem 5 câu đầu)"
                : ""}
            </p>
          )}
          {cid && (
            <Load q={messages}>
              {(items) =>
                items.map((x: Row) => (
                  <div
                    className={x.sender === "user" ? "bubble mine" : "bubble"}
                    key={x.id}
                  >
                    <strong>{x.sender === "user" ? "Bạn" : "Trợ lý"}</strong>
                    <p className="whitespace-pre-wrap">{x.text}</p>
                  </div>
                ))
              }
            </Load>
          )}
          {m.data && (
            <>
              {!messages.data?.some((x: Row) => x.text === m.data.reply) && (
                <p>{m.data.reply}</p>
              )}
            </>
          )}
          {lastProposal &&
            card(
              proposals.data?.find((p: Row) => p.id === lastProposal.id) ??
                lastProposal,
            )}
          {write && (
            <form
              onSubmit={async (e) => {
                e.preventDefault();
                if (!text.trim() || pending || (!edit && !profile)) return;
                client.setQueryData(threadKey, {
                  ...thread,
                  draft: text,
                  pending: true,
                  error: "",
                });
                const inFlight = client.getQueryData(threadKey);
                setLocalText(null);
                try {
                  const r = await m.mutateAsync(text);
                  // A logout or a new session invalidates the original request.
                  if (client.getQueryData(threadKey) !== inFlight) return;
                  sessionStorage.setItem(key, r.conversation_id);
                  client.setQueryData(threadKey, {
                    cid: r.conversation_id,
                    pending: false,
                    draft: "",
                    error: "",
                  });
                  if (cid)
                    void client.invalidateQueries({
                      queryKey: [
                        base +
                          "/agent/history?conversation_id=" +
                          encodeURIComponent(cid),
                      ],
                    });
                  if (edit)
                    void client.invalidateQueries({
                      queryKey: [base + "/proposals"],
                    });
                } catch (err) {
                  if (client.getQueryData(threadKey) !== inFlight) return;
                  client.setQueryData(threadKey, {
                    ...thread,
                    draft: text,
                    error:
                      err instanceof Failure
                        ? err.message
                        : "Chưa thể gửi yêu cầu. Vui lòng thử lại.",
                  });
                }
              }}
            >
              {!edit && !profile && (
                <Load q={agents}>
                  {() => <p role="alert">Máy chủ chưa hỗ trợ trợ lý này.</p>}
                </Load>
              )}
              {suggestions.length > 0 && (
                <details open={!cid} className="advisorPrompts">
                  <summary>Gợi ý cho bước này</summary>
                  {suggestions.map((s) => (
                    <button
                      disabled={pending}
                      type="button"
                      key={s}
                      onClick={() => set(s)}
                    >
                      {s}
                    </button>
                  ))}
                </details>
              )}
              <textarea
                className="w-full"
                disabled={pending}
                aria-label="Yêu cầu"
                placeholder={
                  edit
                    ? "Mô tả thay đổi cần xem trước…"
                    : "Hỏi về " + titles[stage] + "…"
                }
                value={text}
                onChange={(e) => set(e.target.value)}
              />
              <button
                className="primary"
                disabled={!text.trim() || pending || (!edit && !profile)}
              >
                Gửi
              </button>
              {thread.error && <p role="alert">{thread.error}</p>}
            </form>
          )}
        </>
      )}
    </>
  );
}
export default function Drawer() {
  const {
    drawerOpen,
    setDrawerOpen,
    page,
    assistantRequest,
    clearAssistantRequest,
  } = useApp();
  const [params] = useSearchParams();
  const sub = params.get("tab") || "council";
  const stage =
    page === "revision"
      ? "revision-report"
      : page === "council" &&
    ["reviews", "minutes", "revision-report"].includes(sub)
      ? sub
      : page;
  const request =
    assistantRequest &&
    (assistantRequest.stage === stage ||
      (!assistantRequest.stage && stage === "revision-report"))
      ? assistantRequest
      : undefined;
  const mode = request?.mode || stage;
  const [localOpen, setLocalOpen] = useState(false);
  const open = setDrawerOpen ? !!drawerOpen : localOpen;
  const set = setDrawerOpen || setLocalOpen;
  return (
    <>
      <button
        className="primary"
        title={"Trợ lý " + titles[stage]}
        onClick={() => set(true)}
      >
        <MessagesSquare size={16} />
        <span>Trợ lý AI</span>
        <span className="hidden xl:inline">· {titles[stage]}</span>
      </button>
      {open && (
        <Modal
          title="Trợ lý AI"
          close={() => {
            set(false);
            clearAssistantRequest();
          }}
        >
          <Chat
            key={[stage, mode, request?.nonce].join(":")}
            stage={stage}
            mode={mode}
            request={request}
          />
        </Modal>
      )}
    </>
  );
}
