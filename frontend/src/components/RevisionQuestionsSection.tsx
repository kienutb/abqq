import { useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Lock, Pencil, Plus, Search, Sparkles, Trash2, Unlock, Upload } from "lucide-react";
import { api } from "../api/client";
import { Load, Modal, S, label, useApp, useRead, useSend, type Row } from "../ui";

const MCQ_KEYS = ["A", "B", "C", "D"];

function normalizeOptions(raw: any): Array<{ key: string; text: string }> {
  if (Array.isArray(raw)) {
    const out = raw.slice(0, 4).map((opt, idx) => {
      if (opt && typeof opt === "object") {
        return {
          key: String(opt.key || MCQ_KEYS[idx]).trim().toUpperCase(),
          text: String(opt.text ?? ""),
        };
      }
      const s = String(opt ?? "");
      const m = s.match(/^([A-D])[.)]\s*(.*)$/i);
      if (m) return { key: m[1].toUpperCase(), text: m[2] };
      return { key: MCQ_KEYS[idx], text: s };
    });
    while (out.length < 4) {
      out.push({ key: MCQ_KEYS[out.length], text: "" });
    }
    return out;
  }
  if (raw && typeof raw === "object") {
    return MCQ_KEYS.map((k) => ({ key: k, text: String(raw[k] ?? "") }));
  }
  return MCQ_KEYS.map((k) => ({ key: k, text: "" }));
}

function normalizeRubric(raw: any): Array<{ y: number; noi_dung: string; diem: number }> {
  if (!Array.isArray(raw)) return [];
  return raw.map((r, idx) => ({
    y: Number(r?.y) || idx + 1,
    noi_dung: String(r?.noi_dung ?? ""),
    diem: Number(r?.diem ?? 0),
  }));
}

