import { useEffect, useState } from "react";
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
function Chat() {
  const {
      base,
      selected,
      page,
      user,
      write,
      assistantRequest,
      clearAssistantRequest,
    } = useApp(),
    key = "aqbb:" + user.id + base,
    [cid, save] = useState(() => sessionStorage.getItem(key) || ""),
    [mode, choose] = useState(
      assistantRequest?.mode ||
        (page === "matrix"
          ? "matrix"
          : ["bank", "questions", "critic"].includes(page)
            ? "bank"
            : "auto"),
    ),
    [history, tab] = useState(false),
    [text, set] = useState(assistantRequest?.text || ""),
    m = useSend(),
    agents = useRead(base + "/agent/agents"),
    proposals = useRead(base + "/proposals"),
    messages = useRead(
      cid
        ? base + "/agent/history?conversation_id=" + encodeURIComponent(cid)
        : "",
    );

  useEffect(() => {
    if (!assistantRequest) return;
    if (assistantRequest.text) set(assistantRequest.text);
    if (assistantRequest.mode) choose(assistantRequest.mode);
    tab(false);
  }, [assistantRequest?.nonce]);

  const activeRevisionTt: number | undefined =
    assistantRequest?.revisionItemTt ?? undefined;

  const revise = (s: string) => {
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
      <button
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
        <Load q={proposals}>
          {(list) => (list.length ? list.map(card) : "Chưa có đề xuất")}
        </Load>
      ) : (
        <>
          {!cid && !m.data && (
            <p className="assistantHint">
              Chọn gợi ý hoặc nhập yêu cầu. Bạn có thể xem thay đổi trước khi áp
              dụng.
            </p>
          )}
          {selected.length > 0 && (
            <p className="chip">Đã chọn · {selected.join(", ")}</p>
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
              {m.data.proposal &&
                card(
                  proposals.data?.find(
                    (x: Row) => x.id === m.data.proposal.id,
                  ) || m.data.proposal,
                )}
            </>
          )}
          {write && (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                if (!text.trim()) return;
                m.mutate(
                  {
                    path:
                      base +
                      "/agent/" +
                      (mode === "auto" ? "" : mode + "/") +
                      "chat",
                    data: {
                      message: text,
                      agent_type: mode,
                      selected_question_mas: selected,
                      conversation_id: cid || null,
                    },
                  },
                  {
                    onSuccess: (r) => {
                      sessionStorage.setItem(key, r.conversation_id);
                      save(r.conversation_id);
                      set("");
                    },
                  },
                );
              }}
            >
              <select
                aria-label="Trợ lý"
                value={mode}
                onChange={(e) => choose(e.target.value)}
              >
                <option value="auto">Tự động</option>
                <option value="matrix">Ma trận</option>
                <option value="bank">Ngân hàng</option>
              </select>
              <details>
                <summary>Gợi ý lệnh</summary>
                {[
                  ...(m.data?.suggestions || []),
                  ...(agents.data?.agents || [])
                    .filter((x: Row) => mode === "auto" || x.type === mode)
                    .flatMap((x: Row) => x.quick_commands || []),
                ].map((s, i) => (
                  <button key={i} type="button" onClick={() => set(s)}>
                    {s}
                  </button>
                ))}
              </details>
              <textarea
                className="w-full"
                aria-label="Yêu cầu"
                value={text}
                onChange={(e) => set(e.target.value)}
              />
              <button
                className="primary"
                disabled={!text.trim() || m.isPending}
              >
                Gửi
              </button>
              {m.error?.message}
            </form>
          )}
        </>
      )}
    </>
  );
}
export default function Drawer() {
  const { drawerOpen, setDrawerOpen } = useApp();
  const [localOpen, setLocalOpen] = useState(false);
  const open = setDrawerOpen ? !!drawerOpen : localOpen;
  const set = setDrawerOpen || setLocalOpen;
  return (
    <>
      <button className="primary" onClick={() => set(true)}>
        <MessagesSquare size={16} />
        Trợ lý AI
      </button>
      {open && (
        <Modal title="Trợ lý AI" close={() => set(false)}>
          <Chat />
        </Modal>
      )}
    </>
  );
}
