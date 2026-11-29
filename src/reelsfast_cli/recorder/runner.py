"""Run a YAML flow: log in, record, write artifacts/<flow>_<locale>_<ts>/{recording.webm,run.json}.

Vendored from the `reel` recorder (pamfilico/reels). `reelsfast record` drives it; pushing is the
CLI's job (upload_callback), not the recorder's."""

from __future__ import annotations

import json
import time
import os
from pathlib import Path
from typing import Any, Callable

from playwright.sync_api import sync_playwright

from .context import RunContext
from .executor import execute_steps
from .loader import load_flow_file
from .plugins import mailpit, tahidromos
from .schema import validate_config, validate_phases, validate_steps


def _log(msg: str) -> None:
    print(msg, flush=True)


# ---- path inference --------------------------------------------------------


def _infer_reels_path(flow_path: Path) -> Path | None:
    """Walk up from `flow_path` looking for the flows root: `reelsfast/` (or the older `reels/`)."""
    for parent in flow_path.resolve().parents:
        if parent.name in ("reelsfast", "reels"):
            return parent
    return None


def _infer_appname(flow_path: Path, reels_path: Path) -> str | None:
    """First path component under reels-path is the app name."""
    try:
        rel = flow_path.resolve().relative_to(reels_path.resolve())
    except ValueError:
        return None
    parts = rel.parts
    return parts[0] if parts else None


def _resolve_paths(
    flow_path: Path,
    *,
    reels_path: str | None,
    appname: str | None,
    artifact_path: str | None,
) -> tuple[Path | None, str | None, Path]:
    """Resolve --reels-path / --appname / --artifact-path with inference fallbacks."""
    reels_dir = Path(reels_path).resolve() if reels_path else _infer_reels_path(flow_path)
    app = appname or (reels_dir and _infer_appname(flow_path, reels_dir))

    if artifact_path:
        artifacts_root = Path(artifact_path).resolve()
    elif reels_dir and app:
        artifacts_root = reels_dir / app / "artifacts"
    else:
        # Last-resort fallback: write next to the flow file under ./artifacts/.
        artifacts_root = flow_path.resolve().parent / "artifacts"

    return reels_dir, app, artifacts_root


def _finalize_video(ctx: RunContext) -> Path | None:
    if not ctx.video_dir or not ctx.artifacts:
        return None
    webms = list(ctx.video_dir.glob("*.webm"))
    if len(webms) == 1:
        target = ctx.artifacts / "recording.webm"
        webms[0].replace(target)
        _log(f"Saved: {target}")
        return target
    return None


def validate_flow(path: Path) -> list[str]:
    errors: list[str] = []
    try:
        config_raw, phases = load_flow_file(path)
        if not config_raw.get("meta"):
            if not config_raw.get("steps") and not any(p.get("steps") for p in phases):
                errors.append("Subflow requires steps")
            else:
                for i, phase in enumerate(phases):
                    errors.extend(validate_steps(phase.get("steps") or [], path=f"phase[{i}]."))
            return errors

        cfg = validate_config(config_raw)
        validate_phases(phases)
        for i, phase in enumerate(phases):
            errors.extend(validate_steps(phase.get("steps") or [], path=f"phase[{i}]."))
        meta = cfg.meta
        if cfg.strings:
            for loc in meta.locales:
                if loc not in cfg.strings:
                    errors.append(f"Missing strings.{loc} for locale {loc}")
    except Exception as exc:  # noqa: BLE001
        errors.append(str(exc))
    return errors


def _help_video_payload(ctx: RunContext) -> dict[str, Any]:
    help_video = dict(ctx.help_video or {})
    if not help_video:
        return help_video

    help_video["locale"] = ctx.locale
    locale_strings = (ctx.strings or {}).get(ctx.locale) or {}
    if locale_strings.get("video_title"):
        help_video["title"] = locale_strings["video_title"]
    elif locale_strings.get("title"):
        help_video["title"] = locale_strings["title"]
    if locale_strings.get("body_markdown"):
        help_video["body_markdown"] = locale_strings["body_markdown"]

    return help_video


def _write_run_json(ctx: RunContext, extra: dict[str, Any]) -> None:
    if not ctx.artifacts:
        return
    help_video = _help_video_payload(ctx)
    payload = {
        "app": ctx.meta["app"],
        "flow": ctx.meta["slug"],
        "help_video": help_video,
        "locale": ctx.locale,
        "timeline": ctx.timeline,
        **extra,
    }
    (ctx.artifacts / "run.json").write_text(
        json.dumps(payload, indent=2),
        encoding="utf-8",
    )


