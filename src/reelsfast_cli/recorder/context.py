"""Run-time state for YAML flow execution.

`artifacts_root` is provided by the runner (CLI flag `--artifact-path` or
derived from `--reels-path` / `--appname`). The context creates a
timestamped subdirectory under it for each run.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from playwright.sync_api import Browser, BrowserContext, Page, Playwright


@dataclass
class RunContext:
    flow_path: Path
    config_raw: dict[str, Any]
    meta: dict[str, Any]
    env: dict[str, Any]
    strings: dict[str, dict[str, str]]
    locale: str
    artifacts_root: Path
    help_video: dict[str, Any] | None = None
    vars: dict[str, Any] = field(default_factory=dict)
    artifacts: Path | None = None
    screenshots: Path | None = None
    video_dir: Path | None = None
    screenshot_index: int = 0
    saved_state: dict[str, Any] | None = None
    recording: bool = False
    #: time.monotonic() when the recorded page opened — the video's t=0
    record_t0: float | None = None
    #: what happened when, in the recorded phase: [{t, type, test_id, label, say}] (→ run.json → reelsfa.st)
    timeline: list = field(default_factory=list)
    chat: list[str] = field(default_factory=list)
    playwright: Playwright | None = None
    browser: Browser | None = None
    context: BrowserContext | None = None
    page: Page | None = None
    mailpit_ids_before: set[str] = field(default_factory=set)
    subflow_exports: list[str] = field(default_factory=list)

    def artifact_root(self) -> Path:
        run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        slug = self.meta["slug"]
        locales = self.meta.get("locales") or ["en"]
        if len(locales) > 1:
            name = f"{slug}_{self.locale}_{run_id}"
        else:
            name = f"{slug}_{run_id}"
        root = self.artifacts_root / name
        root.mkdir(parents=True, exist_ok=True)
        (root / "screenshots").mkdir(exist_ok=True)
        self.artifacts = root
        self.screenshots = root / "screenshots"
        self.video_dir = root / "video"
        self.video_dir.mkdir(parents=True, exist_ok=True)
        return root

    def merged_env(self) -> dict[str, Any]:
        out = dict(self.env)
        for key, val in os.environ.items():
            if key in out or key in (
                "MAGIC_LINK_EMAIL",
                "MAILPIT_URL",
                "LANDING_URL",
                "SLOW_MO_MS",
                "HEADLESS",
                "VIDEO_TITLE",
                "VIDEO_TITLE_HOLD_S",
            ):
                out[key] = val
        return out

    def viewport(self) -> dict[str, int]:
        vp = self.meta.get("viewport") or {"width": 1280, "height": 720}
        return {"width": int(vp["width"]), "height": int(vp["height"])}

    def slow_mo(self) -> int:
        raw = os.environ.get("SLOW_MO_MS")
        if raw:
            try:
                return int(raw)
            except ValueError:
                pass
        return int(self.meta.get("slow_mo_ms") or 400)

    def headless(self) -> bool:
        if os.environ.get("PLAYWRIGHT_BACKGROUND", "").strip().lower() in ("1", "true", "yes"):
            return True
        raw = os.environ.get("HEADLESS")
        if raw is not None:
            return raw.strip().lower() in ("1", "true", "yes", "on")
        return False

    def demo_chat_enabled(self) -> bool:
        if "DEMO_CHAT" in os.environ:
            return os.environ.get("DEMO_CHAT", "1").strip().lower() not in ("0", "false", "no", "off")
        return bool(self.meta.get("demo_chat"))

    def mailpit_url(self) -> str:
        return os.environ.get("MAILPIT_URL") or self.meta.get("mailpit_url") or "http://localhost:8025"

    def email_tool(self) -> str:
        return self.meta.get("email_tool") or "mailpit"
