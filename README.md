# reelsfast-cli

`reelsfast` records an app's **help reels** (short screen recordings, one task each) from YAML
flows with Playwright. It pushes them to [reelsfa.st](https://reelsfa.st) and writes the app's
`help.json` from them. It replaces the `reel` CLI (pamfilico/reels).

```bash
pipx install git+https://github.com/pamfilico/reelsfast-cli.git
reelsfast install-browser          # once: the Chromium `record` drives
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
| `reelsfast validate reelsfast/<app>/definitions` | check flows without opening a browser |
| `reelsfast record <flow>.yaml [--locale el] [--push] [--dry-run]` | record into `<reels_dir>/artifacts/<flow>_<locale>_<ts>/`; `--push` uploads each recording when it finishes |
| `reelsfast help push --latest [--flow X] [--dry-run]` | push the newest recording of every flow + locale (no re-recording) |
| `reelsfast help pull` | write the app's `help_json:` from the rc (`{locale: [items]}`), atomically; refuses to write an empty one |
| `reelsfast help list` | what reelsfa.st holds for the app |
| `reelsfast help import-adminfast --help-json … --source-prefix … --dest-prefix …` | register videos already copied from an adminfast Space |
| `reelsfast rc show` / `rc check` | which rc, which apps; does each key work |
| `reelsfast rc init --app X --app-id … [--design-system P …] [--key-stdin]` | create (or add an app to) the `.reelsfastrc/` folder |
| `reelsfast rc migrate` | turn the single `.reelsfastrc` file (and an old `.reelsfast/` brand folder) into the folder |
| `reelsfast brand scan` | collect logo / colour / font / radius candidates from the app's `design_system` paths only |
| `reelsfast brand push [--dry-run]` | send `apps/<app>/brand.json` + `knowledge.md` + assets; re-uploads only changed files |
| `reelsfast brand pull` / `brand show` | the live brand back into the repo / live vs repo |

## Brand

Each app keeps its brand in the repo, at `.reelsfastrc/apps/<app>/`:
- `brand.json`: name, domain, colours, font, radius, `logo: {file}`, description, `assets[]`;
- `knowledge.md`;
- `assets/`: the logo files.

The skill `skills/reelsfast-brand-sync` (for Claude Code) reads the design system, writes these files and runs
`brand push`. In a multi-app repo each app names its own `design_system:` paths, so apps on different
design systems never mix.

## Flows

Magic-link login reads the sign-in mail from Mailpit (`MAILPIT_URL`) or, when `TAHIDROMOS_URL` is set,
from tahidromos (mail to other domains is searched in its `captured` mailbox).


A flow is YAML. The first document holds `meta` (slug, app, locales, base_url), `env` and
per-locale `strings`. The documents after it are phases of `steps` (`goto`, `click: {testId}`,
`fill`, `runFlow`, …), and a phase with `record: true` is the one filmed. A `<flow>.video.yaml`
sidecar gives the help reel's `topic_slug`, `title`, `body_markdown` and `order_index`. The
per-locale `video_title` and `body_markdown` in `strings` override the title and body for that
language.

The recorder is MIT-licensed code from pamfilico/reels, vendored here.
