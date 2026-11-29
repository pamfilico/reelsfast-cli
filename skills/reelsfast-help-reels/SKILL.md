---
name: reelsfast-help-reels
description: Author, record and publish an app's HELP REELS (short screen recordings, one task each, en + other locales) with the reelsfast CLI — derive the journey and the data-testids from the app's existing Playwright e2e tests, write the YAML flow + .video.yaml sidecar, validate, dry-run, record (`reelsfast record --push`), then write the app's help.json (`reelsfast help pull`). Use for "make a help video for X", "record a walkthrough of Y", "add Z to the help center", "the help video for X is stale", "turn this e2e test into a help reel", "re-record all reels", "push the reels", "rebuild help.json".
---

# reelsfast-help-reels

**Done means:** `reelsfast record <flow>.yaml --push` leaves a `recording.webm` per locale, which
walks a viewer through one task with highlight rings and narrator overlays. Each one is live on
reelsfa.st, and `reelsfast help pull` has written it into the app's `help.json`.

Do not use this for test coverage (that is the e2e suite), for one-off screenshots
(`reelsfast record --dry-run` plus a `screenshot:` step), or for marketing reels (reelsfa.st's
studio).

## Prerequisites (stop and say what is missing)

1. `reelsfast --version` works. Otherwise run `pipx install git+https://github.com/pamfilico/reelsfast-cli.git`, then
   `reelsfast install-browser` once.
2. `.reelsfastrc` is at the repo root (gitignored) and `reelsfast rc check` is green. If it is
   missing, the user generates it on reelsfa.st → the app → **Developer** (that also mints the key).
   Never write a key into a tracked file.
3. The app runs locally on the URL the flows use (`meta.base_url`), usually the isolated test stack.
   The magic-link mailbox is reachable (Mailpit/tahidromos via `MAILPIT_URL`) and the demo user
   exists with realistic data. If the repo has a seed script (`reelsfast/<app>/seed_demo.py`, `make reels-seed`), run it.
4. The flows live in the rc's `reels_dir`: `reelsfast/<app>/definitions/` (subflows in `definitions/subflows/`),
   and recordings go to `reelsfast/<app>/artifacts/` (gitignored).

## Step 1 — Frame the journey, starting from the tests

Write one sentence: *"From the library, add a song by name and land in its editor."* Then:

- **Look for an e2e test that already walks it.** Check `tests/frontend`, `e2e/` and `*.spec.ts`. That
  test already has the entry point, the clicks, the `data-testid`s and the success state. Translate it
  step by step: `page.get_by_test_id("x").click()` becomes `click: { testId: x, highlight: … }`,
  `fill` becomes `fill`, `expect(...).to_be_visible()` becomes `waitFor`. Leave out the asserts that only a test needs.
- Note the **entry point** (page + auth state), the **success state** (a testId), and the
  **off-camera setup** (login, seeding, toggles), which the viewer must never see.
- **Locales:** only when the user says *"in languages en, el"*. Otherwise use English only, with no `strings:` table.

## Step 2 — Every target needs a stable data-testid

- Locators are `testId` only. `text:` / `getByText` are forbidden by the validator because they break across locales.
- A testId ending in `-first` matches the first `[data-testid^="<prefix>-"]`. This is how dynamic rows work
  (`song-open-<id>` → `song-open-first`). A plain testId that matches more than one element fails as a strict-mode error.
- If one is missing, **edit the component and add it** in the same change. Put it on the outermost
  interactive element. For MUI TextField, put it on `inputProps`. For MUI Select, put it on the Select, with
  `…-option-<value>` on each MenuItem, and only on the copy that is visible at 1280px. For a file input, put it on the native `<input type=file>`.
  Adding testids does not change any test.
- If 4 or more testids need adding across many components, tell the user before you start.

## Step 3 — Setup vs record

Document 1 is the setup phase (not filmed): `runFlow: subflows/login.yaml`, then `saveState: pre_record`.
Document 2 starts with `record: true`: an optional `titleCard`, then the journey, ending on the success state
(plus a `screenshot:` for a thumbnail). If nothing needs to stay off camera, put `record: true` on document 1.

## Step 4 — Subflows

Only extract an atom that 2 or more flows share (login, opening a section) into `definitions/subflows/<atom>.yaml`
(`export: [var]`, `steps:`, `exportPageUrl: var`). Keep flow-specific work inline.

## Step 5 — The flow

`reelsfast/<app>/definitions/<slug>.yaml`:

