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
    for name in ("app", "tests", "samples", "templates", "static", "config"):
        shutil.copytree(root / name, work / name,
                        ignore=shutil.ignore_patterns("__pycache__", ".env*", "*.db"))
    shutil.copy(root / "pytest.ini", work)
    env = dict(os.environ, GEMINI_API_KEY="", DATABASE_URL="sqlite:///./data/test.db",
               DATA_DIR="./data", UPLOAD_DIR="./data/uploads", BANKS_DIR="./data/banks",
               PYTHONPATH=str(work), PYTHONUTF8="1")
    result = subprocess.run([sys.executable, "-m", "pytest", "-o", "addopts=",
                             "-q", "--tb=short"], cwd=work, env=env)
sys.exit(result.returncode)