function QuestionContentPreview({
  item,
  compact = false,
}: {
  item: Row;
  compact?: boolean;
}) {
  const isMcq = item.loai === "trac_nghiem";
  const opts = isMcq ? normalizeOptions(item.phuong_an) : [];
  const rubric = !isMcq ? normalizeRubric(item.huong_dan_cham) : [];
  return (
    <div className={compact ? "text-xs space-y-1" : "text-sm space-y-1"}>
      <div className="font-medium">{item.noi_dung}</div>
      {isMcq ? (
        <ul className="m-0 pl-4 text-xs space-y-0.5 text-slate-700">
          {opts.map((o) => {
            const correct =
              String(item.dap_an_dung || "").toUpperCase() === o.key;
            return (
              <li
                key={o.key}
                className={correct ? "font-semibold text-emerald-800" : ""}
              >
                {o.key}. {o.text} {correct ? "✓" : ""}
              </li>
            );
          })}
        </ul>
      ) : (
        <div className="text-xs text-slate-700">
          <div>
            <strong>Điểm:</strong> {item.diem ?? "—"}
          </div>
          {rubric.length > 0 && (
            <ul className="m-0 pl-4 space-y-0.5">
              {rubric.map((r, i) => (
                <li key={i}>
                  Ý {r.y} ({r.diem}đ): {r.noi_dung}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
      {item.giai_thich && (
        <div className="text-xs text-slate-600">
          <em>Giải thích:</em> {item.giai_thich}
        </div>
      )}
    </div>
  );
}

function UnlockQuestionModal({
  q,
  close,
  onUnlocked,
}: {
  q: Row;
  close: () => void;
  onUnlocked: () => void;
}) {
  const { base, toast } = useApp();
  const [reason, setReason] = useState(
    "Mở khóa để chỉnh sửa theo ý kiến Hội đồng",
  );
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!reason.trim()) {
      setErr("Vui lòng nhập lý do mở khóa.");
      return;
    }
    setBusy(true);
    setErr("");
    try {
      await api(
        base +
          "/acceptance/revision-questions/" +
          encodeURIComponent(q.ma) +
          "/unlock",
        "POST",
        { reason: reason.trim() },
      );
      toast("Đã mở khóa câu " + q.ma);
      onUnlocked();
      close();
    } catch (error: any) {
      setErr(error?.message || "Không thể mở khóa câu hỏi.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal title={"Mở khóa câu hỏi · " + q.ma} close={close}>
      <form onSubmit={submit} className="space-y-3 min-w-[min(90vw,460px)]">
        <p className="text-sm m-0 text-slate-700">
          Hệ thống sẽ tự động chốt bản dữ liệu gốc trước khi mở khóa và ghi lại
          lý do mở khóa vào nhật ký kiểm toán.
        </p>
        <label className="block my-0">
          Lý do mở khóa
          <textarea
            required
            rows={2}
            className="w-full"
            aria-label="Lý do mở khóa"
            value={reason}
            onChange={(e) => setReason(e.target.value)}
          />
        </label>
        {err && <p role="alert">{err}</p>}
        <div className="flex justify-end gap-2">
          <button type="button" onClick={close}>
            Hủy
          </button>
          <button type="submit" className="primary" disabled={busy}>
            <Unlock size={14} />
            {busy ? "Đang mở khóa…" : "Xác nhận mở khóa"}
          </button>
        </div>
      </form>
    </Modal>
  );
}

function QuestionEditModal({
  q,
  close,
  onSaved,
}: {
  q: Row;
  close: () => void;
  onSaved: () => void;
}) {
  const { base, state, toast } = useApp();
  const qc = useQueryClient();
  const isMcq = q.loai === "trac_nghiem";
  const hasBaseline = Boolean(q.baseline_question);
  const oldSnap: Row = q.baseline_question || q;

  const moduleObj = (state.syllabus?.modules || []).find(
    (x: Row) => x.id === q.module_id || x.module_code === q.module_id,
  );
  const validClos: string[] =
    Array.isArray(moduleObj?.clo_ids) && moduleObj.clo_ids.length
      ? moduleObj.clo_ids
      : (state.syllabus?.clos || []).map((c: Row) => String(c.id));

  const initState = () => ({
    noi_dung: String(q.noi_dung ?? ""),
    bloom: String(q.bloom ?? "nho"),
    clo_ids: Array.isArray(q.clo_ids) ? [...q.clo_ids] : [],
    phuong_an: isMcq ? normalizeOptions(q.phuong_an) : [],
    dap_an_dung: String(q.dap_an_dung ?? "A").trim().toUpperCase(),
    co_dinh: Array.isArray(q.co_dinh) ? q.co_dinh.join(", ") : "",
    giai_thich: String(q.giai_thich ?? ""),
    diem: q.diem != null ? Number(q.diem) : 2.0,
    huong_dan_cham: isMcq ? [] : normalizeRubric(q.huong_dan_cham),
  });

  const [form, setForm] = useState(initState);
  const [isLocked, setIsLocked] = useState(Boolean(q.is_locked));
  const [unlockReason, setUnlockReason] = useState(
    "Mở khóa để chỉnh sửa theo ý kiến Hội đồng",
  );
  const [unlocking, setUnlocking] = useState(false);
  const [aiInstruction, setAiInstruction] = useState(
    Array.isArray(q.council_comments) && q.council_comments.length > 0
      ? "Chỉnh sửa câu hỏi theo các góp ý sau: " + q.council_comments.join(" | ")
      : "Rà soát và chuẩn hóa nội dung câu hỏi, phương án nhiễu, đáp án và giải thích.",
  );
  const [aiLoading, setAiLoading] = useState(false);
  const [aiNotes, setAiNotes] = useState<string[] | null>(null);
  const [saving, setSaving] = useState(false);
  const [errorMsg, setErrorMsg] = useState("");

  // Tính nhanh các trường khác biệt giữa nội dung đang sửa và bản cũ để hiển thị trực quan
  const oldOptsNorm = isMcq ? normalizeOptions(oldSnap.phuong_an) : [];
  const oldRubricNorm = !isMcq ? normalizeRubric(oldSnap.huong_dan_cham) : [];
  const changedLabels: string[] = [];
  if (form.noi_dung.trim() !== String(oldSnap.noi_dung ?? "").trim()) {
    changedLabels.push("Nội dung câu hỏi");
  }
  if (form.bloom !== String(oldSnap.bloom ?? "nho")) {
    changedLabels.push("Mức Bloom");
  }
  const oldClosSorted = [...(Array.isArray(oldSnap.clo_ids) ? oldSnap.clo_ids : [])].sort().join(",");
  const currClosSorted = [...form.clo_ids].sort().join(",");
  if (currClosSorted !== oldClosSorted) {
    changedLabels.push("CLO");
  }
  if (isMcq) {
    const optsDiff = form.phuong_an.some(
      (o, i) => o.text.trim() !== (oldOptsNorm[i]?.text ?? "").trim(),
    );
    if (optsDiff) changedLabels.push("Phương án trả lời");
    if (
      form.dap_an_dung !==
      String(oldSnap.dap_an_dung ?? "").trim().toUpperCase()
    ) {
      changedLabels.push("Đáp án đúng");
    }
  } else {
    if (Number(form.diem) !== Number(oldSnap.diem ?? 2.0)) {
      changedLabels.push("Điểm");
    }
    if (JSON.stringify(form.huong_dan_cham) !== JSON.stringify(oldRubricNorm)) {
      changedLabels.push("Hướng dẫn chấm");
    }
  }
  if (form.giai_thich.trim() !== String(oldSnap.giai_thich ?? "").trim()) {
    changedLabels.push("Giải thích");
  }

  async function unlockInline() {
    if (!unlockReason.trim()) {
      setErrorMsg("Vui lòng nhập lý do mở khóa câu hỏi.");
      return;
    }
    setUnlocking(true);
    setErrorMsg("");
    try {
      await api(
        base +
          "/acceptance/revision-questions/" +
          encodeURIComponent(q.ma) +
          "/unlock",
        "POST",
        { reason: unlockReason.trim() },
      );
      setIsLocked(false);
      qc.invalidateQueries({ predicate: (qy) => qy.queryKey[0] != "/auth/me" });
      toast("Đã mở khóa câu " + q.ma + " — bạn có thể lưu chỉnh sửa ngay.");
    } catch (err: any) {
      setErrorMsg(err?.message || "Không thể mở khóa câu hỏi.");
    } finally {
      setUnlocking(false);
    }
  }

  async function runAiSuggest() {
    if (!aiInstruction.trim()) {
      setErrorMsg("Vui lòng nhập yêu cầu cho AI hỗ trợ chỉnh sửa.");
      return;
    }
    setAiLoading(true);
    setErrorMsg("");
    try {
      const res = await api(
        base +
          "/acceptance/revision-questions/" +
          encodeURIComponent(q.ma) +
          "/ai-suggest",
        "POST",
        {
          instruction: aiInstruction.trim(),
          council_comments: q.council_comments || [],
          current_draft: isMcq
            ? {
                noi_dung: form.noi_dung,
                bloom: form.bloom,
                clo_ids: form.clo_ids,
                phuong_an: form.phuong_an,
                dap_an_dung: form.dap_an_dung,
                giai_thich: form.giai_thich,
              }
            : {
                noi_dung: form.noi_dung,
                bloom: form.bloom,
                clo_ids: form.clo_ids,
                diem: form.diem,
                huong_dan_cham: form.huong_dan_cham,
                giai_thich: form.giai_thich,
              },
        },
      );
      const sug = res?.suggested || {};
      setForm((prev) => ({
        ...prev,
        noi_dung: sug.noi_dung ?? prev.noi_dung,
        bloom: sug.bloom ?? prev.bloom,
        clo_ids:
          Array.isArray(sug.clo_ids) && sug.clo_ids.length
            ? sug.clo_ids
            : prev.clo_ids,
        giai_thich:
          sug.giai_thich !== undefined
            ? String(sug.giai_thich ?? "")
            : prev.giai_thich,
        phuong_an:
          isMcq && sug.phuong_an
            ? normalizeOptions(sug.phuong_an)
            : prev.phuong_an,
        dap_an_dung:
          isMcq && sug.dap_an_dung
            ? String(sug.dap_an_dung).trim().toUpperCase()
            : prev.dap_an_dung,
        co_dinh:
          isMcq && Array.isArray(sug.co_dinh)
            ? sug.co_dinh.join(", ")
            : prev.co_dinh,
        diem: !isMcq && sug.diem != null ? Number(sug.diem) : prev.diem,
        huong_dan_cham:
          !isMcq && Array.isArray(sug.huong_dan_cham)
            ? normalizeRubric(sug.huong_dan_cham)
            : prev.huong_dan_cham,
      }));
      setAiNotes(
        Array.isArray(res?.notes)
          ? res.notes
          : ["AI đã gợi ý chỉnh sửa (chưa lưu)."],
      );
      toast("AI đã gợi ý chỉnh sửa — hãy kiểm tra rồi bấm Lưu chỉnh sửa");
    } catch (e: any) {
      setErrorMsg(e?.message || "AI tạm thời không khả dụng.");
    } finally {
      setAiLoading(false);
    }
  }

  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (isLocked) {
      setErrorMsg("Câu hỏi đang bị khóa. Hãy bấm Mở khóa trước khi lưu.");
      return;
    }
    setSaving(true);
    setErrorMsg("");
    try {
      const payload: Row = {
        noi_dung: form.noi_dung.trim(),
        bloom: form.bloom,
        clo_ids: form.clo_ids,
        giai_thich: form.giai_thich.trim(),
      };
      if (isMcq) {
        payload.phuong_an = form.phuong_an.map((o) => ({
          key: o.key,
          text: o.text.trim(),
        }));
        payload.dap_an_dung = form.dap_an_dung;
        const cd = form.co_dinh
          .split(",")
          .map((x) => x.trim().toUpperCase())
          .filter((x) => MCQ_KEYS.includes(x));
        payload.co_dinh = cd;
      } else {
        payload.diem = Number(form.diem);
        payload.huong_dan_cham = form.huong_dan_cham.map((r, i) => ({
          y: i + 1,
          noi_dung: r.noi_dung.trim(),
          diem: Number(r.diem),
        }));
      }
      await api(
        base + "/bank/questions/" + encodeURIComponent(q.ma),
        "PUT",
        payload,
      );
      toast("Đã lưu chỉnh sửa câu " + q.ma);
      qc.invalidateQueries({ predicate: (qy) => qy.queryKey[0] != "/auth/me" });
      onSaved();
      close();
    } catch (err: any) {
      setErrorMsg(err?.message || "Không lưu được chỉnh sửa câu hỏi.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <Modal title={"Chỉnh sửa câu hỏi · " + q.ma} close={close}>
      <div className="space-y-3 min-w-[min(92vw,760px)]">
        {isLocked && (
          <div className="rounded-lg bg-amber-50 border border-amber-300 p-3 space-y-2 text-sm">
            <strong className="flex items-center gap-1.5 text-amber-900">
              <Lock size={15} />
              Câu hỏi này đang bị khóa — cần mở khóa trước khi lưu thay đổi
            </strong>
            <div className="flex flex-wrap items-center gap-2">
              <input
                aria-label="Lý do mở khóa trong hộp sửa"
                className="flex-1 min-w-[220px]"
                value={unlockReason}
                onChange={(e) => setUnlockReason(e.target.value)}
                placeholder="Nhập lý do mở khóa…"
              />
              <button
                type="button"
                className="primary"
                disabled={unlocking}
                onClick={unlockInline}
              >
                <Unlock size={14} />
                {unlocking ? "Đang mở khóa…" : "Mở khóa để chỉnh sửa"}
              </button>
            </div>
          </div>
        )}

        <div className="rounded-lg border border-red-200 bg-red-50/70 p-3 space-y-1.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <strong className="text-sm text-red-900">
              Nội dung cũ (trước chỉnh sửa)
            </strong>
            <span className="chip">
              {hasBaseline
                ? "Từ bản gốc trước chỉnh sửa"
                : "Bản hiện tại trước khi sửa"}
            </span>
          </div>
          <div className="text-xs text-slate-600">
            Bloom: <strong>{label(oldSnap.bloom)}</strong> · CLO:{" "}
            <strong>
              {Array.isArray(oldSnap.clo_ids) && oldSnap.clo_ids.length
                ? oldSnap.clo_ids.join(", ")
                : "—"}
            </strong>
          </div>
          <QuestionContentPreview
            item={{ ...oldSnap, loai: oldSnap.loai || q.loai }}
            compact={true}
          />
        </div>

        {Array.isArray(q.council_comments) && q.council_comments.length > 0 && (
          <div className="rounded-lg bg-amber-50 border border-amber-200 p-3 text-sm">
            <strong>Ý kiến Hội đồng / Lý do cần sửa:</strong>
            <ul className="mt-1 list-disc pl-5 m-0">
              {q.council_comments.map((c: string, i: number) => (
                <li key={i}>{c}</li>
              ))}
            </ul>
          </div>
        )}

        <div className="rounded-lg bg-slate-50 border border-slate-200 p-3 space-y-2">
          <strong className="flex items-center gap-1.5 text-sm">
            <Sparkles size={15} />
            AI hỗ trợ chỉnh sửa câu này
          </strong>
          <textarea
            aria-label="Yêu cầu cho AI chỉnh sửa câu hỏi"
            rows={2}
            className="w-full"
            value={aiInstruction}
            onChange={(e) => setAiInstruction(e.target.value)}
            placeholder="Nhập hướng chỉnh sửa cho AI…"
          />
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              disabled={aiLoading || saving}
              onClick={runAiSuggest}
            >
              <Sparkles size={14} />
              {aiLoading ? "Đang gợi ý…" : "AI gợi ý chỉnh sửa"}
            </button>
          </div>
        </div>

        {aiNotes && (
          <div className="draftBanner" role="status">
            <div>
              <strong>Gợi ý từ AI (chưa lưu vào CSDL)</strong>
              <ul className="mt-1 list-disc pl-5 text-sm m-0">
                {aiNotes.map((n, i) => (
                  <li key={i}>{n}</li>
                ))}
              </ul>
            </div>
            <button
              type="button"
              onClick={() => {
                setForm(initState());
                setAiNotes(null);
              }}
            >
              Hoàn tác về bản đã lưu
            </button>
          </div>
        )}

        <form onSubmit={save} className="space-y-3">
          <label className="block my-0">
            Nội dung câu hỏi (bản mới)
            <textarea
              required
              rows={3}
              className="w-full"
              aria-label="Nội dung câu hỏi"
              value={form.noi_dung}
              onChange={(e) => setForm({ ...form, noi_dung: e.target.value })}
            />
          </label>

          <div className="flex flex-wrap gap-3">
            <label className="my-0 min-w-[160px]">
              Mức Bloom
              <select
                aria-label="Mức Bloom"
                value={form.bloom}
                onChange={(e) => setForm({ ...form, bloom: e.target.value })}
              >
                {S.BloomLevel.enum.map((b: string) => (
                  <option key={b} value={b}>
                    {label(b)}
                  </option>
                ))}
              </select>
            </label>

            {isMcq && (
              <>
                <label className="my-0 min-w-[120px]">
                  Đáp án đúng
                  <select
                    aria-label="Đáp án đúng"
                    value={form.dap_an_dung}
                    onChange={(e) =>
                      setForm({ ...form, dap_an_dung: e.target.value })
                    }
                  >
                    {MCQ_KEYS.map((k) => (
                      <option key={k} value={k}>
                        {k}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="my-0 min-w-[140px]">
                  Cố định (vd: D)
                  <input
                    value={form.co_dinh}
                    onChange={(e) =>
                      setForm({ ...form, co_dinh: e.target.value })
                    }
                    placeholder="D"
                  />
                </label>
              </>
            )}

            {!isMcq && (
              <label className="my-0 min-w-[120px]">
                Tổng điểm
                <input
                  type="number"
                  step="0.25"
                  min="0.25"
                  value={form.diem}
                  onChange={(e) =>
                    setForm({ ...form, diem: Number(e.target.value) })
                  }
                />
              </label>
            )}
          </div>

          {validClos.length > 0 && (
            <div>
              <span className="text-sm font-medium">CLO liên kết:</span>
              <div className="mt-1 flex flex-wrap gap-2">
                {validClos.map((cid) => {
                  const checked = form.clo_ids.includes(cid);
                  return (
                    <label key={cid} className="inline text-sm">
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={(e) =>
                          setForm((prev) => ({
                            ...prev,
                            clo_ids: e.target.checked
                              ? [...prev.clo_ids, cid]
                              : prev.clo_ids.filter((x) => x !== cid),
                          }))
                        }
                      />{" "}
                      {cid}
                    </label>
                  );
                })}
              </div>
            </div>
          )}

          {isMcq ? (
            <div className="space-y-2">
              <span className="text-sm font-medium">Các phương án A, B, C, D:</span>
              {form.phuong_an.map((opt, idx) => (
                <div key={opt.key} className="flex items-center gap-2">
                  <strong className="w-6">{opt.key}.</strong>
                  <input
                    required
                    className="flex-1"
                    aria-label={"Phương án " + opt.key}
                    value={opt.text}
                    onChange={(e) =>
                      setForm((prev) => ({
                        ...prev,
                        phuong_an: prev.phuong_an.map((o, i) =>
                          i === idx ? { ...o, text: e.target.value } : o,
                        ),
                      }))
                    }
                  />
                </div>
              ))}
            </div>
          ) : (
            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-sm font-medium">Hướng dẫn chấm / Rubric:</span>
                <button
                  type="button"
                  onClick={() =>
                    setForm((prev) => ({
                      ...prev,
                      huong_dan_cham: [
                        ...prev.huong_dan_cham,
                        {
                          y: prev.huong_dan_cham.length + 1,
                          noi_dung: "",
                          diem: 0.5,
                        },
                      ],
                    }))
                  }
                >
                  Thêm ý chấm
                </button>
              </div>
              {form.huong_dan_cham.map((r, idx) => (
                <div key={idx} className="flex flex-wrap items-center gap-2">
                  <span className="text-sm">Ý {idx + 1}</span>
                  <input
                    className="flex-1 min-w-[200px]"
                    value={r.noi_dung}
                    onChange={(e) =>
                      setForm((prev) => ({
                        ...prev,
                        huong_dan_cham: prev.huong_dan_cham.map((x, i) =>
                          i === idx ? { ...x, noi_dung: e.target.value } : x,
                        ),
                      }))
                    }
                  />
                  <input
                    type="number"
                    step="0.25"
                    className="w-24"
                    value={r.diem}
                    onChange={(e) =>
                      setForm((prev) => ({
                        ...prev,
                        huong_dan_cham: prev.huong_dan_cham.map((x, i) =>
                          i === idx ? { ...x, diem: Number(e.target.value) } : x,
                        ),
                      }))
                    }
                  />
                  <button
                    type="button"
                    onClick={() =>
                      setForm((prev) => ({
                        ...prev,
                        huong_dan_cham: prev.huong_dan_cham.filter(
                          (_, i) => i !== idx,
                        ),
                      }))
                    }
                  >
                    Bỏ
                  </button>
                </div>
              ))}
            </div>
          )}

          <label className="block my-0">
            Giải thích đáp án
            <textarea
              rows={2}
              className="w-full"
              aria-label="Giải thích đáp án"
              value={form.giai_thich}
              onChange={(e) => setForm({ ...form, giai_thich: e.target.value })}
            />
          </label>

          {changedLabels.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5 text-xs">
              <strong className="text-emerald-800">
                Đang thay đổi so với bản cũ:
              </strong>
              {changedLabels.map((lbl) => (
                <span key={lbl} className="chip">
                  {lbl}
                </span>
              ))}
            </div>
          )}

          {errorMsg && <p role="alert">{errorMsg}</p>}

          <div className="flex justify-end gap-2 pt-2">
            <button type="button" onClick={close}>
              Hủy
            </button>
            <button
              type="submit"
              className="primary"
              disabled={saving || isLocked}
              title={isLocked ? "Hãy mở khóa câu hỏi trước khi lưu" : ""}
            >
              {saving ? "Đang lưu…" : "Lưu chỉnh sửa"}
            </button>
          </div>
        </form>
      </div>
    </Modal>
  );
}

function AddQuestionPickerModal({
  existingMas,
  close,
  onAdded,
}: {
  existingMas: Set<string>;
  close: () => void;
  onAdded: () => void;
}) {
  const { base, state, toast } = useApp();
  const [kw, setKw] = useState("");
  const [mod, setMod] = useState("");
  const [bloom, setBloom] = useState("");
  const [appliedParams, setAppliedParams] = useState("page=1&page_size=50");
  const [picked, setPicked] = useState<string[]>([]);
  const [reason, setReason] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const bankQuery = useRead(base + "/bank/questions?" + appliedParams);

  useEffect(() => {
    const sp = new URLSearchParams({ page: "1", page_size: "50" });
    if (kw.trim()) sp.set("query", kw.trim());
    if (mod) sp.set("module_id", mod);
    if (bloom) sp.set("bloom", bloom);
    setAppliedParams(sp.toString());
  }, [mod, bloom]);

  function toggle(ma: string) {
    setPicked((prev) =>
      prev.includes(ma) ? prev.filter((x) => x !== ma) : [...prev, ma],
    );
  }

  async function confirmAdd() {
    if (picked.length === 0) return;
    setSubmitting(true);
    try {
      await api(base + "/acceptance/revision-questions", "POST", {
        question_mas: picked,
        reason: reason.trim(),
      });
      toast(`Đã thêm ${picked.length} câu vào danh sách cần chỉnh sửa`);
      onAdded();
      close();
    } catch (e: any) {
      toast(e?.message || "Không thêm được câu hỏi.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <Modal title="Thêm câu cần chỉnh sửa" close={close}>
      <div className="space-y-3 min-w-[min(90vw,720px)]">
        <form
          className="flex flex-wrap gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            const sp = new URLSearchParams({ page: "1", page_size: "50" });
            if (kw.trim()) sp.set("query", kw.trim());
            if (mod) sp.set("module_id", mod);
            if (bloom) sp.set("bloom", bloom);
            setAppliedParams(sp.toString());
          }}
        >
          <input
            aria-label="Tìm câu hỏi trong ngân hàng"
            className="flex-1 min-w-[180px]"
            placeholder="Nhập mã câu (vd C1-1-001) hoặc từ khóa…"
            value={kw}
            onChange={(e) => setKw(e.target.value)}
          />
          <select
            aria-label="Lọc module"
            value={mod}
            onChange={(e) => setMod(e.target.value)}
          >
            <option value="">Tất cả module</option>
            {(state.syllabus?.modules || []).map((m: Row) => (
              <option key={m.id || m.module_code} value={m.id || m.module_code}>
                {m.id || m.module_code} · {m.ten}
              </option>
            ))}
          </select>
          <select
            aria-label="Lọc Bloom"
            value={bloom}
            onChange={(e) => setBloom(e.target.value)}
          >
            <option value="">Tất cả Bloom</option>
            {S.BloomLevel.enum.map((b: string) => (
              <option key={b} value={b}>
                {label(b)}
              </option>
            ))}
          </select>
          <button type="submit">
            <Search size={14} />
            Tìm
          </button>
        </form>

        <label className="block my-0">
          Lý do / Yêu cầu chỉnh sửa (tùy chọn)
          <input
            className="w-full"
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            placeholder="VD: Chuẩn hóa diễn đạt hoặc bổ sung giải thích đáp án"
          />
        </label>

        <div className="max-h-[340px] overflow-auto border border-slate-200 rounded-lg">
          <Load q={bankQuery}>
            {(data: Row) => {
              const items: Row[] = data?.items || [];
              if (items.length === 0) {
                return (
                  <p className="p-4 text-sm text-slate-600 m-0">
                    Không tìm thấy câu hỏi phù hợp.
                  </p>
                );
              }
              return (
                <table className="diffTable">
                  <thead>
                    <tr>
                      <th className="w-10">Chọn</th>
                      <th>Mã câu</th>
                      <th>Nội dung</th>
                      <th>Trạng thái</th>
                    </tr>
                  </thead>
                  <tbody>
                    {items.map((it: Row) => {
                      const already = existingMas.has(it.ma);
                      const checked = picked.includes(it.ma);
                      return (
                        <tr key={it.ma}>
                          <td>
                            <input
                              type="checkbox"
                              aria-label={"Chọn câu " + it.ma}
                              checked={checked}
                              disabled={already}
                              onChange={() => toggle(it.ma)}
                            />
                          </td>
                          <td className="font-mono text-xs whitespace-nowrap">
                            <div>{it.ma}</div>
                            <small>
                              {it.module_id} · {label(it.bloom)}
                            </small>
                          </td>
                          <td className="text-sm">{it.noi_dung}</td>
                          <td className="whitespace-nowrap">
                            {already ? (
                              <span className="chip">Đã có trong DS</span>
                            ) : (
                              <small>{label(it.status)}</small>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              );
            }}
          </Load>
        </div>

        <div className="flex justify-end gap-2">
          <button type="button" onClick={close}>
            Đóng
          </button>
          <button
            type="button"
            className="primary"
            disabled={picked.length === 0 || submitting}
            onClick={confirmAdd}
          >
            {submitting
              ? "Đang thêm…"
              : `Thêm ${picked.length} câu vào danh sách`}
          </button>
        </div>
      </div>
    </Modal>
  );
}

const MATCH_BY_LABEL: Record<string, string> = {
  ma: "Khớp mã",
  exact_stem: "Khớp nội dung",
  similar_stem: "Tương đồng",
};

function CompareQuestionsFileModal({
  close,
  onCompared,
}: {
  close: () => void;
  onCompared: () => void;
}) {
  const { base, toast } = useApp();
  const [file, setFile] = useState<File | null>(null);
  const [autoAdd, setAutoAdd] = useState(true);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [result, setResult] = useState<Row | null>(null);
  const [applyingMa, setApplyingMa] = useState<string | null>(null);
  const [appliedMas, setAppliedMas] = useState<Record<string, boolean>>({});

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!file) {
      setErr("Vui lòng chọn tệp danh sách câu hỏi & đáp án.");
      return;
    }
    setBusy(true);
    setErr("");
    try {
      const fd = new FormData();
      fd.append("file", file);
      fd.append("auto_add_targets", String(autoAdd));
      const res = await api(
        base + "/acceptance/revision-questions/compare-file",
        "POST",
        fd,
      );
      setResult(res);
      setAppliedMas({});
      onCompared();
      toast(
        `Đã đối chiếu ${res.total_in_file} câu · khác ${res.changed_count} câu · thêm mới ${res.added_target_mas?.length || 0} câu vào DS chỉnh sửa`,
      );
    } catch (error: any) {
      setErr(error?.message || "Không thể đối chiếu tệp câu hỏi.");
    } finally {
      setBusy(false);
    }
  }

  async function applyFromFile(item: Row) {
    const fq: Row = item.file_question || {};
    const oldQ: Row = item.old_question || {};
    const isMcq = (fq.loai || oldQ.loai) === "trac_nghiem";
    setApplyingMa(item.ma);
    setErr("");
    try {
      const payload: Row = {
        noi_dung: String(fq.noi_dung ?? oldQ.noi_dung ?? "").trim(),
        bloom: oldQ.bloom || fq.bloom || "nho",
        clo_ids: Array.isArray(oldQ.clo_ids) ? oldQ.clo_ids : [],
        giai_thich: String(fq.giai_thich ?? oldQ.giai_thich ?? "").trim(),
      };
      if (isMcq) {
        payload.phuong_an = normalizeOptions(fq.phuong_an || oldQ.phuong_an);
        payload.dap_an_dung = String(
          fq.dap_an_dung || oldQ.dap_an_dung || "A",
        )
          .trim()
          .toUpperCase();
        payload.co_dinh = Array.isArray(fq.co_dinh)
          ? fq.co_dinh
          : Array.isArray(oldQ.co_dinh)
            ? oldQ.co_dinh
            : [];
      } else {
        payload.diem = Number(fq.diem ?? oldQ.diem ?? 2.0);
        payload.huong_dan_cham = normalizeRubric(
          fq.huong_dan_cham || oldQ.huong_dan_cham,
        );
      }
      await api(
        base + "/bank/questions/" + encodeURIComponent(item.ma),
        "PUT",
        payload,
      );
      setAppliedMas((prev) => ({ ...prev, [item.ma]: true }));
      onCompared();
      toast("Đã áp dụng nội dung từ tệp cho câu " + item.ma);
    } catch (error: any) {
      setErr(error?.message || "Không thể áp dụng nội dung từ tệp.");
    } finally {
      setApplyingMa(null);
    }
  }

  return (
    <Modal title="Tải file câu hỏi & đáp án để đối chiếu" close={close}>
      <div className="space-y-3 min-w-[min(92vw,780px)]">
        <p className="text-sm m-0 text-slate-700">
          Hỗ trợ tệp <strong>.docx, .xlsx, .csv, .json, .txt</strong>. Hệ thống
          so sánh với các câu hỏi hiện có (không tự ghi đè ngân hàng) và tự động
          thêm những câu khác bản cũ vào bảng câu hỏi cần chỉnh sửa.
        </p>

        <form onSubmit={submit} className="space-y-2">
          <div className="flex flex-wrap items-center gap-2">
            <input
              type="file"
              aria-label="Chọn tệp câu hỏi để đối chiếu"
              accept=".docx,.xlsx,.csv,.json,.txt"
              onChange={(e) => setFile(e.target.files?.[0] || null)}
            />
            <button type="submit" className="primary" disabled={busy || !file}>
              <Upload size={14} />
              {busy ? "Đang đối chiếu…" : "So sánh với câu cũ"}
            </button>
          </div>
          <label className="inline-flex items-center gap-2 text-sm my-0">
            <input
              type="checkbox"
              checked={autoAdd}
              onChange={(e) => setAutoAdd(e.target.checked)}
            />
            Tự động thêm các câu khác bản cũ vào danh sách cần chỉnh sửa
          </label>
        </form>

        {err && <p role="alert">{err}</p>}

        {result && (
          <div className="space-y-3">
            <div className="grid grid-cols-2 sm:grid-cols-5 gap-2 text-center text-xs">
              <div className="rounded-lg border border-slate-200 bg-slate-50 p-2">
                <div className="text-slate-500">Tổng trong tệp</div>
                <strong className="text-base">{result.total_in_file}</strong>
              </div>
              <div className="rounded-lg border border-slate-200 bg-slate-50 p-2">
                <div className="text-slate-500">Khớp câu cũ</div>
                <strong className="text-base">{result.matched_count}</strong>
              </div>
              <div className="rounded-lg border border-amber-200 bg-amber-50 p-2">
                <div className="text-amber-800">Khác nhau</div>
                <strong className="text-base text-amber-900">
                  {result.changed_count}
                </strong>
              </div>
              <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-2">
                <div className="text-emerald-800">Giống bản cũ</div>
                <strong className="text-base text-emerald-900">
                  {result.unchanged_count}
                </strong>
              </div>
              <div className="rounded-lg border border-slate-200 bg-slate-50 p-2">
                <div className="text-slate-500">Chưa khớp</div>
                <strong className="text-base">{result.unmatched_count}</strong>
              </div>
            </div>

            {Array.isArray(result.warnings) && result.warnings.length > 0 && (
              <div className="rounded-lg border border-amber-200 bg-amber-50 p-2 text-xs text-amber-900">
                {result.warnings.map((w: string, i: number) => (
                  <div key={i}>{w}</div>
                ))}
              </div>
            )}

            {Array.isArray(result.changed_items) &&
            result.changed_items.length > 0 ? (
              <div className="space-y-2 max-h-[380px] overflow-auto pr-1">
                {result.changed_items.map((it: Row) => {
                  const isApplied = Boolean(appliedMas[it.ma]);
                  return (
                    <div
                      key={it.ma}
                      className="rounded-lg border border-slate-200 p-3 space-y-2"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <strong className="font-mono text-xs">{it.ma}</strong>
                          <span className="chip">
                            {MATCH_BY_LABEL[it.match_by] || it.match_by}
                          </span>
                          {it.added_to_targets && (
                            <span className="rounded bg-emerald-50 px-2 py-0.5 text-xs text-emerald-800">
                              Đã thêm vào DS chỉnh sửa
                            </span>
                          )}
                          {!it.added_to_targets &&
                            it.already_in_revision_list && (
                              <span className="chip">Đã có trong DS</span>
                            )}
                          {(it.changes || []).map((c: Row, i: number) => (
                            <span key={i} className="chip">
                              {c.label || c.field}
                            </span>
                          ))}
                        </div>
                        {it.is_locked ? (
                          <span className="text-xs text-amber-800 inline-flex items-center gap-1">
                            <Lock size={12} />
                            Đang khóa — hãy mở khóa ở bảng ngoài trước khi áp
                            dụng
                          </span>
                        ) : (
                          <button
                            type="button"
                            className="primary"
                            disabled={applyingMa === it.ma || isApplied}
                            onClick={() => applyFromFile(it)}
                          >
                            {isApplied
                              ? "Đã áp dụng"
                              : applyingMa === it.ma
                                ? "Đang áp dụng…"
                                : "Áp dụng từ tệp"}
                          </button>
                        )}
                      </div>
                      <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                        <div className="diffBefore rounded-md p-2">
                          <div className="text-[11px] font-semibold uppercase mb-1">
                            Bản cũ (trong ngân hàng)
                          </div>
                          <QuestionContentPreview
                            item={it.old_question || {}}
                            compact={true}
                          />
                        </div>
                        <div className="diffAfter rounded-md p-2">
                          <div className="text-[11px] font-semibold uppercase mb-1">
                            Trong tệp tải lên
                          </div>
                          <QuestionContentPreview
                            item={it.file_question || {}}
                            compact={true}
                          />
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            ) : (
              <p className="text-sm text-emerald-800 m-0">
                Không phát hiện khác biệt nào so với các câu hỏi cũ đã khớp.
              </p>
            )}

            {Array.isArray(result.unmatched_items) &&
              result.unmatched_items.length > 0 && (
                <details className="rounded-lg border border-slate-200 p-2 text-xs">
                  <summary className="cursor-pointer font-medium">
                    Xem {result.unmatched_items.length} câu trong tệp chưa khớp
                    câu cũ nào
                  </summary>
                  <ul className="mt-2 mb-0 pl-4 space-y-1 text-slate-700">
                    {result.unmatched_items.map((u: Row, i: number) => (
                      <li key={i}>
                        {u.source_code && (
                          <strong className="font-mono mr-1">
                            [{u.source_code}]
                          </strong>
                        )}
                        {u.noi_dung}
                      </li>
                    ))}
                  </ul>
                </details>
              )}
          </div>
        )}

        <div className="flex justify-end">
          <button type="button" onClick={close}>
            Đóng
          </button>
        </div>
      </div>
    </Modal>
  );
}

export default function RevisionQuestionsSection() {
  const { base, write, review, admin, openAssistant } = useApp();
  const qc = useQueryClient();
  const listPath = base + "/acceptance/revision-questions";
  const q = useRead(listPath);
  const m = useSend();
  const canUnlock = write || review || admin;

  const [pickerOpen, setPickerOpen] = useState(false);
  const [compareOpen, setCompareOpen] = useState(false);
  const [editing, setEditing] = useState<Row | null>(null);
  const [unlockingTarget, setUnlockingTarget] = useState<Row | null>(null);

  function refreshAll() {
    qc.invalidateQueries({ predicate: (qy) => qy.queryKey[0] != "/auth/me" });
  }

  return (
    <section>
      <Load q={q}>
        {(data: Row) => {
          const items: Row[] = data?.items || [];
          const existingMas = new Set(items.map((it) => String(it.ma)));
          return (
            <>
              <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
                <div>
                  <h2 className="mb-1">
                    Bảng câu hỏi cần chỉnh sửa (theo ý kiến Hội đồng)
                  </h2>
                  <small>
                    Tổng: <strong>{items.length}</strong> câu · Đã chỉnh sửa so
                    với bản gốc: <strong>{data?.modified_count ?? 0}</strong>/
                    {items.length} câu. Hệ thống tự động gom mã câu từ BM-02,
                    BM-03, BM-04 và câu cần kiểm tra.
                  </small>
                </div>
                {write && (
                  <div className="flex flex-wrap gap-2">
                    <button type="button" onClick={() => setCompareOpen(true)}>
                      <Upload size={15} />
                      Tải file câu hỏi để đối chiếu
                    </button>
                    <button
                      type="button"
                      className="primary"
                      onClick={() => setPickerOpen(true)}
                    >
                      <Plus size={15} />
                      Thêm câu cần chỉnh sửa
                    </button>
                  </div>
                )}
              </div>

              {items.length === 0 ? (
                <p className="m-0 text-sm text-slate-600">
                  Chưa có câu hỏi nào được nhắc tới trong ý kiến Hội đồng
                  (BM-02/BM-03/BM-04). Bạn có thể bấm{" "}
                  <strong>Thêm câu cần chỉnh sửa</strong> để tự chọn câu hỏi từ
                  ngân hàng và chỉnh sửa (có AI hỗ trợ).
                </p>
              ) : (
                <div className="overflow-auto">
                  <table className="diffTable">
                    <thead>
                      <tr>
                        <th>Mã câu</th>
                        <th>Nội dung &amp; Đáp án</th>
                        <th>Ý kiến Hội đồng / Nguồn</th>
                        <th>Trạng thái</th>
                        <th>Thao tác</th>
                      </tr>
                    </thead>
                    <tbody>
                      {items.map((it: Row) => {
                        const firstTt =
                          Array.isArray(it.revision_item_tts) &&
                          it.revision_item_tts.length > 0
                            ? it.revision_item_tts[0]
                            : undefined;
                        const hasDiff = Boolean(
                          it.has_changed_vs_baseline && it.baseline_question,
                        );
                        return (
                          <tr key={it.ma}>
                            <td className="whitespace-nowrap">
                              <div className="font-mono font-semibold text-xs">
                                {it.ma}
                              </div>
                              <small>
                                {it.module_id} · {label(it.bloom)}
                              </small>
                            </td>
                            <td className="min-w-[290px]">
                              {hasDiff ? (
                                <div className="space-y-2">
                                  <div className="diffBefore rounded-md p-2">
                                    <div className="text-[11px] font-semibold uppercase mb-1">
                                      Nội dung cũ (trước chỉnh sửa)
                                    </div>
                                    <QuestionContentPreview
                                      item={{
                                        ...it.baseline_question,
                                        loai: it.baseline_question.loai || it.loai,
                                      }}
                                      compact={true}
                                    />
                                  </div>
                                  <div className="diffAfter rounded-md p-2">
                                    <div className="text-[11px] font-semibold uppercase mb-1">
                                      Nội dung sau chỉnh sửa (hiện tại)
                                    </div>
                                    <QuestionContentPreview
                                      item={it}
                                      compact={true}
                                    />
                                  </div>
                                  {Array.isArray(it.baseline_changes) &&
                                    it.baseline_changes.length > 0 && (
                                      <div className="flex flex-wrap gap-1">
                                        {it.baseline_changes.map((c: Row, i: number) => (
                                          <span key={i} className="chip">
                                            {c.label || c.field}
                                          </span>
                                        ))}
                                      </div>
                                    )}
                                </div>
                              ) : (
                                <QuestionContentPreview item={it} />
                              )}
                            </td>
                            <td className="min-w-[200px]">
                              <div className="flex flex-wrap gap-1 mb-1">
                                {(it.sources || []).map((s: string) => (
                                  <span key={s} className="chip">
                                    {s}
                                  </span>
                                ))}
                              </div>
                              {Array.isArray(it.council_comments) &&
                                it.council_comments.length > 0 && (
                                  <ul className="m-0 pl-4 text-xs text-slate-700 space-y-0.5">
                                    {it.council_comments.map(
                                      (c: string, i: number) => (
                                        <li key={i}>{c}</li>
                                      ),
                                    )}
                                  </ul>
                                )}
                            </td>
                            <td className="whitespace-nowrap">
                              <div className="flex flex-col gap-1 items-start">
                                <span
                                  className={
                                    "rounded-lg px-2 py-1 text-xs font-medium " +
                                    (it.has_changed_vs_baseline
                                      ? "bg-emerald-50 text-emerald-800"
                                      : "bg-slate-100 text-slate-700")
                                  }
                                >
                                  {it.has_changed_vs_baseline
                                    ? "Đã chỉnh sửa"
                                    : "Chờ chỉnh sửa"}
                                </span>
                                {it.is_locked && (
                                  <span className="inline-flex items-center gap-1 rounded-lg bg-amber-50 px-2 py-1 text-xs text-amber-800">
                                    <Lock size={12} />
                                    Đang khóa
                                  </span>
                                )}
                              </div>
                            </td>
                            <td className="whitespace-nowrap">
                              <div className="flex flex-col gap-1">
                                {it.is_locked && canUnlock && (
                                  <button
                                    type="button"
                                    className="primary"
                                    onClick={() => setUnlockingTarget(it)}
                                  >
                                    <Unlock size={14} />
                                    Mở khóa
                                  </button>
                                )}
                                {write && (
                                  <>
                                    <button
                                      type="button"
                                      onClick={() => setEditing(it)}
                                    >
                                      <Pencil size={14} />
                                      Chỉnh sửa
                                    </button>
                                    <button
                                      type="button"
                                      onClick={() =>
                                        openAssistant?.({
                                          text:
                                            "Chỉnh sửa câu " +
                                            it.ma +
                                            (it.council_comments?.length
                                              ? " theo góp ý: " +
                                                it.council_comments.join("; ")
                                              : ""),
                                          mode: "bank",
                                          questionMas: [it.ma],
                                          revisionItemTt: firstTt,
                                        })
                                      }
                                    >
                                      <Sparkles size={14} />
                                      AI đề xuất
                                    </button>
                                    {it.is_manual && (
                                      <button
                                        type="button"
                                        disabled={m.isPending}
                                        onClick={() =>
                                          m.mutate({
                                            path:
                                              listPath +
                                              "/" +
                                              encodeURIComponent(it.ma),
                                            method: "DELETE",
                                          })
                                        }
                                      >
                                        <Trash2 size={14} />
                                        Bỏ khỏi DS
                                      </button>
                                    )}
                                  </>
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

              {pickerOpen && (
                <AddQuestionPickerModal
                  existingMas={existingMas}
                  close={() => setPickerOpen(false)}
                  onAdded={refreshAll}
                />
              )}

              {compareOpen && (
                <CompareQuestionsFileModal
                  close={() => setCompareOpen(false)}
                  onCompared={refreshAll}
                />
              )}

              {editing && (
                <QuestionEditModal
                  q={editing}
                  close={() => setEditing(null)}
                  onSaved={refreshAll}
                />
              )}

              {unlockingTarget && (
                <UnlockQuestionModal
                  q={unlockingTarget}
                  close={() => setUnlockingTarget(null)}
                  onUnlocked={refreshAll}
                />
              )}
            </>
          );
        }}
      </Load>
    </section>
  );
}
