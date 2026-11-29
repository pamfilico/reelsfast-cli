"""Pydantic validation for flow documents.

Schema philosophy: permissive defaults so flow files stay small. Only
`slug` and `app` are required in `meta:` — everything else falls back to
sensible local-dev values. `help_video` lives in a sidecar
`<flow>.video.yaml` (or as a top-level `help_video:` key) and is not
required for runs without `--upload`.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class HelpVideoMeta(BaseModel):
    topic_slug: str
    title: str
    locale: str = "en"
    body_markdown: str | None = None
    order_index: int = 0


class FlowMeta(BaseModel):
    slug: str
    app: str
    locales: list[str] = Field(default_factory=lambda: ["en"])
    base_url: str = "http://localhost:3001"
    email_tool: str = "mailpit"
    mailpit_url: str = "http://localhost:8025"
    viewport: dict[str, int] = Field(default_factory=lambda: {"width": 1280, "height": 720})
    slow_mo_ms: int = 400
    demo_chat: bool = False


class FlowConfig(BaseModel):
    meta: FlowMeta
    env: dict[str, Any] = Field(default_factory=dict)
    strings: dict[str, dict[str, str]] = Field(default_factory=dict)
    help_video: HelpVideoMeta | None = None


def validate_config(raw: dict[str, Any]) -> FlowConfig:
    meta_raw = raw.get("meta")
    if not meta_raw:
        raise ValueError("Flow config requires meta:")
    return FlowConfig(
        meta=FlowMeta.model_validate(meta_raw),
        env=raw.get("env") or {},
        strings=raw.get("strings") or {},
        help_video=HelpVideoMeta.model_validate(raw["help_video"]) if raw.get("help_video") else None,
    )


def validate_phases(phases: list[dict[str, Any]]) -> None:
    if not phases:
        raise ValueError("Flow requires at least one phase with steps")
    for i, phase in enumerate(phases):
        steps = phase.get("steps")
        if not steps or not isinstance(steps, list):
            raise ValueError(f"Phase {i} requires a non-empty steps list")


FORBIDDEN_STEP_KEYS = {"text", "textSelector", "getByText"}


def validate_steps(steps: list[Any], *, path: str = "") -> list[str]:
    errors: list[str] = []
    for i, step in enumerate(steps):
        loc = f"{path}steps[{i}]"
        if step is None:
            errors.append(f"{loc}: null step")
            continue
        if isinstance(step, str):
            continue
        if not isinstance(step, dict):
            errors.append(f"{loc}: step must be a mapping")
            continue
        for key in step:
            if key in FORBIDDEN_STEP_KEYS:
                errors.append(f"{loc}: forbidden locator key '{key}' (use testId)")
        if "runFlow" in step:
            rf = step["runFlow"]
            if isinstance(rf, str):
                continue
            if isinstance(rf, dict) and not rf.get("file"):
                errors.append(f"{loc}: runFlow requires file")
    return errors
