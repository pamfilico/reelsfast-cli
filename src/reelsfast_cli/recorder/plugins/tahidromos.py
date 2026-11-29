"""tahidromos (github.com/pamfilico/tahidromos) — a dev mail server with real mailboxes.

Chosen instead of Mailpit when TAHIDROMOS_URL is set (or meta.email_tool: tahidromos). An address
on the server's own domain (TAHIDROMOS_DOMAIN, default tahidromos.test) has its own mailbox; mail to
any other domain is rewritten into the shared `captured` mailbox, so that one is searched by
recipient. Snapshot = the uids already there; the poll returns the first NEW message's sign-in link.
"""

from __future__ import annotations

import json
import os
import time
import urllib.request

from .mailpit import extract_magic_urls

SIGNIN_NEEDLE = os.environ.get("TAHIDROMOS_LINK_CONTAINS", "api/auth/callback/email")


def base_url() -> str | None:
    return (os.environ.get("TAHIDROMOS_URL") or "").rstrip("/") or None


def _domain() -> str:
    return os.environ.get("TAHIDROMOS_DOMAIN", "tahidromos.test")


def mailbox_for(email: str) -> str:
    return email if email.lower().endswith("@" + _domain()) else "captured"


def _capture_address(base: str) -> str:
    """The server's own capture mailbox (`/config` → capture_address), else `captured`."""
    try:
        return str(_get(f"{base}/config").get("capture_address") or "captured")
    except Exception:  # noqa: BLE001 — an older tahidromos has no /config
        return "captured"


def mailboxes_for(base: str, email: str) -> list[str]:
    """Where a message to `email` can land: its own mailbox (a local domain, or a seeded external address on a
    shared dev server), and the server's capture mailbox (any other external address is rewritten there)."""
    out = [email]
    if not email.lower().endswith("@" + _domain()):
        out.append(_capture_address(base))
    return out


def _get(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=30) as r:  # noqa: S310 — local dev server only
        return json.loads(r.read().decode("utf-8"))


def _messages(base: str, user: str) -> list[dict]:
    return (_get(f"{base}/messages/{urllib.request.quote(user)}?limit=200") or {}).get("messages") or []


def _uid(m: dict) -> str:
    return str(m.get("uid") or m.get("id") or "")


def _to_matches(m: dict, email: str) -> bool:
    blob = json.dumps({k: m.get(k) for k in ("to", "To", "recipients", "envelope_to", "original_to", "headers")}, default=str)
    return email.lower() in blob.lower()


def snapshot(email: str | None = None) -> set[str]:
    base = base_url()
    if not base:
        return set()
    users = set(mailboxes_for(base, email)) if email else {_capture_address(base)}
    out: set[str] = set()
    for u in users:
        try:
            out |= {f"{u}:{_uid(m)}" for m in _messages(base, u)}
        except Exception:  # noqa: BLE001 — a mailbox that does not exist yet has nothing in it
            pass
    return out


def poll_magic_link(recipient: str, before: set[str], *, timeout_s: float = 120.0, interval_s: float = 1.5) -> str:
    base = base_url()
    if not base:
        raise RuntimeError("TAHIDROMOS_URL is not set")
    boxes = mailboxes_for(base, recipient)
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        for user in boxes:
            shared = user != recipient
            try:
                msgs = _messages(base, user)
            except Exception:  # noqa: BLE001 — the mailbox may not exist (yet)
                msgs = []
            for m in msgs:
                key = f"{user}:{_uid(m)}"
                if key in before:
                    continue
                full = m
                links = m.get("links")
                if links is None:
                    try:
                        full = _get(f"{base}/messages/{urllib.request.quote(user)}/{_uid(m)}")
                    except Exception:  # noqa: BLE001
                        continue
                    links = full.get("links")
                if shared and not (_to_matches(m, recipient) or _to_matches(full, recipient)):
                    continue
                candidates = list(links or []) + extract_magic_urls(f"{full.get('text') or ''}\n{full.get('html') or ''}")
                for link in candidates:
                    if SIGNIN_NEEDLE in link:
                        return link.replace("&amp;", "&")
        time.sleep(interval_s)
    raise TimeoutError(f"No sign-in link for {recipient} in tahidromos ({base}, mailboxes {', '.join(boxes)}) within {timeout_s}s")
