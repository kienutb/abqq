import { beforeAll, afterAll, afterEach, it, expect, vi } from "vitest";
import {
  act,
  cleanup,
  render,
  screen,
  fireEvent,
  waitFor,
} from "@testing-library/react";
import { setupServer } from "msw/node";
import { http, HttpResponse } from "msw";
import App from "./App";
import { api } from "./api/client";
const json = HttpResponse.json,
  user = { id: 42, role: "giang_vien", full_name: "Giảng viên A" };
const server = setupServer(
  http.get("*/auth/me", () => json({ user, csrf_token: "token" })),
  http.get("*/dashboard/stats", () => json({ summary: {}, courses: [] })),
  http.get("*/health", () => json({})),
  http.get("*/dashboard/courses/1/state", () => json({})),
  http.get("*/proposals", () => json([])),
  http.get("*/acceptance/revision-questions", () =>
    json({ course_id: 1, total: 0, modified_count: 0, items: [] }),
  ),
  http.get("*/syllabus/1", () =>
    json({ ten_hoc_phan: "Tin học", is_confirmed: true }),
  ),
);
beforeAll(() => {
  server.listen();
  HTMLDialogElement.prototype.showModal = function () {
    this.open = true;
  };
  HTMLDialogElement.prototype.close = function () {
    this.open = false;
  };
});
afterEach(() => {
  cleanup();
  sessionStorage.clear();
  vi.restoreAllMocks();
  server.resetHandlers();
});
afterAll(() => server.close());
function open(path: string) {
  history.replaceState({}, "", path);
  render(<App />);
}
it("đăng nhập, CSRF và cookie", async () => {
  server.use(
    http.post("*/auth/login", () => json({ user, csrf_token: "token" })),
    http.put("*/users/1", ({ request }) =>
      json([request.headers.get("X-CSRF-Token"), request.credentials]),
    ),
  );
  open("/login");
  fireEvent.submit(screen.getByText("Đăng nhập").closest("form")!);
  await screen.findByText("Tổng quan ngân hàng câu hỏi thi");
  expect(await api("/users/1", "PUT", {})).toEqual(["token", "include"]);
});
it("chặn quản trị với giảng viên", async () => {
  open("/admin/users");
  await screen.findByText("Tổng quan ngân hàng câu hỏi thi");
  expect(location.pathname).toBe("/");
});
it("đề cương kèm BM-01 và ngân hàng đã xác nhận có đường đi tiếp", async () => {
  const spy = vi.spyOn(globalThis, "fetch");
  server.use(
    http.post("*/syllabus/upload", () =>
      json({ course_id: 1, bm01_import: {}, bank_import: {} }),
    ),
  );
  open("/courses/new");
  await screen.findByText("Phân tích đề cương");
  for (const f of document.querySelectorAll("input[type=file]"))
    fireEvent.change(f, { target: { files: [new File(["abc"], "a.docx")] } });
  fireEvent.submit(document.querySelector("form")!);
  expect((await screen.findByText("Ngân hàng")).getAttribute("href")).toBe(
    "/courses/1/bank",
  );
  const body = spy.mock.calls.find(([url]) =>
    String(url).endsWith("/syllabus/upload"),
  )?.[1]?.body as FormData;
  for (const k of ["file", "bm01_file", "bank_file"])
    expect((body.get(k) as File).name).toBe("a.docx");
  expect(body.get("replace_existing_bank")).toBe("false");
});
it("chính sách và năm thao tác N17", async () => {
  server.use(
    http.get("*/exam-policy", () =>
      json({ hinh_thuc: "trac_nghiem", thoi_gian_lam_bai_phut: 60 }),
    ),
    http.get("*/modules", () => json([])),
  );
  open("/courses/1/policy");
  await screen.findByText("Lưu chính sách");
  await screen.findByText("Kiểm tra CLO");
  for (const t of ["Thêm", "Bớt", "Tách", "Gộp", "Đổi tên"])
    expect(screen.getByText(t)).toBeTruthy();
  fireEvent.click(screen.getByText("Đổi tên"));
  expect(screen.getByRole("dialog")).toBeTruthy();
});
it("ma trận kép và lý do từ chối", async () => {
  let reason = "";
  const matrix = { status: "pending_review", rows: [] };
  server.use(
    http.get("*/auth/me", () => json({ user: { ...user, role: "hoi_dong" } })),
    http.get("*/matrix", () =>
      json({ exam_matrix: matrix, bank_matrix: matrix }),
    ),
    http.post("*/matrix/reject", async ({ request }) => {
      reason = await request.text();
      return json({});
    }),
  );
  open("/courses/1/matrix");
  await screen.findByText("Mục 5 · Đề thi");
  screen.getByText("Mục 6 · Ngân hàng");
  fireEvent.click(screen.getByText("Từ chối"));
  fireEvent.change(screen.getByLabelText("Lý do"), {
    target: { value: "Thiếu CLO" },
  });
  fireEvent.submit(screen.getByText("Gửi lý do").closest("form")!);
  await screen.findByText("Thao tác thành công");
  expect(reason).toBe('{"reason":"Thiếu CLO"}');
});
const admin = http.get("*/auth/me", () =>
  json({ user: { ...user, role: "admin" } }),
);
it("xem diff, xác nhận N19 và chỉ cho hoàn tác đề xuất mới nhất", async () => {
  let payload = "";
  const pending = {
    id: "p",
    trang_thai: "pending",
    lenh_goc: "Đổi câu",
    pham_vi: "ca_hai",
    requires_large_batch_confirm: true,
    diff: {
      ma_tran: [
        {
          matrix_type: "exam_matrix",
          module_id: "M1",
          bloom: "nho",
          truoc: 1,
          sau: 3,
          thay_doi: 2,
        },
      ],
      cau_hoi: [
        { ma: "Q1", truoc: { noi_dung: "Cũ" }, sau: { noi_dung: "Mới" } },
      ],
    },
  };
  server.use(
    http.get("*/agent/agents", () => json({ agents: [] })),
    http.get("*/proposals", () =>
      json([
        pending,
        ...[1, 2].map((i) => ({
          ...pending,
          id: String(i),
          diff: {},
          applied_at: "2026-12-0" + i,
          trang_thai: "applied",
        })),
      ]),
    ),
    http.post("*/proposals/p/apply", async ({ request }) => {
      payload = await request.text();
      return json({});
    }),
  );
  open("/courses/1/syllabus");
  fireEvent.click(await screen.findByText("Trợ lý AI"));
  fireEvent.click(screen.getByText("Lịch sử đề xuất"));
  await screen.findByText("Cũ");
  screen.getByText("Mới");
  screen.getByText(/1 → 3/);
  expect(
    screen
      .getAllByText("Hoàn tác")
      .map((x) => (x as HTMLButtonElement).disabled),
  ).toEqual([true, false]);
  fireEvent.click(screen.getByText("Áp dụng"));
  expect(payload).toBe("");
  fireEvent.click(screen.getByText("Xác nhận áp dụng"));
  await screen.findByText("Thao tác thành công");
  expect(JSON.parse(payload)).toEqual({ confirm_large_batch: true });
});
it("BM-02, BM-03 và BM-04 lấy điểm từ máy chủ", async () => {
  server.use(
    admin,
    http.get("*/acceptance/reviews", () =>
      json([{ id: 1, trang_thai: "draft", tong_diem: 77 }]),
    ),
    http.get("*/acceptance/minutes", () => json({ tong_diem_tb: 72 })),
    http.get("*/acceptance/revision-report", () => json({ items: [] })),
  );
  open("/courses/1/council?tab=reviews");
  await screen.findByText(/Tổng điểm 77/);
  expect(document.querySelectorAll('input[max="30"]').length).toBe(4);
  fireEvent.click(screen.getByText(/BM-03/));
  await screen.findByText(/trung bình · 72/);
  fireEvent.click(screen.getByRole("checkbox"));
  expect(document.querySelector("input[required]")).toBeTruthy();
  fireEvent.click(screen.getByText(/BM-04/));
  await screen.findByText(/Khởi tạo từ góp ý/);
  fireEvent.click(screen.getByText(/^Thêm /));
  screen.getByText("Bỏ dòng");
});
it("kiểm định N13 và tải bộ nghiệm thu", async () => {
  let bundle = false;
  URL.createObjectURL = () => "blob:test";
  HTMLAnchorElement.prototype.click = () => {};
  server.use(
    http.get("*/acceptance/reviews", () => json([])),
    http.get("*/export/modules-bloom-summary", () => json({ cells: [] })),
    http.post("*/export/verify", () =>
      json({
        is_ready_for_release: false,
        n13_checks: [{ code: "N13", passed: false, label: "Thiếu câu" }],
      }),
    ),
    http.get("*/export/acceptance-bundle", () => {
      bundle = true;
      return new HttpResponse("zip");
    }),
  );
  open("/courses/1/export");
  fireEvent.click(await screen.findByText("Kiểm định trước xuất bản"));
  await screen.findByText(/Thiếu câu/);
  fireEvent.click(screen.getByText("Tải trọn bộ hồ sơ nghiệm thu"));
  await screen.findByText("Đã tải tệp");
  expect(bundle).toBe(true);
});
it("hết phiên xóa mã hội thoại và lựa chọn của AQBB trước khi đăng nhập lại", async () => {
  sessionStorage.setItem("aqbb:42:/courses/1:syllabus:syllabus:", "test");
  sessionStorage.setItem("selected:42/courses/1", "[]");
  sessionStorage.setItem("unrelated", "keep");
  server.use(
    http.get("*/auth/me", () =>
      json(
        { error: { code: "UNAUTHORIZED", message: "Phiên đã hết hạn" } },
        { status: 401 },
      ),
    ),
  );
  open("/");
  await screen.findByText("Đăng nhập AQBB");
  expect(location.pathname).toBe("/login");
  expect(
    sessionStorage.getItem("aqbb:42:/courses/1:syllabus:syllabus:"),
  ).toBeNull();
  expect(sessionStorage.getItem("selected:42/courses/1")).toBeNull();
  expect(sessionStorage.getItem("unrelated")).toBe("keep");
  sessionStorage.removeItem("unrelated");
});
it("ngân hàng phân trang, khóa và tổng theo backend", async () => {
  server.use(
    http.get("*/bank/actual-matrix", () =>
      json({ rows: [], col_totals: { tong: 23 }, total_percent: 100 }),
    ),
    http.get("*/bank/questions", ({ request }) => {
      const page = Number(new URL(request.url).searchParams.get("page") || 1);
      return json({
        page,
        page_size: 1,
        total: 2,
        items: [
          {
            id: "Q" + page,
            ma: "Q" + page,
            status: "flagged",
            is_locked: page === 1,
            noi_dung: "Câu " + page,
          },
        ],
      });
    }),
  );
  open("/courses/1/bank");
  await screen.findByText("Câu 1");
  await screen.findByText("100.0%");
  expect(screen.queryByText("Sửa câu hỏi")).toBeNull();
  fireEvent.click(screen.getByText("Sau"));
  await screen.findByText("Câu 2");
  screen.getByText("Sửa câu hỏi");
  expect(location.search).toContain("page=2");
});
it("Critic gửi thẳng mảng mã câu và đọc số câu khóa", async () => {
  let payload = "";
  server.use(
    http.get("*/critic/summary", () =>
      json({ criteria_failures: { dung_bloom: 4 } }),
    ),
    http.get("*/bank/questions", () =>
      json({
        page: 1,
        page_size: 50,
        total: 1,
        items: [
          {
            ma: "C1",
            status: "draft",
            critic: { dung_bloom: { pass: false } },
          },
        ],
      }),
    ),
    http.post("*/critic/run", async ({ request }) => {
      payload = await request.text();
      return json({ skipped_locked: 2 });
    }),
  );
  open("/courses/1/critic");
  fireEvent.click(await screen.findByLabelText("Chọn C1"));
  fireEvent.click(screen.getByText("Thẩm định lại 1"));
  await screen.findByText(/Bỏ qua do khóa/);
  expect(JSON.parse(payload)).toEqual(["C1"]);
});
it("N19 yêu cầu xác nhận bổ sung sau phản hồi 409", async () => {
  const confirmations: boolean[] = [];
  server.use(
    http.get("*/agent/agents", () => json({ agents: [] })),
    http.get("*/proposals", () =>
      json([
        {
          id: "server",
          trang_thai: "pending",
          pham_vi: "ngan_hang",
          lenh_goc: "Cập nhật",
          affected_question_count: 12,
        },
      ]),
    ),
    http.post("*/proposals/server/apply", async ({ request }) => {
      const { confirm_large_batch } = JSON.parse(await request.text());
      confirmations.push(confirm_large_batch);
      return confirm_large_batch
        ? json({ trang_thai: "applied" })
        : json(
            {
              error: {
                code: "LARGE_BATCH_CONFIRM_REQUIRED",
                message: "Cần xác nhận",
              },
            },
            { status: 409 },
          );
    }),
  );
  open("/courses/1/syllabus");
  fireEvent.click(await screen.findByText("Trợ lý AI"));
  fireEvent.click(screen.getByText("Lịch sử đề xuất"));
  fireEvent.click(await screen.findByText("Áp dụng"));
  fireEvent.click(await screen.findByText("Xác nhận áp dụng"));
  await screen.findByText("Thao tác thành công");
  expect(confirmations).toEqual([false, true]);
});
it("lỗi 500 không lộ nội dung kỹ thuật", async () => {
  server.use(
    http.get("*/health", () =>
      json(
        {
          error: { message: "Traceback nội bộ", code: "INTERNAL" },
          correlation_id: "req-12",
        },
        { status: 500 },
      ),
    ),
  );
  await expect(api("/health")).rejects.toMatchObject({
    code: "INTERNAL",
    message: "Máy chủ gặp lỗi. Vui lòng thử lại.",
    correlation: "req-12",
  });
});
it("chặn trang API Key với giảng viên và cho phép Admin cấu hình quay vòng", async () => {
  open("/admin/llm-keys");
  await screen.findByText("Tổng quan ngân hàng câu hỏi thi");
  expect(location.pathname).toBe("/");

  cleanup();
  let updatedSettings = "";
  server.use(
    admin,
    http.get("*/admin/llm-keys", () =>
      json({
        strategy: "round_robin",
        cooldown_sec: 60,
        max_cooldown_sec: 600,
        env_key_count: 1,
        total_active_keys: 2,
        healthy_keys: 2,
        keys: [
          {
            id: 1,
            slot_id: "db:1",
            source: "db",
            label: "Key Chính",
            masked_preview: "AIza••••••1234",
            priority: 10,
            is_active: true,
            runtime_status: "healthy",
            cooldown_remaining_sec: 0,
            total_requests: 5,
            total_success: 5,
            total_errors: 0,
            total_429: 0,
          },
        ],
      }),
    ),
    http.put("*/admin/llm-keys/settings", async ({ request }) => {
      updatedSettings = await request.text();
      return json({
        strategy: "failover",
        cooldown_sec: 60,
        max_cooldown_sec: 600,
        env_key_count: 1,
        total_active_keys: 2,
        healthy_keys: 2,
        keys: [],
      });
    }),
  );
  open("/admin/llm-keys");
  await screen.findByText("Cấu hình quay vòng Gemini API Key");
  screen.getByText("Key Chính");
  screen.getByText("AIza••••••1234");
  fireEvent.change(screen.getByLabelText("Chiến lược quay vòng"), {
    target: { value: "failover" },
  });
  fireEvent.click(screen.getByText("Lưu cấu hình quay vòng"));
  await screen.findByText("Thao tác thành công");
  expect(JSON.parse(updatedSettings)).toEqual({
    strategy: "failover",
    cooldown_sec: 60,
    max_cooldown_sec: 600,
  });
});
it("BM-04 mở Trợ lý AI từ góp ý và tự gắn revision_item_tt khi áp dụng", async () => {
  let applyPayload = "";
  server.use(
    http.get("*/agent/agents", () => json({ agents: [] })),
    http.get("*/proposals", () =>
      json([
        {
          id: "prop-bm04",
          trang_thai: "pending",
          pham_vi: "ngan_hang",
          lenh_goc: "Sửa câu C1-1-001 theo góp ý Hội đồng",
          affected_question_count: 1,
          diff: { ma_tran: [], cau_hoi: [] },
        },
      ]),
    ),
    http.get("*/acceptance/revision-report", () =>
      json({
        id: 1,
        course_id: 1,
        trang_thai_duyet: "draft",
        items: [
          {
            tt: 1,
            y_kien_hoi_dong: "[Phản biện] Chỉnh sửa giải thích câu C1-1-001",
            y_kien_giai_trinh: "",
            ghi_chu: "BM-02 #1",
            related_question_mas: ["C1-1-001"],
            linked_proposal_ids: applyPayload ? ["prop-bm04"] : [],
            status: applyPayload ? "resolved" : "open",
          },
          {
            tt: 2,
            y_kien_hoi_dong: "Góp ý còn lại",
            linked_proposal_ids: [],
            status: "open",
          },
        ],
      }),
    ),
    http.post("*/proposals/prop-bm04/apply", async ({ request }) => {
      applyPayload = await request.text();
      return json({ trang_thai: "applied" });
    }),
  );
  open("/courses/1/council?tab=revision-report");
  await screen.findByText("Câu C1-1-001");
  fireEvent.click(screen.getAllByText("Nhờ AI đề xuất sửa")[0]);
  await screen.findByText(/Đang xử lý góp ý/);
  expect(
    (screen.getByLabelText("Yêu cầu") as HTMLTextAreaElement).value,
  ).toContain("C1-1-001");
  fireEvent.click(screen.getByText("Lịch sử đề xuất"));
  fireEvent.click(await screen.findByText("Áp dụng"));
  await screen.findByText("Thao tác thành công");
  expect(JSON.parse(applyPayload)).toEqual({
    confirm_large_batch: false,
    revision_item_tt: 1,
  });
  for (let i = 0; i < 2; i++) {
    cleanup();
    open("/courses/1/council?tab=revision-report");
    const done = await screen.findByText("Đã giải trình");
    expect(done.closest("tr")?.textContent).toContain("prop-bm04");
    const pending = screen.getByText("Chưa xử lý");
    expect(pending.closest("tr")?.textContent).toContain("Góp ý còn lại");
  }
});
it("Giữ lựa chọn nguồn khi sinh theo ô", async () => {
  let sent: any;
  server.use(
    http.get("*/dashboard/courses/1/state", () =>
      json({ syllabus: { modules: [{ id: "M1" }] } }),
    ),
    http.get("*/questions", () => json([])),
    http.get("*/questions/progress", () => json({})),
    http.post("*/questions/generate-cell", async ({ request }) => {
      sent = await request.json();
      return json([]);
    }),
  );
  open("/courses/1/questions");
  const mode = await screen.findByLabelText(/Nguồn/);
  fireEvent.change(mode, { target: { value: "materials_only" } });
  const form = screen.getByText("Sinh theo ô").closest("form")!;
  const selects = form.querySelectorAll("select");
  fireEvent.change(selects[0], { target: { value: "M1" } });
  fireEvent.change(selects[1], { target: { value: "nho" } });
  fireEvent.submit(form);
  await screen.findByText("Thao tác thành công");

  expect(sent.source_mode).toBe("materials_only");
});
it("Không thể gửi duyệt trước khi lưu ô", async () => {
  let calls: string[] = [];
  const mat = {
    status: "draft",
    rows: [{ module_id: "M1", bloom: { nho: 1 } }],
  };
  server.use(
    http.get("*/matrix", () => json({ exam_matrix: mat, bank_matrix: mat })),
    http.put("*/matrix/cell", () => {
      calls.push("cell");
      return json({});
    }),
    http.post("*/matrix/submit-review", () => {
      calls.push("review");
      return json({});
    }),
  );
  open("/courses/1/matrix");
  fireEvent.change(await screen.findByLabelText("exam_matrix M1 nho"), {
    target: { value: "2" },
  });
  fireEvent.click(screen.getByText("Gửi duyệt"));
  await new Promise((r) => setTimeout(r, 650));

  expect(calls).toEqual(["cell"]);
  fireEvent.click(screen.getByText("Gửi duyệt"));
  await vi.waitFor(() => expect(calls).toEqual(["cell", "review"]));
});
it("Tìm ngân hàng câu hỏi không dấu và xóa bộ lọc", async () => {
  server.use(
    http.get("*/dashboard/stats", () =>
      json({
        summary: { total_courses: 2 },
        courses: [
          {
            id: 1,
            ma_hoc_phan: "M01",
            ten_hoc_phan: "Hệ điều hành",
            bank_version: 1,
          },
          {
            id: 2,
            ma_hoc_phan: "M02",
            ten_hoc_phan: "Toán",
            bank_version: 1,
          },
        ],
      }),
    ),
  );
  open("/");
  const search = await screen.findByLabelText("Tìm ngân hàng câu hỏi");
  fireEvent.change(search, { target: { value: "he dieu hanh" } });
  expect(screen.getByRole("link", { name: "Mở #1 M01" })).toBeTruthy();
  expect(screen.queryByRole("link", { name: "Mở #2 M02" })).toBeNull();
  fireEvent.change(search, { target: { value: "zzzz" } });
  fireEvent.click(screen.getByText("Xóa bộ lọc"));
  screen.getByRole("link", { name: "Mở #2 M02" });
});
it("Dashboard hiển thị và tìm kiếm không dấu theo version_label khi trùng mã học phần", async () => {
  server.use(
    http.get("*/dashboard/stats", () =>
      json({
        summary: { total_courses: 2 },
        courses: [
          {
            id: 10,
            ma_hoc_phan: "ICT0093",
            ten_hoc_phan: "Nguyên lý hệ điều hành",
            bank_version: 1,
            version_label: "HK1 2026-2027",
          },
          {
            id: 11,
            ma_hoc_phan: "ICT0093",
            ten_hoc_phan: "Nguyên lý hệ điều hành",
            bank_version: 2,
            version_label: "Đợt 2 Trắc nghiệm",
          },
        ],
      }),
    ),
  );
  open("/");
  await screen.findByText("Nguyên lý hệ điều hành · HK1 2026-2027");
  screen.getByText("Nguyên lý hệ điều hành · Đợt 2 Trắc nghiệm");
  expect(screen.getByRole("link", { name: "Mở #10 ICT0093" })).toBeTruthy();
  expect(screen.getByRole("link", { name: "Mở #11 ICT0093" })).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Tìm ngân hàng câu hỏi"), {
    target: { value: "dot 2 trac nghiem" },
  });
  expect(screen.queryByRole("link", { name: "Mở #10 ICT0093" })).toBeNull();
  expect(screen.getByRole("link", { name: "Mở #11 ICT0093" })).toBeTruthy();
});
it("đề cương hiển thị Chuẩn đầu ra và Các module dạng bảng, thêm dòng và lưu", async () => {
  let savedPayload: any = null;
  server.use(
    http.get("*/syllabus/1", () =>
      json({
        ma_hoc_phan: "CT101",
        ten_hoc_phan: "Cơ sở dữ liệu",
        so_tin_chi: 3,
        clos: [{ id: "CLO1", noi_dung: "Mô hình hóa dữ liệu" }],
        modules: [
          {
            id: "M1",
            ma_kien_thuc: "C1",
            ten: "Chương 1",
            so_tiet: 15,
            clo_ids: ["CLO1"],
            noi_dung: "Khái niệm CSDL",
            nguon_chuong: ["Chương 1"],
          },
        ],
        is_confirmed: true,
      }),
    ),
    http.put("*/syllabus/1", async ({ request }) => {
      savedPayload = await request.json();
      return json(savedPayload);
    }),
  );
  open("/courses/1/syllabus");
  const cloTable = await screen.findByRole("table", {
    name: "Bảng chuẩn đầu ra",
  });
  const modTable = screen.getByRole("table", { name: "Bảng các module" });
  expect(cloTable).toBeTruthy();
  expect(modTable).toBeTruthy();
  fireEvent.click(screen.getByText("Thêm chuẩn đầu ra"));
  fireEvent.change(screen.getByLabelText("Nội dung CLO 2"), {
    target: { value: "Viết truy vấn SQL" },
  });
  fireEvent.click(screen.getByText("Lưu đề cương"));
  await screen.findByText("Thao tác thành công");
  expect(savedPayload.clos).toHaveLength(2);
  expect(savedPayload.clos[1]).toEqual({
    id: "CLO2",
    noi_dung: "Viết truy vấn SQL",
  });
});
it("BM-01 tải tệp để xem trước, chỉnh ô cục bộ rồi mới lưu", async () => {
  let saved: any = null;
  server.use(
    http.get("*/matrix", () =>
      json({ exam_matrix: null, bank_matrix: null }),
    ),
    http.post("*/matrix/parse-bm01", () =>
      json({
        filename: "BM01.docx",
        extraction_mode: "deterministic_docx",
        warnings: [],
        exam_matrix: {
          matrix_type: "exam_matrix",
          rows: [
            {
              module_id: "M1",
              ten_module: "Chương 1",
              bloom: {
                nho: 2,
                hieu: 0,
                van_dung: 0,
                phan_tich: 0,
                danh_gia: 0,
                sang_tao: 0,
              },
              tong: 2,
              ti_le: 100,
            },
          ],
          tong_cot: { nho: 2 },
          tong_cau: 2,
          ti_le_tong: 100,
        },
        bank_matrix: {
          matrix_type: "bank_matrix",
          rows: [
            {
              module_id: "M1",
              ten_module: "Chương 1",
              bloom: {
                nho: 6,
                hieu: 0,
                van_dung: 0,
                phan_tich: 0,
                danh_gia: 0,
                sang_tao: 0,
              },
              tong: 6,
              ti_le: 100,
            },
          ],
          tong_cot: { nho: 6 },
          tong_cau: 6,
          ti_le_tong: 100,
        },
      }),
    ),
    http.put("*/matrix/save", async ({ request }) => {
      saved = await request.json();
      return json({ status: "draft" });
    }),
  );
  open("/courses/1/matrix");
  fireEvent.click(await screen.findByText("Nhập BM-01"));
  const fileInput = document.querySelector(
    'dialog input[type="file"]',
  ) as HTMLInputElement;
  fireEvent.change(fileInput, {
    target: { files: [new File(["x"], "BM01.docx")] },
  });
  fireEvent.submit(fileInput.closest("form")!);
  await screen.findByText(/Bản nháp từ tệp BM01.docx/);
  fireEvent.change(screen.getByLabelText("exam_matrix M1 nho"), {
    target: { value: "4" },
  });
  expect(saved).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Lưu ma trận" }));
  await screen.findByText("Thao tác thành công");
  expect(saved.exam_rows[0].bloom.nho).toBe(4);
  expect(saved.approve).toBe(false);
});
it("BM-04 tải tệp điền sẵn và AI hỗ trợ trước khi lưu", async () => {
  let saved: any = null;
  server.use(
    http.get("*/acceptance/revision-report", () =>
      json({ id: 1, course_id: 1, trang_thai_duyet: "draft", items: [] }),
    ),
    http.post("*/acceptance/revision-report/parse-file", () =>
      json({
        form_type: "bm04",
        filename: "BM04.docx",
        extraction_mode: "rule_based",
        ai_used: false,
        warnings: [],
        data: {
          items: [
            {
              tt: 1,
              y_kien_hoi_dong: "Rà soát câu C1-1-001",
              y_kien_giai_trinh: "",
              ghi_chu: "BM-02",
              related_question_mas: ["C1-1-001"],
              linked_proposal_ids: [],
              status: "open",
            },
          ],
          ngay_ky: "2026-12-27",
        },
      }),
    ),
    http.post("*/acceptance/ai-assist", () =>
      json({
        form_type: "bm04",
        ai_used: true,
        notes: ["Đã gợi ý giải trình"],
        data: {
          items: [
            {
              tt: 1,
              y_kien_hoi_dong: "Rà soát câu C1-1-001",
              y_kien_giai_trinh: "Đã chỉnh sửa rõ nghĩa câu C1-1-001.",
              ghi_chu: "BM-02",
              related_question_mas: ["C1-1-001"],
              linked_proposal_ids: [],
              status: "resolved",
            },
          ],
          ngay_ky: "2026-12-27",
        },
      }),
    ),
    http.put("*/acceptance/revision-report", async ({ request }) => {
      saved = await request.json();
      return json({ id: 1, course_id: 1, ...saved });
    }),
  );
  open("/courses/1/council?tab=revision-report");
  fireEvent.click(await screen.findByText("Tải tệp BM-04 có sẵn"));
  const fileInput = document.querySelector(
    'dialog input[type="file"]',
  ) as HTMLInputElement;
  fireEvent.change(fileInput, {
    target: { files: [new File(["x"], "BM04.docx")] },
  });
  fireEvent.submit(fileInput.closest("form")!);
  await screen.findByText(/Bản nháp từ tệp BM04.docx/);
  expect(saved).toBeNull();
  fireEvent.click(screen.getByText("AI hỗ trợ giải trình"));
  fireEvent.change(screen.getByLabelText("Yêu cầu AI hỗ trợ chỉnh sửa"), {
    target: { value: "Gợi ý giải trình" },
  });
  fireEvent.click(screen.getByText("Gợi ý chỉnh sửa"));
  await screen.findByText(/Gợi ý chỉnh sửa từ AI/);
  expect(
    (screen.getByLabelText("Ý kiến giải trình") as HTMLTextAreaElement).value,
  ).toContain("Đã chỉnh sửa rõ nghĩa");
  expect(saved).toBeNull();
  fireEvent.click(screen.getByText("Lưu"));
  await screen.findByText("Thao tác thành công");
  expect(saved.items[0].y_kien_giai_trinh).toContain("Đã chỉnh sửa rõ nghĩa");
});
it("Tạo Ngân hàng câu hỏi hỗ trợ phiên bản mới và nhãn phiên bản", async () => {
  const spy = vi.spyOn(globalThis, "fetch");
  server.use(
    http.get("*/dashboard/courses/2/state", () => json({})),
    http.post("*/syllabus/upload", () =>
      json({ course_id: 2, bank_version: 2 }),
    ),
  );
  open("/courses/new");
  await screen.findByText("Tạo Ngân hàng câu hỏi");
  fireEvent.change(screen.getByLabelText("Nhãn phiên bản (tùy chọn)"), {
    target: { value: "HK2 2026-2027" },
  });
  const fileInputs = document.querySelectorAll("input[type=file]");
  fireEvent.change(fileInputs[0], {
    target: { files: [new File(["x"], "dcct.docx")] },
  });
  fireEvent.submit(document.querySelector("form")!);
  await screen.findByText("Thao tác thành công");
  const body = spy.mock.calls.find(([url]) =>
    String(url).endsWith("/syllabus/upload"),
  )?.[1]?.body as FormData;
  expect(body.get("create_new_version")).toBe("true");
  expect(body.get("allow_overwrite")).toBe("false");
  expect(body.get("version_label")).toBe("HK2 2026-2027");
});
it("BM-02 tải nhiều tệp cùng lúc rồi lưu tất cả phiếu nháp", async () => {
  const saved: any[] = [];
  let parseCall = 0;
  server.use(
    admin,
    http.get("*/acceptance/reviews", () => json([])),
    http.post("*/acceptance/reviews/parse-file", () => {
      parseCall += 1;
      return json({
        form_type: "bm02",
        filename: `bm02_${parseCall}.docx`,
        extraction_mode: "rule_based",
        ai_used: false,
        warnings: [],
        data: {
          reviewer_name: `Phản biện ${parseCall}`,
          reviewer_role_label: "Phản biện",
          diem_tc1: 25,
          diem_tc2: 25,
          diem_tc3: 15,
          diem_tc4: 8,
          diem_tc5: 7,
          tong_diem: 80,
          danh_gia_chung: "dat",
        },
      });
    }),
    http.post("*/acceptance/reviews", async ({ request }) => {
      const data = await request.json();
      saved.push(data);
      return json({ id: saved.length, ...(data as object) });
    }),
  );
  open("/courses/1/council?tab=reviews");
  fireEvent.click(
    await screen.findByText("Tải tệp BM-02 (1 hoặc nhiều bản)"),
  );
  const input = document.querySelector(
    'dialog input[type="file"][name="file"]',
  ) as HTMLInputElement;
  fireEvent.change(input, {
    target: {
      files: [
        new File(["a"], "bm02_1.docx"),
        new File(["b"], "bm02_2.docx"),
      ],
    },
  });
  fireEvent.click(screen.getByText("Đọc tệp & điền vào biểu mẫu"));
  await screen.findByText(/Đang chờ lưu 2 phiếu nhận xét BM-02/);
  expect(saved).toHaveLength(0);
  fireEvent.click(
    screen.getByRole("button", { name: "Lưu tất cả 2 phiếu nháp" }),
  );
  await vi.waitFor(() => expect(saved).toHaveLength(2));
  expect(saved.map((x) => x.reviewer_name)).toEqual([
    "Phản biện 1",
    "Phản biện 2",
  ]);
});

