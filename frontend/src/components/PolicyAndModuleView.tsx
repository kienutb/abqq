import { useState } from "react";
import {
  Fields,
  Info,
  Load,
  Modal,
  S,
  useApp,
  useRead,
  useSend,
  label,
  type Row,
} from "../ui";
const ops: Row = {
  rename: ["Đổi tên", "ModuleRenameOp"],
  add: ["Thêm", "ModuleAddOp"],
  remove: ["Bớt", "ModuleRemoveOp"],
  split: ["Tách", "ModuleSplitOp"],
  merge: ["Gộp", "ModuleMergeOp"],
};
function Operation({
  op,
  mods,
  close,
}: {
  op: string;
  mods: Row[];
  close: () => void;
}) {
  const { base, state } = useApp(),
    [v, set] = useState<Row>(op === "split" ? { parts: [{}, {}] } : {}),
    m = useSend(),
    ids = mods.map((x) => x.id),
    questions = useRead(op === "split" ? base + "/questions" : "");
  const type = ops[op][1],
    options = {
      clo_ids: state.syllabus?.clos?.map((x: Row) => x.id),
      module_ids: ids,
      module_id: ids,
      source_module_id: ids,
      move_questions_to: ids,
      reallocate_hours_to: ids,
      transfer_clos_to: ids,
      question_action: ["block", "move", "archive"],
      reallocate_hours_mode: ["proportional", "manual"],
    };
  return (
    <Modal title={ops[op][0] + " module"} close={close}>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          m.mutate(
            { path: base + "/modules/" + op, data: v },
            { onSuccess: close },
          );
        }}
      >
        <Fields
          type={type}
          value={v}
          set={set}
          options={options}
          omit={Object.keys(S[type].properties).filter(
            (k) =>
              /^part\d|question_reassignments/.test(k) ||
              (k === "manual_hours" && v.reallocate_hours_mode !== "manual"),
          )}
        />
        {op === "split" && (
          <>
            <p>
              Chọn ít nhất hai phần. Có thể chuyển từng câu hoặc để hệ thống đối
              chiếu CLO.
            </p>
            {questions.data
              ?.filter((x: Row) => x.module_id === v.source_module_id)
              .map((x: Row) => (
                <label key={x.ma}>
                  {x.ma}
                  <select
                    onChange={(e) =>
                      set({
                        ...v,
                        question_reassignments: {
                          ...v.question_reassignments,
                          [x.ma]: e.target.value || undefined,
                        },
                      })
                    }
                  >
                    <option value="">Theo CLO</option>
                    {v.parts.map((p: Row, i: number) => (
                      <option key={i} value={"part_" + i}>
                        {p.ten || i + 1}
                      </option>
                    ))}
                  </select>
                </label>
              ))}
          </>
        )}
        <button
          className="primary"
          disabled={
            m.isPending ||
            (op === "split" && v.parts.length < 2) ||
            (op === "merge" && !(v.module_ids?.length >= 2))
          }
        >
          Xác nhận
        </button>
        {m.error?.message}
      </form>
    </Modal>
  );
}
function Policy({ initial }: { initial: Row }) {
  const { base, state, write } = useApp(),
    [dirty, mark] = useState(false),
    [v, set] = useState(initial),
    m = useSend(),
    path = base + "/exam-policy",
    format = v.hinh_thuc,
    credits = state.course?.so_tin_chi,
    times = format === "trac_nghiem" ? [60] : credits > 3 ? [120] : [60, 90];
  const modes =
      format === "tn_ket_hop_tl" ? ["trac_nghiem", "tu_luan"] : [format],
    low = modes.some((k) => {
      const minimum =
        format === "van_dap"
          ? Math.max(credits * 10, 10 * (v.van_dap?.so_cau_moi_phieu ?? 2))
          : format === "trac_nghiem"
            ? credits * 50
            : credits * 3 * (v[k]?.so_cau_moi_de ?? 0);
      return (v.quy_mo_ngan_hang?.[k] ?? 0) < minimum;
    });
  return (
    <section>
      <h2>Quy định đề thi · {v.is_confirmed ? "Đã xác nhận" : "Đề xuất"}</h2>
      {Object.entries(v.nguon || {}).map(([k, x]) => (
        <span className="chip" key={k}>
          {label(k)} · {String(x)}
        </span>
      ))}
      <fieldset disabled={!write || m.isPending} onChange={() => mark(true)}>
        <Fields
          type="ExamConfig"
          value={v}
          set={(next) => {
            if (next.hinh_thuc !== format) {
              for (const k of next.hinh_thuc === "tn_ket_hop_tl"
                ? ["trac_nghiem", "tu_luan"]
                : [next.hinh_thuc])
                if (k && !next[k]) next[k] = {};
              for (const k of S.QuestionType.enum)
                if (
                  k !== next.hinh_thuc &&
                  !(next.hinh_thuc === "tn_ket_hop_tl" && k !== "van_dap")
                )
                  next[k] = null;
            }
            for (const k of modes)
              if (k && next[k] === null && format === next.hinh_thuc)
                next[k] = {};
            set(next);
          }}
          omit={[
            "thoi_gian_lam_bai_phut",
            ...S.QuestionType.enum.filter((k: string) => !modes.includes(k)),
          ]}
        />
        {format === "van_dap" ? (
          <p>Điều 10 · Chuẩn bị 10–15 phút, trả lời 5–10 phút.</p>
        ) : (
          <>
            <label>
              Thời gian theo Điều 10
              <select
                value={
                  times.includes(v.thoi_gian_lam_bai_phut)
                    ? v.thoi_gian_lam_bai_phut
                    : ""
                }
                onChange={(e) =>
                  set({ ...v, thoi_gian_lam_bai_phut: Number(e.target.value) })
                }
              >
                {times.map((t) => (
                  <option key={t} value={t}>
                    {t} phút
                  </option>
                ))}
                <option value="">Khác</option>
              </select>
            </label>
            {!times.includes(v.thoi_gian_lam_bai_phut) && (
              <label className="text-red-700">
                Ngoài thời lượng Điều 10, kiểm tra lại số phút
                <input
                  type="number"
                  value={v.thoi_gian_lam_bai_phut ?? ""}
                  onChange={(e) =>
                    set({
                      ...v,
                      thoi_gian_lam_bai_phut: Number(e.target.value),
                    })
                  }
                />
              </label>
            )}
          </>
        )}
        {low && (
          <p className="text-red-700">
            Dưới mức tối thiểu. Ghi lý do ngoại lệ theo Điều 25.5.
          </p>
        )}
        {m.error && (
          <p role="alert" className="text-red-700">
            {m.error.message}
          </p>
        )}
        <Info value={v.warnings} />
        <button
          disabled={low && !v.ly_do_ngoai_le?.trim()}
          onClick={() =>
            m.mutate(
              { path, method: "PUT", data: { ...v, is_confirmed: false } },
              {
                onSuccess: (r) => {
                  set(r);
                  mark(false);
                },
              },
            )
          }
        >
          Lưu chính sách
        </button>
        <button
          disabled={dirty || (low && !v.ly_do_ngoai_le?.trim())}
          onClick={() =>
            m.mutate(
              { path: path + "/confirm" },
              { onSuccess: (r) => set(r.config) },
            )
          }
        >
          Xác nhận bản đã lưu
        </button>
      </fieldset>
    </section>
  );
}
export default function PolicyAndModule() {
  const { base, write, state } = useApp(),
    p = useRead(base + "/exam-policy"),
    mods = useRead(base + "/modules"),
    [op, set] = useState(""),
    check = useSend();
  return (
    <>
      <Load q={p}>{(v) => <Policy initial={v} />}</Load>
      <Load q={mods}>
        {(list) => (
          <section>
            <h2>Module và độ phủ CLO</h2>
            {write &&
              state.matrices?.bank_matrix?.status !== "approved" &&
              Object.entries(ops).map(([k, x]) => (
                <button key={k} onClick={() => set(k)}>
                  {x[0]}
                </button>
              ))}
            <button
              onClick={() => check.mutate({ path: base + "/modules/validate" })}
            >
              Kiểm tra CLO
            </button>
            {check.data && <Info value={check.data} />}
            <table>
              <thead>
                <tr>
                  {["Mã", "Module", "Tiết", "CLO", "Nguồn chương"].map((x) => (
                    <th key={x}>{x}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {list.map((r: Row) => (
                  <tr key={r.id}>
                    <td>{r.id}</td>
                    <td>{r.ten}</td>
                    <td>{r.so_tiet}</td>
                    <td>{r.clo_ids?.join(", ")}</td>
                    <td>
                      <Info value={r.nguon_chuong} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            {op && <Operation op={op} mods={list} close={() => set("")} />}
          </section>
        )}
      </Load>
    </>
  );
}
