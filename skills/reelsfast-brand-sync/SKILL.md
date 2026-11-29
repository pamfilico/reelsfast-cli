---
name: reelsfast-brand-sync
description: Extract an app's real brand (logo / mark / wordmark files, colours, font, radius) and product knowledge from the app's OWN design system in its repo, keep it in the repo's .reelsfastrc folder (apps/<app>/brand.json, knowledge.md, assets/), and push it to the app on reelsfa.st with the reelsfast CLI (`reelsfast brand scan|push|pull|show`). Multi-app aware — each app in the rc names its own design_system paths (a monorepo whose apps do not share a design system). Also sets up the .reelsfastrc folder (config.yaml committed, credentials gitignored) or migrates the single-file rc into it. Use for "sync <app>'s branding to reelsfast", "push the logos / brand to reelsfa.st", "set up <app> on reelsfast from its repo", "the design system changed — update reelsfast", "add the .reelsfastrc folder", "migrate .reelsfastrc to the folder format".
argument-hint: "[app name in the rc — required when the rc has several apps]"
---

# reelsfast-brand-sync

reelsfa.st draws every reel of an app with that app's **brand** (name, domain, colours, font, logo, radius)
and writes it with the app's **knowledge** (markdown that goes into every reel agent run). This skill fills
both from the app's own design system. It never guesses, and it never pastes. The result stays in the repo,
so the next sync is a diff.

**Done means:** `reelsfast --app <app> brand push` reports `brand already up to date`. The repo also has
`.reelsfastrc/apps/<app>/{brand.json,knowledge.md,assets/,.synced.json}` committed, with `credentials` never committed.

## 0. The rc: the folder form

```
.reelsfastrc/
  config.yaml      committed: api_url + apps.<name>: app_id, locales, reels_dir, help_json, design_system, domain
  credentials      GITIGNORED, chmod 600: api_key: … (default) and/or apps: {<name>: {api_key: …}}
  apps/<name>/     brand.json, knowledge.md, assets/, .synced.json (committed); scan.json (ignored)
```

- **No rc:** the user generates a key on reelsfa.st → the app → **Developer** (a key can never mint a key, so an
  agent cannot do this step). Then:
  `echo "$KEY" | reelsfast rc init --app <name> --app-id <uuid|slug> --locales en,el --design-system <path> … --key-stdin`.
  If the app does not exist on reelsfa.st yet, the SDK can create it (`ReelsfastClient.apps.create`).
- **Single-file rc** (`.reelsfastrc` file, or an old `.reelsfast/` brand folder): `reelsfast rc migrate`.
  The keys move to `credentials` and the brand files move to `apps/<name>/`.
- **Repo `.gitignore`**: the file form is secret but the folder is committed. Use these lines:
  ```
  .reelsfastrc
  !.reelsfastrc/
  .reelsfastrc/credentials
  .reelsfastrc/apps/*/scan.json
  ```
  Check with `git check-ignore -v .reelsfastrc/credentials` (ignored) and `.reelsfastrc/config.yaml` (not ignored).
- `reelsfast rc check` must be green before anything else.

## 1. Point each app at ITS design system

`design_system:` in `config.yaml` is the only thing `brand scan` reads, so in a monorepo every app names its own.
For example, a monorepo with two products on different design systems: app-a → `frontends/packages/ui-a/design-system`, app-b → `frontends/app-b/src/theme`.
Shared paths are fine when the apps really share one. Good paths:
the design-system folder (`design-system/` with `tokens.json` + `README.md` + `assets/`), the theme file
(`theme.tsx`, `tokens.ts`, Tailwind config), and `public/` (manifest, logos, favicons). Never the whole repo:
vendored libraries ship their own icons.

## 2. Scan, then READ

```bash
reelsfast --app <app> brand scan        # → .reelsfastrc/apps/<app>/scan.json (+ a summary)
```

The scan collects **candidates** only:
- **logos:** logo / mark / wordmark / favicon / apple-touch files, SVG first;
- **colours:** design tokens first (`{name, value, usage}` JSON), then CSS variables, the MUI palette, and the most repeated values;
- **fonts:** token families, `next/font/google`, Google Fonts URLs, `fontFamily`;
- **radius**, **manifests**;
- **docs:** design-system READMEs;
- **hints:** the token file's own `meta.paths`, e.g. the root layout that loads the fonts.

Then **read** the design-system README and the theme. The README decides, not the counts.

## 3. Decide the brand: `apps/<app>/brand.json`

| field | take |
|---|---|
| `name` | exactly as the brand writes it, casing and punctuation included (`Shop.io`, not `Shopio`) |
| `domain` | the public domain |
| `colors.primary` | **the** accent, the one loud colour (CTAs, "live") |
| `colors.secondary` | the supporting accent (links, info) |
| `colors.success/error/warning` | the status tokens (error ≠ primary when the brand has a deeper variant) |
| `colors.ink` / `paper` / `night` | text / light surface / the dark (night, performance) surface |
| `font` | `{family, url}`: a family that covers **every locale the reels use**. Greek reels need a Greek-capable face, so prefer the UI font over a Latin-only display face. `url` only as `https://fonts.googleapis.com/…` |
| `radius` | the **card** radius in px (0–40) |
| `logo` | `{"file": "assets/<mark>.svg"}`: the compact mark, which must read on light AND dark scenes. If it is a single dark or light colour, compose it on a tile of one of the brand's own surfaces, never redraw it. An SVG is sent inline; a PNG is uploaded and referenced by URL |
| `description` | one sentence for the app card, in the brand's voice |
| `assets` | `[{file, key, name}]`: the wordmark (light and night), signature glyphs, patterns. They go to the reelsfa.st library as `<app>-<key>` |

Copy the chosen files into `apps/<app>/assets/`. Copy them; don't link them, because the brand must survive a design-system move.

## 4. Write `apps/<app>/knowledge.md` (≤ 20k chars)

Write it from the repo's own copy (README, landing page, messages), never invented. Cover:
- the product in one paragraph;
- who it's for;
- **the pains** (BEFORE scenes) and **the fixes** (AFTER scenes);
- words and voice: name casing, banned words, number style, emoji policy, good lines;
- the look, in 4–5 lines;
- sample data the app already uses (names, items, prices).

Start with the sources you used.

## 5. Push and check

```bash
reelsfast --app <app> brand push --dry-run   # the diff against reelsfa.st + which files would upload
reelsfast --app <app> brand push             # PUT the app + library uploads (only files whose hash changed)
reelsfast --app <app> brand push             # must say: brand already up to date
reelsfast --app <app> brand show             # live vs repo
```

Open the app on reelsfa.st (Brand tab, a reel preview) and **look**: is the mark legible on dark and light, is
the primary readable, did the font load, does Greek render? Then commit `.reelsfastrc/` (never `credentials`)
and the `.gitignore` lines. Push only if the user asks.

`reelsfast --app <app> brand pull [--force]` goes the other way: it writes brand.json, knowledge.md and
assets/logo.svg from what is live, which is useful when someone edited the brand in the reelsfa.st UI.
