"""Run AQBB offline checks and request QA suggestions using aggregate results only."""
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def summarize(output: str, code: int, diff_ok: bool) -> str:
    """Never include free text from the repository, terminal, or test runner."""
    plain = re.sub(r"\x1b\[[0-9;]*m", "", output)
    ui = re.search(r"(?m)^\s*Tests\s+(\d+) passed \(\d+\)", plain)
    backend = re.search(r"(?m)^\s*(?:\d+ failed, )?(\d+) passed in [\d.]+s", plain)
    return (
        f"test.bat={'PASS' if code == 0 else 'FAIL'}, "
        f"Vitest={int(ui[1]) if ui else '?'}, "
        f"pytest={int(backend[1]) if backend else '?'}, "
        f"git diff --check={'PASS' if diff_ok else 'FAIL'}"
    )


def ask_ag(summary: str) -> str | None:
    exe = shutil.which("agy.exe")
    if not exe:
        return None
    prompt = (
        "Chỉ tư vấn bằng văn bản. Không dùng tool, không đọc tệp, không truy cập dự án. "
        "Ứng dụng giả định có 13 trợ lý theo bước, bản nháp, xác nhận đề xuất và hoàn tác. "
        "Kết quả kiểm thử tự động với AI giả lập, các số là số bài đạt. " + summary +
        ". Đề xuất hai ca kiểm thử ưu tiên với thao tác và kết quả mong đợi, không khẳng định "
        "đã đọc mã hoặc chạy thử. Viết tiếng Việt dưới 150 từ. Bắt đầu bằng AG-QA."
    )
    env = {k: v for k, v in os.environ.items() if k.upper() in {
        "APPDATA", "LOCALAPPDATA", "USERPROFILE", "HOME", "HOMEDRIVE", "HOMEPATH",
        "PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "COMSPEC", "TEMP", "TMP", "PROGRAMDATA",
        "PROGRAMFILES", "USERNAME", "USERDOMAIN", "SYSTEMDRIVE",
    }}
    try:
        with tempfile.TemporaryDirectory(prefix="ag-qa-") as work:
            result = subprocess.run(
                [exe, "--mode", "plan", "--print-timeout", "120s", "-p", prompt],
                cwd=work, env=env, stdin=subprocess.DEVNULL, capture_output=True,
                encoding="utf-8", errors="replace", timeout=145,
            )
    except (OSError, subprocess.TimeoutExpired):
        return None
    reply = result.stdout.strip()
    if result.returncode or not reply.startswith(("AG-QA", "**AG-QA")):
        return None
    return reply[:4000]


def source_stamp(root: Path) -> str:
    """Local marker only. Never send the digest or filenames to AG."""
    paths = subprocess.check_output(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard",
         "--", "app", "frontend/src", "scripts", "tests", "alembic", "config",
         "frontend/package.json", "frontend/package-lock.json", "frontend/index.html",
         "frontend/vite.config.*", "frontend/tsconfig*.json", "test.bat", "coordinate-ag.bat",
         "pytest.ini", "pyproject.toml", "uv.lock", "requirements*.txt"],
        cwd=root,
    )
    digest = hashlib.sha256()
    for raw in sorted(set(paths.split(b"\0")) - {b""}):
        path = root / raw.decode("utf-8")
        if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(root):
            continue
        if path.suffix.lower() not in {
            ".py", ".ts", ".tsx", ".js", ".mjs", ".css", ".html", ".json", ".yaml",
            ".yml", ".bat", ".ini", ".toml", ".lock", ".txt", ".svg",
        } or path.name.startswith(".env"):
            continue
        digest.update(raw + b"\0")
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def main() -> int:
    folder = ROOT / "logs"
    folder.mkdir(exist_ok=True)
    marker = folder / "ag-qa-passed.sha256"
    stamp = source_stamp(ROOT)
    if "--if-changed" in sys.argv and marker.exists() and marker.read_text().strip() == stamp:
        print("SKIP: Không có thay đổi kể từ lần kiểm tra đạt gần nhất.")
        return 0
    marker.unlink(missing_ok=True)
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("GEMINI_", "GOOGLE_API_KEY"))}
    env.update(AQBB_LIVE_STAGE_TEST="0", GEMINI_API_KEY="", NO_COLOR="1")
    print("Đang chạy test.bat với dữ liệu tạm…", flush=True)
    result = subprocess.run(
        ["cmd.exe", "/d", "/c", "test.bat"], cwd=ROOT, env=env,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8", errors="replace",
    )
    if result.returncode:
        print(result.stdout[-3000:])
    diff = subprocess.run(["git", "diff", "--check"], cwd=ROOT, capture_output=True)
    summary = summarize(result.stdout, result.returncode, diff.returncode == 0)
    print(summary, flush=True)
    report = folder / datetime.now().strftime("ag-qa-%Y%m%d-%H%M%S-%f.txt")
    report.write_text(summary + "\n", encoding="utf-8")
    print(f"Báo cáo tại {report}\nĐang chờ nhận xét từ AG CLI…", flush=True)
    advice = ask_ag(summary)
    note = advice or "Chưa nhận được phản hồi hợp lệ. Kiểm tra agy, đăng nhập và hạn mức."
    with report.open("a", encoding="utf-8") as stream:
        stream.write(note + "\n")
    print(note)
    if result.returncode or diff.returncode:
        return 1
    if not advice:
        return 2
    if source_stamp(ROOT) == stamp:
        marker.write_text(stamp, encoding="ascii")
    else:
        print("Mã đã thay đổi khi đang chạy. Cần kiểm tra lại ở lượt sau.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
