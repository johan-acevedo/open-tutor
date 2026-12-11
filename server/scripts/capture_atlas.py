"""Capture the CI-maintained UI screenshot atlas from the replayable user scenario.

Serves the built ``web/dist`` locally on an ephemeral loopback port (no LiveKit,
no API keys, no external network), drives Playwright Chromium through every step
listed in ``web/src/scenarioSteps.json`` in desktop (1440x900) and mobile
(390x844) viewports, saves compressed WebP screenshots under ``design/atlas/``,
and writes ``design/atlas/manifest.json`` for agents and visual editing workflows.

External requests (such as the Smart Screen shell's CDN font link) are stubbed
locally and CSS animations/transitions are frozen so consecutive captures are
deterministic. Any uncaught page error or console error fails the run without
writing partial output, so the atlas doubles as rendered-UI QA on every PR and
release.

Usage:
    cd server && uv run python scripts/capture_atlas.py
"""

from __future__ import annotations

import argparse
import asyncio
import functools
import http.server
import io
import json
import shutil
import subprocess
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from PIL import Image
from playwright.async_api import Route, async_playwright

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DIST = REPO_ROOT / "web" / "dist"
DEFAULT_OUT = REPO_ROOT / "design" / "atlas"
STEPS_JSON = REPO_ROOT / "web" / "src" / "scenarioSteps.json"

SCENARIO_ID = "math-homework"

VIEWPORTS: list[dict[str, Any]] = [
    {"name": "desktop", "width": 1440, "height": 900, "scale": 1, "is_mobile": False, "has_touch": False},
    {"name": "mobile", "width": 390, "height": 844, "scale": 2, "is_mobile": True, "has_touch": True},
]

_ASSET_SUFFIXES = frozenset({
    ".js", ".mjs", ".css", ".map", ".png", ".jpg", ".jpeg", ".webp",
    ".svg", ".ico", ".woff", ".woff2", ".ttf", ".json", ".mp3", ".wav",
})

_FREEZE_CSS = """
*, *::before, *::after {
  animation-duration: 0s !important;
  animation-delay: 0s !important;
  animation-iteration-count: 1 !important;
  transition-duration: 0s !important;
  transition-delay: 0s !important;
  caret-color: transparent !important;
}
"""


def load_steps(steps_path: Path = STEPS_JSON) -> list[dict[str, str]]:
    data = json.loads(steps_path.read_text(encoding="utf-8"))
    if not isinstance(data, list) or not data:
        raise ValueError(f"{steps_path} must contain a non-empty list of scenario steps")
    return data


class _SpaHandler(http.server.SimpleHTTPRequestHandler):
    """Serve static assets from web/dist with safe SPA fallback and stub /api/config."""

    def do_GET(self) -> None:
        raw_path = self.path.split("?", 1)[0]
        if raw_path == "/api/config":
            body = b'{"posthog":null,"band":null}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        dist_root = Path(self.directory).resolve()
        rel = raw_path.lstrip("/")
        candidate = (dist_root / rel).resolve()
        if not candidate.is_relative_to(dist_root):
            self.send_error(403)
            return
        if raw_path != "/" and not candidate.exists():
            # Return 404 for missing static assets instead of silently serving HTML.
            if Path(raw_path).suffix.lower() in _ASSET_SUFFIXES:
                self.send_error(404)
                return
            self.path = "/index.html"
        super().do_GET()

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return


def _start_static_server(dist_dir: Path) -> tuple[http.server.ThreadingHTTPServer, str]:
    handler = functools.partial(_SpaHandler, directory=str(dist_dir))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{port}"


def _git_sha() -> str:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"], cwd=REPO_ROOT, text=True
        ).strip()
    except Exception:
        return "unknown"


def _png_to_webp(png_bytes: bytes, out_path: Path, quality: int = 82) -> tuple[int, int, int]:
    with Image.open(io.BytesIO(png_bytes)) as img:
        pw, ph = img.size
        img.save(out_path, format="WEBP", quality=quality, method=6)
    return out_path.stat().st_size, pw, ph


async def _stub_external(route: Route) -> None:
    """Keep captures 100% offline: fulfill external stylesheets with empty CSS, abort others."""
    url = route.request.url
    if route.request.resource_type == "stylesheet" or url.endswith(".css"):
        await route.fulfill(status=200, content_type="text/css", body="")
    else:
        await route.fulfill(status=204, body="")


