import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useApp, useRead, useSend, Load, Editor, Info } from "../ui";
export default function Syllabus() {
  const { id, base, write } = useApp(),
    path = "/syllabus/" + id,
    q = useRead(id ? path : ""),
    m = useSend(),
    nav = useNavigate(),
    [sample, set] = useState("");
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
            <Editor
              type="Syllabus"
              initial={v}
              path={path}
              disabled={!write}
              submit="Lưu đề cương"
            />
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
      <h1>Tạo học phần từ đề cương</h1>
      <p>
        Chọn tệp PDF, DOCX hoặc dùng đề cương mẫu. Bạn có thể kiểm tra thông tin
        trước khi xác nhận.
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
          for (const k of [
            "sync_bank_if_empty",
            "replace_existing_bank",
            "allow_overwrite",
          ])
            data.set(k, String(data.has(k)));
          m.mutate(
            sample
              ? {
                  path:
                    "/syllabus/sample?sample_name=" +
                    encodeURIComponent(sample) +
                    "&allow_overwrite=" +
                    data.get("allow_overwrite"),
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
            Đề cương
            <input type="file" name="file" accept=".docx,.pdf" required />
          </label>
        )}
        <fieldset className="fields">
          <legend>Tệp đính kèm (không bắt buộc)</legend>
          <label>
            BM-01
            <input type="file" name="bm01_file" accept=".docx" />
          </label>
          <label>
            Ngân hàng có sẵn
            <input type="file" name="bank_file" />
          </label>
        </fieldset>
        <label>
          <input type="checkbox" name="sync_bank_if_empty" value="true" />
          Đồng bộ nếu ngân hàng trống
        </label>
        <label>
          <input type="checkbox" name="replace_existing_bank" value="true" />
          Thay ngân hàng hiện có
        </label>
        <label>
          <input type="checkbox" name="allow_overwrite" value="true" />
          Cho phép ghi đè học phần trùng mã
        </label>
        <button disabled={m.isPending} className="primary">
          Phân tích đề cương
        </button>
        {m.error && <p role="alert">{m.error.message}</p>}
      </form>
    </section>
  );
}