it("Giảng viên nhìn thấy nút Tải tệp BM-02 và BM-03 trong bước Nghiệm thu", async () => {
  server.use(
    http.get("*/council", () => json({})),
    http.get("*/acceptance/reviews", () => json([])),
    http.get("*/acceptance/minutes", () => json(null)),
  );
  open("/courses/1/council?tab=council");
  await screen.findByText("Nhập hồ sơ nghiệm thu có sẵn");
  screen.getByRole("button", { name: "Tải tệp BM-02 (1 hoặc nhiều bản)" });
  screen.getByRole("button", { name: "Tải tệp BM-03 có sẵn" });
  screen.getByText("Chuyển sang Bước Chỉnh sửa →");

  fireEvent.click(screen.getByRole("button", { name: "BM-02 · Nhận xét" }));
  await screen.findByRole("button", { name: "Tải tệp BM-02 (1 hoặc nhiều bản)" });

  fireEvent.click(screen.getByRole("button", { name: "BM-03 · Biên bản" }));
  await screen.findByRole("button", { name: "Tải tệp BM-03 có sẵn" });
});

it("Bước Chỉnh sửa hiển thị dữ liệu trước chỉnh sửa, diff và lưu đợt chỉnh sửa", async () => {
  let checkpointPayload: any = null;
  server.use(
    http.get("*/acceptance/snapshots", () =>
      json({
        pre_revision: {
          id: 10,
          course_id: 1,
          snapshot_type: "pre_revision",
          revision_number: 0,
          label: "Dữ liệu trước chỉnh sửa sau nghiệm thu",
          summary: "",
          counts: {
            total_questions: 2,
            approved_questions: 2,
            matrix_exam_total: 20,
            matrix_bank_total: 40,
          },
          created_by: "gv_demo",
          created_at: "2026-12-27T08:00:00",
        },
        checkpoints: [],
        current_counts: {
          total_questions: 2,
          matrix_exam_total: 20,
          matrix_bank_total: 40,
        },
        live_diff: {
          has_changes: true,
          stats: {
            added_count: 0,
            modified_count: 1,
            archived_count: 0,
            matrix_change_count: 0,
            exam_config_change_count: 0,
            bm04_changed: false,
          },
          questions_added: [],
          questions_removed_or_archived: [],
          matrix_changes: [],
          exam_config_changes: [],
          bm04_diff: { after_resolved: 0, after_total: 1 },
          questions_modified: [
            {
              ma: "C1-1-001",
              module_id: "M1",
              bloom: "nho",
              changes: [
                {
                  field: "noi_dung",
                  label: "Nội dung câu hỏi",
                  before: "Câu hỏi cũ",
                  after: "Câu hỏi mới đã sửa",
                },
              ],
            },
          ],
        },
      }),
    ),
    http.get("*/acceptance/revision-report", () =>
      json({
        id: 1,
        course_id: 1,
        trang_thai_duyet: "draft",
        items: [
          {
            tt: 1,
            y_kien_hoi_dong: "Làm rõ câu C1-1-001",
            y_kien_giai_trinh: "",
            ghi_chu: "",
            related_question_mas: ["C1-1-001"],
            linked_proposal_ids: [],
            status: "open",
          },
        ],
      }),
    ),
    http.post("*/acceptance/snapshots/checkpoint", async ({ request }) => {
      checkpointPayload = await request.json();
      return json(
        {
          id: 11,
          course_id: 1,
          snapshot_type: "revision_checkpoint",
          revision_number: 1,
          label: checkpointPayload.label || "Đợt chỉnh sửa #1",
          summary: checkpointPayload.summary || "",
          counts: { total_questions: 2 },
          diff_summary: { modified_count: 1, added_count: 0, archived_count: 0, matrix_change_count: 0 },
          created_by: "gv_demo",
          created_at: "2026-12-27T08:15:00",
        },
        { status: 201 },
      );
    }),
  );
  open("/courses/1/revision");
  await screen.findByText("Dữ liệu trước chỉnh sửa");
  screen.getByTitle("Trợ lý Giải trình BM-04");
  screen.getByText("Câu hỏi cũ");
  screen.getByText("Câu hỏi mới đã sửa");
  screen.getByText("Làm rõ câu C1-1-001");
  fireEvent.change(screen.getByPlaceholderText(/Chỉnh sửa theo góp ý/), {
    target: { value: "Chỉnh sửa đợt 1" },
  });
  fireEvent.change(screen.getByPlaceholderText(/Ghi chú ngắn nội dung/), {
    target: { value: "Sửa câu C1-1-001 theo phản biện" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Lưu đợt chỉnh sửa" }));
  await vi.waitFor(() =>
    expect(checkpointPayload).toEqual({
      label: "Chỉnh sửa đợt 1",
      summary: "Sửa câu C1-1-001 theo phản biện",
    }),
  );
  screen.getByRole("button", { name: "Xuất Hồ sơ BM-NHCHT-01 (.docx)" });
  screen.getByRole("button", {
    name: "Xuất Danh sách câu hỏi và đáp án (.docx)",
  });
});

it("Trang Xuất bản hỗ trợ xuất BM-NHCHT-01 và Danh sách câu hỏi kèm tùy chọn", async () => {
  let bm01Called = false;
  let questionsUrl = "";
  URL.createObjectURL = () => "blob:test";
  HTMLAnchorElement.prototype.click = () => {};
  server.use(
    http.get("*/acceptance/reviews", () => json([])),
    http.get("*/export/modules-bloom-summary", () => json({ cells: [] })),
    http.get("*/export/bm01", () => {
      bm01Called = true;
      return new HttpResponse("docx-bm01", {
        headers: {
          "content-type":
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
          "content-disposition": 'attachment; filename="BM-NHCHT-01_ICT0093.docx"',
        },
      });
    }),
    http.get("*/export/questions", ({ request }) => {
      questionsUrl = request.url;
      return new HttpResponse("docx-q", {
        headers: {
          "content-type":
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
          "content-disposition": 'attachment; filename="Mau_TracNghiem_ICT0093.docx"',
        },
      });
    }),
  );
  open("/courses/1/export");
  fireEvent.click(
    await screen.findByRole("button", {
      name: "Xuất Hồ sơ BM-NHCHT-01 (.docx)",
    }),
  );
  await vi.waitFor(() => expect(bm01Called).toBe(true));

  fireEvent.change(screen.getByLabelText("Phạm vi câu hỏi xuất"), {
    target: { value: "all" },
  });
  fireEvent.click(
    screen.getByRole("checkbox", {
      name: /Kèm giải thích đáp án/,
    }),
  );
  fireEvent.click(
    screen.getByRole("button", {
      name: "Xuất Danh sách câu hỏi và đáp án (.docx)",
    }),
  );
  await vi.waitFor(() =>
    expect(questionsUrl).toContain("only_approved=false"),
  );
  expect(questionsUrl).toContain("include_explanation=true");
});

it("Trang Ngân hàng hiển thị nút xuất nhanh BM-NHCHT-01 và Danh sách câu hỏi", async () => {
  server.use(
    http.get("*/bank/actual-matrix", () =>
      json({ rows: [], col_totals: { tong: 23 }, total_percent: 100 }),
    ),
    http.get("*/bank/questions", () =>
      json({ page: 1, page_size: 20, total: 0, items: [] }),
    ),
  );
  open("/courses/1/bank");
  await screen.findByRole("button", {
    name: "Xuất Hồ sơ BM-NHCHT-01 (.docx)",
  });
  screen.getByRole("button", {
    name: "Xuất Danh sách câu hỏi và đáp án (.docx)",
  });
});

it("Bước Chỉnh sửa hiển thị bảng câu cần sửa, tự chọn thêm và sửa có AI hỗ trợ", async () => {
  let addedPayload: any = null;
  let savedPayload: any = null;
  server.use(
    http.get("*/acceptance/snapshots", () =>
      json({
        pre_revision: null,
        checkpoints: [],
        live_diff: null,
        current_counts: { total_questions: 2, approved_questions: 2, matrix_exam_total: 20, matrix_bank_total: 40 },
      }),
    ),
    http.get("*/acceptance/revision-report", () => json({ items: [] })),
    http.get("*/acceptance/revision-questions", () =>
      json({
        course_id: 1,
        total: 1,
        modified_count: 0,
        items: [
          {
            ma: "C1-1-001",
            module_id: "M1",
            clo_ids: ["CLO1"],
            bloom: "nho",
            loai: "trac_nghiem",
            noi_dung: "Câu hỏi gốc cần sửa?",
            phuong_an: [
              { key: "A", text: "A1" },
              { key: "B", text: "B1" },
              { key: "C", text: "C1" },
              { key: "D", text: "D1" },
            ],
            dap_an_dung: "A",
            giai_thich: "",
            status: "approved",
            is_locked: false,
            sources: ["BM-02 #1 (TS. A)"],
            council_comments: ["[TS. A] Diễn đạt rõ câu C1-1-001"],
            revision_item_tts: [1],
            is_manual: false,
            manual_reason: "",
            has_changed_vs_baseline: false,
            baseline_changes: [],
          },
        ],
      }),
    ),
    http.get("*/bank/questions", () =>
      json({
        page: 1,
        page_size: 50,
        total: 2,
        items: [
          { ma: "C1-1-001", module_id: "M1", bloom: "nho", noi_dung: "Câu hỏi gốc cần sửa?", status: "approved" },
          { ma: "C1-2-001", module_id: "M1", bloom: "hieu", noi_dung: "Câu hỏi bổ sung từ ngân hàng", status: "approved" },
        ],
      }),
    ),
    http.post("*/acceptance/revision-questions", async ({ request }) => {
      addedPayload = await request.json();
      return json({ course_id: 1, total: 2, modified_count: 0, items: [] }, { status: 201 });
    }),
    http.post("*/acceptance/revision-questions/C1-1-001/ai-suggest", () =>
      json({
        question_ma: "C1-1-001",
        ai_used: true,
        suggested: {
          noi_dung: "Câu hỏi đã được AI chỉnh sửa rõ nghĩa?",
          dap_an_dung: "B",
          giai_thich: "Giải thích từ AI",
          phuong_an: [
            { key: "A", text: "A mới" },
            { key: "B", text: "B mới" },
            { key: "C", text: "C mới" },
            { key: "D", text: "D mới" },
          ],
          bloom: "nho",
          clo_ids: ["CLO1"],
        },
        notes: ["Đã làm rõ thân câu hỏi"],
      }),
    ),
    http.put("*/bank/questions/C1-1-001", async ({ request }) => {
      savedPayload = await request.json();
      return json({ ma: "C1-1-001" });
    }),
  );

  open("/courses/1/revision");
  await screen.findByText("Bảng câu hỏi cần chỉnh sửa (theo ý kiến Hội đồng)");
  screen.getByText("Câu hỏi gốc cần sửa?");

  // 1. Tự chọn thêm câu từ ngân hàng
  fireEvent.click(screen.getByRole("button", { name: "Thêm câu cần chỉnh sửa" }));
  fireEvent.click(await screen.findByLabelText("Chọn câu C1-2-001"));
  fireEvent.click(screen.getByRole("button", { name: "Thêm 1 câu vào danh sách" }));
  await vi.waitFor(() =>
    expect(addedPayload).toEqual({ question_mas: ["C1-2-001"], reason: "" }),
  );

  // 2. Chỉnh sửa câu hỏi có AI hỗ trợ gợi ý trước khi lưu
  fireEvent.click(screen.getByRole("button", { name: "Chỉnh sửa" }));
  await screen.findByText("Chỉnh sửa câu hỏi · C1-1-001");
  fireEvent.click(screen.getByRole("button", { name: "AI gợi ý chỉnh sửa" }));
  await screen.findByText("Gợi ý từ AI (chưa lưu vào CSDL)");
  expect(
    (screen.getByLabelText("Nội dung câu hỏi") as HTMLTextAreaElement).value,
  ).toBe("Câu hỏi đã được AI chỉnh sửa rõ nghĩa?");

  fireEvent.click(screen.getByRole("button", { name: "Lưu chỉnh sửa" }));
  await vi.waitFor(() =>
    expect(savedPayload?.noi_dung).toBe("Câu hỏi đã được AI chỉnh sửa rõ nghĩa?"),
  );
  expect(savedPayload?.dap_an_dung).toBe("B");
  expect(savedPayload?.giai_thich).toBe("Giải thích từ AI");
});

it("Câu bị khóa có nút Mở khóa và modal hiển thị nội dung cũ trước chỉnh sửa", async () => {
  let unlockBody: any = null;
  server.use(
    http.get("*/acceptance/snapshots", () =>
      json({
        pre_revision: null,
        checkpoints: [],
        live_diff: null,
        current_counts: { total_questions: 1, approved_questions: 1, matrix_exam_total: 20, matrix_bank_total: 40 },
      }),
    ),
    http.get("*/acceptance/revision-report", () => json({ items: [] })),
    http.get("*/acceptance/revision-questions", () =>
      json({
        course_id: 1,
        total: 1,
        modified_count: 1,
        items: [
          {
            ma: "C1-1-001",
            module_id: "M1",
            clo_ids: ["CLO1"],
            bloom: "nho",
            loai: "trac_nghiem",
            noi_dung: "Câu hỏi hiện tại?",
            phuong_an: [
              { key: "A", text: "A mới" },
              { key: "B", text: "B mới" },
              { key: "C", text: "C mới" },
              { key: "D", text: "D mới" },
            ],
            dap_an_dung: "B",
            giai_thich: "",
            status: "approved",
            is_locked: true,
            sources: ["BM-02 #1 (TS. A)"],
            council_comments: ["[TS. A] Rà soát C1-1-001"],
            revision_item_tts: [],
            is_manual: false,
            manual_reason: "",
            has_changed_vs_baseline: true,
            baseline_changes: [{ field: "noi_dung", label: "Nội dung câu hỏi" }],
            baseline_question: {
              ma: "C1-1-001",
              loai: "trac_nghiem",
              bloom: "nho",
              clo_ids: ["CLO1"],
              noi_dung: "Câu hỏi cũ nguyên bản trước sửa?",
              phuong_an: [
                { key: "A", text: "A gốc" },
                { key: "B", text: "B gốc" },
                { key: "C", text: "C gốc" },
                { key: "D", text: "D gốc" },
              ],
              dap_an_dung: "A",
              giai_thich: "Giải thích gốc",
            },
          },
        ],
      }),
    ),
    http.post("*/acceptance/revision-questions/C1-1-001/unlock", async ({ request }) => {
      unlockBody = await request.json();
      return json({ ma: "C1-1-001", is_locked: false, message: "Đã mở khóa" });
    }),
  );

  open("/courses/1/revision");
  await screen.findByText("Câu hỏi cũ nguyên bản trước sửa?");
  screen.getByRole("button", { name: "Mở khóa" });

  // Mở modal chỉnh sửa câu đang khóa: thấy nội dung cũ & nút mở khóa trực tiếp
  fireEvent.click(screen.getByRole("button", { name: "Chỉnh sửa" }));
  await screen.findByText("Chỉnh sửa câu hỏi · C1-1-001");
  screen.getByText("Từ bản gốc trước chỉnh sửa");
  expect(
    (screen.getByRole("button", { name: "Lưu chỉnh sửa" }) as HTMLButtonElement).disabled,
  ).toBe(true);

  fireEvent.click(screen.getByRole("button", { name: "Mở khóa để chỉnh sửa" }));
  await vi.waitFor(() =>
    expect(unlockBody?.reason).toContain("Mở khóa"),
  );
  await vi.waitFor(() =>
    expect(
      (screen.getByRole("button", { name: "Lưu chỉnh sửa" }) as HTMLButtonElement).disabled,
    ).toBe(false),
  );
});
it("Bước Chỉnh sửa cho phép tải file câu hỏi để đối chiếu và áp dụng từ tệp", async () => {
  let appliedPayload: any = null;
  server.use(
    http.get("*/acceptance/snapshots", () =>
      json({
        pre_revision: null,
        checkpoints: [],
        live_diff: null,
        current_counts: {},
      }),
    ),
    http.get("*/acceptance/revision-report", () =>
      json({ id: 1, course_id: 1, trang_thai_duyet: "draft", items: [] }),
    ),
    http.get("*/acceptance/revision-questions", () =>
      json({ course_id: 1, total: 0, modified_count: 0, items: [] }),
    ),
    http.post("*/acceptance/revision-questions/compare-file", () =>
      json({
        filename: "sua.json",
        total_in_file: 2,
        matched_count: 1,
        changed_count: 1,
        unchanged_count: 0,
        unmatched_count: 1,
        added_target_mas: ["C1-1-001"],
        already_in_list_mas: [],
        warnings: ["Có 1 câu trong tệp chưa khớp với câu hỏi cũ nào."],
        unmatched_items: [
          { noi_dung: "Câu mới ngoài ngân hàng?", loai: "trac_nghiem" },
        ],
        changed_items: [
          {
            ma: "C1-1-001",
            match_by: "ma",
            is_locked: false,
            added_to_targets: true,
            already_in_revision_list: false,
            changes: [
              {
                field: "dap_an_dung",
                label: "Đáp án đúng",
                before: "A",
                after: "B",
              },
            ],
            old_question: {
              ma: "C1-1-001",
              loai: "trac_nghiem",
              bloom: "nho",
              clo_ids: ["CLO1"],
              noi_dung: "Câu hỏi mẫu?",
              phuong_an: [
                { key: "A", text: "Đáp án A" },
                { key: "B", text: "Đáp án B" },
                { key: "C", text: "Đáp án C" },
                { key: "D", text: "Đáp án D" },
              ],
              dap_an_dung: "A",
            },
            file_question: {
              ma: "C1-1-001",
              loai: "trac_nghiem",
              bloom: "nho",
              clo_ids: ["CLO1"],
              noi_dung: "Câu hỏi mẫu?",
              phuong_an: [
                { key: "A", text: "Đáp án A" },
                { key: "B", text: "Đáp án B" },
                { key: "C", text: "Đáp án C" },
                { key: "D", text: "Đáp án D" },
              ],
              dap_an_dung: "B",
            },
          },
        ],
      }),
    ),
    http.put("*/bank/questions/C1-1-001", async ({ request }) => {
      appliedPayload = await request.json();
      return json({ ma: "C1-1-001" });
    }),
  );

  open("/courses/1/revision");
  fireEvent.click(
    await screen.findByRole("button", { name: "Tải file câu hỏi để đối chiếu" }),
  );
  const input = await screen.findByLabelText("Chọn tệp câu hỏi để đối chiếu");
  fireEvent.change(input, {
    target: { files: [new File(["[]"], "sua.json", { type: "application/json" })] },
  });
  fireEvent.click(screen.getByRole("button", { name: "So sánh với câu cũ" }));

  await screen.findByText("Đã thêm vào DS chỉnh sửa");
  screen.getByText("Bản cũ (trong ngân hàng)");
  screen.getByText("Trong tệp tải lên");
  fireEvent.click(screen.getByRole("button", { name: "Áp dụng từ tệp" }));
  await vi.waitFor(() => expect(appliedPayload?.dap_an_dung).toBe("B"));
});

it("Trợ lý tự chuyển theo công đoạn và tách hội thoại", async () => {
  const calls: Record<string, unknown>[] = [];
  server.use(
    http.get("*/agent/agents", () =>
      json({
        agents: [],
        advisors: {
          syllabus: {
            description: "Kiểm tra đề cương",
            quick_commands: ["Kiểm tra CLO đã lưu"],
          },
          minutes: {
            description: "Đối chiếu biên bản",
            quick_commands: ["Điểm từ đâu?"],
          },
        },
      }),
    ),
    http.get("*/agent/history", () => json([])),
    http.get("*/proposals", () => json([])),
    http.get("*/acceptance/minutes", () => json(null)),
    http.post("*/agent/chat", async ({ request }) => {
      const data = JSON.parse(await request.text());
      calls.push(data);
      return json({
        conversation_id: "advisor_" + data.agent_type + "_1",
        reply: "Đã đọc " + data.agent_type,
      });
    }),
  );
  for (const [path, suggestion, stage] of [
    ["syllabus", "Kiểm tra CLO đã lưu", "syllabus"],
    ["council?tab=minutes", "Điểm từ đâu?", "minutes"],
    ["syllabus", "Kiểm tra CLO đã lưu", "syllabus"],
  ]) {
    const app = renderAt(path);
    fireEvent.click(await screen.findByText("Trợ lý AI"));
    fireEvent.click(await screen.findByText(suggestion));
    fireEvent.click(screen.getByText("Gửi"));
    await screen.findByText("Đã đọc " + stage);
    app.unmount();
  }
  function renderAt(path: string) {
    history.replaceState({}, "", "/courses/1/" + path);
    return render(<App />);
  }
  expect(calls.map((c) => [c.agent_type, c.conversation_id])).toEqual([
    ["syllabus", null],
    ["minutes", null],
    ["syllabus", "advisor_syllabus_1"],
  ]);
});

it("Đóng trợ lý giữ nháp và nhận đúng phản hồi đầu tiên khi mở lại", async () => {
  sessionStorage.clear();
  let finish!: () => void;
  const waiting = new Promise<void>((resolve) => {
    finish = resolve;
  });
  server.use(
    http.get("*/agent/agents", () =>
      json({
        agents: [],
        advisors: { syllabus: { quick_commands: ["Đọc CLO"] } },
      }),
    ),
    http.post("*/agent/chat", async () => {
      await waiting;
      return json({
        conversation_id: "advisor_syllabus_late",
        reply: "Đã trả lời",
      });
    }),
    http.get("*/agent/history", ({ request }) =>
      json(
        new URL(request.url).searchParams.get("conversation_id") ===
          "advisor_syllabus_late"
          ? [{ id: 1, sender: "assistant", text: "Phản hồi đến muộn" }]
          : [],
      ),
    ),
  );
  open("/courses/1/syllabus");
  const show = async () =>
    fireEvent.click(await screen.findByText("Trợ lý AI"));
  await show();
  await screen.findByText("Đọc CLO");
  fireEvent.change(screen.getByLabelText("Yêu cầu"), {
    target: { value: "Đọc giúp tôi" },
  });
  for (let i = 0; i < 3; i++) {
    fireEvent.click(screen.getByLabelText("Đóng"));
    await show();
    await screen.findByDisplayValue("Đọc giúp tôi");
  }
  fireEvent.click(screen.getByText("Gửi"));
  fireEvent.click(screen.getByLabelText("Đóng"));
  await show();
  expect((screen.getByText("Gửi") as HTMLButtonElement).disabled).toBe(true);
  finish();
  await screen.findByText("Phản hồi đến muộn");
  expect((screen.getByLabelText("Yêu cầu") as HTMLTextAreaElement).value).toBe(
    "",
  );
});

it("BM-04 giữ riêng nháp của từng góp ý và nháp tư vấn", async () => {
  sessionStorage.clear();
  server.use(
    http.get("*/agent/agents", () =>
      json({
        agents: [],
        advisors: { "revision-report": { quick_commands: [] } },
      }),
    ),
    http.get("*/acceptance/revision-report", () =>
      json({
        id: 1,
        course_id: 1,
        trang_thai_duyet: "draft",
        items: [1, 2].map((tt) => ({
          tt,
          y_kien_hoi_dong: "Góp ý " + tt,
          y_kien_giai_trinh: "",
          ghi_chu: "",
          related_question_mas: ["C1-1-00" + tt],
          linked_proposal_ids: [],
          status: "open",
        })),
      }),
    ),
  );
  open("/courses/1/council?tab=revision-report");
  const buttons = await screen.findAllByText("Nhờ AI đề xuất sửa");
  const type = (value: string) =>
    fireEvent.change(screen.getByLabelText("Yêu cầu"), { target: { value } });
  const close = () => fireEvent.click(screen.getByLabelText("Đóng"));
  fireEvent.click(screen.getByText("Trợ lý AI"));
  type("Nháp tư vấn");
  close();
  for (const i of [0, 1]) {
    fireEvent.click(buttons[i]);
    expect(
      (screen.getByLabelText("Yêu cầu") as HTMLTextAreaElement).value,
    ).toContain("Góp ý " + (i + 1));
    type("Nháp sửa " + i);
    close();
  }
  for (const i of [0, 1, 0, 1]) {
    fireEvent.click(buttons[i]);
    screen.getByDisplayValue("Nháp sửa " + i);
    fireEvent.click(screen.getByText("Bỏ gắn mục BM-04"));
    screen.getByDisplayValue("Nháp tư vấn");
    close();
  }
  expect(sessionStorage.getItem("selected:42/courses/1")).toBeNull();
});

it.each([200, 503])(
  "Phản hồi muộn %i của Đề cương không ghi đè BM-03 khi chuyển bước",
  async (status) => {
    sessionStorage.clear();
    let finish!: () => void;
    const waiting = new Promise<void>((resolve) => {
      finish = resolve;
    });
    server.use(
      http.get("*/acceptance/minutes", () => json(null)),
      http.get("*/agent/agents", () =>
        json({
          agents: [],
          advisors: {
            syllabus: { quick_commands: ["Hỏi A"] },
            minutes: { quick_commands: ["Hỏi B"] },
          },
        }),
      ),
      http.post("*/agent/chat", async ({ request }) => {
        const a = JSON.parse(await request.text()).agent_type === "syllabus";
        if (a) {
          await waiting;
          if (status === 503)
            return json({ error: { code: "ADVISOR_UNAVAILABLE" } }, { status });
        }
        return json({
          conversation_id: a ? "advisor_syllabus_A" : "advisor_minutes_B",
          reply: a ? "Đáp A" : "Đáp B",
        });
      }),
      http.get("*/agent/history", ({ request }) =>
        json([
          {
            id: 1,
            sender: "assistant",
            text: request.url.endsWith("_A") ? "Đáp A" : "Đáp B",
          },
        ]),
      ),
    );
    open("/courses/1/syllabus");
    async function change(path: string) {
      fireEvent.click(screen.getByLabelText("Đóng"));
      await act(async () => {
        history.pushState({}, "", "/courses/1/" + path);
        window.dispatchEvent(new PopStateEvent("popstate"));
      });
      fireEvent.click(await screen.findByText("Trợ lý AI"));
    }
    fireEvent.click(await screen.findByText("Trợ lý AI"));
    fireEvent.click(await screen.findByText("Hỏi A"));
    fireEvent.click(screen.getByText("Gửi"));
    await change("council?tab=minutes");
    fireEvent.click(await screen.findByText("Hỏi B"));
    fireEvent.click(screen.getByText("Gửi"));
    await screen.findByText("Đáp B");
    fireEvent.change(screen.getByLabelText("Yêu cầu"), {
      target: { value: "Nháp BM-03" },
    });
    finish();
    await waitFor(() => expect(screen.queryByText("Đang xử lý…")).toBeNull());
    expect(screen.queryByText(/Máy chủ gặp lỗi/)).toBeNull();
    screen.getByDisplayValue("Nháp BM-03");
    if (status === 503) {
      await change("syllabus");
      await screen.findByText(/Máy chủ gặp lỗi/);
      screen.getByDisplayValue("Hỏi A");
      expect((screen.getByText("Gửi") as HTMLButtonElement).disabled).toBe(
        false,
      );
      await change("council?tab=minutes");
      screen.getByDisplayValue("Nháp BM-03");
      expect(screen.queryByText(/Máy chủ gặp lỗi/)).toBeNull();
      return;
    }
    expect(screen.queryByText("Đáp A")).toBeNull();
    screen.getByText("Đáp B");
    for (const path of ["syllabus", "council?tab=minutes", "syllabus"]) {
      await change(path);
      await screen.findByText(path === "syllabus" ? "Đáp A" : "Đáp B");
      expect(
        screen.queryByText(path === "syllabus" ? "Đáp B" : "Đáp A"),
      ).toBeNull();
    }
  },
);

it("Đăng xuất từ tab khác đóng trợ lý và xóa hội thoại cục bộ", async () => {
  const peer = new BroadcastChannel("aqbb-session");
  try {
    server.use(
      http.get("*/agent/agents", () =>
        json({ agents: [], advisors: { syllabus: { quick_commands: [] } } }),
      ),
    );
    open("/courses/1/syllabus");
    fireEvent.click(await screen.findByText("Trợ lý AI"));
    fireEvent.change(screen.getByLabelText("Yêu cầu"), {
      target: { value: "Bản nháp A" },
    });
    sessionStorage.setItem("aqbb:42:old", "old");
    peer.postMessage("logout");
    await screen.findByText("Đăng nhập AQBB");
    expect(sessionStorage.getItem("aqbb:42:old")).toBeNull();
    expect(screen.queryByDisplayValue("Bản nháp A")).toBeNull();
    peer.postMessage("login");
    await screen.findByText("Tổng quan ngân hàng câu hỏi thi");
    expect(screen.queryByDisplayValue("Bản nháp A")).toBeNull();
  } finally {
    peer.close();
  }
});

it("Trợ lý giữ nháp sau lỗi 503, gửi lại một lần rồi xóa nháp", async () => {
  const attempts: string[] = [];
  server.use(
    http.get("*/agent/agents", () =>
      json({
        agents: [],
        advisors: { syllabus: { quick_commands: ["Kiểm tra CLO mẫu"] } },
      }),
    ),
    http.post("*/agent/chat", async ({ request }) => {
      attempts.push(JSON.parse(await request.text()).message);
      if (attempts.length === 1) {
        return json(
          {
            error: {
              code: "ADVISOR_UNAVAILABLE",
              message: "Chi tiết kỹ thuật mẫu",
            },
          },
          { status: 503 },
        );
      }
      return json({
        conversation_id: "advisor_syllabus_retry",
        reply: "Đã kiểm tra CLO mẫu",
      });
    }),
    http.get("*/agent/history", () => json([])),
  );
  open("/courses/1/syllabus");
  fireEvent.click(await screen.findByText("Trợ lý AI"));
  fireEvent.click(await screen.findByText("Kiểm tra CLO mẫu"));
  fireEvent.click(screen.getByText("Gửi"));
  await screen.findAllByText(/Máy chủ gặp lỗi/);
  expect(screen.queryByText(/Chi tiết kỹ thuật mẫu/)).toBeNull();
  fireEvent.click(screen.getByLabelText("Đóng"));
  fireEvent.click(screen.getByText("Trợ lý AI"));
  await screen.findByDisplayValue("Kiểm tra CLO mẫu");
  fireEvent.click(screen.getByText("Gửi"));
  await screen.findByText("Đã kiểm tra CLO mẫu");
  expect(attempts).toEqual(["Kiểm tra CLO mẫu", "Kiểm tra CLO mẫu"]);
  expect((screen.getByLabelText("Yêu cầu") as HTMLTextAreaElement).value).toBe(
    "",
  );
});
