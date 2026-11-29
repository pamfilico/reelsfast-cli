"""Mailpit magic-link polling plugin."""

from __future__ import annotations

import html
import json
import re
import time
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from playwright.sync_api import Playwright

    from engine.context import RunContext


def extract_magic_urls(text: str) -> list[str]:
    if not text:
        return []
    plain = html.unescape(text)
    urls = re.findall(r"https?://[^\s<>\"']+", plain)
    out: list[str] = []
    for u in urls:
        u = u.rstrip(").,;]")
        if "api/auth/callback/email" in u or "/auth/magic" in u:
            out.append(u)
    return out


def fetch_latest_messages(playwright: Playwright, mailpit_base: str, limit: int = 30) -> list[dict]:
    req = playwright.request.new_context()
    try:
        res = req.get(f"{mailpit_base.rstrip('/')}/api/v1/messages?limit={limit}")
        if not res.ok:
            snippet = res.text()[:500] if hasattr(res, "text") else ""
            raise RuntimeError(f"Mailpit list failed HTTP {res.status}: {snippet}")
        return res.json().get("messages") or []
    finally:
        req.dispose()


def get_message(playwright: Playwright, mailpit_base: str, message_id: str) -> dict:
    req = playwright.request.new_context()
    try:
        res = req.get(f"{mailpit_base.rstrip('/')}/api/v1/message/{message_id}")
        if not res.ok:
            snippet = res.text()[:500] if hasattr(res, "text") else ""
            raise RuntimeError(f"Mailpit message {message_id} HTTP {res.status}: {snippet}")
        return res.json()
    finally:
        req.dispose()


def message_matches_recipient(msg_summary: dict, email: str) -> bool:
    el = email.lower()
    to = msg_summary.get("To") or []
    if isinstance(to, list):
        for entry in to:
            if isinstance(entry, dict):
                addr = (entry.get("Address") or entry.get("address") or "").lower()
                if el in addr:
                    return True
            elif isinstance(entry, str) and el in entry.lower():
                return True
    if el in json.dumps(msg_summary).lower():
        return True
    return False


def ids_snapshot(playwright: Playwright, mailpit_base: str, limit: int = 80) -> set[str]:
    ids: set[str] = set()
    for summary in fetch_latest_messages(playwright, mailpit_base, limit=limit):
        mid = summary.get("ID") or summary.get("Id") or summary.get("id")
        if mid:
            ids.add(str(mid))
    return ids


def poll_magic_link(
    ctx: RunContext,
    *,
    recipient: str,
    timeout_s: float = 120.0,
    interval_s: float = 2.0,
) -> str:
    if ctx.email_tool() != "mailpit":
        raise RuntimeError(f"Unsupported email_tool: {ctx.email_tool()}")
    if not ctx.playwright:
        raise RuntimeError("Playwright not initialized")

    mailpit_base = ctx.mailpit_url()
    ids_before = ctx.mailpit_ids_before
    deadline = time.monotonic() + timeout_s
    last_log = 0.0

    while time.monotonic() < deadline:
        summaries = fetch_latest_messages(ctx.playwright, mailpit_base, limit=50)
        for summary in summaries:
            mid = summary.get("ID") or summary.get("Id") or summary.get("id")
            if not mid or str(mid) in ids_before:
                continue
            if not message_matches_recipient(summary, recipient):
                continue
            full = get_message(ctx.playwright, mailpit_base, str(mid))
            text = full.get("Text") or ""
            html_body = full.get("HTML") or ""
            blob = f"{text}\n{html_body}"
            urls = extract_magic_urls(blob)
            if urls:
                return urls[0]
        now = time.monotonic()
        if now - last_log >= 8.0:
            last_log = now
        time.sleep(interval_s)

    raise TimeoutError(
        f"No magic link found in Mailpit for {recipient} within {timeout_s}s "
        f"(ignored {len(ids_before)} pre-existing message ids)."
    )
