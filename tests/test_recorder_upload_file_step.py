"""Tests for the ``uploadFile`` step + a regression guard that the existing
step set and validator are unchanged.

The package historically shipped no tests; these cover the new step's contract
(registration, validation, path resolution, error paths) and assert the prior
behaviour (forbidden ``text`` locator, every legacy step still registered).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytest

from reelsfast_cli.recorder.executor import STEP_HANDLERS, ReelStepError, StepCtx, _step_upload_file
from reelsfast_cli.recorder.schema import FORBIDDEN_STEP_KEYS, validate_steps


# --------------------------------------------------------------------------- #
# Registration / regression
# --------------------------------------------------------------------------- #
def test_upload_file_registered():
    assert STEP_HANDLERS.get("uploadFile") is _step_upload_file


def test_existing_steps_still_registered():
    # Guard against an accidental removal/rename of any prior step.
    for key in [
        "goto", "runFlow", "saveState", "click", "hover", "fill", "waitFor",
        "waitForHidden", "waitForUrl", "scroll", "titleCard", "screenshot",
        "pollMagicLink", "exportPageUrl", "assertLocalStorage", "assertCookie",
        "assertTextVisible", "evaluate", "sleep", "chat", "snapshotMailpit",
    ]:
        assert key in STEP_HANDLERS, f"step {key!r} disappeared from STEP_HANDLERS"


def test_validator_accepts_uploadfile_and_still_forbids_text():
    assert "text" in FORBIDDEN_STEP_KEYS
    errs = validate_steps([
        {"uploadFile": {"testId": "upload-file-input", "path": "x.pdf"}},
        {"click": "submit"},
    ])
    assert errs == []
    bad = validate_steps([{"uploadFile": {"testId": "x"}, "text": "nope"}])
    assert any("forbidden locator key 'text'" in e for e in bad)


# --------------------------------------------------------------------------- #
# Handler behaviour — fakes only, no real browser
# --------------------------------------------------------------------------- #
@dataclass
class _FakeCtx:
    page: object


class _FakeLocator:
    def __init__(self):
        self.files = None
        self.first = self

    def wait_for(self, state=None, timeout=None):
        self.waited_state = state

    def set_input_files(self, paths, timeout=None):
        self.files = paths

    # used only by diagnostics on failure
    def count(self):
        return 1

    def get_attribute(self, name):
        return "upload-file-input"

    def is_visible(self):
        return False

    def is_enabled(self):
        return True

    def bounding_box(self):
        return None


class _FakePage:
    def __init__(self, loc):
        self._loc = loc

    def get_by_test_id(self, tid):
        return self._loc

    def locator(self, sel):
        return self._loc

    def evaluate(self, *a, **k):
        return []


def _ctx(payload, base_dir):
    loc = _FakeLocator()
    page = _FakePage(loc)
    return StepCtx(ctx=_FakeCtx(page=page), payload=payload, scope={}, base_dir=base_dir, dry_run=False), loc


def test_upload_resolves_relative_path_and_sets_files(tmp_path):
    f = tmp_path / "chart.pdf"
    f.write_bytes(b"%PDF-1.4 test")
    s, loc = _ctx({"testId": "upload-file-input", "path": "chart.pdf"}, tmp_path)
    _step_upload_file(s)
    assert loc.files == [str(f.resolve())]
    assert loc.waited_state == "attached"  # hidden file inputs → attached, not visible


def test_upload_accepts_list_of_paths(tmp_path):
    a = tmp_path / "a.pdf"; a.write_bytes(b"a")
    b = tmp_path / "b.pdf"; b.write_bytes(b"b")
    s, loc = _ctx({"testId": "upload-file-input", "path": ["a.pdf", "b.pdf"]}, tmp_path)
    _step_upload_file(s)
    assert loc.files == [str(a.resolve()), str(b.resolve())]


def test_upload_missing_path_raises(tmp_path):
    s, _ = _ctx({"testId": "upload-file-input"}, tmp_path)
    with pytest.raises(ReelStepError, match="requires 'path'"):
        _step_upload_file(s)


def test_upload_missing_file_raises(tmp_path):
    s, _ = _ctx({"testId": "upload-file-input", "path": "does-not-exist.pdf"}, tmp_path)
    with pytest.raises(ReelStepError, match="not found"):
        _step_upload_file(s)
