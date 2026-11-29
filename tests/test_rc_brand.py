import json
import os
import stat

import pytest
from click.testing import CliRunner

from reelsfast_cli import brand as B
from reelsfast_cli import cli as cli_mod

APP = "11111111-1111-1111-1111-111111111111"
SVG = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><circle cx="32" cy="32" r="30" fill="#ff5f00"/></svg>'


@pytest.fixture
def repo(tmp_path, monkeypatch):
    for k in ("REELSFAST_RC", "REELSFAST_APP", "REELSFAST_API_KEY", "REELSFAST_API_URL"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_init_creates_folder_with_private_credentials(repo):
    r = CliRunner().invoke(cli_mod.cli, ["rc", "init", "--app", "shop", "--app-id", APP, "--locales", "en,el",
                                         "--design-system", "web/src/theme", "--key-stdin"], input="reelsfast-key_abc\n")
    assert r.exit_code == 0, r.output
    f = repo / ".reelsfastrc"
    assert (f / "config.yaml").is_file() and (f / "apps" / "shop").is_dir()
    assert "reelsfast-key_abc" not in (f / "config.yaml").read_text()
    assert stat.S_IMODE(os.stat(f / "credentials").st_mode) == 0o600
    assert (f / ".gitignore").read_text().startswith("credentials")
    # a second app joins the same folder
    r = CliRunner().invoke(cli_mod.cli, ["rc", "init", "--app", "blog", "--app-id", "22222222-2222-2222-2222-222222222222"])
    assert r.exit_code == 0, r.output
    show = CliRunner().invoke(cli_mod.cli, ["rc", "show"])
    assert "shop: app_id=" in show.output and "blog: app_id=" in show.output and "reelsfast-key_abc" not in show.output


def test_migrate_file_to_folder_moves_keys_and_legacy_brand(repo):
    (repo / ".reelsfastrc").write_text(f"api_url: http://x\napi_key: reelsfast-key_abc\napp_id: {APP}   # shop\n")
    (repo / ".reelsfast").mkdir()
    (repo / ".reelsfast" / "brand.json").write_text('{"name": "Shop"}')
    r = CliRunner().invoke(cli_mod.cli, ["rc", "migrate", "--yes"])
    assert r.exit_code == 0, r.output
    f = repo / ".reelsfastrc"
    assert f.is_dir() and "reelsfast-key_abc" in (f / "credentials").read_text()
    assert "reelsfast-key_abc" not in (f / "config.yaml").read_text()
    assert json.loads((f / "apps" / "default" / "brand.json").read_text())["name"] == "Shop"


def test_scan_finds_logos_colours_fonts_in_design_system_only(repo):
    ds = repo / "web" / "src" / "theme"
    ds.mkdir(parents=True)
    (ds / "theme.ts").write_text("export default createTheme({ palette: { primary: { main: '#FF5F00' }, "
                                 "secondary: { main: '#000E33' } }, shape: { borderRadius: 12 }, "
                                 "typography: { fontFamily: 'Geist, sans-serif' } });")
    (ds / "tokens.css").write_text(":root { --brand-primary: #FF5F00; --radius-card: 12px; }\n"
                                   "@import url('https://fonts.googleapis.com/css2?family=Geist:wght@400;700');")
    (ds / "logo-mark.svg").write_text(SVG)
    other = repo / "other"
    other.mkdir()
    (other / "logo.svg").write_text(SVG)  # another app's — must not be scanned
    CliRunner().invoke(cli_mod.cli, ["rc", "init", "--app", "shop", "--app-id", APP, "--design-system", "web/src/theme"])
    (repo / ".reelsfastrc" / "credentials").write_text("api_key: reelsfast-key_abc\n")
    r = CliRunner().invoke(cli_mod.cli, ["brand", "scan"])
    assert r.exit_code == 0, r.output
    s = json.loads((repo / ".reelsfastrc" / "apps" / "shop" / "scan.json").read_text())
    assert [lo["file"] for lo in s["logos"]] == ["web/src/theme/logo-mark.svg"]
    assert s["logos"][0]["size"] == [64, 64]
    assert list(s["color_counts"])[0] == "#ff5f00"
    assert any(c["name"] == "palette.primary.main" for c in s["colors"])
    assert any("fonts.googleapis.com" in f.get("google_url", "") for f in s["fonts"])
    assert 12 in [x["px"] for x in s["radius"]]


class FakeApps:
    def __init__(self):
        self.app = {"name": "Shop", "slug": "shop", "brand": {"name": "Shop", "colors": {"primary": "#6d5dfc"}}, "knowledge": ""}
        self.updates = []

    def get(self, app_id):
        return self.app

    def update(self, app_id, **fields):
        self.updates.append(fields)
        self.app = {**self.app, "brand": fields["brand"], "knowledge": fields.get("knowledge") or self.app["knowledge"],
                    "description": fields.get("description") or self.app.get("description")}
        return self.app


class FakeAssets:
    def __init__(self):
        self.uploaded, self.archived = [], []

    def upload(self, path, *, key, name=None, app_id=None):
        self.uploaded.append(key)
        return {"id": f"id-{len(self.uploaded)}", "key": key, "url": f"https://cdn/{key}-{len(self.uploaded)}.png"}

    def archive(self, asset_id):
        self.archived.append(asset_id)


@pytest.fixture
def fake(monkeypatch):
    apps, assets = FakeApps(), FakeAssets()

    class FakeClient:
        @classmethod
        def for_app(cls, cfg):
            c = cls()
            c.apps, c.assets = apps, assets
            return c

    monkeypatch.setattr(cli_mod, "ReelsfastClient", FakeClient)
    return apps, assets


def test_push_inlines_svg_uploads_raster_once_and_is_idempotent(repo, fake):
    apps, assets = fake
    CliRunner().invoke(cli_mod.cli, ["rc", "init", "--app", "shop", "--app-id", APP])
    (repo / ".reelsfastrc" / "credentials").write_text("api_key: reelsfast-key_abc\n")
    d = repo / ".reelsfastrc" / "apps" / "shop"
    (d / "assets").mkdir()
    (d / "assets" / "mark.svg").write_text(SVG)
    (d / "assets" / "wordmark.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"\0" * 20)
    B.write_json(d / "brand.json", {"name": "Shop", "domain": "shop.test", "colors": {"primary": "#ff5f00"}, "radius": 12,
                                    "logo": {"file": "assets/mark.svg"}, "description": "A shop.",
                                    "assets": [{"file": "assets/wordmark.png", "key": "wordmark"}]})
    (d / "knowledge.md").write_text("# Shop\nSells things.")
    dry = CliRunner().invoke(cli_mod.cli, ["brand", "push", "--dry-run"])
    assert dry.exit_code == 0 and "would upload assets/wordmark.png" in dry.output and not apps.updates
    r = CliRunner().invoke(cli_mod.cli, ["brand", "push"])
    assert r.exit_code == 0, r.output
    sent = apps.updates[-1]
    assert sent["brand"]["logo"]["svg"].startswith("<svg") and sent["brand"]["colors"]["primary"] == "#ff5f00"
    assert sent["knowledge"].startswith("# Shop") and sent["description"] == "A shop."
    assert assets.uploaded == ["shop-wordmark"]
    again = CliRunner().invoke(cli_mod.cli, ["brand", "push"])
    assert again.exit_code == 0 and "already up to date" in again.output and assets.uploaded == ["shop-wordmark"]
    (d / "assets" / "wordmark.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"\1" * 20)
    CliRunner().invoke(cli_mod.cli, ["brand", "push"])
    assert assets.uploaded == ["shop-wordmark", "shop-wordmark"] and assets.archived == ["id-1"]


def test_raster_logo_becomes_library_url(repo, fake):
    apps, assets = fake
    CliRunner().invoke(cli_mod.cli, ["rc", "init", "--app", "shop", "--app-id", APP])
    (repo / ".reelsfastrc" / "credentials").write_text("api_key: reelsfast-key_abc\n")
    d = repo / ".reelsfastrc" / "apps" / "shop"
    (d / "assets").mkdir()
    (d / "assets" / "logo.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"\0" * 20)
    B.write_json(d / "brand.json", {"name": "Shop", "logo": {"file": "assets/logo.png"}})
    r = CliRunner().invoke(cli_mod.cli, ["brand", "push", "--no-knowledge"])
    assert r.exit_code == 0, r.output
    assert apps.updates[-1]["brand"]["logo"] == {"url": "https://cdn/shop-logo-1.png"}