def run_flow(
    path: Path,
    *,
    reels_path: str | None = None,
    appname: str | None = None,
    artifact_path: str | None = None,
    locale: str | None = None,
    dry_run: bool = False,
    upload_callback: Callable[[Path, dict[str, Any]], None] | None = None,
) -> None:
    config_raw, phases = load_flow_file(path)
    cfg = validate_config(config_raw)
    validate_phases(phases)

    meta = cfg.meta.model_dump()
    env = cfg.env
    strings = cfg.strings
    help_video = cfg.help_video.model_dump() if cfg.help_video else None

    reels_dir, inferred_app, artifacts_root = _resolve_paths(
        path,
        reels_path=reels_path,
        appname=appname,
        artifact_path=artifact_path,
    )

    # CLI/--appname overrides take precedence; falls back to meta.app then inference.
    app = appname or meta.get("app") or inferred_app
    if app:
        meta["app"] = app

    if not dry_run:
        _log(
            f"paths: reels={reels_dir} app={meta.get('app')} artifacts={artifacts_root}"
        )

    locales = [locale] if locale else meta["locales"]
    base_dir = path.parent

    if dry_run:
        os.environ.setdefault("DEMO_CHAT", "0")

    for loc in locales:
        _log(f"===== [{loc}] {'dry-run' if dry_run else 'run'} =====")
        ctx = RunContext(
            flow_path=path,
            config_raw=config_raw,
            meta=meta,
            env=env,
            strings=strings,
            help_video=help_video,
            locale=loc,
            artifacts_root=artifacts_root,
        )
        if not dry_run:
            ctx.artifact_root()

        if dry_run:
            scope_env = ctx.merged_env()
            _log(f"meta.slug={meta['slug']} base_url={meta['base_url']} email={scope_env.get('MAGIC_LINK_EMAIL')}")
            for i, phase in enumerate(phases):
                record = bool(phase.get("record"))
                _log(f"--- phase {i} record={record} ---")
                execute_steps(
                    ctx,
                    phase.get("steps") or [],
                    base_dir=base_dir,
                    dry_run=True,
                )
            continue

        with sync_playwright() as p:
            ctx.playwright = p
            # Snapshot Mailpit ids if a Mailpit server is reachable. Many flows
            # don't use email at all — a missing Mailpit must NOT crash the run.
            # A flow that needs Mailpit will fail later (snapshotMailpit /
            # pollMagicLink) with a clearer error.
            try:
                if tahidromos.base_url() or ctx.email_tool() == "tahidromos":
                    ctx.mailpit_ids_before = tahidromos.snapshot(ctx.merged_env().get("MAGIC_LINK_EMAIL"))
                else:
                    ctx.mailpit_ids_before = mailpit.ids_snapshot(p, ctx.mailpit_url())
            except Exception as exc:  # noqa: BLE001
                _log(f"Mailpit snapshot skipped ({ctx.mailpit_url()} unreachable): {exc}")
                ctx.mailpit_ids_before = set()
            browser = p.chromium.launch(headless=ctx.headless(), slow_mo=ctx.slow_mo())
            ctx.browser = browser

            try:
                for i, phase in enumerate(phases):
                    record = bool(phase.get("record"))
                    steps = phase.get("steps") or []

                    if record:
                        if not ctx.saved_state:
                            raise RuntimeError("record phase requires saveState in a prior phase")
                        ctx.recording = True
                        ctx.context = browser.new_context(
                            storage_state=ctx.saved_state,
                            viewport=ctx.viewport(),
                            record_video_dir=str(ctx.video_dir),
                            record_video_size=ctx.viewport(),
                        )
                        ctx.page = ctx.context.new_page()
                        ctx.record_t0 = time.monotonic()  # Playwright's video starts with this page
                    else:
                        ctx.context = browser.new_context(viewport=ctx.viewport())
                        ctx.page = ctx.context.new_page()

                    if not ctx.demo_chat_enabled():
                        os.environ["DEMO_CHAT"] = "0"

                    _log(f"Phase {i} (record={record}) — {len(steps)} steps")
                    execute_steps(ctx, steps, base_dir=base_dir, dry_run=False)

                    if record and ctx.context:
                        ctx.page.close()
                        ctx.context.close()
                        ctx.page = None
                        ctx.context = None

                recording = _finalize_video(ctx)
                run_extra = {
                    "landing_url": f"{meta['base_url']}/{loc}",
                    "mailpit_url": ctx.mailpit_url(),
                    "email": ctx.merged_env().get("MAGIC_LINK_EMAIL"),
                    "dashboard_url": ctx.vars.get("dashboard_url"),
                    "recording_started_after": "dashboard",
                    "sensor_enabled_before_record": True,
                }
                _write_run_json(ctx, run_extra)

                if recording:
                    _log(f"Recording complete: {recording}")
                _log(f"Artifacts: {ctx.artifacts}")

                if recording and upload_callback is not None:
                    cb_metadata = {
                        "app": ctx.meta["app"],
                        "flow": ctx.meta["slug"],
                        "locale": ctx.locale,
                        "help_video": _help_video_payload(ctx),
                        "recording": str(recording),
                    }
                    _log(f"Running upload_callback for {ctx.artifacts}")
                    upload_callback(ctx.artifacts, cb_metadata)

            finally:
                if ctx.page:
                    try:
                        ctx.page.close()
                    except Exception:
                        pass
                if ctx.context:
                    try:
                        ctx.context.close()
                    except Exception:
                        pass
                if browser:
                    try:
                        browser.close()
                    except Exception:
                        pass
                # Rename the Playwright-default page_<hex>.webm to recording.webm
                # even when the run failed partway. Idempotent: if already
                # finalized in the success path, the glob is empty and this is
                # a no-op. Ensures the push step / consumers always find
                # `<artifacts>/recording.webm` rather than a random page name.
                try:
                    _finalize_video(ctx)
                except Exception as exc:  # noqa: BLE001
                    _log(f"finalize on failure skipped: {exc}")

        _log(f"Done [{loc}].")


def _collect_yaml_files(target: Path) -> list[Path]:
    if target.is_file():
        return [target]
    return sorted(p for p in target.rglob("*.yaml") if not p.name.endswith(".video.yaml"))
