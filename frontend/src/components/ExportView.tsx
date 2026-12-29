import { useState } from "react";
import { Download, ClipboardCheck, FileText, FileSpreadsheet } from "lucide-react";
import { Info, Load, useApp, useRead, useSend, type Row } from "../ui";

export default function ExportView() {
  const { base, admin, roles, write } = useApp(),
    path = base + "/export/",
    [onlyApproved, setOnlyApproved] = useState(true),
    [includeExplanation, setIncludeExplanation] = useState(false),
    summaryQuery = path + "modules-bloom-summary?only_approved=" + String(onlyApproved),
    q = useRead(summaryQuery),
    r = useRead(base + "/acceptance/reviews"),
    verify = useSend(),
    download = useSend();

  const questionsUrl =
    path +
    "questions?" +
    new URLSearchParams({
      only_approved: String(onlyApproved),
      include_explanation: String(includeExplanation),
    }).toString();

  const zipBloomUrl =
    path + "modules-bloom-zip?only_approved=" + String(onlyApproved);

  const link = (
    url: string,
    title: string,
    file: string,
    primary = false,
  ) => (
    <button
      key={url + title}
      type="button"
      className={primary ? "primary" : ""}
      disabled={download.isPending}
      onClick={() => download.mutate({ path: url, method: "GET", file })}
    >
      <Download size={16} />
      {title}
    </button>
  );

  return (
    <>
      <section>
        <div className="heading checkExport">
          <div>
            <h2>Xuất nhanh Hồ sơ BM-NHCHT-01 &amp; Danh sách câu hỏi</h2>
            <p>
              Tải ngay biểu mẫu ma trận BM-NHCHT-01 (.docx) và danh sách câu hỏi
              kèm đáp án theo đúng mẫu Word của Trường (tác giả: Phan Trung
              Kiên).
            </p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-3 mb-3">
          <label className="my-0 inline-flex items-center gap-2 text-sm">
            Phạm vi câu hỏi:
            <select
              aria-label="Phạm vi câu hỏi xuất"
              value={onlyApproved ? "approved" : "all"}
              onChange={(e) => setOnlyApproved(e.target.value === "approved")}
            >
              <option value="approved">Chỉ câu đã duyệt (chuẩn nghiệm thu)</option>
              <option value="all">Tất cả câu đang dùng (gồm bản nháp)</option>
            </select>
          </label>
          <label className="inline text-sm">
            <input
              type="checkbox"
              checked={includeExplanation}
              onChange={(e) => setIncludeExplanation(e.target.checked)}
            />{" "}
            Kèm giải thích đáp án (trắc nghiệm)
          </label>
        </div>
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            className="primary"
            disabled={download.isPending}
            onClick={() =>
              download.mutate({
                path: path + "bm01",
                method: "GET",
                file: "BM-NHCHT-01.docx",
              })
            }
          >
            <FileSpreadsheet size={16} />
            Xuất Hồ sơ BM-NHCHT-01 (.docx)
          </button>
          <button
            type="button"
            className="primary"
            disabled={download.isPending}
            onClick={() =>
              download.mutate({
                path: questionsUrl,
                method: "GET",
                file: "DanhSachCauHoi_DapAn.docx",
              })
            }
          >
            <FileText size={16} />
            Xuất Danh sách câu hỏi và đáp án (.docx)
          </button>
        </div>
      </section>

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
        <div className="flex flex-wrap gap-2">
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
            onlyApproved
              ? path + "acceptance-bundle"
              : path + "acceptance-bundle?only_approved=false",
            "Tải trọn bộ hồ sơ nghiệm thu",
            "HoSo.zip",
            true,
          )}
          {(admin || (write && roles.includes("chu_tri"))) &&
            link(
              base + "/backup/export",
              "Sao lưu JSON · SHA-256",
              "backup.json",
            )}
        </div>
      </section>

      <section>
        <h2>Ngân hàng câu hỏi</h2>
        <p>
          Cột “Loại câu” để trống theo quy ước Trường. Nếu học phần có cả trắc
          nghiệm và tự luận/vấn đáp, hệ thống tự động đóng gói 2 tệp Word trong
          tệp ZIP. Tác giả trong thuộc tính Word · Phan Trung Kiên.
        </p>
        <div className="flex flex-wrap gap-2 mb-3">
          {link(questionsUrl, "Tải câu hỏi Word", "CauHoi.docx")}
          {link(zipBloomUrl, "Tải ZIP theo module và Bloom", "Modules.zip")}
        </div>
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
                              only_approved: String(onlyApproved),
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