```yaml
meta:
  slug: myapp_add_item          # = file name; = the help reel's topic
  app: myapp
  locales: [en, el]             # only if asked
  base_url: http://localhost:3001
  slow_mo_ms: 600
env:
  MAGIC_LINK_EMAIL: demo@example.test
strings:                        # multi-locale only; highlights read from here
  en: { video_title: How to add an item, body_markdown: "Add an **item** from the list.", highlight_add: Add }
  el: { video_title: Πώς να προσθέσεις στοιχείο, body_markdown: "Προσθέστε ένα **στοιχείο**.", highlight_add: Προσθήκη }
steps:
  - runFlow: subflows/login.yaml
  - saveState: pre_record
---
record: true
steps:
  - titleCard: { text: "${strings.${locale}.video_title}", hold_s: 2.5 }
  - goto: ${vars.dashboard_url}
  - click: { testId: items-add-button, highlight: "${strings.${locale}.highlight_add}" }
  - waitFor: item-editor
  - screenshot: 01-final
```

Shorthands: `click: id`, `hover: id`, `waitFor: id`, `waitForHidden: id`, `waitForUrl: ".*/x.*"`,
`titleCard: "Text"`, `fill: { testId, value }`, `uploadFile: { testId, path: fixtures/x.pdf }`
(the path is relative to `definitions/`), `sleep: { seconds: 0.5 }`, and `evaluate:` as a last resort only. Highlights are
1 to 3 words a viewer would say out loud.

## Step 5½ — Narration (`say:`)

Help reels are voiced, and nothing about that is agentic. Write one short line per moment, in the brand's voice and in
every locale (`strings.<loc>.say_*`). Spell the product name the way it should be **spoken** (`ShopIO`, not `Shop.io`).
- `- say: ${strings.${locale}.say_intro}` is a step of its own: the recording pauses for about 2.6 words/s plus a breath.
  Use it where the viewer should watch while the voice explains (intro, result).
- `say:` inside a click / fill / … step is spoken as that step starts.

The recorder writes the step timeline to run.json, and the `say:` lines become the reel's narration on reelsfa.st.

## Step 6 — The sidecar `<slug>.video.yaml`

```yaml
topic_slug: myapp_add_item     # stable: a re-push REPLACES the reel, never duplicates
title: How to add an item      # en default; strings.<locale>.video_title overrides per locale
locale: en
order_index: 30                # position in the help center (10, 20, 30…)
body_markdown: |
  Two sentences on what the video shows. **Bold** the key terms.
```

## Step 7 — Validate, dry-run, record

```bash
reelsfast validate reelsfast/<app>/definitions/<slug>.yaml          # exit 0
reelsfast record reelsfast/<app>/definitions/<slug>.yaml --dry-run  # every ${…} resolved, phases where intended
reelsfast record reelsfast/<app>/definitions/<slug>.yaml            # headed Chromium, both locales
```

A failure raises `ReelStepError` with the step, the testId and diagnostics (match count,
visibility, similar testIds on the page). Read the whole message before you re-run. After recording,
**watch the webm**: no wrong pages, no clicks too fast to follow (raise `slow_mo_ms`), and no stray dialogs.

## Step 8 — Publish and rebuild help.json

```bash
reelsfast record …/<slug>.yaml --push        # record + push in one go, or after the fact:
reelsfast help push --latest [--flow <slug>] # newest run per flow + locale, no re-recording
reelsfast help list                          # what reelsfa.st has
reelsfast help pull                          # write the rc's help_json: (atomic; refuses an empty feed)
```

Then voice and render it on reelsfa.st, from the CLI or from the app's Help reels page. That page shows the player,
the cover, the narration, the voice and the flow YAML:

```bash
reelsfast help voice <topic> --locale en --tier draft --wait   # check the words cheaply
reelsfast help voice <topic> --locale en --tier final --wait   # ElevenLabs
reelsfast help render <topic> --locale en --speed 1.25 --voice final --wait
reelsfast help pull
```

The flow YAML lives on reelsfa.st: `reelsfast flows push` after editing locally, and `reelsfast flows pull` before
recording when it was edited on reelsfa.st.

Commit the flow, the sidecar, the testid edits and the regenerated `help.json`. Never commit `artifacts/` or `.reelsfastrc`.

## Checklist (paste into the PR)

- [ ] `reelsfast validate` exits 0 and `--dry-run` resolves every variable
- [ ] Recorded every locale and watched each webm end to end
- [ ] The sidecar has `topic_slug`, `title`, `body_markdown`, `order_index`
- [ ] `reelsfast help push` was 2xx, and `help.json` was regenerated and committed
