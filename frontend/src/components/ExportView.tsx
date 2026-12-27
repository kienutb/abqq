import { Download, ClipboardCheck } from "lucide-react";
import { Info, Load, useApp, useRead, useSend, type Row } from "../ui";
export default function ExportView() {
  const { base, admin, roles, write } = useApp(),
    path = base + "/export/",
    q = useRead(path + "modules-bloom-summary"),
    r = useRead(base + "/acceptance/reviews"),
    verify = useSend(),
    download = useSend();
  const link = (url: string, title: string, file: string) => (
    <button
      key={url}
      className={url.endsWith("acceptance-bundle") ? "primary" : ""}
      disabled={download.isPending}
      onClick={() => download.mutate({ path: url, method: "GET", file })}
    >
      <Download />
      {title}
    </button>
  );
  return (
    <>
      <section>
        <div className="heading checkExport">
          <div>
            <h2>Kiểm tra hồ sơ</h2>
            <p>
              Đối chiếu ma trận, câu hỏi và những mục còn thiếu trước khi tải
              tệp.
            </p>
          </div>
          <button
            className="primary"
            onClick={() => verify.mutate({ path: path + "verify" })}
            disabled={verify.isPending}
          >
            <ClipboardCheck />
            Kiểm định trước xuất bản
          </button>
        </div>
        {verify.data && (
          <>
            <h2>
              {verify.data.is_ready_for_release
                ? "Đủ điều kiện"
                : "Chưa đủ điều kiện"}
            </h2>
            {verify.data.n13_checks?.map((x: Row) => (
              <p
                key={x.code}
                className={x.passed ? "text-emerald-700" : "text-red-700"}
              >
                {x.passed ? "Đạt" : "Chưa đạt"} · {x.label} · {x.detail}
              </p>
            ))}
            <Info
              value={{
                bm01_verification: verify.data.bm01_verification,
                questions_verification: verify.data.questions_verification,
                missing_items: verify.data.missing_items,
              }}
            />
          </>
        )}
      </section>
      <section>
        <h2>Hồ sơ nghiệm thu</h2>
        {["bm01", "bm03", "bm04"].map((k, i) =>
          link(
            path + k,
            "BM-" +
              k.slice(2) +
              " · " +
              ["Ma trận", "Biên bản", "Giải trình"][i],
            k + ".docx",
          ),
        )}
        <Load q={r}>
          {(list) =>
            list.map((x: Row) =>
              link(
                path + "bm02/" + x.id,
                "BM-02 · " + x.reviewer_name,
                "BM02-" + x.id + ".docx",
              ),
            )
          }
        </Load>
        {link(
          path + "acceptance-bundle",
          "Tải trọn bộ hồ sơ nghiệm thu",
          "HoSo.zip",
        )}
        {(admin || (write && roles.includes("chu_tri"))) &&
          link(
            base + "/backup/export",
            "Sao lưu JSON · SHA-256",
            "backup.json",
          )}
      </section>
      <section>
        <h2>Ngân hàng câu hỏi</h2>
        <p>
          Cột “Loại câu” để trống theo quy ước Trường. Tác giả trong thuộc tính
          Word · Phan Trung Kiên.
        </p>
        {link(path + "questions", "Tải câu hỏi Word", "CauHoi.docx")}
        {link(
          path + "modules-bloom-zip",
          "Tải ZIP theo module và Bloom",
          "Modules.zip",
        )}
        <Load q={q}>
          {(v) => (
            <table>
              <thead>
                <tr>
                  <th>Module</th>
                  <th>Bloom</th>
                  <th>Số câu</th>
                  <th>Tệp</th>
                </tr>
              </thead>
              <tbody>
                {v.cells.map((x: Row) => (
                  <tr key={x.module_id + x.bloom_level}>
                    <td>{x.module_name}</td>
                    <td>{x.bloom_name}</td>
                    <td>{x.question_count}</td>
                    <td>
                      {x.question_count > 0 &&
                        link(
                          path +
                            "module-bloom?" +
                            new URLSearchParams({
                              module_id: x.module_id,
                              bloom_level: x.bloom_level,
                            }),
                          "Tải xuống",
                          x.filename,
                        )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Load>
      </section>
    </>
  );
}
