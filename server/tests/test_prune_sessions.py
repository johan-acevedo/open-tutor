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
