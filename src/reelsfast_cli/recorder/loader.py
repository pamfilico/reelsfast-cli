"""Load multi-document YAML flow files."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml


def load_flow_file(path: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Return (config_doc, phase_docs).

    Parent flows: meta/env/strings in config; steps in phase list.
    Subflows: export (optional) in config; steps in phase list.

    If a `<flow>.video.yaml` sidecar exists next to `path`, its contents
    are merged into config as `help_video`.
    """
    raw = path.read_text(encoding="utf-8")
    documents = [d for d in yaml.safe_load_all(raw) if d is not None]
    if not documents:
        raise ValueError(f"Empty flow file: {path}")

    config = dict(documents[0])
    if not isinstance(documents[0], dict):
        raise ValueError(f"First YAML document must be a mapping: {path}")

    phases: list[dict[str, Any]] = []

    if "steps" in config:
        phases.append({"record": False, "steps": config.pop("steps")})

    for doc in documents[1:]:
        if not isinstance(doc, dict):
            raise ValueError(f"Phase document must be a mapping: {path}")
        phases.append(doc)

    if not phases:
        raise ValueError(f"Flow has no steps: {path}")

    sidecar = load_video_sidecar(path)
    if sidecar is not None and "help_video" not in config:
        config["help_video"] = sidecar

    return config, phases


def load_video_sidecar(flow_path: Path) -> dict[str, Any] | None:
    """Read `<flow>.video.yaml` next to `flow_path`, if present."""
    sidecar = flow_path.with_suffix(".video.yaml")
    if not sidecar.is_file():
        return None
    raw = sidecar.read_text(encoding="utf-8")
    doc = yaml.safe_load(raw) or {}
    if not isinstance(doc, dict):
        raise ValueError(f"Invalid sidecar (expected mapping): {sidecar}")
    return doc


def load_subflow(path: Path) -> dict[str, Any]:
    raw = path.read_text(encoding="utf-8")
    documents = [d for d in yaml.safe_load_all(raw) if d is not None]
    doc = documents[0] if documents else {}
    if not isinstance(doc, dict):
        raise ValueError(f"Invalid subflow: {path}")
    return doc
