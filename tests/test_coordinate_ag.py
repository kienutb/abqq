"""Offline checks for the AG handoff. No external provider is invoked."""
import subprocess
from types import SimpleNamespace

import pytest

from scripts import coordinate_ag as qa


def test_handoff_includes_only_aggregate_results():
    raw = "private details\n Tests  23 passed (23)\n188 passed in 88.35s (0:01:28)\nprivate path"
    assert qa.summarize(raw, 0, True) == "test.bat=PASS, Vitest=23, pytest=188, git diff --check=PASS"
    assert "pytest=191" in qa.summarize("1 failed, 191 passed in 58.37s", 1, True)
    assert qa.summarize("private failure", 1, False) == "test.bat=FAIL, Vitest=?, pytest=?, git diff --check=FAIL"


def test_ag_isolated_working_directory_and_environment(monkeypatch):
    monkeypatch.setattr(qa.shutil, "which", lambda _: "agy.exe")
    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-only")
    monkeypatch.setenv("DATABASE_URL", "synthetic-only")

    def fake(args, **options):
        assert options["cwd"] != qa.ROOT
        assert not list(qa.Path(options["cwd"]).iterdir())
        assert "GEMINI_API_KEY" not in options["env"]
        assert "DATABASE_URL" not in options["env"]
        assert options["stdin"] == subprocess.DEVNULL
        assert "synthetic-only" not in args[-1]
        return SimpleNamespace(returncode=0, stdout="AG-QA\nĐề xuất mẫu")

    monkeypatch.setattr(qa.subprocess, "run", fake)
    assert qa.ask_ag(qa.summarize("synthetic-only", 0, True)) == "AG-QA\nĐề xuất mẫu"


@pytest.mark.parametrize("timeout", [False, True])
def test_ag_missing_response_is_not_success(monkeypatch, timeout):
    monkeypatch.setattr(qa.shutil, "which", lambda _: "agy.exe")

    def unavailable(*args, **kwargs):
        if timeout:
            raise subprocess.TimeoutExpired("agy", 1)
        return SimpleNamespace(returncode=1, stdout="Authentication required")

    monkeypatch.setattr(qa.subprocess, "run", unavailable)
    assert qa.ask_ag("test.bat=PASS") is None

def test_source_stamp_tracks_edits_without_reading_secrets(tmp_path, monkeypatch):
    monkeypatch.setattr(qa.subprocess, "check_output", lambda *a, **kw: b"a.py\0.env\0notes.log\0")
    script = tmp_path / "a.py"
    script.write_text("one")
    first = qa.source_stamp(tmp_path)
    (tmp_path / ".env").write_text("fake")
    (tmp_path / "notes.log").write_text("ignored")
    assert qa.source_stamp(tmp_path) == first
    script.write_text("two")
    assert qa.source_stamp(tmp_path) != first
    script.unlink()
    assert qa.source_stamp(tmp_path) != first


def test_unchanged_run_skips_tests_and_ag(tmp_path, monkeypatch):
    monkeypatch.setattr(qa, "ROOT", tmp_path)
    monkeypatch.setattr(qa, "source_stamp", lambda _: "same")
    monkeypatch.setattr(qa.sys, "argv", ["coordinate_ag.py", "--if-changed"])
    (tmp_path / "logs").mkdir()
    (tmp_path / "logs/ag-qa-passed.sha256").write_text("same")
    monkeypatch.setattr(qa.subprocess, "run", lambda *a, **kw: pytest.fail("Unexpected run"))
    assert qa.main() == 0
