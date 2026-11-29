"""Execute YAML flow steps against Playwright.

Step handlers are registered in STEP_HANDLERS. Each takes a StepCtx and
returns None. To add a new step type: write a `_step_<name>` function and
add it to the registry.

Most steps accept shorthand: `click: btn-login` is equivalent to
`click: {testId: btn-login}`.
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Locator, Page

from .context import RunContext
from .interpolate import build_scope, interpolate_value
from .loader import load_subflow
from .plugins import mailpit, tahidromos
from .utils import (
    demo_chat_append,
    demo_chat_render,
    demo_click,
    demo_cursor_init,
    demo_cursor_move_to,
    demo_fill,
    demo_target_highlight,
    demo_video_title_card,
)

GOTO_WAIT_UNTIL = "load"

class ReelStepError(RuntimeError):
    """Raised when a flow step fails; includes testId resolution diagnostics."""

    def __init__(
        self,
        step_type: str,
        *,
        test_id: str | None = None,
        message: str,
        diagnostics: str = "",
        cause: BaseException | None = None,
    ) -> None:
        self.step_type = step_type
        self.test_id = test_id
        self.diagnostics = diagnostics
        parts = [f"Reel step {step_type!r} failed: {message}"]
        if test_id:
            parts.append(f"testId={test_id!r}")
        if diagnostics:
            parts.append(diagnostics)
        super().__init__("\n".join(parts))
        if cause is not None:
            self.__cause__ = cause

# Generic suffix: any testId ending in ``-first`` resolves as a prefix match on
# the part before ``-first``. E.g. ``admin-project-list-item-first`` →
#   ``[data-testid^="admin-project-list-item-"]``.first
_FIRST_SUFFIX = "-first"


def _log(msg: str) -> None:
    print(msg, flush=True)


@dataclass
class StepCtx:
    ctx: RunContext
    payload: Any
    scope: dict[str, Any]
    base_dir: Path
    dry_run: bool

    @property
    def page(self) -> Page:
        assert self.ctx.page, "step requires an active page"
        return self.ctx.page

    def resolved(self) -> Any:
        try:
            return interpolate_value(self.payload, self.scope)
        except KeyError:
            if self.dry_run:
                return self.payload
            raise


def _build_scope(ctx: RunContext, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    scope = build_scope(
        meta=ctx.meta,
        env=ctx.merged_env(),
        locale=ctx.locale,
        strings=ctx.strings,
        vars_=ctx.vars,
    )
    if extra:
        scope.update(extra)
    return scope


def _resolution_description(test_id: str) -> str:
    if test_id.endswith(_FIRST_SUFFIX):
        prefix = test_id[: -len(_FIRST_SUFFIX)] + "-"
        return f"generic -first suffix [data-testid^='{prefix}'] (first match)"
    return "exact data-testid match"


def _locator(page: Page, test_id: str) -> Locator:
    # Generic ``-first`` suffix: ``foo-bar-first`` → first ``[data-testid^="foo-bar-"]``.
    if test_id.endswith(_FIRST_SUFFIX):
        prefix = test_id[: -len(_FIRST_SUFFIX)] + "-"
        return page.locator(f"[data-testid^='{prefix}']").first

    return page.get_by_test_id(test_id)


def _collect_test_ids(page: Page, *, limit: int = 40) -> list[str]:
    try:
        raw = page.evaluate(
            """() => [...document.querySelectorAll('[data-testid]')]
            .map((el) => el.getAttribute('data-testid'))
            .filter(Boolean)"""
        )
    except PlaywrightError:
        return []
    if not isinstance(raw, list):
        return []
    return [str(item) for item in raw[:limit]]


def _diagnose_locator(page: Page, test_id: str, loc: Locator) -> str:
    resolution = _resolution_description(test_id)
    lines = [f"  resolution: {resolution}"]
    try:
        count = loc.count()
    except PlaywrightError as exc:
        lines.append(f"  locator count: error ({exc})")
        return "\n".join(lines)

    lines.append(f"  locator count: {count}")
    if count == 0:
        prefix = test_id
        if test_id.endswith(_FIRST_SUFFIX):
            prefix = test_id[: -len(_FIRST_SUFFIX)] + "-"
        similar = [
            tid
            for tid in _collect_test_ids(page, limit=200)
            if tid == test_id or tid.startswith(prefix)
        ]
        if similar:
            lines.append(f"  similar testids on page: {similar[:25]}")
        else:
            lines.append(
                "  similar testids on page: (none — element missing or wrong testId in YAML/UI)"
            )
        return "\n".join(lines)

    try:
        first_id = loc.first.get_attribute("data-testid")
        visible = loc.first.is_visible()
        enabled = loc.first.is_enabled()
        box = loc.first.bounding_box()
        lines.append(f"  first match: {first_id!r}")
        lines.append(f"  visible={visible} enabled={enabled} bounding_box={box}")
    except PlaywrightError as exc:
        lines.append(f"  first match inspect: error ({exc})")
    return "\n".join(lines)


def _require_locator(
    page: Page,
    test_id: str,
    *,
    step_type: str,
    action: str,
    state: str = "visible",
    timeout_ms: int = 60_000,
) -> Locator:
    loc = _locator(page, test_id)
    try:
        loc.wait_for(state=state, timeout=timeout_ms)
    except PlaywrightError as exc:
        raise ReelStepError(
            step_type,
            test_id=test_id,
            message=f"Could not {action} (wait_for state={state!r}, timeout={timeout_ms}ms)",
            diagnostics=_diagnose_locator(page, test_id, loc),
            cause=exc,
        ) from exc
    return loc


def _act_on_locator(
    page: Page,
    test_id: str,
    *,
    step_type: str,
    action: str,
    timeout_ms: int = 60_000,
    fn: Callable[[Locator], None],
) -> None:
    loc = _require_locator(
        page,
        test_id,
        step_type=step_type,
        action=action,
        state="visible",
        timeout_ms=timeout_ms,
    )
    try:
        fn(loc)
    except PlaywrightError as exc:
        raise ReelStepError(
            step_type,
            test_id=test_id,
            message=f"Action {action!r} failed after element became visible",
            diagnostics=_diagnose_locator(page, test_id, loc),
            cause=exc,
        ) from exc


def _normalize_testid(payload: Any, *, key: str = "testId") -> dict[str, Any]:
    """`click: btn-login` → `{testId: btn-login}` (shorthand expansion)."""
    if isinstance(payload, str):
        return {key: payload}
    return payload


def _goto_page(page: Page, url: str, ctx: RunContext) -> None:
    page.goto(url, wait_until=GOTO_WAIT_UNTIL, timeout=60_000)
    if ctx.demo_chat_enabled():
        demo_chat_render(page, ctx.chat)
    demo_cursor_init(page)


def _screenshot(ctx: RunContext, page: Page, name: str | None) -> None:
    if not ctx.screenshots:
        return
    ctx.screenshot_index += 1
    label = name or f"{ctx.screenshot_index:02d}-step"
    if not label.endswith(".png"):
        label = f"{label}.png"
    page.screenshot(path=str(ctx.screenshots / label), full_page=True)


# ---- step handlers ----------------------------------------------------------


def _step_goto(s: StepCtx) -> None:
    url = s.resolved()
    if s.dry_run:
        _log(f"  goto {url}")
        return
    _goto_page(s.page, str(url), s.ctx)


def _step_run_flow(s: StepCtx) -> None:
    rf = s.payload
    if isinstance(rf, str):
        rf = {"file": rf}
    file_rel = interpolate_value(rf["file"], s.scope)
    subflow_path = (s.base_dir / str(file_rel)).resolve()
    sub_doc = load_subflow(subflow_path)
    sub_env = rf.get("env") or {}
    resolved_env = {k: interpolate_value(v, s.scope) for k, v in sub_env.items()}
    s.ctx.subflow_exports = list(sub_doc.get("export") or [])
    sub_base = subflow_path.parent
    if s.dry_run:
        _log(f"  runFlow {subflow_path.name} env={list(resolved_env.keys())}")
    execute_steps(
        s.ctx,
        sub_doc.get("steps") or [],
        base_dir=sub_base,
        env_overlay=resolved_env,
        dry_run=s.dry_run,
    )


def _step_save_state(s: StepCtx) -> None:
    if s.dry_run:
        _log(f"  saveState {s.payload}")
        return
    assert s.ctx.context and s.ctx.page
    s.ctx.saved_state = s.ctx.context.storage_state()
    s.ctx.page.close()
    s.ctx.context.close()
    s.ctx.page = None
    s.ctx.context = None


def _step_click(s: StepCtx) -> None:
    p = _normalize_testid(s.resolved())
    test_id = str(p["testId"])
    _log(f"  click: {test_id}")

    def _do_click(loc: Locator) -> None:
        demo_click(
            s.page,
            loc,
            highlight=p.get("highlight"),
            cursor=p.get("cursor", True),
        )

    _act_on_locator(
        s.page,
        test_id,
        step_type="click",
        action="click",
        fn=_do_click,
    )


def _step_hover(s: StepCtx) -> None:
    p = _normalize_testid(s.resolved())
    test_id = str(p["testId"])
    _log(f"  hover: {test_id}")

    def _do_hover(loc: Locator) -> None:
        highlight = p.get("highlight")
        if highlight:
            demo_target_highlight(s.page, loc, str(highlight))
        demo_cursor_move_to(
            s.page,
            loc,
            settle_s=float(p.get("settle_s", 0.7)),
        )
        loc.hover(timeout=15_000)
        seconds = p.get("seconds")
        if seconds is not None:
            time.sleep(float(seconds))

    _act_on_locator(
        s.page,
        test_id,
        step_type="hover",
        action="hover",
        fn=_do_hover,
    )


def _step_fill(s: StepCtx) -> None:
    p = s.resolved()
    test_id = str(p["testId"])

    def _do_fill(loc: Locator) -> None:
        demo_fill(
            s.page,
            loc,
            str(p["value"]),
            highlight=p.get("highlight"),
            cursor=p.get("cursor", True),
        )

    _act_on_locator(
        s.page,
        test_id,
        step_type="fill",
        action="fill",
        fn=_do_fill,
    )


def _step_upload_file(s: StepCtx) -> None:
    """Set files on an ``<input type=file>`` by testId — drives a real upload UI
    without an OS file-chooser dialog (Playwright ``set_input_files``).

    Payload: ``{testId, path}`` where ``path`` is a single path or a list.
    Relative paths resolve against the flow's ``base_dir`` (its definitions dir).
    File inputs are commonly visually hidden (MUI), so we wait for ``attached``
    (not ``visible``); ``set_input_files`` works on hidden inputs. An optional
    ``highlight`` is best-effort (skipped silently if the input can't be ringed).
    """
    p = s.resolved()
    test_id = str(p["testId"])
    raw = p.get("path", p.get("files"))
    if raw is None:
        raise ReelStepError(
            "uploadFile",
            test_id=test_id,
            message="uploadFile requires 'path' (a file path or list of paths)",
        )
    items = raw if isinstance(raw, list) else [raw]
    resolved_paths: list[str] = []
    for item in items:
        path = Path(str(item))
        if not path.is_absolute():
            path = (s.base_dir / path).resolve()
        if not path.is_file():
            raise ReelStepError(
                "uploadFile",
                test_id=test_id,
                message=f"upload file not found: {path}",
            )
        resolved_paths.append(str(path))
    _log(f"  uploadFile: {test_id} <- {[Path(x).name for x in resolved_paths]}")

    loc = _require_locator(
        s.page,
        test_id,
        step_type="uploadFile",
        action="upload file to",
        state="attached",
        timeout_ms=int(p.get("timeout_ms", 30_000)),
    )
    highlight = p.get("highlight")
    if highlight:
        try:
            demo_target_highlight(s.page, loc, str(highlight))
        except PlaywrightError:
            pass  # hidden file inputs can't be ringed — non-fatal
    try:
        loc.set_input_files(resolved_paths, timeout=15_000)
    except PlaywrightError as exc:
        raise ReelStepError(
            "uploadFile",
            test_id=test_id,
            message="set_input_files failed",
            diagnostics=_diagnose_locator(s.page, test_id, loc),
            cause=exc,
        ) from exc


def _step_wait_for(s: StepCtx) -> None:
    p = _normalize_testid(s.resolved())
    test_id = str(p["testId"])
    _require_locator(
        s.page,
        test_id,
        step_type="waitFor",
        action="wait for",
        state=str(p.get("state", "visible")),
        timeout_ms=int(p.get("timeout_ms", 60_000)),
    )


def _step_wait_for_hidden(s: StepCtx) -> None:
    """Wait for an element to be hidden/detached (e.g. dialog closing)."""
    p = _normalize_testid(s.resolved())
    test_id = str(p["testId"])
    loc = _locator(s.page, test_id)
    try:
        loc.wait_for(
            state="hidden",
            timeout=int(p.get("timeout_ms", 30_000)),
        )
    except PlaywrightError as exc:
        raise ReelStepError(
            "waitForHidden",
            test_id=test_id,
            message="Element did not become hidden",
            diagnostics=_diagnose_locator(s.page, test_id, loc),
            cause=exc,
        ) from exc


def _step_wait_for_url(s: StepCtx) -> None:
    payload = s.payload
    if isinstance(payload, dict):
        pattern = interpolate_value(payload.get("pattern") or payload.get("url"), s.scope)
        timeout = int(payload.get("timeout_ms", 120_000))
    else:
        pattern = interpolate_value(payload, s.scope)
        timeout = 120_000
    s.page.wait_for_url(re.compile(str(pattern)), timeout=timeout)


def _step_scroll(s: StepCtx) -> None:
    p = _normalize_testid(s.resolved())
    scroll = s.page.get_by_test_id(p["testId"])
    scroll.wait_for(state="visible", timeout=120_000)
    tops = p.get("top") or [0]
    pauses = p.get("pause_s") or [0.4] * len(tops)
    for top, pause in zip(tops, pauses):
        scroll.evaluate(
            f"el => {{ el.scrollTop = Math.min({int(top)}, el.scrollHeight - el.clientHeight); }}"
        )
        time.sleep(float(pause))


def _step_title_card(s: StepCtx) -> None:
    p = s.resolved()
    if isinstance(p, str):
        p = {"text": p}
    text = p.get("text")
    if text:
        demo_video_title_card(s.page, str(text), hold_s=float(p.get("hold_s", 2.5)))


def _step_screenshot(s: StepCtx) -> None:
    name = s.payload if isinstance(s.payload, str) else s.payload.get("name")
    if name:
        name = interpolate_value(name, s.scope)
    _screenshot(s.ctx, s.page, str(name) if name else None)


def _step_poll_magic_link(s: StepCtx) -> None:
    p = s.resolved()
    email = str(p["email"])
    save_as = p.get("saveAs", "magic_url")
    if tahidromos.base_url() or s.ctx.email_tool() == "tahidromos":
        link = tahidromos.poll_magic_link(email, s.ctx.mailpit_ids_before)
    else:
        link = mailpit.poll_magic_link(s.ctx, recipient=email)
    s.ctx.vars[str(save_as)] = link
    if s.ctx.artifacts:
        (s.ctx.artifacts / "magic_link.txt").write_text(link + "\n", encoding="utf-8")


def _step_export_page_url(s: StepCtx) -> None:
    name = s.payload if isinstance(s.payload, str) else s.payload.get("name")
    s.ctx.vars[str(name)] = s.page.url


def _step_assert_local_storage(s: StepCtx) -> None:
    p = s.resolved()
    stored = s.page.evaluate(f"() => localStorage.getItem({json.dumps(p['key'])})")
    expected = str(p["value"])
    if stored != expected:
        raise RuntimeError(f"localStorage[{p['key']!r}] expected {expected!r}, got {stored!r}")


def _step_assert_cookie(s: StepCtx) -> None:
    p = s.resolved()
    cookies = s.page.context.cookies()
    name = p["name"]
    expected = str(p["value"])
    if not any(c.get("name") == name and c.get("value") == expected for c in cookies):
        raise RuntimeError(f"Expected cookie {name}={expected}")


def _step_assert_text_visible(s: StepCtx) -> None:
    """Assert that specific text content is visible on the page.

    Unlike ``click`` / ``fill`` (which must use ``testId``), this step is an
    *assertion* — it verifies that dynamic content (project names, success
    messages, etc.) appears after a form submission or navigation.

    Usage::

        - assertTextVisible: Demo Project        # simple
        - assertTextVisible:                      # with options
            text: "Code: dgrp01"
            exact: true
            timeout_ms: 30000
    """
    p = s.resolved()
    if isinstance(p, str):
        p = {"text": p}
    text = str(p["text"])
    exact = bool(p.get("exact", False))
    timeout = int(p.get("timeout_ms", 30_000))
    s.page.get_by_text(text, exact=exact).first.wait_for(
        state="visible",
        timeout=timeout,
    )


def _step_evaluate(s: StepCtx) -> None:
    p = s.resolved()
    s.page.evaluate(p if isinstance(p, str) else p["script"])


def _step_sleep(s: StepCtx) -> None:
    seconds = float(s.payload if not isinstance(s.payload, dict) else s.payload.get("seconds", 0))
    time.sleep(seconds)


def _step_chat(s: StepCtx) -> None:
    text = interpolate_value(
        s.payload if isinstance(s.payload, str) else s.payload.get("text"),
        s.scope,
    )
    if s.ctx.demo_chat_enabled():
        demo_chat_append(s.ctx.chat, s.page, str(text))


def _say_hold(text: str) -> float:
    """How long a narrated line takes to say (≈ 2.6 words/s + a breath) — the recording waits that long."""
    return round(max(1.2, len(text.split()) / 2.6 + 0.4), 2)


def _step_say(s: StepCtx) -> None:
    """`say: "text"` or `say: {text, hold_s}` — a narration line; the recording pauses so the voice fits."""
    p = s.resolved()
    text = str(p.get("text") if isinstance(p, dict) else p).strip()
    hold = float(p.get("hold_s")) if isinstance(p, dict) and p.get("hold_s") is not None else _say_hold(text)
    if s.ctx.recording and s.ctx.page:
        s.page.wait_for_timeout(int(hold * 1000))


def _step_snapshot_mailpit(s: StepCtx) -> None:
    if tahidromos.base_url() or s.ctx.email_tool() == "tahidromos":
        s.ctx.mailpit_ids_before = tahidromos.snapshot(s.ctx.merged_env().get("MAGIC_LINK_EMAIL"))
        return
    assert s.ctx.playwright
    s.ctx.mailpit_ids_before = mailpit.ids_snapshot(s.ctx.playwright, s.ctx.mailpit_url())


# Steps that handle their own dry-run logic (skip auto dry-run short-circuit).
_DRY_RUN_AWARE: set[str] = {"goto", "runFlow", "saveState"}

STEP_HANDLERS: dict[str, Callable[[StepCtx], None]] = {
    "goto": _step_goto,
    "runFlow": _step_run_flow,
    "saveState": _step_save_state,
    "click": _step_click,
    "hover": _step_hover,
    "fill": _step_fill,
    "uploadFile": _step_upload_file,
    "waitFor": _step_wait_for,
    "waitForHidden": _step_wait_for_hidden,
    "waitForUrl": _step_wait_for_url,
    "scroll": _step_scroll,
    "titleCard": _step_title_card,
    "screenshot": _step_screenshot,
    "pollMagicLink": _step_poll_magic_link,
    "exportPageUrl": _step_export_page_url,
    "assertLocalStorage": _step_assert_local_storage,
    "assertCookie": _step_assert_cookie,
    "assertTextVisible": _step_assert_text_visible,
    "evaluate": _step_evaluate,
    "sleep": _step_sleep,
    "chat": _step_chat,
    "snapshotMailpit": _step_snapshot_mailpit,
    "say": _step_say,
}


def _timeline_event(ctx: RunContext, key: str, s: StepCtx) -> None:
    import time as _time

    try:
        p = s.resolved()
    except Exception:  # noqa: BLE001 — the timeline must never break a recording
        p = s.payload
    ev = {"t": round(_time.monotonic() - ctx.record_t0, 2), "type": key}
    if isinstance(p, dict):
        if p.get("testId"):
            ev["test_id"] = str(p["testId"])
        label = p.get("highlight") or p.get("text") if key != "say" else None
        if label:
            ev["label"] = str(label)
        if key == "say":
            ev["say"] = str(p.get("text") or "").strip()
        elif p.get("say"):
            ev["say"] = str(p["say"]).strip()
    elif isinstance(p, str):
        if key == "say":
            ev["say"] = p.strip()
        elif key in ("click", "hover", "waitFor", "goto", "titleCard"):
            ev["label" if key == "titleCard" else "test_id"] = p
    ctx.timeline.append(ev)


def execute_steps(
    ctx: RunContext,
    steps: list[Any],
    *,
    base_dir: Path,
    env_overlay: dict[str, Any] | None = None,
    dry_run: bool = False,
) -> None:
    for step in steps:
        execute_step(ctx, step, base_dir=base_dir, env_overlay=env_overlay, dry_run=dry_run)


def execute_step(
    ctx: RunContext,
    step: Any,
    *,
    base_dir: Path,
    env_overlay: dict[str, Any] | None = None,
    dry_run: bool = False,
) -> None:
    scope = _build_scope(ctx, env_overlay)

    if isinstance(step, str):
        step = {"goto": step}

    if not isinstance(step, dict) or len(step) != 1:
        raise ValueError(f"Invalid step (expected single-key dict): {step}")

    key, payload = next(iter(step.items()))
    handler = STEP_HANDLERS.get(key)
    if handler is None:
        raise ValueError(f"Unknown step type: {key}")

    s = StepCtx(ctx=ctx, payload=payload, scope=scope, base_dir=base_dir, dry_run=dry_run)

    if not dry_run and ctx.recording and ctx.record_t0 is not None:
        _timeline_event(ctx, key, s)
    say_attr = None
    if isinstance(payload, dict) and key != "say" and payload.get("say"):
        # `say:` on any step: spoken when that step starts; the step itself must not see the extra key
        say_attr = payload["say"]
        s = StepCtx(ctx=ctx, payload={k: v for k, v in payload.items() if k != "say"}, scope=scope, base_dir=base_dir,
                    dry_run=dry_run)
    if dry_run and say_attr:
        try:
            _log(f"  say: {interpolate_value(say_attr, scope)}")
        except KeyError:
            _log(f"  say: {say_attr}")

    if dry_run and key not in _DRY_RUN_AWARE:
        _log(f"  {key}: {payload}")
        return

    try:
        handler(s)
    except ReelStepError:
        raise
    except PlaywrightError as exc:
        raise ReelStepError(
            key,
            message=str(exc),
            cause=exc,
        ) from exc
    except Exception as exc:
        raise ReelStepError(
            key,
            message=str(exc),
            cause=exc,
        ) from exc
