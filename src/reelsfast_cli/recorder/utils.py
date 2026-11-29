"""
Shared Playwright helpers for demo flows: narrator chat overlay + human-readable target highlights.

Vendored from the `reel` recorder (pamfilico/reels) into reelsfast-cli; the help-center upload
helpers were dropped — `reelsfast` pushes recordings through the SDK instead.
"""

from __future__ import annotations

import html
import os
import time

from playwright.sync_api import Locator, Page

DEMO_CHAT_CONTAINER_ID = "ts-flow-demo-chat"
DEMO_TARGET_HIGHLIGHT_ID = "ts-flow-demo-target-highlight"
DEMO_CURSOR_ID = "ts-flow-demo-cursor"


def _env_enabled(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def demo_video_title_card(page: Page, title: str, *, hold_s: float = 2.5) -> None:
    """Full-viewport black screen with centered title; use at the start of a recording context."""
    if not title or not str(title).strip():
        return
    safe = html.escape(str(title).strip())
    doc = (
        "<!DOCTYPE html><html><head><meta charset=\"utf-8\"><title>"
        + safe
        + "</title><style>"
        + "html,body{margin:0;height:100%;}"
        + "body{background:#000;color:#fff;display:flex;align-items:center;justify-content:center;"
        + "min-height:100vh;font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;"
        + "font-size:clamp(1.25rem,4vw,2.25rem);font-weight:600;text-align:center;"
        + "padding:2rem;box-sizing:border-box;line-height:1.35;word-break:break-word;}"
        + "</style></head><body><div>"
        + safe
        + "</div></body></html>"
    )
    page.set_content(doc, wait_until="load")
    time.sleep(max(0.0, hold_s))


def demo_chat_enabled() -> bool:
    """Overlay narrator; set DEMO_CHAT=0 to disable."""
    raw = os.environ.get("DEMO_CHAT")
    if raw is None or raw == "":
        return True
    return raw.strip().lower() not in ("0", "false", "no", "off")


def demo_cursor_enabled() -> bool:
    """Synthetic cursor; set DEMO_CURSOR=0 to disable."""
    raw = os.environ.get("DEMO_CURSOR")
    if raw is None or raw == "":
        return True
    return raw.strip().lower() not in ("0", "false", "no", "off")


def demo_chat_render(
    page: Page, messages: list[str], *, typing: bool = False
) -> None:
    """Inject / refresh fixed chat-style bubbles (lost on full navigation; call again after goto)."""
    if not demo_chat_enabled():
        return
    try:
        page.evaluate(
            """payload => {
  const id = payload.id;
  const messages = payload.messages;
  const showTyping = payload.showTyping;
  let root = document.getElementById(id);
  if (!root) {
    root = document.createElement("div");
    root.id = id;
    document.body.appendChild(root);
  }
  const styleId = id + "-style";
  if (!document.getElementById(styleId)) {
    const style = document.createElement("style");
    style.id = styleId;
    style.textContent = `
#${id} {
  position: fixed;
  bottom: 16px;
  left: 16px;
  z-index: 2147483646;
  font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
  font-size: 13px;
  line-height: 1.35;
  max-width: min(320px, 42vw);
  pointer-events: none;
  isolation: isolate;
  color-scheme: light;
}
#${id} .ts-flow-chat-panel {
  max-height: 40vh;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 6px;
  box-sizing: border-box;
}
#${id} .ts-flow-bubble {
  box-sizing: border-box;
  background: #1565c0 !important;
  color: #fff !important;
  font-size: 13px !important;
  line-height: 1.35 !important;
  border-radius: 14px 14px 14px 4px;
  padding: 10px 12px;
  box-shadow: 0 2px 12px rgba(0,0,0,0.22);
  border: 1px solid rgba(255,255,255,0.2);
  word-break: break-word;
}
#${id} .ts-flow-bubble--enter {
  animation: ts-flow-bubble-in 0.38s ease-out both;
}
@keyframes ts-flow-bubble-in {
  from { opacity: 0; transform: translateY(10px); }
  to { opacity: 1; transform: translateY(0); }
}
#${id} .ts-flow-typing {
  align-self: flex-start;
  box-sizing: border-box;
  background: #eceff1;
  border-radius: 14px;
  padding: 12px 16px;
  display: flex;
  gap: 4px;
  box-shadow: 0 2px 8px rgba(0,0,0,0.12);
  border: 1px solid rgba(0,0,0,0.08);
}
#${id} .ts-flow-typing span {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: #546e7a;
  animation: ts-flow-dot 1s ease-in-out infinite;
}
#${id} .ts-flow-typing span:nth-child(2) { animation-delay: 0.15s; }
#${id} .ts-flow-typing span:nth-child(3) { animation-delay: 0.3s; }
@keyframes ts-flow-dot {
  0%, 80%, 100% { transform: scale(0.75); opacity: 0.5; }
  40% { transform: scale(1); opacity: 1; }
}
#${id} .ts-flow-chat-title {
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.04em;
  text-transform: uppercase;
  color: rgba(255,255,255,0.95);
  margin-bottom: 6px;
  padding: 6px 10px;
  border-radius: 8px;
  background: rgba(21, 101, 192, 0.92);
  box-shadow: 0 1px 6px rgba(0,0,0,0.15);
}
    `;
    document.head.appendChild(style);
  }
  root.replaceChildren();
  const title = document.createElement("div");
  title.className = "ts-flow-chat-title";
  title.textContent = "Demo";
  root.appendChild(title);
  const panel = document.createElement("div");
  panel.className = "ts-flow-chat-panel";
  const n = messages.length;
  messages.forEach((text, i) => {
    const b = document.createElement("div");
    b.className = "ts-flow-bubble" + (i === n - 1 ? " ts-flow-bubble--enter" : "");
    b.textContent = text;
    panel.appendChild(b);
  });
  if (showTyping) {
    const t = document.createElement("div");
    t.className = "ts-flow-typing";
    for (let k = 0; k < 3; k++) {
      t.appendChild(document.createElement("span"));
    }
    panel.appendChild(t);
  }
  root.appendChild(panel);
  panel.scrollTop = panel.scrollHeight;
}""",
            {"id": DEMO_CHAT_CONTAINER_ID, "messages": messages, "showTyping": typing},
        )
    except Exception:
        pass


def demo_chat_append(chat: list[str], page: Page, line: str) -> None:
    chat.append(line)
    demo_chat_render(page, chat)


def demo_chat_typing_then_append(
    chat: list[str], page: Page, line: str, *, pause_s: float = 0.4
) -> None:
    """Show typing indicator, then append line (same-page polish)."""
    if not demo_chat_enabled():
        chat.append(line)
        return
    demo_chat_render(page, chat, typing=True)
    time.sleep(pause_s)
    chat.append(line)
    demo_chat_render(page, chat)


def demo_target_highlight(page: Page, loc: Locator, label: str) -> None:
    """Draw a fixed ring around the target and a short caption (not Playwright's locator string)."""
    if not label:
        return
    try:
        loc.scroll_into_view_if_needed(timeout=15_000)
        box = loc.bounding_box()
        if not box:
            return
        page.evaluate(
            """payload => {
  const hostId = payload.hostId;
  const pad = payload.pad;
  const x = payload.x;
  const y = payload.y;
  const w = payload.w;
  const h = payload.h;
  const text = payload.label;
  let host = document.getElementById(hostId);
  if (!host) {
    host = document.createElement("div");
    host.id = hostId;
    host.style.cssText = "pointer-events:none;";
    document.body.appendChild(host);
  }
  host.replaceChildren();
  const left = x - pad;
  const top = y - pad;
  const width = w + pad * 2;
  const height = h + pad * 2;
  const ring = document.createElement("div");
  ring.style.cssText =
    "position:fixed;left:" + left + "px;top:" + top + "px;width:" + width + "px;height:" + height + "px;" +
    "border:3px solid #e65100;border-radius:10px;box-sizing:border-box;" +
    "box-shadow:0 0 0 4px rgba(230,81,0,0.22),0 4px 24px rgba(0,0,0,0.12);z-index:2147483645;";
  const cap = document.createElement("div");
  cap.textContent = text;
  cap.style.cssText =
    "position:fixed;left:0;top:0;transform:none;" +
    "z-index:2147483645;max-width:min(90vw,300px);box-sizing:border-box;text-align:center;" +
    "background:#fff;color:#1a1a1a;font:600 14px system-ui,-apple-system,sans-serif;" +
    "padding:10px 16px;border-radius:10px;border:2px solid #e65100;" +
    "box-shadow:0 4px 16px rgba(0,0,0,0.18);word-break:break-word;";
  host.appendChild(ring);
  host.appendChild(cap);
  function placeCaption() {
    const M = 8;
    const gap = 12;
    const vw = window.innerWidth;
    const vh = window.innerHeight;
    const ringCx = left + width / 2;
    const ringCy = top + height / 2;
    cap.style.transform = "none";
    let capL = left + width / 2 - cap.offsetWidth / 2;
    let capT = top + height + gap;
    cap.style.left = capL + "px";
    cap.style.top = capT + "px";
    let rect = cap.getBoundingClientRect();
    const overflowRight = rect.right > vw - M;
    const overflowLeft = rect.left < M;
    const ringRightZone = ringCx > 0.65 * vw;
    const ringLeftZone = ringCx < 0.35 * vw;
    if (overflowRight || ringRightZone) {
      capL = left - rect.width - gap;
      capT = ringCy - rect.height / 2;
    } else if (overflowLeft || ringLeftZone) {
      capL = left + width + gap;
      capT = ringCy - rect.height / 2;
    }
    cap.style.left = capL + "px";
    cap.style.top = capT + "px";
    rect = cap.getBoundingClientRect();
    if (rect.left < M) capL += M - rect.left;
    if (rect.right > vw - M) capL -= rect.right - (vw - M);
    cap.style.left = capL + "px";
    rect = cap.getBoundingClientRect();
    if (rect.top < M) capT += M - rect.top;
    if (rect.bottom > vh - M) capT -= rect.bottom - (vh - M);
    cap.style.top = capT + "px";
    rect = cap.getBoundingClientRect();
    if (rect.bottom > vh - M) {
      capT = top - rect.height - gap;
      cap.style.top = capT + "px";
      rect = cap.getBoundingClientRect();
      if (rect.left < M) capL += M - rect.left;
      if (rect.right > vw - M) capL -= rect.right - (vw - M);
      if (rect.top < M) capT += M - rect.top;
      if (rect.bottom > vh - M) capT -= rect.bottom - (vh - M);
      cap.style.left = capL + "px";
      cap.style.top = capT + "px";
    }
  }
  requestAnimationFrame(() => {
    placeCaption();
    requestAnimationFrame(placeCaption);
  });
}""",
            {
                "hostId": DEMO_TARGET_HIGHLIGHT_ID,
                "x": box["x"],
                "y": box["y"],
                "w": box["width"],
                "h": box["height"],
                "label": label,
                "pad": 6,
            },
        )
    except Exception:
        pass


def demo_cursor_init(page: Page) -> None:
    """
    Inject / re-inject the synthetic cursor. Call once per page, and again after full navigations
    (same pattern as demo_chat_render). Idempotent: safe to call repeatedly.

    The cursor starts offscreen (top-left, hidden) and is revealed on the first move.
    """
    if not demo_cursor_enabled():
        return
    try:
        page.evaluate(
            """payload => {
  const id = payload.id;
  if (document.getElementById(id)) return;
  const styleId = id + "-style";
  if (!document.getElementById(styleId)) {
    const style = document.createElement("style");
    style.id = styleId;
    style.textContent = `
#${id} {
  position: fixed;
  left: 0;
  top: 0;
  width: 24px;
  height: 24px;
  transform: translate(-100px, -100px);
  pointer-events: none;
  z-index: 2147483644;
  transition: transform 650ms cubic-bezier(0.22, 1, 0.36, 1),
              opacity 180ms ease-out;
  opacity: 0;
  will-change: transform, opacity;
  filter: drop-shadow(0 2px 3px rgba(0,0,0,0.28));
}
#${id}.ts-flow-cursor--visible {
  opacity: 1;
}
#${id}.ts-flow-cursor--pressed svg {
  transform: scale(0.88);
}
#${id} svg {
  width: 100%;
  height: 100%;
  transform-origin: 4px 4px;
  transition: transform 120ms ease-out;
}
#${id}-ripple {
  position: fixed;
  left: 0;
  top: 0;
  width: 40px;
  height: 40px;
  margin-left: -20px;
  margin-top: -20px;
  border-radius: 50%;
  pointer-events: none;
  z-index: 2147483643;
  border: 3px solid rgba(230, 81, 0, 0.85);
  opacity: 0;
  transform: translate(-100px, -100px) scale(0.4);
  will-change: transform, opacity;
}
#${id}-ripple.ts-flow-ripple--play {
  animation: ts-flow-ripple 520ms ease-out forwards;
}
@keyframes ts-flow-ripple {
  0%   { opacity: 0.9; transform: var(--ts-flow-ripple-origin) scale(0.4); }
  60%  { opacity: 0.5; }
  100% { opacity: 0;   transform: var(--ts-flow-ripple-origin) scale(1.8); }
}
    `;
    document.head.appendChild(style);
  }
  const cursor = document.createElement("div");
  cursor.id = id;
  cursor.innerHTML = `
<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
  <path d="M4 2 L4 18 L8.5 14 L11 20 L13.5 19 L11 13 L17 13 Z"
        fill="#ffffff" stroke="#1a1a1a" stroke-width="1.4" stroke-linejoin="round"/>
</svg>`;
  document.body.appendChild(cursor);
  const ripple = document.createElement("div");
  ripple.id = id + "-ripple";
  document.body.appendChild(ripple);
}""",
            {"id": DEMO_CURSOR_ID},
        )
    except Exception:
        pass


def demo_cursor_move_to(
    page: Page, loc: Locator, *, settle_s: float = 0.7
) -> tuple[float, float] | None:
    """
    Ease the synthetic cursor to the center of a target. Returns the final (x, y)
    in viewport coords so callers can chain ripples without re-measuring.

    `settle_s` should be >= the CSS transition duration (650ms) so the cursor has
    arrived before the next action (e.g. a real DOM click) fires.
    """
    if not demo_cursor_enabled():
        return None
    try:
        loc.scroll_into_view_if_needed(timeout=15_000)
        box = loc.bounding_box()
        if not box:
            return None
        # Aim slightly above exact-center — feels more natural, like a human's overshoot-settle.
        cx = box["x"] + box["width"] / 2
        cy = box["y"] + box["height"] / 2
        # Nudge the aim off dead-center by a few px in a deterministic-but-varied way,
        # so successive clicks don't all land on the identical pixel.
        jitter_x = ((int(cx) * 17) % 7) - 3
        jitter_y = ((int(cy) * 13) % 5) - 2
        tx = cx + jitter_x
        ty = cy + jitter_y
        demo_cursor_init(page)
        page.evaluate(
            """payload => {
  const id = payload.id;
  const x = payload.x;
  const y = payload.y;
  const cursor = document.getElementById(id);
  if (!cursor) return;
  cursor.classList.add("ts-flow-cursor--visible");
  cursor.style.transform = "translate(" + x + "px, " + y + "px)";
}""",
            {"id": DEMO_CURSOR_ID, "x": tx, "y": ty},
        )
        time.sleep(settle_s)
        return (tx, ty)
    except Exception:
        return None


def demo_cursor_click_ripple(
    page: Page, pos: tuple[float, float] | None = None, *, hold_s: float = 0.12
) -> None:
    """
    Play a click ripple at `pos` (defaults to the current cursor position) and briefly
    scale the cursor down to simulate the mouse-down press. Non-blocking visual only.
    """
    if not demo_cursor_enabled():
        return
    try:
        page.evaluate(
            """payload => {
  const id = payload.id;
  const pos = payload.pos;
  const cursor = document.getElementById(id);
  const ripple = document.getElementById(id + "-ripple");
  if (!cursor || !ripple) return;
  let x, y;
  if (pos) {
    x = pos.x; y = pos.y;
  } else {
    // Parse current cursor translate() to reuse its position.
    const m = /translate\\(([-\\d.]+)px,\\s*([-\\d.]+)px\\)/.exec(cursor.style.transform || "");
    if (!m) return;
    x = parseFloat(m[1]);
    y = parseFloat(m[2]);
  }
  ripple.style.setProperty("--ts-flow-ripple-origin", "translate(" + x + "px, " + y + "px)");
  ripple.classList.remove("ts-flow-ripple--play");
  void ripple.offsetWidth; // restart animation
  ripple.classList.add("ts-flow-ripple--play");
  cursor.classList.add("ts-flow-cursor--pressed");
  setTimeout(() => cursor.classList.remove("ts-flow-cursor--pressed"), 140);
}""",
            {
                "id": DEMO_CURSOR_ID,
                "pos": {"x": pos[0], "y": pos[1]} if pos else None,
            },
        )
        time.sleep(hold_s)
    except Exception:
        pass


def demo_click(
    page: Page,
    loc: Locator,
    *,
    highlight: str | None = "Click here",
    cursor: bool = True,
) -> None:
    loc.scroll_into_view_if_needed(timeout=15_000)
    box = loc.bounding_box()
    test_id = loc.get_attribute("data-testid")
    if not box:
        raise RuntimeError(
            f"Click target has no bounding box (not visible or zero size). "
            f"data-testid={test_id!r}"
        )
    if highlight:
        demo_target_highlight(page, loc, highlight)
    pos = demo_cursor_move_to(page, loc) if cursor else None
    if cursor:
        demo_cursor_click_ripple(page, pos)
    try:
        loc.click(timeout=15_000)
    except Exception as exc:
        raise RuntimeError(
            f"Playwright click failed on data-testid={test_id!r} "
            f"(bounding_box={box}): {exc}"
        ) from exc


def demo_fill(
    page: Page,
    loc: Locator,
    value: str,
    *,
    highlight: str | None = "Type here",
    cursor: bool = True,
) -> None:
    if highlight:
        demo_target_highlight(page, loc, highlight)
    if cursor:
        demo_cursor_move_to(page, loc)
    loc.fill(value)