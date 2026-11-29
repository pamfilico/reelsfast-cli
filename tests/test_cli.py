import json
from pathlib import Path

import pytest
from click.testing import CliRunner

from reelsfast_cli import cli as cli_mod
from reelsfast_cli.artifacts import latest_runs

APP = "11111111-1111-1111-1111-111111111111"


def _run(artifacts: Path, name: str, flow: str, locale: str, topic: str | None = None, order: int = 10):
    d = artifacts / name
    d.mkdir(parents=True)
    (d / "recording.webm").write_bytes(b"webm")
    hv = {"topic_slug": topic or flow, "title": f"T {flow}", "locale": locale, "order_index": order} if topic != "" else {}
    (d / "run.json").write_text(json.dumps({"app": "shop", "flow": flow, "locale": locale, "help_video": hv}))
    return d


@pytest.fixture
def repo(tmp_path, monkeypatch):
    (tmp_path / ".reelsfastrc").write_text(
        f"api_url: https://api.example.test\napi_key: reelsfast-key_x\napps:\n  shop:\n    app_id: {APP}\n"
        "    locales: [en, el]\n    reels_dir: reelsfast/shop\n    help_json: web/public/help.json\n")
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("REELSFAST_RC", raising=False)
    monkeypatch.delenv("REELSFAST_APP", raising=False)
    return tmp_path


class FakeHelpReels:
    def __init__(self):
        self.pushed, self.imported = [], []
        self.feed = {"en": [], "el": []}

    def push(self, app, video, meta):
        self.pushed.append((app, Path(video).parent.name, meta))
        return {"video_url": f"https://cdn/{meta.topic_slug}.webm"}

    def import_items(self, app, items):
        self.imported.extend(items)
        return {"created": len(items), "updated": 0, "items": []}

    def help_json(self, app_id, locales):
        return self.feed


@pytest.fixture
def fake(monkeypatch):
    hr = FakeHelpReels()

    class FakeClient:
        help_reels = hr

        @classmethod
        def for_app(cls, cfg):
            return cls()

    monkeypatch.setattr(cli_mod, "ReelsfastClient", FakeClient)
    return hr


def test_latest_run_per_flow_and_locale(tmp_path):
    a = tmp_path / "artifacts"
    _run(a, "shop_add_en_20260101T000000Z", "shop_add", "en")
    _run(a, "shop_add_en_20260201T000000Z", "shop_add", "en")
    _run(a, "shop_add_el_20260101T000000Z", "shop_add", "el")
    (a / "shop_broken_en_20260301T000000Z").mkdir()  # no recording → ignored
    runs = latest_runs(a)
    assert [(r.flow, r.locale, r.ts) for r in runs] == [("shop_add", "el", "20260101T000000Z"), ("shop_add", "en", "20260201T000000Z")]
    assert runs[1].meta().recorded_at == "2026-02-01T00:00:00Z"


def test_push_latest_pushes_newest_and_skips_runs_without_metadata(repo, fake):
    a = repo / "reelsfast/shop/artifacts"
    _run(a, "shop_add_en_20260101T000000Z", "shop_add", "en")
    _run(a, "shop_add_en_20260201T000000Z", "shop_add", "en")
    _run(a, "shop_tour_en_20260201T000000Z", "shop_tour", "en", topic="")
    r = CliRunner().invoke(cli_mod.cli, ["help", "push", "--latest"])
    assert r.exit_code == 1, r.output  # one run had no metadata
    assert [(p[1], p[2].topic_slug) for p in fake.pushed] == [("shop_add_en_20260201T000000Z", "shop_add")]
    dry = CliRunner().invoke(cli_mod.cli, ["help", "push", "--latest", "--flow", "shop_add", "--dry-run"])
    assert dry.exit_code == 0 and "would push shop_add [en]" in dry.output


def test_pull_refuses_empty_then_writes(repo, fake):
    r = CliRunner().invoke(cli_mod.cli, ["help", "pull"])
    assert r.exit_code != 0 and "refusing" in r.output
    fake.feed = {"en": [{"id": "1", "title": "Add"}], "el": []}
    r = CliRunner().invoke(cli_mod.cli, ["help", "pull"])
    assert r.exit_code == 0, r.output
    assert json.loads((repo / "web/public/help.json").read_text())["en"][0]["title"] == "Add"


def test_import_adminfast_maps_urls_to_keys(repo, fake):
    src = "https://old.example.test/apps/x/help-center/videos/"
    hj = repo / "help.json"
    hj.write_text(json.dumps({"en": [{"id": "a", "topic_slug": "shop_tour", "locale": "en", "title": "Tour", "body_markdown": "b",
                                      "order_index": 10, "video_url": src + "en/a/f.webm"},
                                     {"id": "b", "topic_slug": "shop_elsewhere", "locale": "en", "title": "X", "order_index": 1,
                                      "video_url": "https://elsewhere/x.webm"}]}))
    r = CliRunner().invoke(cli_mod.cli, ["help", "import-adminfast", "--help-json", str(hj), "--source-prefix", src,
                                         "--dest-prefix", "prod/imports/adminfast/shop/"])
    assert r.exit_code == 0, r.output
    assert fake.imported == [{"topic_slug": "shop_tour", "locale": "en", "title": "Tour", "body_markdown": "b", "order_index": 10,
                              "storage_key": "prod/imports/adminfast/shop/en/a/f.webm"}]


def test_rc_show_hides_keys(repo):
    r = CliRunner().invoke(cli_mod.cli, ["rc", "show"])
    assert r.exit_code == 0 and "shop: app_id=" in r.output and "reelsfast-key_x" not in r.output.replace("reelsfast-key_x…", "")


def test_validate_a_flow(tmp_path):
    f = tmp_path / "flow.yaml"
    f.write_text("meta:\n  slug: shop_add\n  app: shop\n---\nsteps:\n  - goto: /\n")
    r = CliRunner().invoke(cli_mod.cli, ["validate", str(f)])
    assert r.exit_code == 0, r.output
