"""Delete per-session debug directories older than N days (default 90).

Session logs live one directory per session under ``TUTOR_DEBUG_LOG_DIR``
(default ``~/.local/state/open-tutor/sessions``): ``events.jsonl``/
``report.json`` plus ``pages/`` and ``images/`` (see
``open_tutor/debug_log.py`` and ``sessions_base_dir`` in
``open_tutor/reviewed_images.py``). This script enforces the retention the
privacy page promises: anything whose newest file is older than the cutoff
goes. Run daily from the ``open-tutor-prune.timer`` systemd unit.

Safety, in order:

- only direct children of the sessions dir are ever considered;
- refuse to run when the base dir does not exist or looks wrong
  (``/`` or home);
- never delete a directory with any file modified in the last 24 h, so a
  live call is never pruned mid-session, whatever ``--days`` says;
- never print transcript content or learner names: output is counts and
  directory names only (room ids are sanitised generated ids).
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from open_tutor.debug_log import default_dir  # noqa: E402

#: A live call always writes within the last day; never touch such a dir.
LIVE_GRACE_S = 24 * 3600


def base_dir() -> Path:
    override = os.environ.get("TUTOR_DEBUG_LOG_DIR", "")
    return Path(override).expanduser() if override else default_dir()


def base_looks_wrong(base: Path) -> str | None:
    """Why ``base`` must not be pruned under, or None when it looks right."""
    try:
        resolved = base.resolve()
    except OSError:
        return f"cannot resolve {base}"
    if not base.exists() or not base.is_dir():
        return f"not a directory: {base}"
    if resolved == Path("/") or resolved == Path.home().resolve():
        return f"refusing to prune under {resolved}"
    return None


def newest_mtime(session_dir: Path) -> float | None:
    """Newest mtime under ``session_dir`` (its own when empty), None on error."""
    newest: float | None = None
    try:
        entries = list(session_dir.iterdir())
    except OSError:
        return None
    if not entries:
        try:
            return session_dir.stat().st_mtime
        except OSError:
            return None
    for root, _dirs, files in os.walk(session_dir, followlinks=False):
        for name in files:
            path = Path(root) / name
            try:
                if path.is_symlink():
                    continue
                stamp = path.stat().st_mtime
            except OSError:
                continue
            if newest is None or stamp > newest:
                newest = stamp
    if newest is None:
        try:
            newest = session_dir.stat().st_mtime
        except OSError:
            return None
    return newest


def plan(base: Path, days: int, now: float | None = None) -> tuple[list[str], list[str], list[str]]:
    """Split direct children into (prune, keep, skipped) dir names. No deletes."""
    now = time.time() if now is None else now
    cutoff = now - days * 86400
    prune, keep, skipped = [], [], []
    for child in sorted(base.iterdir(), key=lambda p: p.name):
        if child.is_symlink() or not child.is_dir():
            skipped.append(child.name)
            continue
        newest = newest_mtime(child)
        if newest is None:
            skipped.append(child.name)
            continue
        if newest >= now - LIVE_GRACE_S:
            keep.append(child.name)  # live or just-ended call: hands off
        elif newest < cutoff:
            prune.append(child.name)
        else:
            keep.append(child.name)
    return prune, keep, skipped


def run(base: Path, days: int, dry_run: bool) -> tuple[list[str], list[str], list[str], list[str]]:
    """Delete what ``plan`` marks; return (deleted, kept, skipped, failed)."""
    prune, keep, skipped = plan(base, days)
    deleted, failed = [], []
    if not dry_run:
        for name in prune:
            try:
                shutil.rmtree(base / name)
                deleted.append(name)
            except OSError:
                failed.append(name)
    else:
        deleted = []
    return deleted, keep, skipped, failed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--days", type=int, default=90, help="delete sessions older than this (default 90)")
    parser.add_argument("--dry-run", action="store_true", help="print counts only, delete nothing")
    parser.add_argument("--dir", default="", help="sessions dir (default: TUTOR_DEBUG_LOG_DIR or the worker default)")
    args = parser.parse_args(argv)
    base = Path(args.dir).expanduser() if args.dir else base_dir()
    wrong = base_looks_wrong(base)
    if wrong is not None:
        print(f"prune_sessions: {wrong}", file=sys.stderr)
        return 2
    if args.days < 0:
        print("prune_sessions: --days must be >= 0", file=sys.stderr)
        return 2
    prune, keep, skipped = plan(base, args.days)
    if args.dry_run:
        print(f"prune_sessions: base={base} days={args.days} dry-run")
        print(f"prune_sessions: would delete {len(prune)}, keep {len(keep)}, skip {len(skipped)}")
        for name in prune:
            print(f"  would delete: {name}")
        return 0
    deleted, _keep, _skipped, failed = run(base, args.days, dry_run=False)
    print(f"prune_sessions: base={base} days={args.days} deleted={len(deleted)} kept={len(keep)} skipped={len(skipped)} failed={len(failed)}")
    for name in deleted:
        print(f"  deleted: {name}")
    for name in failed:
        print(f"  failed: {name}", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
