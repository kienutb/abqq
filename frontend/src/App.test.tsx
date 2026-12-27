import { beforeAll, afterAll, afterEach, it, expect, vi } from "vitest";
import { cleanup, render, screen, fireEvent } from "@testing-library/react";
import { setupServer } from "msw/node";
import { http, HttpResponse } from "msw";
import App from "./App";
import { api } from "./api/client";
const json = HttpResponse.json,
  user = { role: "giang_vien", full_name: "Giảng viên A" };
const server = setupServer(
  http.get("*/auth/me", () => json({ user, csrf_token: "token" })),
  http.get("*/dashboard/stats", () => json({ summary: {}, courses: [] })),
  http.get("*/health", () => json({})),
  http.get("*/dashboard/courses/1/state", () => json({})),
  http.get("*/proposals", () => json([])),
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
  await screen.findByText("Tổng quan học phần");
  expect(await api("/users/1", "PUT", {})).toEqual(["token", "include"]);
});
it("chặn quản trị với giảng viên", async () => {
  open("/admin/users");
  await screen.findByText("Tổng quan học phần");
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
it("hết phiên đưa về đăng nhập", async () => {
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
  await screen.findByText("Tổng quan học phần");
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
  fireEvent.click(screen.getByText("Nhờ AI đề xuất sửa"));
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
it("Tìm học phần không dấu và xóa bộ lọc", async () => {
  server.use(
    http.get("*/dashboard/stats", () =>
      json({
        summary: { total_courses: 2 },
        courses: [
          { id: 1, ma_hoc_phan: "M01", ten_hoc_phan: "Hệ điều hành" },
          { id: 2, ma_hoc_phan: "M02", ten_hoc_phan: "Toán" },
        ],
      }),
    ),
  );
  open("/");
  const search = await screen.findByLabelText("Tìm học phần");
  fireEvent.change(search, { target: { value: "he dieu hanh" } });
  expect(screen.getByRole("link", { name: "Mở M01" })).toBeTruthy();
  expect(screen.queryByRole("link", { name: "Mở M02" })).toBeNull();
  fireEvent.change(search, { target: { value: "zzzz" } });
  fireEvent.click(screen.getByText("Xóa bộ lọc"));
  screen.getByRole("link", { name: "Mở M02" });
});
