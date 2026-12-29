import { useEffect, useState } from "react";
import {
  BrowserRouter,
  Link,
  NavLink,
  Navigate,
  Routes,
  Route,
  useNavigate,
  useParams,
  useLocation,
} from "react-router-dom";
import {
  QueryClient,
  QueryClientProvider,
  useQueryClient,
  useIsMutating,
} from "@tanstack/react-query";
import {
  BookOpen,
  Activity,
  Search,
  Plus,
  Trash2,
  RotateCcw,
  ChevronRight,
  ChevronDown,
  Eye,
  EyeOff,
  BookMarked,
  FileText,
  ListChecks,
  Library,
  Grid3X3,
  ScrollText,
  FolderOpen,
  PenLine,
  ClipboardCheck,
  FileDown,
  History,
  Layers,
  MessageSquare,
  KeyRound,
  LayoutDashboard,
  LogOut,
  Users,
} from "lucide-react";
import {
  Context,
  Editor,
  Load,
  Modal,
  useApp,
  useRead,
  useSend,
  label,
  type Row,
} from "./ui";
import Syllabus from "./components/SyllabusView";
import Policy from "./components/PolicyAndModuleView";
import Matrix from "./components/MatrixView";
import Materials from "./components/MaterialView";
import Author from "./components/QuestionAuthoringView";

import Council from "./components/Council";
import ExportView from "./components/ExportView";