async def capture_atlas(
    dist_dir: Path,
    out_dir: Path,
    quality: int = 82,
    steps_path: Path = STEPS_JSON,
) -> dict[str, Any]:
    if not (dist_dir / "index.html").exists():
        raise FileNotFoundError(
            f"{dist_dir / 'index.html'} not found — run `cd web && npm run build` first."
        )

    steps = load_steps(steps_path)
    server, base_url = _start_static_server(dist_dir)
    entries: list[dict[str, Any]] = []
    errors: list[str] = []

    with tempfile.TemporaryDirectory(prefix="talarum-atlas-") as tmp:
        stage_dir = Path(tmp)
        try:
            async with async_playwright() as p:
                browser = await p.chromium.launch()
                try:
                    for vp in VIEWPORTS:
                        context = await browser.new_context(
                            viewport={"width": vp["width"], "height": vp["height"]},
                            is_mobile=vp["is_mobile"],
                            has_touch=vp["has_touch"],
                            device_scale_factor=vp["scale"],
                            locale="sv-SE",
                            reduced_motion="reduce",
                        )
                        await context.route("https://**", _stub_external)
                        await context.route("http://**", lambda r: r.continue_() if r.request.url.startswith(base_url) else _stub_external(r))

                        page = await context.new_page()
                        step_errors: list[str] = []
                        page.on("pageerror", lambda err: step_errors.append(f"pageerror: {err}"))
                        page.on(
                            "console",
                            lambda msg: step_errors.append(f"console.{msg.type}: {msg.text}")
                            if msg.type == "error"
                            else None,
                        )

                        for step in steps:
                            step_errors.clear()
                            url = f"{base_url}/?scenario={SCENARIO_ID}&step={step['id']}"
                            await page.goto(url, wait_until="load")
                            await page.wait_for_selector(
                                f'[data-scenario-step="{step["id"]}"][data-scenario-ready="1"]',
                                timeout=10_000,
                            )
                            await page.add_style_tag(content=_FREEZE_CSS)
                            # Wait for fonts, images, and Smart Screen iframe to finish rendering.
                            await page.evaluate("() => document.fonts.ready")
                            await page.evaluate(
                                """async () => {
                                    const imgs = Array.from(document.images);
                                    await Promise.all(imgs.map(img =>
                                        img.complete ? Promise.resolve() :
                                        new Promise(r => { img.onload = r; img.onerror = r; })
                                    ));
                                    const frames = Array.from(document.querySelectorAll('iframe'));
                                    await Promise.all(frames.map(f =>
                                        f.contentDocument?.readyState === 'complete' ? Promise.resolve() :
                                        new Promise(r => { f.addEventListener('load', r, { once: true }); setTimeout(r, 1500); })
                                    ));
                                    await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
                                }"""
                            )

                            if step_errors:
                                errors.append(f"{step['id']} ({vp['name']}): {'; '.join(step_errors)}")

                            filename = f"{step['id']}-{vp['name']}.webp"
                            png_bytes = await page.screenshot(
                                type="png", full_page=False, animations="disabled"
                            )
                            size_bytes, pixel_w, pixel_h = _png_to_webp(
                                png_bytes, stage_dir / filename, quality=quality
                            )

                            entries.append({
                                "id": f"{step['id']}-{vp['name']}",
                                "step": step["id"],
                                "title": step["title"],
                                "description": step["description"],
                                "phase": step["phase"],
                                "band": step["band"],
                                "viewport": vp["name"],
                                "width": vp["width"],
                                "height": vp["height"],
                                "pixel_width": pixel_w,
                                "pixel_height": pixel_h,
                                "file": filename,
                                "bytes": size_bytes,
                            })

                        await context.close()
                finally:
                    await browser.close()
        finally:
            server.shutdown()
            server.server_close()

        if errors:
            raise RuntimeError("Console/page errors during atlas capture:\n" + "\n".join(errors))

        manifest: dict[str, Any] = {
            "scenario": SCENARIO_ID,
            "commit": _git_sha(),
            "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "screens": entries,
        }
        (stage_dir / "manifest.json").write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )

        # Commit staged output cleanly and prune any stale .webp files from removed steps.
        out_dir.mkdir(parents=True, exist_ok=True)
        expected_files = {s["file"] for s in entries} | {"manifest.json"}
        for old in out_dir.iterdir():
            if old.is_file() and old.suffix == ".webp" and old.name not in expected_files:
                old.unlink()
        for src in stage_dir.iterdir():
            shutil.copy2(src, out_dir / src.name)

    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description="Capture the Talarum UI screenshot atlas.")
    parser.add_argument("--dist", type=Path, default=DEFAULT_DIST, help="Path to built web/dist")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="Output directory (design/atlas)")
    parser.add_argument("--quality", type=int, default=82, help="WebP quality (1-100)")
    args = parser.parse_args()

    manifest = asyncio.run(capture_atlas(args.dist, args.out, quality=args.quality))
    total_kb = sum(s["bytes"] for s in manifest["screens"]) / 1024.0
    print(
        f"Captured {len(manifest['screens'])} screenshots to {args.out} "
        f"({total_kb:.1f} KB total, commit {manifest['commit']})"
    )


if __name__ == "__main__":
    main()
