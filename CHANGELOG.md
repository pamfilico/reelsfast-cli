# Changelog

## 0.6.1 — 2026-11-29
- `help render --voice auto` (the new default on reelsfa.st: final if voiced, else draft, else none).

## 0.6.0 — 2026-11-29
- `help render --sync voice|fixed`: voice-led timing — each stretch between narration lines plays as fast as its line
  needs, so actions land as they are said (the default when the reel has a voice).

## 0.5.0 — 2026-11-29
- `help render`: `--cover-style brand|plain`, `--cover-title`, `--cover-subtitle`, `--cover-eyebrow`, `--keep-title-card`
  (by default the flow's own recorded title card is skipped when the reel has a cover).

## 0.4.0 — 2026-11-29
- Recorder: `say:` (a step, or an attribute of any step) and a step **timeline** in run.json; `help push` sends it
  (narration on reelsfa.st comes from the `say:` lines).
- `help voice` (draft = OpenAI, final = ElevenLabs) and `help render` (cover + speed + voice → MP4), `--wait` follows the job.
- `flows push|pull|list`: the flow YAML is kept on reelsfa.st.
- tahidromos: watch the recipient's own mailbox and the server's `capture_address` (shared dev mail servers).

## 0.3.0 — 2026-11-29
- The `.reelsfastrc/` FOLDER form everywhere (SDK 0.3.0); `rc init` (with `--key-stdin`, credentials chmod 600) and `rc migrate`.
- `brand scan|show|pull|push`: brand candidates from the app's own design system (tokens JSON, CSS vars, MUI palette,
  next/font, Google Fonts, logo/mark/wordmark files, manifests), push with hash-tracked library uploads.
- `skills/reelsfast-brand-sync`.

## 0.2.1 — 2026-11-29
- Recorder: tahidromos mail server for magic-link login (`TAHIDROMOS_URL`, or `meta.email_tool: tahidromos`); Mailpit stays the default.

## 0.2.0 — 2026-11-29
- `help pull` writes to the rc's `help_json:` (else `<public_dir>/help.json`); SDK 0.2.0.
- Flows live in `reelsfast/<app>/` in an app repo (the recorder still recognises the old `reels/`).
- `rc check` accepts an app named by slug.

## 0.1.1 — 2026-11-29
- `reelsfast install-browser` (Playwright Chromium inside the CLI's venv).
- `skills/reelsfast-help-reels`: the agent skill for authoring, recording and publishing help reels.

## 0.1.0 — 2026-11-29
- First release. `reelsfast record` (the YAML flow recorder, vendored from pamfilico/reels with its
  adminfast upload removed), `validate`, `help push|pull|list|import-adminfast`, `rc show|check`.
  Reads `.reelsfastrc` through reelsfast-sdk-python 0.1.0.
