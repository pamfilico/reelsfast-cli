# reelsfast-cli

`reelsfast` records an app's **help reels** (short screen recordings, one task each) from YAML
flows with Playwright. It pushes them to [reelsfa.st](https://reelsfa.st) and writes the app's
`help.json` from them. It replaces the `reel` CLI (pamfilico/reels).

```bash
pipx install git+https://github.com/pamfilico/reelsfast-cli.git
playwright install chromium        # once, for `record` (pipx: pipx run --spec playwright playwright install chromium)
```

## Setup

On reelsfa.st, open **your app → Developer → Generate .reelsfastrc**. That mints an API key and
shows the file. Save it at the repo root, then:

```bash
echo .reelsfastrc >> .gitignore && chmod 600 .reelsfastrc
reelsfast rc check
```

A repo with several apps lists them all under `apps:` and picks one with `--app <name>` (or
`REELSFAST_APP`). See [reelsfast-sdk-python](https://github.com/pamfilico/reelsfast-sdk-python)
for the file format.

## Commands

| Command | What it does |
|---|---|
| `reelsfast validate reels/<app>/definitions` | check flows without opening a browser |
| `reelsfast record <flow>.yaml [--locale el] [--push] [--dry-run]` | record into `<reels_dir>/artifacts/<flow>_<locale>_<ts>/`; `--push` uploads each recording when it finishes |
| `reelsfast help push --latest [--flow X] [--dry-run]` | push the newest recording of every flow + locale (no re-recording) |
| `reelsfast help pull` | write `<public_dir>/help.json` (`{locale: [items]}`), atomically; refuses to write an empty one |
| `reelsfast help list` | what reelsfa.st holds for the app |
| `reelsfast help import-adminfast --help-json … --source-prefix … --dest-prefix …` | register videos already copied from an adminfast Space |
| `reelsfast rc show` / `rc check` | which rc, which apps; does each key work |

## Flows

A flow is YAML. The first document holds `meta` (slug, app, locales, base_url), `env` and
per-locale `strings`. The documents after it are phases of `steps` (`goto`, `click: {testId}`,
`fill`, `runFlow`, …), and a phase with `record: true` is the one filmed. A `<flow>.video.yaml`
sidecar gives the help reel's `topic_slug`, `title`, `body_markdown` and `order_index`. The
per-locale `video_title` and `body_markdown` in `strings` override the title and body for that
language.

The recorder is MIT-licensed code from pamfilico/reels, vendored here.
