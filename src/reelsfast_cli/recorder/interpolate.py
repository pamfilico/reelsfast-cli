"""Resolve ${dotted.path} placeholders in flow YAML values."""

from __future__ import annotations

import re
from typing import Any

_VAR_PATTERN = re.compile(r"\$\{([^{}]+)\}")


def _lookup(scope: dict[str, Any], path: str) -> Any:
    parts = path.split(".")
    cur: Any = scope
    for part in parts:
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            raise KeyError(f"Unknown interpolation path: {path}")
    return cur


def interpolate_string(value: str, scope: dict[str, Any]) -> str:
    """Resolve ${...} innermost-first so ${strings.${locale}.key} works."""
    for _ in range(32):
        match = _VAR_PATTERN.search(value)
        if not match:
            break
        path = match.group(1).strip()
        replacement = str(_lookup(scope, path))
        value = value[: match.start()] + replacement + value[match.end() :]
    return value


def interpolate_value(value: Any, scope: dict[str, Any]) -> Any:
    if isinstance(value, str):
        if value.startswith("${") and value.endswith("}") and value.count("${") == 1:
            inner = value[2:-1].strip()
            return _lookup(scope, inner)
        return interpolate_string(value, scope)
    if isinstance(value, dict):
        return {k: interpolate_value(v, scope) for k, v in value.items()}
    if isinstance(value, list):
        return [interpolate_value(v, scope) for v in value]
    return value


def build_scope(
    *,
    meta: dict[str, Any],
    env: dict[str, Any],
    locale: str,
    strings: dict[str, Any],
    vars_: dict[str, Any],
) -> dict[str, Any]:
    locale_strings = strings.get(locale, {}) if strings else {}
    return {
        "meta": meta,
        "env": env,
        "locale": locale,
        "strings": {**strings, locale: locale_strings},
        "vars": vars_,
        "base_url": meta.get("base_url", ""),
        **env,
        **vars_,
    }
