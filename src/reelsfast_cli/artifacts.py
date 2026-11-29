"""Recorded runs on disk: <artifacts>/<flow>[_<locale>]_<UTC ts>/{recording.webm, run.json}."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from reelsfast_sdk import HelpReelMeta

TS = re.compile(r"_(\d{8}T\d{6}Z)$")


@dataclass
class Run:
    dir: Path
    flow: str
    locale: str
    ts: str
    recording: Path
    help_video: dict
    timeline: list | None = None

    @property
    def key(self) -> tuple[str, str]:
        return (self.flow, self.locale)

    def meta(self) -> HelpReelMeta | None:
        hv = self.help_video or {}
        if not hv.get("topic_slug") or not hv.get("title"):
            return None
        recorded = f"{self.ts[0:4]}-{self.ts[4:6]}-{self.ts[6:8]}T{self.ts[9:11]}:{self.ts[11:13]}:{self.ts[13:15]}Z"
        return HelpReelMeta(topic_slug=hv["topic_slug"], title=hv["title"], locale=hv.get("locale") or self.locale,
                            body_markdown=hv.get("body_markdown"), order_index=int(hv.get("order_index") or 0),
                            recorded_at=recorded, timeline=self.timeline)


def read_run(d: Path) -> Run | None:
    """A finished run — has recording.webm and run.json; else None."""
    m = TS.search(d.name)
    rec, rj = d / "recording.webm", d / "run.json"
    if not m or not rec.is_file() or not rj.is_file():
        return None
    try:
        run = json.loads(rj.read_text(encoding="utf-8"))
    except ValueError:
        return None
    hv = run.get("help_video") or {}
    locale = run.get("locale") or hv.get("locale") or "en"
    return Run(dir=d, flow=run.get("flow") or d.name[: m.start()], locale=locale, ts=m.group(1), recording=rec, help_video=hv,
               timeline=run.get("timeline") if isinstance(run.get("timeline"), list) else None)


def latest_runs(artifacts: Path) -> list[Run]:
    """The newest finished run per (flow, locale)."""
    best: dict[tuple[str, str], Run] = {}
    if not artifacts.is_dir():
        return []
    for d in artifacts.iterdir():
        if not d.is_dir():
            continue
        r = read_run(d)
        if r and (r.key not in best or r.ts > best[r.key].ts):
            best[r.key] = r
    return sorted(best.values(), key=lambda r: (r.locale, int((r.help_video or {}).get("order_index") or 0), r.flow))
