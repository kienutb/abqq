import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Plus, Trash2 } from "lucide-react";
import { useApp, useRead, useSend, Load, Info, type Row } from "../ui";

function SyllabusTableEditor({
  initial,
  path,
  disabled,
}: {
  initial: Row;
  path: string;
  disabled: boolean;
}) {
  const m = useSend();
  const [form, setForm] = useState<Row>(() => ({
    ma_hoc_phan: initial.ma_hoc_phan || "",
    ten_hoc_phan: initial.ten_hoc_phan || "",
    so_tin_chi: initial.so_tin_chi ?? 3,
    doi_tuong: initial.doi_tuong || "",
    hinh_thuc_thi: initial.hinh_thuc_thi || "",
    thoi_gian_thi_phut: initial.thoi_gian_thi_phut ?? "",
    clos: Array.isArray(initial.clos) ? initial.clos : [],
    modules: Array.isArray(initial.modules) ? initial.modules : [],
    warnings: Array.isArray(initial.warnings) ? initial.warnings : [],
  }));

  useEffect(() => {
    setForm({
      ma_hoc_phan: initial.ma_hoc_phan || "",
      ten_hoc_phan: initial.ten_hoc_phan || "",
      so_tin_chi: initial.so_tin_chi ?? 3,
      doi_tuong: initial.doi_tuong || "",
      hinh_thuc_thi: initial.hinh_thuc_thi || "",
      thoi_gian_thi_phut: initial.thoi_gian_thi_phut ?? "",
      clos: Array.isArray(initial.clos) ? initial.clos : [],
      modules: Array.isArray(initial.modules) ? initial.modules : [],
      warnings: Array.isArray(initial.warnings) ? initial.warnings : [],
    });
  }, [initial]);

  const clos: Row[] = form.clos || [];
  const modules: Row[] = form.modules || [];
  const allCloIds = clos.map((c) => String(c.id || "").trim()).filter(Boolean);
  const totalHours = modules.reduce(
    (sum, mod) => sum + (Number(mod.so_tiet) || 0),
    0,
  );

  function updateClo(idx: number, patch: Row) {
    setForm((prev) => ({
      ...prev,
      clos: prev.clos.map((c: Row, i: number) =>
        i === idx ? { ...c, ...patch } : c,
      ),
    }));
  }

  function updateModule(idx: number, patch: Row) {
    setForm((prev) => ({
      ...prev,
      modules: prev.modules.map((mod: Row, i: number) =>
        i === idx ? { ...mod, ...patch } : mod,
      ),
    }));
  }

  function toggleModuleClo(idx: number, cloId: string) {
    const cur: string[] = Array.isArray(modules[idx]?.clo_ids)
      ? modules[idx].clo_ids
      : [];
    const next = cur.includes(cloId)
      ? cur.filter((x) => x !== cloId)
      : [...cur, cloId];
    updateModule(idx, { clo_ids: next });
  }

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        const payload = {
          ma_hoc_phan: String(form.ma_hoc_phan || "").trim(),
          ten_hoc_phan: String(form.ten_hoc_phan || "").trim(),
          so_tin_chi: Number(form.so_tin_chi) || 1,
          doi_tuong: String(form.doi_tuong || "").trim() || null,
          hinh_thuc_thi: String(form.hinh_thuc_thi || "").trim() || null,
          thoi_gian_thi_phut:
            form.thoi_gian_thi_phut === "" || form.thoi_gian_thi_phut == null
              ? null
              : Number(form.thoi_gian_thi_phut),
          clos: clos.map((c, i) => ({
            id: String(c.id || `CLO${i + 1}`).trim(),
            noi_dung: String(c.noi_dung || "").trim(),
          })),
          modules: modules.map((mod, i) => ({
            id: String(mod.id || `M${i + 1}`).trim(),
            ten: String(mod.ten || "").trim(),
            so_tiet: Math.max(1, Number(mod.so_tiet) || 1),
            clo_ids: Array.isArray(mod.clo_ids) ? mod.clo_ids : [],
            noi_dung: String(mod.noi_dung || "").trim(),
            ma_kien_thuc: String(mod.ma_kien_thuc || `C${i + 1}`).trim(),
            nguon_chuong: Array.isArray(mod.nguon_chuong)
              ? mod.nguon_chuong.map((x: any) => String(x).trim()).filter(Boolean)
              : String(mod.nguon_chuong || "")
                  .split(",")
                  .map((x) => x.trim())
                  .filter(Boolean),
          })),
          warnings: form.warnings || [],
        };
        m.mutate({ path, method: "PUT", data: payload });
      }}
    >
      <fieldset disabled={disabled || m.isPending}>
        <section>
          <h2>Thông tin chung học phần</h2>
          <div className="fields">
            <label>
              Mã học phần
              <input
                required
                value={form.ma_hoc_phan}
                onChange={(e) =>
                  setForm((p) => ({ ...p, ma_hoc_phan: e.target.value }))
                }
              />
            </label>
            <label>
              Tên học phần
              <input
                required
                value={form.ten_hoc_phan}
                onChange={(e) =>
                  setForm((p) => ({ ...p, ten_hoc_phan: e.target.value }))
                }
              />
            </label>
            <label>
              Số tín chỉ
              <input
                type="number"
                min={1}
                max={10}
                required
                value={form.so_tin_chi}
                onChange={(e) =>
                  setForm((p) => ({ ...p, so_tin_chi: e.target.value }))
                }
              />
            </label>
            <label>
              Đối tượng
              <input
                value={form.doi_tuong}
                onChange={(e) =>
                  setForm((p) => ({ ...p, doi_tuong: e.target.value }))
                }
              />
            </label>
            <label>
              Hình thức thi
              <input
                value={form.hinh_thuc_thi}
                onChange={(e) =>
                  setForm((p) => ({ ...p, hinh_thuc_thi: e.target.value }))
                }
              />
            </label>
            <label>
              Thời gian thi (phút)
              <input
                type="number"
                min={15}
                max={300}
                value={form.thoi_gian_thi_phut}
                onChange={(e) =>
                  setForm((p) => ({ ...p, thoi_gian_thi_phut: e.target.value }))
                }
              />
            </label>
          </div>
        </section>

        <section>
          <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
            <h2 className="mb-0">Chuẩn đầu ra ({clos.length})</h2>
            {!disabled && (
              <button
                type="button"
                onClick={() =>
                  setForm((prev) => ({
                    ...prev,
                    clos: [
                      ...prev.clos,
                      { id: `CLO${prev.clos.length + 1}`, noi_dung: "" },
                    ],
                  }))
                }
              >
                <Plus size={16} />
                Thêm chuẩn đầu ra
              </button>
            )}
          </div>
          <div className="overflow-auto">
            <table className="syllabusTable" aria-label="Bảng chuẩn đầu ra">
              <thead>
                <tr>
                  <th className="w-12">TT</th>
                  <th className="w-28">Mã CLO</th>
                  <th>Nội dung chuẩn đầu ra</th>
                  {!disabled && <th className="w-24">Thao tác</th>}
                </tr>
              </thead>
              <tbody>
                {clos.length === 0 ? (
                  <tr>
                    <td colSpan={disabled ? 3 : 4} className="text-slate-500">
                      Chưa có chuẩn đầu ra nào.
                    </td>
                  </tr>
                ) : (
                  clos.map((c, idx) => (
                    <tr key={idx}>
                      <td>{idx + 1}</td>
                      <td>
                        <input
                          required
                          aria-label={`Mã CLO ${idx + 1}`}
                          value={c.id ?? ""}
                          onChange={(e) =>
                            updateClo(idx, { id: e.target.value })
                          }
                        />
                      </td>
                      <td>
                        <textarea
                          required
                          rows={2}
                          aria-label={`Nội dung CLO ${idx + 1}`}
                          value={c.noi_dung ?? ""}
                          onChange={(e) =>
                            updateClo(idx, { noi_dung: e.target.value })
                          }
                        />
                      </td>
                      {!disabled && (
                        <td>
                          <button
                            type="button"
                            aria-label={`Xóa CLO ${idx + 1}`}
                            onClick={() =>
                              setForm((prev) => ({
                                ...prev,
                                clos: prev.clos.filter(
                                  (_: Row, j: number) => j !== idx,
                                ),
                              }))
                            }
                          >
                            <Trash2 size={15} />
                            Bỏ
                          </button>
                        </td>
                      )}
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </section>

        <section>
          <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
            <div>
              <h2 className="mb-0">Các module ({modules.length})</h2>
              <small>Tổng số tiết: {totalHours}</small>
            </div>
            {!disabled && (
              <button
                type="button"
                onClick={() =>
                  setForm((prev) => ({
                    ...prev,
                    modules: [
                      ...prev.modules,
                      {
                        id: `M${prev.modules.length + 1}`,
                        ma_kien_thuc: `C${prev.modules.length + 1}`,
                        ten: "",
                        so_tiet: 1,
                        clo_ids: allCloIds.slice(0, 1),
                        noi_dung: "",
                        nguon_chuong: [],
                      },
                    ],
                  }))
                }
              >
                <Plus size={16} />
                Thêm module
              </button>
            )}
          </div>
          <div className="overflow-auto">
            <table className="syllabusTable" aria-label="Bảng các module">
              <thead>
                <tr>
                  <th className="w-20">Mã</th>
                  <th className="w-20">Mã KT</th>
                  <th className="min-w-[180px]">Tên module / chương</th>
                  <th className="w-20">Số tiết</th>
                  <th className="min-w-[160px]">CLO liên kết</th>
                  <th className="min-w-[200px]">Nội dung tóm tắt</th>
                  <th className="min-w-[140px]">Nguồn chương</th>
                  {!disabled && <th className="w-24">Thao tác</th>}
                </tr>
              </thead>
              <tbody>
                {modules.length === 0 ? (
                  <tr>
                    <td colSpan={disabled ? 7 : 8} className="text-slate-500">
                      Chưa có module nào.
                    </td>
                  </tr>
                ) : (
                  modules.map((mod, idx) => {
                    const modClos: string[] = Array.isArray(mod.clo_ids)
                      ? mod.clo_ids
                      : [];
                    const nguonVal = Array.isArray(mod.nguon_chuong)
                      ? mod.nguon_chuong.join(", ")
                      : String(mod.nguon_chuong || "");
                    return (
                      <tr key={idx}>
                        <td>
                          <input
                            required
                            aria-label={`Mã module ${idx + 1}`}
                            value={mod.id ?? ""}
                            onChange={(e) =>
                              updateModule(idx, { id: e.target.value })
                            }
                          />
                        </td>
                        <td>
                          <input
                            required
                            aria-label={`Mã kiến thức module ${idx + 1}`}
                            value={mod.ma_kien_thuc ?? ""}
                            onChange={(e) =>
                              updateModule(idx, {
                                ma_kien_thuc: e.target.value,
                              })
                            }
                          />
                        </td>
                        <td>
                          <input
                            required
                            aria-label={`Tên module ${idx + 1}`}
                            value={mod.ten ?? ""}
                            onChange={(e) =>
                              updateModule(idx, { ten: e.target.value })
                            }
                          />
                        </td>
                        <td>
                          <input
                            type="number"
                            min={1}
                            required
                            aria-label={`Số tiết module ${idx + 1}`}
                            value={mod.so_tiet ?? 1}
                            onChange={(e) =>
                              updateModule(idx, {
                                so_tiet: Number(e.target.value),
                              })
                            }
                          />
                        </td>
                        <td>
                          {allCloIds.length > 0 ? (
                            <div className="flex flex-wrap gap-1">
                              {allCloIds.map((cid) => (
                                <button
                                  key={cid}
                                  type="button"
                                  aria-pressed={modClos.includes(cid)}
                                  className={
                                    "cloToggle " +
                                    (modClos.includes(cid) ? "primary" : "")
                                  }
                                  onClick={() => toggleModuleClo(idx, cid)}
                                >
                                  {cid}
                                </button>
                              ))}
                            </div>
                          ) : (
                            <input
                              placeholder="CLO1, CLO2"
                              value={modClos.join(", ")}
                              onChange={(e) =>
                                updateModule(idx, {
                                  clo_ids: e.target.value
                                    .split(",")
                                    .map((x) => x.trim())
                                    .filter(Boolean),
                                })
                              }
                            />
                          )}
                        </td>
                        <td>
                          <textarea
                            rows={2}
                            aria-label={`Nội dung module ${idx + 1}`}
                            value={mod.noi_dung ?? ""}
                            onChange={(e) =>
                              updateModule(idx, { noi_dung: e.target.value })
                            }
                          />
                        </td>
                        <td>
                          <input
                            aria-label={`Nguồn chương module ${idx + 1}`}
                            value={nguonVal}
                            placeholder="Chương 1, Chương 2"
                            onChange={(e) =>
                              updateModule(idx, {
                                nguon_chuong: e.target.value
                                  .split(",")
                                  .map((x) => x.trim())
                                  .filter(Boolean),
                              })
                            }
                          />
                        </td>
                        {!disabled && (
                          <td>
                            <button
                              type="button"
                              aria-label={`Xóa module ${idx + 1}`}
                              onClick={() =>
                                setForm((prev) => ({
                                  ...prev,
                                  modules: prev.modules.filter(
                                    (_: Row, j: number) => j !== idx,
                                  ),
                                }))
                              }
                            >
                              <Trash2 size={15} />
                              Bỏ
                            </button>
                          </td>
                        )}
                      </tr>
                    );
                  })
                )}
              </tbody>
              {modules.length > 0 && (
                <tfoot>
                  <tr>
                    <th colSpan={3}>Tổng cộng ({modules.length} module)</th>
                    <th>{totalHours}</th>
                    <td colSpan={disabled ? 3 : 4}></td>
                  </tr>
                </tfoot>
              )}
            </table>
          </div>
        </section>

        {!disabled && (
          <button type="submit" className="primary">
            {m.isPending ? "Đang lưu…" : "Lưu đề cương"}
          </button>
        )}
        {m.error && <p role="alert">{m.error.message}</p>}
      </fieldset>
    </form>
  );
}

export default function Syllabus() {
  const { id, base, write } = useApp(),
    path = "/syllabus/" + id,
    q = useRead(id ? path : ""),
    m = useSend(),
    nav = useNavigate(),
    [sample, set] = useState(""),
    [createNewVersion, setCreateNewVersion] = useState(true),
    [allowOverwrite, setAllowOverwrite] = useState(false);
  if (id)
    return (
      <Load q={q}>
        {(v) => (
          <>
            <section className="shortcuts">
              <strong>{v.is_confirmed ? "Đã xác nhận" : "Chờ xác nhận"}</strong>
              {["policy", "matrix", "bank"].map((s, i) => (
                <Link key={s} to={base + "/" + s}>
                  {["Chính sách thi", "Ma trận", "Ngân hàng"][i]}
                </Link>
              ))}
              {v.warnings?.length > 0 && <Info value={v.warnings} />}
            </section>
            <SyllabusTableEditor initial={v} path={path} disabled={!write} />
            {write && !v.is_confirmed && (
              <button
                className="primary"
                disabled={m.isPending}
                onClick={() =>
                  m.mutate(
                    { path: path + "/confirm" },
                    { onSuccess: () => nav(base + "/policy") },
                  )
                }
              >
                Xác nhận bản đã lưu
              </button>
            )}
          </>
        )}
      </Load>
    );
  return (
    <section className="intake">
      <h1>Tạo Ngân hàng câu hỏi</h1>
      <p>
        Tải lên Đề cương chi tiết học phần (bắt buộc). Có thể đính kèm thêm
        BM-01 và/hoặc Dữ liệu ngân hàng câu hỏi &amp; đáp án để tự động cập nhật
        Chính sách thi và Ma trận. Nếu trùng mã học phần đã có, hệ thống sẽ tạo
        phiên bản mới để quản lý song song.
      </p>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          const data = new FormData(e.currentTarget);
          for (const input of e.currentTarget.querySelectorAll<HTMLInputElement>(
            "input[type=file]",
          )) {
            const file = input.files?.[0];
            if (file) data.set(input.name, file);
            else data.delete(input.name);
          }
          for (const k of ["sync_bank_if_empty", "replace_existing_bank"])
            data.set(k, String(data.has(k)));
          data.set("create_new_version", String(createNewVersion));
          data.set("allow_overwrite", String(allowOverwrite));
          m.mutate(
            sample
              ? {
                  path:
                    "/syllabus/sample?sample_name=" +
                    encodeURIComponent(sample) +
                    "&allow_overwrite=" +
                    allowOverwrite +
                    "&create_new_version=" +
                    createNewVersion,
                  data,
                }
              : { path: "/syllabus/upload", data },
            { onSuccess: (r) => nav("/courses/" + r.course_id + "/syllabus") },
          );
        }}
      >
        <label>
          Nguồn đề cương
          <select onChange={(e) => set(e.target.value)}>
            <option value="">Tải lên</option>
            {[
              "Test_1TC.docx",
              "Test_2TC.docx",
              "Test_4TC.docx",
              "DE CUONG CHI TIET HOC PHAN - KTDT-DTS.docx",
              "DE CUONG CHI TIET HOC PHAN - KTDT-DTS.pdf",
              "ĐỀ CƯƠNG CHI TIẾT HỌC PHẦN - NLHDH.docx",
              "ĐỀ CƯƠNG CHI TIẾT HỌC PHẦN - NLHDH.pdf",
            ].map((x) => (
              <option key={x} value={x}>
                Mẫu · {x}
              </option>
            ))}
          </select>
        </label>
        {!sample && (
          <label>
            Đề cương chi tiết học phần (bắt buộc)
            <input type="file" name="file" accept=".docx,.pdf" required />
          </label>
        )}
        <label>
          Nhãn phiên bản (tùy chọn)
          <input
            type="text"
            name="version_label"
            maxLength={120}
            placeholder="Ví dụ: HK1 2026-2027 · Trắc nghiệm"
          />
        </label>
        <fieldset className="fields">
          <legend>Tệp đính kèm tự động cập nhật Chính sách thi &amp; Ma trận (tùy chọn)</legend>
          <label>
            Biểu mẫu ma trận BM-01 (.docx, .pdf)
            <input type="file" name="bm01_file" accept=".docx,.pdf" />
          </label>
          <label>
            Dữ liệu ngân hàng câu hỏi &amp; đáp án (.docx, .xlsx, .csv, .json, .txt)
            <input
              type="file"
              name="bank_file"
              accept=".docx,.xlsx,.csv,.json,.txt"
            />
          </label>
        </fieldset>
        <label>
          <input
            type="checkbox"
            name="sync_bank_if_empty"
            value="true"
            defaultChecked
          />
          Tự động đồng bộ ma trận ngân hàng nếu BM-01 thiếu Mục 6
        </label>
        <label>
          <input type="checkbox" name="replace_existing_bank" value="true" />
          Thay thế câu hỏi hiện có khi ghi đè phiên bản cũ
        </label>
        <label>
          <input
            type="checkbox"
            name="create_new_version"
            checked={createNewVersion}
            onChange={(e) => {
              setCreateNewVersion(e.target.checked);
              if (e.target.checked) setAllowOverwrite(false);
            }}
          />
          Tạo phiên bản ngân hàng mới nếu trùng mã học phần đã có
        </label>
        <label>
          <input
            type="checkbox"
            name="allow_overwrite"
            checked={allowOverwrite}
            onChange={(e) => {
              setAllowOverwrite(e.target.checked);
              if (e.target.checked) setCreateNewVersion(false);
            }}
          />
          Ghi đè phiên bản mới nhất khi trùng mã học phần
        </label>
        <button disabled={m.isPending} className="primary">
          Phân tích đề cương
        </button>
        {m.error && <p role="alert">{m.error.message}</p>}
      </form>
    </section>
  );
}
