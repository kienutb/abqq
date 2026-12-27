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
import { BookOpen, KeyRound, LayoutDashboard, LogOut, Users } from "lucide-react";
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
  critic: "Thẩm định",
  bank: "Ngân hàng",
  council: "Nghiệm thu",
  export: "Xuất bản",
  audit: "Nhật ký",
  policy: "Chính sách thi",
  matrix: "Ma trận",
  materials: "Tài liệu",
  questions: "Sinh câu hỏi",
};
export function Login() {
  const m = useSend(),
    nav = useNavigate(),
    client = useQueryClient();
  return (
    <section className="max-w-md mx-auto mt-24">
      <BookOpen className="text-indigo-600 mb-5" />
      <h1>Đăng nhập AQBB</h1>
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
                client.setQueryData(["/auth/me"], { user: r.user });
                nav("/", { replace: true });
              },
            },
          );
        }}
      >
        <label>
          Tên đăng nhập
          <input name="username" required />
        </label>
        <label>
          Mật khẩu
          <input name="password" type="password" required />
        </label>
        <button
          disabled={m.isPending}
          className="primary w-full justify-center"
        >
          Đăng nhập
        </button>
      </form>
      {m.error && <p role="alert">{m.error.message}</p>}
    </section>
  );
}
function Dashboard() {
  const { courses, summary, admin, write, toast } = useApp(),
    [del, set] = useState<Row>(),
    [code, edit] = useState(""),
    m = useSend();
  return (
    <>
      <h1>Tổng quan học phần</h1>
      <div className="grid grid-cols-2 lg:grid-cols-3 gap-x-4">
        {Object.entries(summary).map(([k, v]) => (
          <section key={k}>
            {label(k)}
            <strong className="block text-3xl text-indigo-700 mt-2">
              {String(v)}
            </strong>
          </section>
        ))}
      </div>
      {write && (
        <Link className="primary" to="/courses/new">
          Tạo học phần
        </Link>
      )}
      {admin && (
        <label>
          Khôi phục bản sao JSON
          <input
            type="file"
            accept=".json"
            onChange={async (e) => {
              const f = e.target.files?.[0];
              if (f)
                try {
                  m.mutate({
                    path: "/courses/backup/restore",
                    data: JSON.parse(await f.text()),
                  });
                } catch {
                  toast("Tệp JSON không hợp lệ");
                }
            }}
          />
        </label>
      )}
      <section className="mt-4">
        {!courses.length && "Chưa có học phần."}
        {courses.map((c: Row) => (
          <div
            key={c.id}
            className="flex flex-wrap items-center justify-between py-3 border-b"
          >
            <Link to={"/courses/" + c.id + "/syllabus"}>
              {c.ma_hoc_phan} · {c.ten_hoc_phan}
            </Link>
            <small>
              {c.tien_do_label} · {c.so_cau_thuc_te} câu
            </small>
            {admin && (
              <button
                onClick={() => {
                  edit("");
                  set(c);
                }}
              >
                Xóa
              </button>
            )}
          </div>
        ))}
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
              <Link to="/admin/llm-keys">API Key Gemini</Link>
            </div>
          </div>
          <section>
            <button onClick={() => set({})}>Tạo tài khoản</button>
            {list.map((x: Row) => (
              <div key={x.id}>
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
    if (Array.isArray(req.questionMas) && req.questionMas.length > 0) {
      select(req.questionMas);
    }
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
          <div className="lg:grid grid-cols-[210px_minmax(0,1fr)] gap-6">
            <nav className="flex flex-wrap lg:flex-col mb-5">
              {Object.entries(pages).map(([p, t], i) => (
                <NavLink key={p} to={base + "/" + p}>
                  {i + 1} · {t}
                </NavLink>
              ))}
            </nav>
            <div className="min-w-0" key={base + page}>
              <div className="float-right">
                <Drawer />
              </div>
              <h1>{pages[page]}</h1>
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
                <header className="bg-white border-b px-5 py-3 flex flex-wrap items-center gap-3">
                  <Link to="/" className="font-bold text-xl">
                    <BookOpen />
                    AQBB
                  </Link>
                  <Link to="/">
                    <LayoutDashboard size={17} />
                    Tổng quan
                  </Link>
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
                        {c.ma_hoc_phan} · {c.ten_hoc_phan} · {c.so_tin_chi} TC ·
                        v{c.bank_version}
                      </option>
                    ))}
                  </select>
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
                  {admin && (
                    <>
                      <Link to="/admin/users">
                        <Users size={16} />
                        Quản trị
                      </Link>
                      <Link to="/admin/llm-keys">
                        <KeyRound size={16} />
                        API Key
                      </Link>
                    </>
                  )}
                  <details className="ml-auto">
                    <summary className="cursor-pointer">
                      {user.full_name} · {label(user.role)}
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
                </header>
                <main className="max-w-screen-2xl mx-auto p-4 md:p-8">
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
    const expire = () => {
      client.clear();
      nav("/login", { replace: true });
    };
    window.addEventListener("expired", expire);
    return () => window.removeEventListener("expired", expire);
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
