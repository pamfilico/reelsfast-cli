import json
from pathlib import Path

import pytest
from click.testing import CliRunner

from reelsfast_cli import cli as cli_mod
from reelsfast_cli.artifacts import read_run
from reelsfast_cli.recorder import executor
from reelsfast_cli.recorder.context import RunContext

APP = "11111111-1111-1111-1111-111111111111"


def _ctx(tmp_path):
    ctx = RunContext(flow_path=tmp_path / "f.yaml", config_raw={}, meta={"slug": "s", "app": "a", "locales": ["en"]}, env={},
                     strings={"en": {"say_open": "Open the library."}}, help_video=None, locale="en", artifacts_root=tmp_path)
    return ctx


class FakePage:
    def __init__(self):
        self.waited = []

    def wait_for_timeout(self, ms):
        self.waited.append(ms)


def test_say_step_and_say_attribute_land_in_the_timeline(tmp_path, monkeypatch):
    ctx = _ctx(tmp_path)
    ctx.recording, ctx.record_t0, ctx.page = True, 0.0, FakePage()
    clicked = []
    monkeypatch.setitem(executor.STEP_HANDLERS, "click", lambda s: clicked.append(s.resolved()))
    monkeypatch.setattr("time.monotonic", lambda: 2.5)
    executor.execute_step(ctx, {"say": "${strings.${locale}.say_open}"}, base_dir=tmp_path)
    executor.execute_step(ctx, {"click": {"testId": "nav-songs", "highlight": "Songs", "say": "Then pick a song."}}, base_dir=tmp_path)
    assert ctx.timeline == [{"t": 2.5, "type": "say", "say": "Open the library."},
                            {"t": 2.5, "type": "click", "test_id": "nav-songs", "label": "Songs", "say": "Then pick a song."}]
    assert clicked == [{"testId": "nav-songs", "highlight": "Songs"}]  # the step never sees `say`
    assert ctx.page.waited == [int(executor._say_hold("Open the library.") * 1000)]


def test_nothing_is_timed_outside_the_recorded_phase(tmp_path):
    ctx = _ctx(tmp_path)
    executor.execute_step(ctx, {"say": "Hello."}, base_dir=tmp_path, dry_run=True)
    assert ctx.timeline == []


def test_run_json_timeline_goes_into_the_push(tmp_path):
    d = tmp_path / "s_en_20260101T000000Z"
    d.mkdir()
    (d / "recording.webm").write_bytes(b"x")
    tl = [{"t": 1.0, "type": "say", "say": "Hi."}]
    (d / "run.json").write_text(json.dumps({"flow": "s", "locale": "en", "timeline": tl,
                                            "help_video": {"topic_slug": "s", "title": "S"}}))
    form = read_run(d).meta().form()
    assert json.loads(form["timeline"]) == tl


class FakeHelp:
    def __init__(self):
        self.remote = {"a.yaml": {"path": "a.yaml", "kind": "flow", "slug": "s", "sha256": "x", "content": "meta: {slug: s}\n"},
                       "subflows/login.yaml": {"path": "subflows/login.yaml", "kind": "subflow", "slug": None, "sha256": "y",
                                               "content": "steps: []\n"}}
        self.pushed = None

    def flows(self, app, content=False):
        return list(self.remote.values())

    def push_flows(self, app, files, delete_missing=False):
        self.pushed = (files, delete_missing)
        return {"created": len(files), "updated": 0, "unchanged": 0, "deleted": 0}


@pytest.fixture
def repo(tmp_path, monkeypatch):
    for k in ("REELSFAST_RC", "REELSFAST_APP", "REELSFAST_API_KEY", "REELSFAST_API_URL"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".reelsfastrc").write_text(f"api_key: reelsfast-key_x\napps:\n  shop:\n    app_id: {APP}\n    reels_dir: reelsfast/shop\n")
    fake = FakeHelp()

    class FakeClient:
        help_reels = fake

        @classmethod
        def for_app(cls, cfg):
            return cls()

    monkeypatch.setattr(cli_mod, "ReelsfastClient", FakeClient)
    return tmp_path, fake


def test_flows_push_and_pull(repo):
    root, fake = repo
    d = root / "reelsfast/shop/definitions"
    (d / "subflows").mkdir(parents=True)
    (d / "a.yaml").write_text("meta: {slug: s, local: true}\n")
    (d / "subflows/login.yaml").write_text("steps: []\n")
    (d / "fixtures").mkdir()
    (d / "fixtures/x.pdf").write_bytes(b"%PDF")
    r = CliRunner().invoke(cli_mod.cli, ["flows", "push"])
    assert r.exit_code == 0, r.output
    assert sorted(fake.pushed[0]) == ["a.yaml", "subflows/login.yaml"]
    pull = CliRunner().invoke(cli_mod.cli, ["flows", "pull"])
    assert "1 kept" in pull.output and "local: true" in (d / "a.yaml").read_text()
    forced = CliRunner().invoke(cli_mod.cli, ["flows", "pull", "--force"])
    assert forced.exit_code == 0 and (d / "a.yaml").read_text() == "meta: {slug: s}\n"
