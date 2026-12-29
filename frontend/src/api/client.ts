let csrf = "";
export class Failure extends Error {
  constructor(
    public code: string,
    message: string,
    public details?: unknown,
    public correlation?: string,
  ) {
    super(message);
  }
}
export async function api(
  path: string,
  method = "GET",
  data?: unknown,
  download?: string,
) {
  const headers = new Headers();
  if (method !== "GET")
    headers.set(
      "X-CSRF-Token",
      decodeURIComponent(
        document.cookie.match(/(?:^|; )aqbb_csrf=([^;]+)/)?.[1] || csrf,
      ),
    );
  if (data !== undefined && !(data instanceof FormData))
    headers.set("Content-Type", "application/json");
  const r = await fetch("/api/v1" + path, {
    credentials: "include",
    method,
    headers,
    body: data instanceof FormData ? data : JSON.stringify(data),
  }).catch(() => {
    throw new Failure(
      "NETWORK",
      "Không thể kết nối máy chủ. Vui lòng thử lại.",
    );
  });
  if (download && r.ok) {
    const cd = r.headers.get("content-disposition") || "";
    const utf8Match = cd.match(/filename\*=UTF-8''([^;\r\n]+)/i);
    const plainMatch = cd.match(/filename="?([^";\r\n]+)"?/i);
    let resolvedName = "";
    if (utf8Match?.[1]) {
      try {
        resolvedName = decodeURIComponent(utf8Match[1].trim());
      } catch {
        resolvedName = utf8Match[1].trim();
      }
    } else if (plainMatch?.[1]) {
      resolvedName = plainMatch[1].trim();
    }
    const a = document.createElement("a");
    a.href = URL.createObjectURL(await r.blob());
    a.download =
      resolvedName ||
      (r.headers.get("content-type")?.includes("zip")
        ? download.replace(/\.docx$/, ".zip")
        : download);
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 30000);
    return true;
  }
  const b = r.status === 204 ? null : await r.json().catch(() => null);
  if (!r.ok) {
    if (r.status === 401 && path != "/auth/login") {
      csrf = "";
      window.dispatchEvent(new Event("expired"));
    }
    const e = b?.error;
    if (e?.code === "EXAM_POLICY_INVALID" && Array.isArray(e.details))
      throw new Failure(
        e.code,
        e.details.filter((x: unknown) => typeof x === "string").join(" ") ||
          "Kiểm tra lại chính sách thi.",
        e.details,
        b.correlation_id,
      );
    throw new Failure(
      e?.code || String(r.status),
      r.status >= 500
        ? "Máy chủ gặp lỗi. Vui lòng thử lại."
        : e?.code === "QUESTION_LOCKED"
          ? "Câu hỏi đã khóa. Hãy tải lại danh sách."
          : e?.message ||
            (
              {
                401: "Vui lòng đăng nhập lại.",
                403: "Bạn không có quyền thực hiện.",
                422: "Kiểm tra lại dữ liệu nhập.",
              } as Record<number, string>
            )[r.status] ||
            "Yêu cầu không thành công.",
      e?.details,
      b?.correlation_id,
    );
  }
  if (
    b === null &&
    r.status !== 204 &&
    path != "/auth/logout" &&
    !/acceptance\/(minutes|revision-report)$/.test(path)
  )
    throw new Failure(
      "INVALID_RESPONSE",
      "Phản hồi không hợp lệ. Vui lòng tải lại.",
    );
  if (b?.csrf_token) csrf = b.csrf_token;
  if (path === "/auth/logout") csrf = "";
  return b;
}
