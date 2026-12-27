import { useSearchParams } from "react-router-dom";
import { Editor, Info, Load, useApp, useRead, useSend, type Row } from "../ui";
const tabs: Row = {
  council: "Thông tin hội đồng",
  reviews: "BM-02 · Nhận xét",
  minutes: "BM-03 · Biên bản",
  "revision-report": "BM-04 · Giải trình",
};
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
      <section>
        {Object.keys(tabs).map((k) => (
          <button
            key={k}
            className={k === tab ? "primary" : ""}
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
          const approved = data?.trang_thai_duyet === "approved";
          return (
            <section>
              {write &&
                !approved &&
                action("Khởi tạo từ góp ý BM-02 và BM-03", "init-from-reviews")}
              <Editor
                key={data?.updated_at || "new"}
                path={path}
                type="RevisionReportUpdateRequest"
                initial={data || {}}
                disabled={!write || approved}
              />
              {chair &&
                data &&
                !approved &&
                action("Duyệt báo cáo đã lưu", "approve")}
              {approved && "Đã duyệt"}
            </section>
          );
        }}
      </Load>
    </>
  );
}
