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
from reelsfast_sdk import ReelsfastClient, ReelsfastError, ReelsfastNotFound, load_rc, write_help_json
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


def main() -> None:
    cli()


if __name__ == "__main__":
    main()
