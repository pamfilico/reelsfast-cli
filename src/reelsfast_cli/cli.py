"""`reelsfast` — help reels for an app, from its repo.

    reelsfast rc check                      # the rc works: key valid, app found
    reelsfast record reelsfast/<app>/definitions/add_item.yaml --push
    reelsfast help push --latest            # push the newest recording of every flow + locale
    reelsfast help pull                     # write <public_dir>/help.json
    reelsfast help list

Reads `.reelsfastrc` (walks up from the current directory; generate it on reelsfa.st → your app →
Developer). A multi-app repo picks one with `--app <name>` (or REELSFAST_APP).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import click
from reelsfast_sdk import ReelsfastClient, ReelsfastError, ReelsfastNotFound, find_rc, load_rc, write_help_json
from reelsfast_sdk.rc import RC_FILENAME as RC_FOLDER
from reelsfast_sdk.help_reels import HELP_JSON_KEYS

from reelsfast_cli import __version__
from reelsfast_cli.artifacts import latest_runs, read_run


def _say(msg: str) -> None:
    click.echo(msg, err=True)


def _ctx_app(ctx):
    obj = ctx.obj
    try:
        cfg = load_rc(obj["rc"]).app(obj["app"])
    except ReelsfastError as exc:
        raise click.ClickException(str(exc))
    return ReelsfastClient.for_app(cfg), cfg


class _Cli(click.Group):
    def invoke(self, ctx):
        try:
            return super().invoke(ctx)
        except ReelsfastError as exc:
            raise click.ClickException(str(exc))


@click.group(cls=_Cli)
@click.option("--rc", "rc_path", envvar="REELSFAST_RC", default=None, help="Path to .reelsfastrc (default: walk up from here).")
@click.option("--app", "app", envvar="REELSFAST_APP", default=None, help="Which app of the rc (name or app_id).")
@click.version_option(__version__, prog_name="reelsfast")
@click.pass_context
def cli(ctx, rc_path, app):
    """reelsfa.st from an app's repo: record, push and pull help reels."""
    ctx.obj = {"rc": rc_path, "app": app}


# ── rc ─────────────────────────────────────────────────────────────────────────


@cli.group("rc")
def rc_group():
    """The repo's .reelsfastrc."""


@rc_group.command("show")
@click.pass_context
def rc_show(ctx):
    """Where the rc is and which apps it names (never the keys)."""
    rc = load_rc(ctx.obj["rc"])
    click.echo(f"rc       {rc.path}")
    click.echo(f"api_url  {rc.api_url}")
    for a in rc.apps.values():
        click.echo(f"  {a.name}: app_id={a.app_id} locales={','.join(a.locales)} key={a.api_key[:16]}…")
        click.echo(f"      reels_dir={a.reels_dir or '-'}  help_json={a.help_json or '-'}")


@rc_group.command("check")
@click.pass_context
def rc_check(ctx):
    """Call reelsfa.st with each app's key: the key works and the app is yours."""
    rc = load_rc(ctx.obj["rc"])
    names = [ctx.obj["app"]] if ctx.obj["app"] else list(rc.apps)
    if not names:
        raise click.ClickException(f"{rc.path} names no app")
    bad = 0
    for name in names:
        a = rc.app(name)
        client = ReelsfastClient.for_app(a)
        try:
            try:
                info = client.get_app(a.app_id)
                what = f"{info.get('name')} ({info.get('slug')})"
            except ReelsfastNotFound:
                # /apps/<id> takes a uuid only; the help-reels routes also take the slug
                what = f"{len(client.help_reels.list(a.app_id))} help reels"
            click.echo(click.style("✓ ", fg="green") + f"{a.name}: {what} at {a.api_url}")
        except ReelsfastError as exc:
            bad += 1
            click.echo(click.style("✗ ", fg="red") + f"{a.name}: {exc}")
    sys.exit(1 if bad else 0)


FOLDER_README = """# .reelsfastrc — this repo on reelsfa.st

| file | committed? | what |
|---|---|---|
| `config.yaml` | yes | `api_url` and one `apps.<name>` per app: `app_id`, `locales`, `reels_dir`, `help_json`, `design_system` (the paths `reelsfast brand scan` reads — point each app at its own design system in a multi-app monorepo) |
| `credentials` | **no** (gitignored, chmod 600) | `api_key:` (default) and/or `apps: {<name>: {api_key: …}}`. Generate keys on reelsfa.st → the app → Developer. Never print or commit. |
| `apps/<name>/brand.json` | yes | name, domain, colours, font, radius, logo (by file), description, extra assets — `reelsfast brand push` sends it |
| `apps/<name>/knowledge.md` | yes | what reelsfa.st's reel agent knows about the product |
| `apps/<name>/assets/` | yes | the logo / mark / wordmark files brand.json points at |
| `apps/<name>/.synced.json` | yes | what was last pushed (asset ids + hashes) |
| `apps/<name>/scan.json` | no | `reelsfast brand scan` candidates |

CLI: `pipx install git+https://github.com/pamfilico/reelsfast-cli.git` — `reelsfast rc check`,
`reelsfast --app <name> brand scan|show|push|pull`, `reelsfast --app <name> help push|pull`.
Skill: `reelsfast-brand-sync` (extract the brand from the design system and push it).
"""
FOLDER_GITIGNORE = "credentials\napps/*/scan.json\n"


