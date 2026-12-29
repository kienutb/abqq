"""Run the Python suite in a disposable project copy without local data or .env."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory(prefix="aqbb-") as folder:
    work = Path(folder)
    for name in ("app", "tests", "samples", "templates", "static", "config", "alembic"):
        src = root / name
        if src.exists():
            shutil.copytree(
                src,
                work / name,
                ignore=shutil.ignore_patterns("__pycache__", ".env*", "*.db"),
            )
    (work / "scripts").mkdir()
    shutil.copy(root / "scripts" / "coordinate_ag.py", work / "scripts")
    frontend_dist = root / "frontend" / "dist"
    if frontend_dist.exists():
        shutil.copytree(frontend_dist, work / "frontend" / "dist")
    shutil.copy(root / "pytest.ini", work)
    if (root / "alembic.ini").exists():
        shutil.copy(root / "alembic.ini", work)
    env = dict(
        os.environ,
        GEMINI_API_KEY="",
        DATABASE_URL="sqlite:///./data/test.db",
        DATA_DIR="./data",
        UPLOAD_DIR="./data/uploads",
        BANKS_DIR="./data/banks",
        PYTHONPATH=str(work),
        PYTHONUTF8="1",
    )
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-o", "addopts=", "-q", "--tb=short"],
        cwd=work,
        env=env,
    )
sys.exit(result.returncode)
