"""Capture the CI-maintained UI screenshot atlas from the replayable user scenario.

Serves the built ``web/dist`` locally on an ephemeral loopback port (no LiveKit,
no API keys, no external network), drives Playwright Chromium through every step
of ``?scenario=math-homework`` in desktop (1440x900) and mobile (390x844)
viewports, saves compressed WebP screenshots under ``design/atlas/``, and writes
``design/atlas/manifest.json`` for agents and visual editing workflows.

Any uncaught page error or console error fails the run so the atlas doubles as
real rendered-UI QA on every release.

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
import subprocess
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from PIL import Image
from playwright.async_api import async_playwright

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DIST = REPO_ROOT / "web" / "dist"
DEFAULT_OUT = REPO_ROOT / "design" / "atlas"

SCENARIO_ID = "math-homework"

# Kept in sync with web/src/scenarios.ts (MATH_HOMEWORK_SCENARIO).
STEPS: list[dict[str, str]] = [
    {
        "id": "01-landing-first",
        "title": "First visit landing (åk 1–6)",
        "description": "Warm paper start page for a new learner arriving at /ak1-6 with Räven.",
        "phase": "profiles",
        "band": "primary",
    },
    {
        "id": "02-landing-returning",
        "title": "Returning learner landing (Noa)",
        "description": "Start page welcoming returning learner Noa with recent study notes.",
        "phase": "profiles",
        "band": "primary",
    },
    {
        "id": "03-call-greeting",
        "title": "Active call — greeting",
        "description": "Live voice session arrival stage: Räven greets Noa before the first board page.",
        "phase": "live",
        "band": "primary",
    },
    {
        "id": "04-call-smart-screen",
        "title": "Active call — Smart Screen teaching",
        "description": "Mid-lesson teaching stage with interactive Smart Screen clock page and Räven pointing.",
        "phase": "live",
        "band": "primary",
    },
    {
        "id": "05-call-homework-tray",
        "title": "Active call — homework tray open",
        "description": "Learner has picked a photo of their math workbook and is about to share it with Räven.",
        "phase": "live",
        "band": "primary",
    },
    {
        "id": "06-call-quiet-work",
        "title": "Active call — quiet work on division",
        "description": "Second Smart Screen page (division) while Räven waits quietly for Noa to calculate.",
        "phase": "live",
        "band": "primary",
    },
    {
        "id": "07-session-end",
        "title": "Lesson ended — saved study notes",
        "description": "Session end card summarizing what Noa practiced and what to try next time.",
        "phase": "ended",
        "band": "primary",
    },
]

VIEWPORTS: list[dict[str, Any]] = [
    {"name": "desktop", "width": 1440, "height": 900, "is_mobile": False, "has_touch": False},
    {"name": "mobile", "width": 390, "height": 844, "is_mobile": True, "has_touch": True},
]


class _SpaHandler(http.server.SimpleHTTPRequestHandler):
    """Serve static assets from web/dist with SPA fallback and stub /api/config."""

    def do_GET(self) -> None:
        path = self.path.split("?", 1)[0]
        if path == "/api/config":
            body = b'{"posthog":null,"band":null}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        candidate = Path(self.directory) / path.lstrip("/")
        if path != "/" and not candidate.exists():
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


def _png_to_webp(png_bytes: bytes, out_path: Path, quality: int = 82) -> int:
    with Image.open(io.BytesIO(png_bytes)) as img:
        img.save(out_path, format="WEBP", quality=quality, method=6)
    return out_path.stat().st_size


async def capture_atlas(dist_dir: Path, out_dir: Path, quality: int = 82) -> dict[str, Any]:
    if not (dist_dir / "index.html").exists():
        raise FileNotFoundError(
            f"{dist_dir / 'index.html'} not found — run `cd web && npm run build` first."
        )

    out_dir.mkdir(parents=True, exist_ok=True)
    server, base_url = _start_static_server(dist_dir)
    entries: list[dict[str, Any]] = []
    errors: list[str] = []

    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch()
            try:
                for vp in VIEWPORTS:
                    context = await browser.new_context(
                        viewport={"width": vp["width"], "height": vp["height"]},
                        is_mobile=vp["is_mobile"],
                        has_touch=vp["has_touch"],
                        device_scale_factor=2 if vp["is_mobile"] else 1,
                        locale="sv-SE",
                        reduced_motion="reduce",
                    )
                    page = await context.new_page()
                    step_errors: list[str] = []
                    page.on("pageerror", lambda err: step_errors.append(f"pageerror: {err}"))
                    page.on(
                        "console",
                        lambda msg: step_errors.append(f"console.{msg.type}: {msg.text}")
                        if msg.type == "error"
                        else None,
                    )

                    for step in STEPS:
                        step_errors.clear()
                        url = f"{base_url}/?scenario={SCENARIO_ID}&step={step['id']}"
                        await page.goto(url, wait_until="networkidle")
                        await page.wait_for_selector(
                            f'[data-scenario-step="{step["id"]}"][data-scenario-ready="1"]',
                            timeout=10_000,
                        )
                        # Wait for fonts, images, and any Smart Screen iframe to settle.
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
                            }"""
                        )
                        await page.wait_for_timeout(350)

                        if step_errors:
                            errors.append(f"{step['id']} ({vp['name']}): {'; '.join(step_errors)}")

                        filename = f"{step['id']}-{vp['name']}.webp"
                        png_bytes = await page.screenshot(type="png", full_page=False)
                        size_bytes = _png_to_webp(png_bytes, out_dir / filename, quality=quality)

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
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "screens": entries,
    }
    (out_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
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