def _yaml_dump(data) -> str:
    import yaml

    return yaml.safe_dump(data, sort_keys=False, allow_unicode=True)


def _write_credentials(path: Path, data: dict) -> None:
    import os

    path.write_text("# reelsfa.st API keys — GITIGNORED, chmod 600. Never print or commit.\n" + _yaml_dump(data),
                    encoding="utf-8")
    os.chmod(path, 0o600)


def _ensure_folder(folder: Path) -> None:
    (folder / "apps").mkdir(parents=True, exist_ok=True)
    if not (folder / ".gitignore").exists():
        (folder / ".gitignore").write_text(FOLDER_GITIGNORE, encoding="utf-8")
    if not (folder / "README.md").exists():
        (folder / "README.md").write_text(FOLDER_README, encoding="utf-8")


@rc_group.command("init")
@click.option("--app", "name", required=True, help="The app's name in this repo (e.g. its slug on reelsfa.st).")
@click.option("--app-id", required=True, help="The app's id (or slug) on reelsfa.st.")
@click.option("--api-url", default=None, help="Default https://api.reelsfa.st.")
@click.option("--locales", default=None, help="e.g. en,el")
@click.option("--reels-dir", default=None, help="Default reelsfast/<app>.")
@click.option("--help-json", default=None, help="Where `help pull` writes, relative to the repo root.")
@click.option("--design-system", "design_system", multiple=True,
              help="Where this app's design system lives (repeatable) — the only paths `brand scan` reads.")
@click.option("--domain", default=None)
@click.option("--key-stdin", is_flag=True, help="Read this app's API key from stdin into credentials.")
@click.option("--dir", "root", type=click.Path(file_okay=False, path_type=Path), default=Path("."),
              help="The repo root (default: here).")
def rc_init(name, app_id, api_url, locales, reels_dir, help_json, design_system, domain, key_stdin, root):
    """Create (or add an app to) the .reelsfastrc FOLDER: config.yaml + credentials + apps/<name>/."""
    import yaml

    folder = root.resolve() / RC_FOLDER
    if folder.is_file():
        raise click.ClickException(f"{folder} is the FILE form — `reelsfast rc migrate` turns it into the folder")
    _ensure_folder(folder)
    cfg_path = folder / "config.yaml"
    cfg = (yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}) if cfg_path.is_file() else {}
    if api_url:
        cfg["api_url"] = api_url
    cfg.setdefault("api_url", "https://api.reelsfa.st")
    apps = cfg.setdefault("apps", {})
    spec = apps.setdefault(name, {})
    spec["app_id"] = app_id
    for k, v in (("locales", [x.strip() for x in locales.split(",")] if locales else None),
                 ("reels_dir", reels_dir or spec.get("reels_dir") or f"reelsfast/{name}"),
                 ("help_json", help_json), ("design_system", list(design_system) or None), ("domain", domain)):
        if v:
            spec[k] = v
    cfg_path.write_text("# reelsfa.st — this repo's apps (committed). Keys live in ./credentials (gitignored).\n"
                        + _yaml_dump(cfg), encoding="utf-8")
    (folder / "apps" / name).mkdir(parents=True, exist_ok=True)
    cred_path = folder / "credentials"
    if key_stdin:
        key = sys.stdin.readline().strip()
        if not key.startswith("reelsfast-key_"):
            raise click.ClickException("that is not a reelsfa.st key (reelsfast-key_…)")
        creds = (yaml.safe_load(cred_path.read_text(encoding="utf-8")) or {}) if cred_path.is_file() else {}
        if creds.get("api_key") and creds["api_key"] != key:
            creds.setdefault("apps", {}).setdefault(name, {})["api_key"] = key
        else:
            creds["api_key"] = key
        _write_credentials(cred_path, creds)
    click.echo(f"{folder}: app {name} → {app_id}" + ("" if cred_path.is_file() else
               f"\n  no credentials yet — put `api_key: reelsfast-key_…` in {cred_path} (chmod 600)"))
    _gitignore_hint(root.resolve())


def _gitignore_hint(root: Path) -> None:
    gi = root / ".gitignore"
    text = gi.read_text(encoding="utf-8") if gi.is_file() else ""
    if ".reelsfastrc/credentials" not in text and ".reelsfastrc\n" in text:
        click.echo("  note: the repo .gitignore ignores the whole .reelsfastrc — change that line to "
                   "`.reelsfastrc/credentials` so the config and brand files can be committed")