import Bank from "./components/Bank";
import Drawer from "./components/AgentChatDrawer";
import AdminLlmKeys from "./components/AdminLlmKeys";
import "./style.css";
const pages: Record<string, string> = {
  syllabus: "Đề cương",
  policy: "Chính sách thi",
  matrix: "Ma trận",
  materials: "Tài liệu",
  questions: "Sinh câu hỏi",
  critic: "Thẩm định",
  bank: "Ngân hàng",
  council: "Nghiệm thu",
  export: "Xuất bản",
  audit: "Nhật ký",
};
const pageIcons = [
  FileText,
  ScrollText,
  Grid3X3,
  FolderOpen,
  PenLine,
  ListChecks,
  Library,
  ClipboardCheck,
  FileDown,
  History,
];
const groups: Record<number, string> = {
  0: "Thiết lập",
  3: "Biên soạn",
  7: "Hồ sơ",
};
const metrics: Record<string, typeof Library> = {
  total_courses: BookMarked,
  total_questions: Layers,
  total_approved_questions: ClipboardCheck,
  total_matrices: Grid3X3,
  total_proposals: MessageSquare,
  total_audits: History,
};
function Brand() {
  return (
    <span className="brand">
      <BookOpen size={32} strokeWidth={2.2} />
      AQBB
    </span>
  );
}
export function Login() {
  const [visible, reveal] = useState(false);
  const m = useSend(),
    nav = useNavigate(),
    client = useQueryClient();
  return (
    <main className="entry">
      <aside>
        <Brand />
        <div>
          <h2>
            Ngân hàng
            <br />
            câu hỏi thi
          </h2>
          <p>Từ đề cương học phần đến hồ sơ nghiệm thu.</p>
        </div>
        <svg viewBox="0 0 520 320" aria-hidden="true">
          <g fill="none" stroke="#86d6c7" opacity=".23">
            {Array.from({ length: 16 }, (_, i) => (
              <circle key={i} cx="280" cy="205" r={65 + i * 15} />
            ))}
          </g>
          {["#66c7bc", "#f1be67", "#a6e8cf"].map((fill, i) => (
            <g
              key={fill}
              transform={
                "translate(" + (i === 1 ? 30 : 0) + "," + (108 - i * 54) + ")"
              }
            >
              <path d="M48 97 L288 20 458 85 219 170Z" fill={fill} />
              <path d="M48 97v36l171 74v-37Z" fill={fill} />
              <path d="M48 97v36l171 74v-37Z" fill="#002e31" opacity=".32" />
              <path d="M219 171L457 86v31l-238 87Z" fill="#fff9e8" />
              <path d="M220 206l239-86" stroke={fill} strokeWidth="5" />
              <path d="M72 120l73 31" stroke="white" strokeWidth="4" />
            </g>
          ))}
          <path fill="#e67f51" d="M323 130l34-12v68l-17-7-17 17Z" />
        </svg>
      </aside>
      <div className="entryForm">
        <div>
          <Brand />
          <h1>Đăng nhập AQBB</h1>
          <p>Dùng tài khoản được cấp để mở không gian làm việc.</p>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              m.mutate(
                {
                  path: "/auth/login",
                  data: Object.fromEntries(new FormData(e.currentTarget)),
                },
                {
                  onSuccess: (r) => {
                    window.dispatchEvent(new Event("aqbb-login"));
                    client.setQueryData(["/auth/me"], { user: r.user });
                    nav("/", { replace: true });
                  },
                },
              );
            }}
          >
            <label>
              Tên đăng nhập
              <input
                name="username"
                autoComplete="username"
                placeholder="Tên đăng nhập"
                required
              />
            </label>
            <label>
              Mật khẩu
              <span className="pass">
                <input
                  name="password"
                  autoComplete="current-password"
                  placeholder="Mật khẩu"
                  type={visible ? "text" : "password"}
                  required
                />
                <button
                  type="button"
                  aria-label={visible ? "Ẩn mật khẩu" : "Hiện mật khẩu"}
                  onClick={() => reveal(!visible)}
                >
                  {visible ? <EyeOff /> : <Eye />}
                </button>
              </span>
            </label>
            <button
              disabled={m.isPending}
              className="primary w-full justify-center"
            >
              Đăng nhập
            </button>
          </form>
          {m.error && <p role="alert">{m.error.message}</p>}
        </div>
      </div>
    </main>
  );
}
function Dashboard() {
  const { courses, summary, admin, write, toast } = useApp(),
    [del, set] = useState<Row>(),
    [code, edit] = useState(""),
    m = useSend();
  const [query, search] = useState(""),
    [filter, choose] = useState(""),
    [restore, show] = useState(false);
  const normalize = (v: string) =>
    v
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "")
      .toLowerCase()
      .replace(/đ/g, "d");
  const list = courses.filter(
    (c: Row) =>
      normalize(c.ma_hoc_phan + " " + c.ten_hoc_phan).includes(
        normalize(query.trim()),
      ) &&
      (!filter || c.hinh_thuc_thi === filter),
  );
  return (
    <>
      <div className="heading">
        <h1>Tổng quan học phần</h1>
        <div>
          {admin && (
            <button onClick={() => show(true)}>
              <RotateCcw />
              Khôi phục
            </button>
          )}
          {write && (
            <Link className="primary" to="/courses/new">
              <Plus />
              Tạo học phần
            </Link>
          )}
        </div>
      </div>
      {restore && (
        <Modal title="Khôi phục bản sao JSON" close={() => show(false)}>
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              const f = new FormData(e.currentTarget).get("file") as File;
              try {
                m.mutate(
                  {
                    path: "/courses/backup/restore",
                    data: JSON.parse(await f.text()),
                  },
                  { onSuccess: () => show(false) },
                );
              } catch {
                toast("Tệp JSON không hợp lệ");
              }
            }}
          >
            <label>
              Chọn bản sao học phần
              <input name="file" type="file" required accept=".json" />
            </label>
            <button disabled={m.isPending} className="primary">
              Khôi phục học phần
            </button>
            {m.error?.message}
          </form>
        </Modal>
      )}
      {Object.keys(summary).length > 0 && (
        <section className="metrics">
          {Object.entries(summary).map(([k, v]) => {
            const Icon = metrics[k] || Layers;
            return (
              <div key={k}>
                <Icon />
                <span>{label(k)}</span>
                <strong>{String(v)}</strong>
              </div>
            );
          })}
        </section>
      )}
      <section className="catalog">
        <div className="catalogTop">
          <h2>
            Học phần của bạn <small>{list.length}</small>
          </h2>
          <div className="search">
            <Search />
            <input
              type="search"
              aria-label="Tìm học phần"
              placeholder="Tìm tên hoặc mã học phần"
              value={query}
              onChange={(e) => search(e.target.value)}
            />
          </div>
          <select
            aria-label="Lọc hình thức thi"
            value={filter}
            onChange={(e) => choose(e.target.value)}
          >
            <option value="">Tất cả hình thức thi</option>
            {Array.from(
              new Set<string>(
                courses.map((c: Row) => c.hinh_thuc_thi).filter(Boolean),
              ),
            ).map((t) => (
              <option key={t}>{t}</option>
            ))}
          </select>
        </div>
        {!list.length ? (
          <div className="empty">
            <Library />
            <h2>
              {courses.length ? "Không tìm thấy học phần" : "Chưa có học phần"}
            </h2>
            {courses.length ? (
              <button
                onClick={() => {
                  search("");
                  choose("");
                }}
              >
                Xóa bộ lọc
              </button>
            ) : write ? (
              "Tạo học phần từ đề cương để bắt đầu."
            ) : (
              "Liên hệ quản trị viên để được phân công."
            )}
          </div>
        ) : (
          <div className="courseList">
            <div className="row head">
              <span>Học phần</span>
              <span>Hình thức thi</span>
              <span>Câu hỏi</span>
              <span>Tiến độ</span>
            </div>
            {list.map((c: Row) => (
              <div key={c.id} className="row">
                <Link
                  className="courseName"
                  to={"/courses/" + c.id + "/syllabus"}
                >
                  <BookMarked />
                  <span>
                    {c.ten_hoc_phan}
                    <small>
                      {c.ma_hoc_phan} · {c.so_tin_chi} tín chỉ · v
                      {c.bank_version}
                    </small>
                  </span>
                </Link>
                <span>{c.hinh_thuc_thi}</span>
                <span>
                  {c.so_cau_thuc_te} câu
                  <small>{c.so_cau_approved} đã duyệt</small>
                </span>
                <span className="progress">
                  {c.tien_do_label}
                  <progress
                    value={c.tien_do_pct}
                    max="100"
                    aria-label={c.tien_do_label}
                  />
                </span>
                <div className="rowActions">
                  {admin && (
                    <button
                      className="danger"
                      aria-label={"Xóa " + c.ma_hoc_phan}
                      onClick={() => {
                        edit("");
                        set(c);
                      }}
                    >
                      <Trash2 />
                    </button>
                  )}
                  <Link
                    aria-label={"Mở " + c.ma_hoc_phan}
                    to={"/courses/" + c.id + "/syllabus"}
                  >
                    <ChevronRight />
                  </Link>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>
      {del && (
        <Modal
          title="Xóa học phần và toàn bộ dữ liệu liên quan"
          close={() => set(undefined)}
        >
          <label>
            Nhập {del.ma_hoc_phan} để xác nhận
            <input value={code} onChange={(e) => edit(e.target.value)} />
          </label>
          <button
            disabled={!code || code !== del.ma_hoc_phan || m.isPending}
            onClick={() =>
              m.mutate(
                {
                  path:
                    "/dashboard/courses/" +
                    del.id +
                    "?confirm_code=" +
                    encodeURIComponent(code),
                  method: "DELETE",
                },
                { onSuccess: () => set(undefined) },
              )
            }
          >
            Xác nhận xóa
          </button>
        </Modal>
      )}
    </>
  );
}
function Admin() {
  const users = useRead("/users"),
    { courses } = useApp(),
    [id, pick] = useState(""),
    path = id ? "/courses/" + id + "/members" : "",
    members = useRead(path),
    [u, set] = useState<Row>();
  return (
    <Load q={users}>
      {(list) => (
        <>
          <div className="flex flex-wrap items-center justify-between gap-2 mb-4">
            <h1 className="mb-0">Người dùng và phân công</h1>
            <div className="flex flex-wrap gap-1">
              <Link to="/admin/users" className="active">
                Tài khoản &amp; phân công
              </Link>
              <Link aria-label="API Key" to="/admin/llm-keys">
                API Key Gemini
              </Link>
            </div>
          </div>
          <section>
            <button className="primary" onClick={() => set({})}>
              Tạo tài khoản
            </button>
            {list.map((x: Row) => (
              <div className="account" key={x.id}>
                {x.full_name} · {label(x.role)}{" "}
                <button onClick={() => set(x)}>Cập nhật</button>
              </div>
            ))}
          </section>
          <select
            aria-label="Phân công học phần"
            onChange={(e) => pick(e.target.value)}
          >
            <option value="">Chọn học phần</option>
            {courses.map((c: Row) => (
              <option key={c.id} value={c.id}>
                {c.ten_hoc_phan}
              </option>
            ))}
          </select>
          {id && (
            <Load q={members}>
              {(a) => (
                <Editor
                  key={id}
                  path={path}
                  type="CourseMembersUpdateRequest"
                  initial={{
                    members: a.map(({ user_id, course_role }: Row) => ({
                      user_id,
                      course_role,
                    })),
                  }}
                  options={{ user_id: list }}
                />
              )}
            </Load>
          )}
          {u && (
            <Modal title="Tài khoản" close={() => set(undefined)}>
              <Editor
                key={u.id ?? "new"}
                type={u.id ? "UserUpdateRequest" : "UserCreateRequest"}
                initial={u.id ? u : {}}
                path={u.id ? "/users/" + u.id : "/users"}
                method={u.id ? "PUT" : "POST"}
                done={() => set(undefined)}
              />
            </Modal>
          )}
        </>
      )}
    </Load>
  );
}
function Course() {
  const { courseId: id, page = "syllabus" } = useParams(),
    q = useRead("/dashboard/courses/" + id + "/state"),
    ctx = useApp(),
    base = "/courses/" + id;

  useEffect(() => {
    const nav = document.querySelector(".workspace nav");
    const active = nav?.querySelector<HTMLElement>(".active");
    function center() {
      if (nav && active && nav.scrollWidth > nav.clientWidth)
        nav.scrollLeft =
          active.offsetLeft - nav.clientWidth / 2 + active.offsetWidth / 2;
    }
    center();
    window.addEventListener("resize", center);
    return () => window.removeEventListener("resize", center);
  }, [page, q.data]);
  const selectionKey = "selected:" + ctx.user.id + base;
  const [selected, save] = useState<string[]>(() =>
    JSON.parse(sessionStorage.getItem(selectionKey) || "[]"),
  );
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [assistantRequest, setAssistantRequest] = useState<Row | null>(null);
  function select(codes: string[]) {
    save(codes);
    sessionStorage.setItem(selectionKey, JSON.stringify(codes));
  }
  function openAssistant(req: Row) {
    setAssistantRequest({ ...req, nonce: Date.now() });
    setDrawerOpen(true);
  }
  function clearAssistantRequest() {
    setAssistantRequest(null);
  }
  if (!Object.prototype.hasOwnProperty.call(pages, page))
    return <Navigate to={base + "/syllabus"} replace />;
  return (
    <Load q={q}>
      {(state) => (
        <Context.Provider
          value={{
            ...ctx,
            id,
            base,
            state,
            selected,
            select,
            drawerOpen,
            setDrawerOpen,
            assistantRequest,
            openAssistant,
            clearAssistantRequest,
            page,
            roles: state.my_course_roles || [],
          }}
        >
          <div className="workspace">
            <nav aria-label="Quy trình học phần">
              <div className="current">
                <small>{state.course?.ma_hoc_phan}</small>
                <strong>{state.course?.ten_hoc_phan}</strong>
              </div>
              {Object.entries(pages).map(([p, t], i) => {
                const Icon = pageIcons[i];
                return (
                  <div key={p}>
                    {groups[i] && <small>{groups[i]}</small>}
                    <NavLink to={base + "/" + p}>
                      <Icon />
                      {p === "bank" ? "Ngân hàng câu hỏi" : t}
                    </NavLink>
                  </div>
                );
              })}
            </nav>
            <div className="min-w-0" key={base + page}>
              <div className="heading">
                <h1>{pages[page]}</h1>
                <Drawer />
              </div>
              {page === "syllabus" && <Syllabus />}
              {page === "critic" && <Bank />}
              {page === "bank" && <Bank />}
              {page === "council" && <Council />}
              {page === "export" && <ExportView />}
              {page === "audit" && <Bank />}
              {page === "policy" && <Policy />}
              {page === "matrix" && <Matrix />}
              {page === "materials" && <Materials />}
              {page === "questions" && <Author />}
            </div>
          </div>
        </Context.Provider>
      )}
    </Load>
  );
}
function Shell() {
  const me = useRead("/auth/me"),
    stats = useRead(me.data ? "/dashboard/stats" : ""),
    health = useRead("/health"),
    m = useSend(),
    nav = useNavigate(),
    loc = useLocation(),
    ctx = useApp();
  return (
    <Load q={me}>
      {({ user }) => (
        <Load q={stats}>
          {(data) => {
            const admin = user.role === "admin",
              write = admin || user.role === "giang_vien",
              review = admin || user.role === "hoi_dong",
              h = health.data?.components;
            return (
              <Context.Provider
                value={{ ...ctx, ...data, user, admin, write, review }}
              >
                <header className="top">
                  <div className="topInner">
                    <Link to="/" className="font-bold text-xl">
                      <Brand />
                    </Link>
                    <NavLink aria-label="Tổng quan" to="/" end>
                      <LayoutDashboard size={17} />
                      Tổng quan
                    </NavLink>
                    <select
                      className="sm:max-w-xs"
                      aria-label="Học phần"
                      value={loc.pathname.match(/^\/courses\/(\d+)/)?.[1] || ""}
                      onChange={(e) =>
                        nav(
                          e.target.value
                            ? "/courses/" + e.target.value + "/syllabus"
                            : "/",
                        )
                      }
                    >
                      <option value="">Chọn học phần</option>
                      {data.courses.map((c: Row) => (
                        <option key={c.id} value={c.id}>
                          {c.ma_hoc_phan} · {c.ten_hoc_phan} · {c.so_tin_chi} TC
                          · v{c.bank_version}
                        </option>
                      ))}
                    </select>
                    <details className="system">
                      <summary aria-label="Trạng thái hệ thống">
                        <Activity />
                        <span>Hệ thống</span>
                      </summary>
                      <small>
                        {h
                          ? "DB " +
                            (h.database === "healthy" ? "ổn" : "lỗi") +
                            " · Gemini " +
                            (h.gemini_keys_total > 0
                              ? h.gemini_keys_healthy +
                                "/" +
                                h.gemini_keys_total +
                                " key"
                              : h.gemini_api_configured
                                ? "đã cấu hình"
                                : "chưa cấu hình") +
                            " · FAISS " +
                            (h.faiss_available ? "có" : "không")
                          : "Chưa có trạng thái hệ thống"}
                      </small>
                    </details>
                    {admin && (
                      <>
                        <Link aria-label="Quản trị" to="/admin/users">
                          <Users size={16} />
                          Quản trị
                        </Link>
                        <Link to="/admin/llm-keys">
                          <KeyRound size={16} />
                          API Key
                        </Link>
                      </>
                    )}
                    <details className="profile">
                      <summary
                        aria-label={user.full_name + " · " + label(user.role)}
                        className="cursor-pointer"
                      >
                        <b>
                          {user.full_name?.trim().split(" ").pop()?.charAt(0)}
                        </b>
                        <span>
                          {user.full_name}
                          <small>{label(user.role)}</small>
                        </span>
                        <ChevronDown />
                      </summary>
                      <button
                        onClick={() =>
                          m.mutate(
                            { path: "/auth/logout" },
                            {
                              onSuccess: () =>
                                window.dispatchEvent(new Event("expired")),
                            },
                          )
                        }
                      >
                        <LogOut size={16} />
                        Đăng xuất
                      </button>
                    </details>
                  </div>
                </header>
                <main className="shell">
                  <Routes>
                    <Route path="/" element={<Dashboard />} />
                    <Route
                      path="/admin/users"
                      element={admin ? <Admin /> : <Navigate to="/" replace />}
                    />
                    <Route
                      path="/admin/llm-keys"
                      element={
                        admin ? <AdminLlmKeys /> : <Navigate to="/" replace />
                      }
                    />
                    <Route
                      path="/courses/new"
                      element={write ? <Syllabus /> : <Navigate to="/" />}
                    />
                    <Route
                      path="/courses/:courseId/:page"
                      element={<Course key={loc.pathname.split("/")[2]} />}
                    />
                    <Route path="*" element={<Navigate to="/" />} />
                  </Routes>
                </main>
              </Context.Provider>
            );
          }}
        </Load>
      )}
    </Load>
  );
}
function Root() {
  const nav = useNavigate(),
    client = useQueryClient(),
    [msg, toast] = useState(""),
    busy = useIsMutating();
  useEffect(() => {
    const channel =
      typeof BroadcastChannel === "undefined"
        ? null
        : new BroadcastChannel("aqbb-session");
    const clearSession = () => {
      client.clear();
      toast("");
      for (const key of Object.keys(sessionStorage)) {
        if (key.startsWith("aqbb:") || key.startsWith("selected:"))
          sessionStorage.removeItem(key);
      }
    };
    const reset = () => {
      clearSession();
      nav("/login", { replace: true });
    };
    // Cookies are shared between tabs. Never broadcast credentials or chat data.
    const expire = () => {
      channel?.postMessage("logout");
      reset();
    };
    const login = () => {
      clearSession();
      channel?.postMessage("login");
    };
    if (channel)
      channel.onmessage = ({ data }) => {
        if (data === "logout") reset();
        if (data === "login") {
          clearSession();
          nav("/", { replace: true });
        }
      };
    window.addEventListener("expired", expire);
    window.addEventListener("aqbb-login", login);
    return () => {
      window.removeEventListener("expired", expire);
      window.removeEventListener("aqbb-login", login);
      channel?.close();
    };
  }, [client, nav]);
  useEffect(() => {
    const t = setTimeout(() => toast(""), 5000);
    return () => clearTimeout(t);
  }, [msg]);
  return (
    <Context.Provider value={{ toast }}>
      <Routes>
        <Route path="/login" element={<Login />} />
        <Route path="*" element={<Shell />} />
      </Routes>
      {(msg || busy > 0) && (
        <div
          role="status"
          className="fixed bottom-5 left-5 rounded-xl bg-slate-900 px-5 py-3 text-white"
        >
          {busy ? "Đang xử lý…" : msg}
        </div>
      )}
    </Context.Provider>
  );
}
export default function App() {
  const [client] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: { retry: false, refetchOnWindowFocus: false },
        },
      }),
  );
  return (
    <QueryClientProvider client={client}>
      <BrowserRouter
        future={{ v7_startTransition: true, v7_relativeSplatPath: true }}
      >
        <Root />
      </BrowserRouter>
    </QueryClientProvider>
  );
}
