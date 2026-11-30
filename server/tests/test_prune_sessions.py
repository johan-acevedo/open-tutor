"""Retention pruning for per-session debug dirs (scripts/prune_sessions.py).

All material here is synthetic and fictional. The test never reads real
session logs; every session dir is built fresh under tmp_path.
"""

import importlib.util
import os
import time
from pathlib import Path

SPEC = importlib.util.spec_from_file_location(
    "prune_sessions", Path(__file__).parent.parent / "scripts" / "prune_sessions.py"
)
assert SPEC is not None and SPEC.loader is not None
prune_sessions = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(prune_sessions)

DAY = 86400


def make_session(base: Path, name: str, newest_age_s: float, fresh_file_age_s: float | None = None) -> Path:
    """A fake session dir whose newest file is ``newest_age_s`` old.

    When ``fresh_file_age_s`` is given, one extra file is that fresh (a live
    call next to old history in the same dir).
    """
    session = base / name
    (session / "pages").mkdir(parents=True)
    old = session / "events.jsonl"
    old.write_text("{}\n", encoding="utf-8")
    stamp = time.time() - newest_age_s
    os.utime(old, (stamp, stamp))
    for child in (session, session / "pages"):
        os.utime(child, (stamp, stamp))
    if fresh_file_age_s is not None:
        fresh = session / "pages" / "page-1.html"
        fresh.write_text("<html></html>", encoding="utf-8")
        stamp = time.time() - fresh_file_age_s
        os.utime(fresh, (stamp, stamp))
    return session


def test_old_dir_is_removed(tmp_path):
    base = tmp_path / "sessions"
    base.mkdir()
    make_session(base, "tutor-old", newest_age_s=100 * DAY)
    assert prune_sessions.main(["--dir", str(base), "--days", "90"]) == 0
    assert not (base / "tutor-old").exists()


def test_recent_dir_is_kept(tmp_path):
    base = tmp_path / "sessions"
    base.mkdir()
    make_session(base, "tutor-new", newest_age_s=10 * DAY)
    assert prune_sessions.main(["--dir", str(base), "--days", "90"]) == 0
    assert (base / "tutor-new" / "events.jsonl").is_file()


def test_dir_with_one_fresh_file_is_kept(tmp_path):
    base = tmp_path / "sessions"
    base.mkdir()
    make_session(base, "tutor-live", newest_age_s=100 * DAY, fresh_file_age_s=3600)
    assert prune_sessions.main(["--dir", str(base), "--days", "90"]) == 0
    assert (base / "tutor-live" / "events.jsonl").is_file()


def test_dry_run_deletes_nothing(tmp_path, capsys):
    base = tmp_path / "sessions"
    base.mkdir()
    make_session(base, "tutor-old", newest_age_s=100 * DAY)
    assert prune_sessions.main(["--dir", str(base), "--days", "90", "--dry-run"]) == 0
    assert (base / "tutor-old" / "events.jsonl").is_file()
    out = capsys.readouterr().out
    assert "dry-run" in out and "would delete 1" in out
    assert "tutor-old" in out


def test_refuses_missing_base_dir(tmp_path):
    assert prune_sessions.main(["--dir", str(tmp_path / "nope"), "--days", "90"]) == 2


def test_refuses_root_and_home(tmp_path, monkeypatch):
    assert prune_sessions.base_looks_wrong(Path("/")) is not None
    base = tmp_path / "sessions"
    base.mkdir()
    assert prune_sessions.base_looks_wrong(base) is None
    assert prune_sessions.main(["--dir", "/", "--days", "90"]) == 2
    monkeypatch.setenv("HOME", str(base))
    assert prune_sessions.base_looks_wrong(base) is not None
    assert prune_sessions.main(["--dir", str(base), "--days", "90"]) == 2


def test_only_direct_children_are_touched(tmp_path):
    base = tmp_path / "sessions"
    base.mkdir()
    (base / "stray.json").write_text("{}", encoding="utf-8")
    old = time.time() - 100 * DAY
    os.utime(base / "stray.json", (old, old))
    make_session(base, "tutor-old", newest_age_s=100 * DAY)
    assert prune_sessions.main(["--dir", str(base), "--days", "90"]) == 0
    assert (base / "stray.json").is_file()  # files are never deleted
    assert not (base / "tutor-old").exists()


def test_unreadable_subdir_fails_closed(tmp_path):
    base = tmp_path / "sessions"
    session = make_session(base, "tutor-locked", 120 * DAY)
    (session / "pages").chmod(0)
    try:
        if os.access(session / "pages", os.R_OK):  # running as root: chmod has no effect
            return
        deleted, _keep, skipped, _failed = prune_sessions.run(base, 90, dry_run=False)
        assert deleted == []
        assert "tutor-locked" in skipped
        assert (session / "events.jsonl").exists()
    finally:
        (session / "pages").chmod(0o700)


def test_activity_after_scan_keeps_session(tmp_path, monkeypatch):
    base = tmp_path / "sessions"
    session = make_session(base, "tutor-woke", 120 * DAY)
    real_plan = prune_sessions.plan

    def plan_then_write(*args, **kwargs):
        result = real_plan(*args, **kwargs)
        (session / "events.jsonl").write_text("{}\n{}\n", encoding="utf-8")  # a call resumes
        return result

    monkeypatch.setattr(prune_sessions, "plan", plan_then_write)
    deleted, keep, _skipped, _failed = prune_sessions.run(base, 90, dry_run=False)
    assert deleted == []
    assert "tutor-woke" in keep
    assert session.exists()


def test_retargeted_base_symlink_cannot_redirect_deletes(tmp_path, monkeypatch):
    real = tmp_path / "real-sessions"
    make_session(real, "tutor-old", 120 * DAY)
    elsewhere = tmp_path / "elsewhere"
    victim = make_session(elsewhere, "tutor-old", 120 * DAY)
    link = tmp_path / "sessions"
    link.symlink_to(real)
    real_plan = prune_sessions.plan

    def plan_then_retarget(*args, **kwargs):
        result = real_plan(*args, **kwargs)
        link.unlink()
        link.symlink_to(elsewhere)
        return result

    monkeypatch.setattr(prune_sessions, "plan", plan_then_retarget)
    deleted, _keep, _skipped, _failed = prune_sessions.run(link, 90, dry_run=False)
    assert deleted == ["tutor-old"]
    assert not (real / "tutor-old").exists()
    assert victim.exists()


def test_base_dir_matches_worker(monkeypatch, tmp_path):
    from open_tutor.reviewed_images import sessions_base_dir

    monkeypatch.setenv("TUTOR_DEBUG_LOG_DIR", "")
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    assert prune_sessions.base_dir() == sessions_base_dir(os.environ)
    monkeypatch.setenv("TUTOR_DEBUG_LOG_DIR", "~/sessions")
    assert prune_sessions.base_dir() == sessions_base_dir(os.environ) == Path("~/sessions")