@rc_group.command("migrate")
@click.option("--yes", is_flag=True, help="Remove the old file after writing the folder.")
@click.pass_context
def rc_migrate(ctx, yes):
    """Turn the .reelsfastrc FILE into the FOLDER (keys → credentials, the rest → config.yaml, .reelsfast/ → apps/)."""
    import shutil

    import yaml

    old = find_rc(ctx.obj["rc"])
    if old.is_dir():
        raise click.ClickException(f"{old} is already the folder form")
    raw = yaml.safe_load(old.read_text(encoding="utf-8")) or {}
    rc = load_rc(old)
    root = old.parent
    creds: dict = {}
    if raw.get("api_key"):
        creds["api_key"] = raw["api_key"]
    cfg: dict = {"api_url": raw.get("api_url") or "https://api.reelsfa.st", "apps": {}}
    for a in rc.apps.values():
        spec = dict((raw.get("apps") or {}).get(a.name) or {k: raw[k] for k in raw if k not in ("api_url", "api_key", "apps")})
        key = spec.pop("api_key", None)
        if key and key != creds.get("api_key"):
            creds.setdefault("apps", {})[a.name] = {"api_key": key}
        spec.pop("app", None)
        spec["app_id"] = a.app_id
        cfg["apps"][a.name] = spec
    tmp = root / (RC_FOLDER + ".new")
    _ensure_folder(tmp)
    (tmp / "config.yaml").write_text("# reelsfa.st — this repo's apps (committed). Keys live in ./credentials.\n"
                                     + _yaml_dump(cfg), encoding="utf-8")
    _write_credentials(tmp / "credentials", creds)
    for a in rc.apps.values():
        target = tmp / "apps" / a.name
        if a.brand_dir and a.brand_dir.is_dir():
            shutil.copytree(a.brand_dir, target, dirs_exist_ok=True)
        target.mkdir(parents=True, exist_ok=True)
    backup = root / (RC_FOLDER + ".file.bak")
    old.rename(backup)
    tmp.rename(root / RC_FOLDER)
    click.echo(f"{root / RC_FOLDER}: {', '.join(rc.apps)} (keys in credentials, chmod 600)")
    if yes:
        backup.unlink()
        click.echo("removed the old file")
    else:
        click.echo(f"the old file is at {backup} — delete it once `reelsfast rc check` is green")
    legacy = root / ".reelsfast"
    if legacy.is_dir():
        click.echo(f"{legacy} was copied into apps/ — `git rm -r .reelsfast` when you are happy")
    _gitignore_hint(root)


# ── record ─────────────────────────────────────────────────────────────────────


@cli.command("install-browser")
def install_browser():
    """Install the Chromium that `record` drives (Playwright's, inside this CLI's own venv)."""
    import subprocess

    sys.exit(subprocess.call([sys.executable, "-m", "playwright", "install", "chromium"]))


@cli.command("validate")
@click.argument("path", type=click.Path(exists=True, path_type=Path))
def validate(path):
    """Check flow YAML (a file or a directory of them) without a browser."""
    from reelsfast_cli.recorder.runner import _collect_yaml_files, validate_flow

    bad = 0
    for f in _collect_yaml_files(path):
        if f.name.endswith(".video.yaml"):
            continue
        errors = validate_flow(f)
        if errors:
            bad += 1
            click.echo(click.style("✗ ", fg="red") + str(f))
            for e in errors:
                click.echo(f"    {e}")
        else:
            click.echo(click.style("✓ ", fg="green") + str(f))
    sys.exit(1 if bad else 0)


@cli.command("record")
@click.argument("flow", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option("--locale", default=None, help="Only this locale (default: every locale in the flow).")
@click.option("--push", is_flag=True, help="Push each recording to reelsfa.st when it finishes.")
@click.option("--dry-run", is_flag=True, help="Print the steps, open no browser.")
@click.option("--artifacts", "artifacts", type=click.Path(file_okay=False, path_type=Path), default=None,
              help="Where runs go (default: the app's reels_dir/artifacts, else next to the flow).")
@click.pass_context
def record(ctx, flow, locale, push, dry_run, artifacts):
    """Record a YAML flow with Playwright (needs `playwright install chromium` once)."""
    from reelsfast_cli.recorder import run_flow

    client = cfg = None
    if push or artifacts is None:
        try:
            client, cfg = _ctx_app(ctx)
        except click.ClickException:
            if push:
                raise
    target = artifacts or (cfg.artifacts_dir if cfg and cfg.reels_dir else None)

    def _push(run_dir: Path, _metadata: dict) -> None:
        run = read_run(run_dir)
        meta = run.meta() if run else None
        if meta is None:
            _say(f"  ! {run_dir.name}: no help_video metadata (add a <flow>.video.yaml) — not pushed")
            return
        meta.flow_path = _rel(flow, cfg)
        row = client.help_reels.push(cfg.app_id, run.recording, meta)
        _say(click.style("  ✓ pushed ", fg="green") + f"{meta.topic_slug} [{meta.locale}] → {row.get('video_url')}")

    run_flow(flow, artifact_path=str(target) if target else None, locale=locale, dry_run=dry_run,
             upload_callback=_push if (push and not dry_run) else None)


def _rel(path: Path, cfg) -> str:
    base = cfg.rc_path.parent if cfg and cfg.rc_path else Path.cwd()
    try:
        return str(path.resolve().relative_to(base))
    except ValueError:
        return str(path)


# ── help ───────────────────────────────────────────────────────────────────────


@cli.group("help")
def help_group():
    """The app's help reels on reelsfa.st."""


@help_group.command("list")
@click.option("--locale", default=None)
@click.option("--json", "as_json", is_flag=True)
@click.pass_context
def help_list(ctx, locale, as_json):
    """What reelsfa.st has for this app."""
    client, cfg = _ctx_app(ctx)
    rows = client.help_reels.list(cfg.app_id, locale=locale)
    if as_json:
        click.echo(json.dumps(rows, indent=2, ensure_ascii=False))
        return
    if not rows:
        click.echo("No help reels yet.")
        return
    click.echo(f"{'LOC':4s} {'#':>4s}  {'PUB':3s}  {'FROM':6s}  TOPIC / TITLE")
    for r in rows:
        click.echo(f"{r['locale']:4s} {r['order_index']:>4d}  {'yes' if r['published'] else 'no':3s}  {r['source']:6s}  "
                   f"{r['topic_slug']} — {r['title']}")


@help_group.command("push")
@click.argument("runs", nargs=-1, type=click.Path(exists=True, file_okay=False, path_type=Path))
@click.option("--latest", is_flag=True, help="The newest run of every flow + locale in the app's artifacts.")
@click.option("--flow", "flows", multiple=True, help="Only these flow slugs (with --latest).")
@click.option("--locale", default=None, help="Only this locale (with --latest).")
@click.option("--dry-run", is_flag=True, help="Show what would be pushed.")
@click.pass_context
def help_push(ctx, runs, latest, flows, locale, dry_run):
    """Push recorded runs (no re-recording): each run's recording.webm + its run.json metadata."""
    client, cfg = _ctx_app(ctx)
    if latest:
        if not cfg.artifacts_dir:
            raise click.ClickException(f"apps.{cfg.name}.reels_dir is not set in the rc — pass run directories instead")
        picked = latest_runs(cfg.artifacts_dir)
    else:
        if not runs:
            raise click.ClickException("pass run directories, or --latest")
        picked = [r for r in (read_run(Path(d)) for d in runs) if r]
    if flows:
        picked = [r for r in picked if r.flow in flows]
    if locale:
        picked = [r for r in picked if r.locale == locale]
    if not picked:
        raise click.ClickException("no finished runs found (a run needs recording.webm + run.json)")
    failed = 0
    for run in picked:
        meta = run.meta()
        if meta is None:
            _say(f"  ! {run.dir.name}: no help_video metadata — skipped")
            failed += 1
            continue
        line = f"{meta.topic_slug} [{meta.locale}] ← {run.dir.name}"
        if dry_run:
            click.echo(f"  would push {line}")
            continue
        try:
            row = client.help_reels.push(cfg.app_id, run.recording, meta)
            click.echo(click.style("  ✓ ", fg="green") + f"{line} → {row.get('video_url')}")
        except ReelsfastError as exc:
            failed += 1
            click.echo(click.style("  ✗ ", fg="red") + f"{line}: {exc}")
    if not dry_run:
        click.echo(f"{len(picked) - failed} pushed, {failed} failed. Then: reelsfast help pull")
    sys.exit(1 if failed else 0)


@help_group.command("pull")
@click.option("--out", "out", type=click.Path(dir_okay=False, path_type=Path), default=None,
              help="Default: the app's help_json: from the rc (else <public_dir>/help.json).")
@click.option("--allow-empty", is_flag=True, help="Write even when reelsfa.st returns no reels at all.")
@click.pass_context
def help_pull(ctx, out, allow_empty):
    """Write the app's help.json ({locale: [items]}) from the public feed — atomically, to the rc's help_json:."""
    client, cfg = _ctx_app(ctx)
    target = out or cfg.help_json
    if target is None:
        raise click.ClickException(f"apps.{cfg.name} has no help_json: (or public_dir:) in the rc — pass --out")
    feed = client.help_reels.help_json(cfg.app_id, cfg.locales)
    total = sum(len(v) for v in feed.values())
    if total == 0 and not allow_empty:
        raise click.ClickException("reelsfa.st returned no help reels — refusing to overwrite help.json (use --allow-empty)")
    write_help_json(feed, target)
    click.echo(f"wrote {target} ({', '.join(f'{k}: {len(v)}' for k, v in feed.items())})")


@help_group.command("import-adminfast")
@click.option("--help-json", "help_json", type=click.Path(exists=True, dir_okay=False, path_type=Path), required=True,
              help="The help.json adminfast generated (its items carry video_url on adminfast's Space).")
@click.option("--source-prefix", required=True,
              help="The URL prefix the videos had, e.g. https://<bucket>.<region>.digitaloceanspaces.com/apps/<id>/help-center/videos/")
@click.option("--dest-prefix", required=True,
              help="The storage key prefix they were copied to (operationsdo do spaces copy), e.g. prod/imports/adminfast/<app>/")
@click.option("--dry-run", is_flag=True)
@click.pass_context
def help_import_adminfast(ctx, help_json, source_prefix, dest_prefix, dry_run):
    """Register videos already copied from adminfast's Space into reelsfa.st's (no bytes move here)."""
    client, cfg = _ctx_app(ctx)
    data = json.loads(help_json.read_text(encoding="utf-8"))
    items, skipped = [], 0
    for loc, rows in data.items():
        for r in rows or []:
            url = r.get("video_url") or ""
            if not url.startswith(source_prefix):
                skipped += 1
                _say(f"  ! {r.get('topic_slug')} [{loc}]: video_url not under --source-prefix — skipped")
                continue
            items.append({k: r.get(k) for k in HELP_JSON_KEYS if k not in ("id", "video_url")}
                         | {"locale": r.get("locale") or loc, "storage_key": dest_prefix.rstrip("/") + "/" + url[len(source_prefix):].lstrip("/")})
    if dry_run:
        for it in items:
            click.echo(f"  would import {it['topic_slug']} [{it['locale']}] ← {it['storage_key']}")
        click.echo(f"{len(items)} to import, {skipped} skipped")
        return
    out = client.help_reels.import_items(cfg.app_id, items)
    click.echo(f"imported: {out['created']} new, {out['updated']} updated, {skipped} skipped")


# ── voice / render (worker jobs on reelsfa.st) ───────────────────────────────


def _find_reel(client, cfg, topic: str, locale: str | None) -> dict:
    rows = client.help_reels.list(cfg.app_id, locale=locale)
    hits = [r for r in rows if r["topic_slug"] == topic or r["topic_slug"] == f"{cfg.name}_{topic}"]
    if not hits:
        raise click.ClickException(f"no help reel {topic!r}" + (f" [{locale}]" if locale else "") + " — `reelsfast help list`")
    if len(hits) > 1 and not locale:
        raise click.ClickException(f"{topic} exists in {', '.join(h['locale'] for h in hits)} — pass --locale")
    return hits[0]


def _wait_job(client, job: dict, timeout: int = 900) -> dict:
    import time

    started, last = time.monotonic(), ""
    while time.monotonic() - started < timeout:
        job = client.help_reels.job(job["id"])
        msg = (job.get("progress") or {}).get("message") or job["status"]
        if msg != last:
            _say(f"  … {msg}")
            last = msg
        if job["status"] in ("done", "error", "cancelled"):
            return job
        time.sleep(2)
    raise click.ClickException(f"job {job['id']} still {job['status']} after {timeout}s")


@help_group.command("voice")
@click.argument("topic")
@click.option("--locale", default=None)
@click.option("--tier", type=click.Choice(["draft", "final"]), default="draft", show_default=True,
              help="draft = OpenAI (cheap, for checking the script) · final = ElevenLabs.")
@click.option("--wait", is_flag=True, help="Follow the job until it finishes.")
@click.pass_context
def help_voice(ctx, topic, locale, tier, wait):
    """Voice a help reel's narration (one clip per line; unchanged lines are reused, not paid twice)."""
    client, cfg = _ctx_app(ctx)
    reel = _find_reel(client, cfg, topic, locale)
    job = client.help_reels.voice(reel["id"], tier)["job"]
    click.echo(f"voice {tier} queued for {reel['topic_slug']} [{reel['locale']}] (job {job['id']})")
    if wait:
        job = _wait_job(client, job)
        if job["status"] != "done":
            raise click.ClickException(job.get("error") or job["status"])
        click.echo(click.style("✓ ", fg="green") + ((job.get("progress") or {}).get("message") or "done"))


@help_group.command("render")
@click.argument("topic")
@click.option("--locale", default=None)
@click.option("--speed", type=float, default=None, help="0.5–3 (1 = as recorded).")
@click.option("--cover/--no-cover", default=None, help="The branded cover at the start.")
@click.option("--cover-seconds", type=float, default=None)
@click.option("--voice", "voice_tier", type=click.Choice(["auto", "none", "draft", "final"]), default=None,
              help="auto (default): the best voice the reel has — final, else draft, else none.")
@click.option("--cover-style", type=click.Choice(["brand", "plain"]), default=None)
@click.option("--cover-title", default=None, help="Default: the reel's title ('' resets).")
@click.option("--cover-subtitle", default=None, help="Default: the first sentence of its description ('' resets).")
@click.option("--cover-eyebrow", default=None, help="Default: 'Help' in the reel's language ('' resets).")
@click.option("--sync", "sync_mode", type=click.Choice(["voice", "fixed"]), default=None,
              help="voice: each stretch lasts its narration line (actions land as they are said); fixed: one speed.")
@click.option("--keep-title-card", is_flag=True, default=None,
              help="Keep the flow's own recorded title card (by default it is skipped when there is a cover).")
@click.option("--wait", is_flag=True, help="Follow the job until the MP4 is ready.")
@click.pass_context
def help_render(ctx, topic, locale, speed, cover, cover_seconds, voice_tier, cover_style, cover_title, cover_subtitle,
                cover_eyebrow, sync_mode, keep_title_card, wait):
    """Render (or re-render) a help reel: cover + recording at speed + voice → MP4 the help center plays."""
    client, cfg = _ctx_app(ctx)
    reel = _find_reel(client, cfg, topic, locale)
    settings = {k: v for k, v in (("speed", speed), ("cover", cover), ("cover_seconds", cover_seconds), ("voice", voice_tier),
                                  ("cover_style", cover_style), ("cover_title", cover_title), ("cover_subtitle", cover_subtitle),
                                  ("cover_eyebrow", cover_eyebrow), ("sync", sync_mode)) if v is not None}
    if keep_title_card:
        settings["trim_start"] = 0
    out = client.help_reels.render(reel["id"], settings or None)
    job = out["job"]
    click.echo(f"render queued for {reel['topic_slug']} [{reel['locale']}] with {json.dumps(out['reel']['settings'])} (job {job['id']})")
    if wait:
        job = _wait_job(client, job)
        if job["status"] != "done":
            raise click.ClickException(job.get("error") or job["status"])
        r = job.get("result") or {}
        click.echo(click.style("✓ ", fg="green") + f"{r.get('seconds')} s → {r.get('url')}")
        if r.get("cover_url"):
            click.echo(f"  cover: {r['cover_url']}")
        click.echo("Then: reelsfast help pull")


# ── flows: the YAML lives on reelsfa.st; the repo's definitions/ mirrors it ────


@cli.group("flows")
def flows_group():
    """The help reels' YAML flows — kept on reelsfa.st (source of truth), mirrored in <reels_dir>/definitions/."""


def _defs(cfg) -> Path:
    if not cfg.definitions_dir:
        raise click.ClickException(f"apps.{cfg.name} has no reels_dir in the rc")
    return cfg.definitions_dir


def _local_flows(d: Path) -> dict[str, str]:
    out = {}
    for p in sorted(d.rglob("*")):
        if p.is_file() and p.suffix in (".yaml", ".yml") and "artifacts" not in p.parts:
            out[p.relative_to(d).as_posix()] = p.read_text(encoding="utf-8")
    return out


@flows_group.command("list")
@click.pass_context
def flows_list(ctx):
    """The flow files reelsfa.st has, and how they compare with the repo."""
    import hashlib

    client, cfg = _ctx_app(ctx)
    local = _local_flows(_defs(cfg)) if _defs(cfg).is_dir() else {}
    remote = {f["path"]: f for f in client.help_reels.flows(cfg.app_id)}
    for path in sorted(set(local) | set(remote)):
        r = remote.get(path)
        l_sha = hashlib.sha256(local[path].encode()).hexdigest() if path in local else None
        state = "only here" if not r else "only on reelsfa.st" if l_sha is None else "same" if r["sha256"] == l_sha else "DIFFERENT"
        click.echo(f"{state:20s} {path}" + (f"  ({r['kind']}{', ' + r['slug'] if r.get('slug') else ''})" if r else ""))


@flows_group.command("push")
@click.option("--delete-missing", is_flag=True, help="Also delete files on reelsfa.st that are not in the repo.")
@click.pass_context
def flows_push(ctx, delete_missing):
    """Upload <reels_dir>/definitions/**.yaml to reelsfa.st (fixtures stay local)."""
    client, cfg = _ctx_app(ctx)
    files = _local_flows(_defs(cfg))
    if not files:
        raise click.ClickException(f"no YAML under {_defs(cfg)}")
    out = client.help_reels.push_flows(cfg.app_id, files, delete_missing=delete_missing)
    click.echo(f"flows → reelsfa.st: {out['created']} new, {out['updated']} changed, {out['unchanged']} unchanged, {out['deleted']} deleted")


@flows_group.command("pull")
@click.option("--force", is_flag=True, help="Overwrite local files that differ.")
@click.pass_context
def flows_pull(ctx, force):
    """Write reelsfa.st's flow files into <reels_dir>/definitions/ (the source of truth wins with --force)."""
    client, cfg = _ctx_app(ctx)
    d = _defs(cfg)
    local = _local_flows(d) if d.is_dir() else {}
    written = kept = 0
    for f in client.help_reels.flows(cfg.app_id, content=True):
        target = d / f["path"]
        if f["path"] in local and local[f["path"]] != f["content"] and not force:
            _say(f"  ! {f['path']} differs locally — kept (use --force, or `reelsfast flows push` if the repo is right)")
            kept += 1
            continue
        if local.get(f["path"]) != f["content"]:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(f["content"], encoding="utf-8")
            written += 1
    click.echo(f"flows ← reelsfa.st: {written} written, {kept} kept (different here)")


# ── brand ──────────────────────────────────────────────────────────────────────


@cli.group("brand")
def brand_group():
    """The app's brand (logo, colours, font, radius, knowledge), kept in the repo and synced to reelsfa.st."""


def _brand_dir(cfg) -> Path:
    if not cfg.brand_dir:
        raise click.ClickException("this rc gives the app no brand_dir")
    return cfg.brand_dir


@brand_group.command("scan")
@click.option("--path", "paths", multiple=True, type=click.Path(exists=True, path_type=Path),
              help="Scan these instead of the app's design_system paths.")
@click.option("--json", "as_json", is_flag=True)
@click.pass_context
def brand_scan(ctx, paths, as_json):
    """Collect brand candidates (logos, colours, fonts, radius, manifest) from the app's design_system paths."""
    from reelsfast_cli import brand as B

    cfg = load_rc(ctx.obj["rc"]).app(ctx.obj["app"])
    roots = [p.resolve() for p in paths] or cfg.design_system or [cfg.root]
    if not paths and not cfg.design_system:
        _say(f"  ! apps.{cfg.name} has no design_system: — scanning the whole repo ({cfg.root}). "
             "Set it in the rc to keep the scan on this app's own design system.")
    result = B.scan(roots, cfg.root)
    out = _brand_dir(cfg) / B.SCAN_FILE
    B.write_json(out, result)
    if as_json:
        click.echo(json.dumps(result, indent=2, ensure_ascii=False))
        return
    click.echo(f"scanned {', '.join(result['roots'])} → {out}")
    click.echo(f"  logos   {len(result['logos'])}: " + ", ".join(lo['file'] for lo in result['logos'][:6]))
    click.echo("  colours " + ", ".join(f"{v}×{n}" for v, n in list(result['color_counts'].items())[:10]))
    click.echo("  fonts   " + ", ".join(f.get("next_font") or f.get("family") or f.get("google_url", "")[:60] for f in result['fonts'][:6]))
    click.echo("  radius  " + ", ".join(sorted({str(r['px']) for r in result['radius']})[:8]))
    for m in result["manifests"]:
        click.echo(f"  manifest {m['file']}: {m.get('name')} theme={m.get('theme_color')} bg={m.get('background_color')}")


@brand_group.command("show")
@click.pass_context
def brand_show(ctx):
    """The brand reelsfa.st has for the app, next to the repo's brand.json."""
    from reelsfast_cli import brand as B

    client, cfg = _ctx_app(ctx)
    app = client.apps.get(cfg.app_id)
    live = app.get("brand") or {}
    local = B.read_json(_brand_dir(cfg) / B.BRAND_FILE)
    click.echo(f"reelsfa.st  {app.get('name')} ({app.get('slug')}): " + json.dumps({k: live.get(k) for k in ('name', 'domain', 'colors', 'font', 'radius')}, ensure_ascii=False))
    click.echo(f"            logo: {'svg' if (live.get('logo') or {}).get('svg') else (live.get('logo') or {}).get('url') or '-'}; "
               f"knowledge: {len(app.get('knowledge') or '')} chars")
    click.echo(f"repo        {_brand_dir(cfg) / B.BRAND_FILE}: " + ("missing — `reelsfast brand pull` or write it" if local is None else
               json.dumps({k: local.get(k) for k in ('name', 'domain', 'colors', 'font', 'radius', 'logo')}, ensure_ascii=False)))


@brand_group.command("pull")
@click.option("--force", is_flag=True, help="Overwrite brand.json / knowledge.md that already exist.")
@click.pass_context
def brand_pull(ctx, force):
    """Write brand.json (+ assets/logo.svg) and knowledge.md from what reelsfa.st has."""
    from reelsfast_cli import brand as B

    client, cfg = _ctx_app(ctx)
    d = _brand_dir(cfg)
    app = client.apps.get(cfg.app_id)
    live = dict(app.get("brand") or {})
    bj, kn = d / B.BRAND_FILE, d / B.KNOWLEDGE_FILE
    if bj.exists() and not force:
        raise click.ClickException(f"{bj} exists — use --force to overwrite (or `brand show` to compare)")
    logo = live.pop("logo", None) or {}
    if logo.get("svg"):
        (d / "assets").mkdir(parents=True, exist_ok=True)
        (d / "assets" / "logo.svg").write_text(logo["svg"], encoding="utf-8")
        live["logo"] = {"file": "assets/logo.svg"}
    elif logo.get("url"):
        live["logo"] = {"url": logo["url"]}
    if app.get("description"):
        live["description"] = app["description"]
    B.write_json(bj, live)
    if app.get("knowledge") and (force or not kn.exists()):
        kn.write_text(app["knowledge"], encoding="utf-8")
    click.echo(f"wrote {bj}" + (f" and {kn}" if app.get("knowledge") else ""))


@brand_group.command("push")
@click.option("--dry-run", is_flag=True)
@click.option("--no-knowledge", is_flag=True, help="Leave the app's knowledge alone.")
@click.pass_context
def brand_push(ctx, dry_run, no_knowledge):
    """Send brand.json (+ logo, extra assets, knowledge.md, description) to the app on reelsfa.st.
    Library uploads happen only for files whose hash changed since the last push."""
    from reelsfast_cli import brand as B

    client, cfg = _ctx_app(ctx)
    d = _brand_dir(cfg)
    brand = B.read_json(d / B.BRAND_FILE)
    if not brand:
        raise click.ClickException(f"{d / B.BRAND_FILE} missing — write it (skill reelsfast-brand-sync) or `brand pull`")
    if not brand.get("name"):
        raise click.ClickException("brand.json needs a name")
    synced = B.read_json(d / B.SYNCED_FILE, {}) or {}
    assets_state = synced.setdefault("assets", {})
    try:
        wanted = B.uploads_wanted(d, brand)
    except FileNotFoundError as exc:
        raise click.ClickException(str(exc))
    logo_url = None
    for u in wanted:
        lib_key = f"{cfg.name}-{u['key']}".lower()
        prev = assets_state.get(lib_key)
        if prev and prev.get("sha256") == u["sha256"]:
            click.echo(f"  = {u['file']} unchanged ({lib_key})")
        elif dry_run:
            click.echo(f"  would upload {u['file']} → library {lib_key}")
        else:
            row = client.assets.upload(u["path"], key=lib_key, name=u["name"], app_id=cfg.app_id)
            if prev and prev.get("id"):
                try:
                    client.assets.archive(prev["id"])
                except ReelsfastError as exc:
                    _say(f"  ! could not archive the previous {lib_key}: {exc}")
            url = row.get("url") if str(row.get("url") or "").startswith("https://") else None  # an SVG comes back inline
            prev = assets_state[lib_key] = {"sha256": u["sha256"], "id": row.get("id"), "url": url,
                                            "key": row.get("key"), "file": u["file"]}
            click.echo(click.style("  ✓ ", fg="green") + f"{u['file']} → library {row.get('key')}")
        if u["role"] == "logo":
            logo_url = (prev or {}).get("url")
    payload = B.brand_payload(d, brand, logo_url)
    kn_path = d / B.KNOWLEDGE_FILE
    knowledge = None if no_knowledge or not kn_path.is_file() else kn_path.read_text(encoding="utf-8")
    current = client.apps.get(cfg.app_id)
    changes = B.diff(current.get("brand") or {}, payload)
    logo_file = (brand.get("logo") or {}).get("file")
    logo_hash = B.sha256(d / logo_file) if logo_file else None
    if logo_hash and synced.get("logo_sha256") == logo_hash:
        changes = [c for c in changes if not c.startswith("logo:")]
    if knowledge is not None and knowledge.strip() != (current.get("knowledge") or "").strip():
        changes.append(f"knowledge: {len(current.get('knowledge') or '')} → {len(knowledge)} chars")
    if brand.get("description") and brand["description"] != current.get("description"):
        changes.append("description changed")
    if not changes:
        click.echo(f"{cfg.name}: brand already up to date on reelsfa.st")
    else:
        for c in changes:
            click.echo(f"  {c}")
    if dry_run:
        return
    if changes:
        client.apps.update(cfg.app_id, brand=payload, knowledge=knowledge, description=brand.get("description"))
        click.echo(click.style("✓ ", fg="green") + f"{cfg.name}: pushed to {cfg.api_url} (app {cfg.app_id})")
    if logo_hash:
        synced["logo_sha256"] = logo_hash
    B.write_json(d / B.SYNCED_FILE, synced)


def main() -> None:
    cli()


if __name__ == "__main__":
    main()
