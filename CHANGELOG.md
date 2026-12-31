---
this_file: CHANGELOG.md
---

# Changelog

All notable changes to this project are documented here. This project adheres to
[Semantic Versioning](https://semver.org/) via git tags (`hatch-vcs`).

## [Unreleased]

## [4.1.1] - 2026-12-31

- A download batch now pauses when Suno rate-limits it, then retries the same song with a fresh license. If Suno still refuses after three pauses, the batch stops asking, and the remaining songs stay selected. `sunatra-cli download` waits in the same way, and the command line now reports each pause. The Chrome extension is version 2.3.1.

## [4.1.0] - 2026-12-31

- Rebuilt the desktop window. It opens on `Music/Suno`, scans it, loads the newest library export from that folder or Downloads, and shows what is on disk and missing. One suggested next step replaces the grid of nine buttons; the rest moved to menus. Untitled songs show their first sung line.
- Added `sunatra-cli scan-local [folder]`, which prints the same index JSON as the desktop app, plus `scan-suno`, `status`, `songs`, `tag`, `collect`, `browser`, `extension` and `credits`. The command line now uses Fire. `tag` and `collect` preview unless given `--apply`, and a mistyped flag is rejected before any work starts.
- Added `collect` to the app and the CLI. It moves new songs from `Downloads/Suno` into the library folder, one copy per song, without replacing files.
- The side panel can read a folder directly, offers All, Missing and Liked filters, and remembers what it downloaded, so finished songs no longer count as missing. A rate-limited scan pauses and resumes instead of starting over.
- `sunatra-cli download` finds the extension while its service worker sleeps.
- Installed wheels and the macOS app include the Chrome extension. Release archives include a standalone `sunatra-cli`. CI uses uv's Python, because the macOS runner's Homebrew Python has no Tk.
- Added `sunatra-cli download <song-ID>`, which drives the unpacked extension in Sunatra's signed-in Chrome for Testing profile through PlaywrightAuthor to save one song's player audio (original container or local MP3) without spending a download credit. It reuses the side panel's license, decrypt and save pipeline, including title and creation-time filenames, and searches all windows for a signed-in Suno Library tab.
- Name Chrome downloads with the UTC Suno creation time, title when available, and full clip UUID. Match that final UUID in the desktop scanner, including when a title contains another UUID or Chrome adds a copy number.

## [4.0.0] - 2026-11-29

The revival release: a Python desktop app, a Manifest V3 Chrome extension, and
credit-free batch downloads in place of the retired Firefox add-on.

### What changed

- The side panel batch-downloads the player's own streamed audio for one track, a selection or the whole filtered list, without spending Suno download credits. It licenses each song in the signed-in tab, fetches and decrypts the media, and saves it as the original container or as an MP3 320 kbps with a title tag. Per-song progress, failure reasons, a persistent folder and format, and `chrome.downloads` saving replaced the single-track menu handoff, which stays available as **Open in Suno**. Adapted from the Suno Song Downloader; see [chrome_extension/vendor/NOTICE.txt](chrome_extension/vendor/NOTICE.txt).
- Added a persistent PlaywrightAuthor Chrome for Testing profile from the desktop app, updated the side panel for Suno's current sign-in flow, and added a single-track download control.
- Replaced the desktop downloader with a Tk app that imports a Suno catalogue, matches local audio by clip UUID, and previews and applies lyrics and metadata changes.
- Replaced browser token transfer with a Chrome side panel for library export, local index comparison, and a handoff to Suno’s own download menu. Added an optional import through the existing read-only Suno account CLI.
- Retired the Firefox add-on, built-in player, prompt vault, and legacy background services. The revival uses existing audio files through folder scanning and leaves legacy data files on disk.
- Kept both desktop entry points. Added a reproducible Chrome extension ZIP to the release build and included the unpacked extension in the source distribution.

### Pre-revival development

#### Docs site, type hints & mypy-clean

- Added a **Just-the-Docs documentation site** under `docs/` (GitHub Pages): home,
  install (per-OS binary table), account setup (extension vs. manual cookie), browser
  extension setup, library-filter reference, build-from-source, and an FAQ (antivirus
  false positives, unsigned binaries, VLC). README now links to it.
- Typed the pure `song_passes_filters()` predicate (`core/downloader.py`) and fixed the
  one remaining **mypy** error (mixed logging-handler list in `app.py`); `mypy sunatra`
  is now clean across all 33 modules.
- Added `docs/assets/icon.png` — a single-line project mark.

#### Package restructure + uv tooling

- **Eliminated the root `main.py`.** All code now lives in a single importable
  `sunatra/` package (`core`, `services`, `ui` moved under it; `assets`/`resources`
  became package data). The app runs as `python -m sunatra` or the `sunatra` command;
  the entry point is `sunatra/app.py:main` via `sunatra/__main__.py`. All imports were
  rewritten to the `sunatra.*` namespace.
- `uv build` now produces a clean, publishable wheel + sdist (assets bundled, `sunatra`
  gui-script entry point). `hatch-vcs` writes `sunatra/_version.py`.
- **`build.py`** rewritten with a `uv run` shebang: `uvx hatch clean` → `uv build`
  (wheel/sdist) → PyInstaller standalone (`./build.py [--wheel|--exe]`).
- **`publish.py`** added: `uvx gitnextver` (bump+tag) → build wheel → `uv publish`.
- **`install.py`** added: build wheel → `uv tool install` (installs the `sunatra` command).
- GitHub Actions (`ci.yml`, `release.yml`) now use uv end-to-end (`setup-uv`, `uv sync`,
  `uv run`, `build.py`); release adds an optional `uv publish` job. Added `uv.lock`.
- Mutable files (`library_cache.json`, `tags.json`, `changelog.txt`) now resolve to the
  data dir when not frozen, so a pip/uv-installed package never writes into site-packages.
- Removed vestigial `version.json` (the updater uses the GitHub Releases API).

## [3.1.0] — Sunatra rebrand + cross-platform release pipeline

### Rebranded SunoSync → Sunatra

- Renamed the application, window title, classes (`SunoSyncApp` → `SunatraApp`),
  Discord Rich Presence, token server, crash dialog, log filenames, and both browser
  extensions (Chrome + Firefox, including manifest names and the Firefox gecko id).
- Centralized app identity in `core/app_meta.py` (`APP_NAME`, `APP_AUTHOR`, GitHub URLs,
  Windows AppUserModelID).
- **Data migration:** the per-user data directory moved to `Sunatra/twardoch`. A one-shot,
  idempotent, non-destructive migration imports config, manifest, prompt vault, and caches
  from the legacy `SunoSync/InternetThot` **and** `SunoSync/SunoSync` directories (the
  latter was a divergent location used only by the prompt vault — now unified).

### Packaging, versioning & CI/CD (cross-platform: Windows / macOS / Linux)

- Added `pyproject.toml` (Hatchling + `hatch-vcs`); the version is derived from semver git
  tags and written to a git-ignored `core/_version.py` at build time. `core/version.py`
  resolves it with safe fallbacks.
- Added `build.py`: a single cross-platform PyInstaller entry point that validates inputs,
  derives all paths from the repo (no more spec drift), and emits a one-file binary on
  Windows/Linux and a `.app` bundle on macOS. Removed the Windows-only `SunoSync.spec`.
- Added GitHub Actions: `ci.yml` (lint + syntax + tests on all three OSes, plus a
  rebrand-regression guard) and `release.yml` (tag-triggered builds + GitHub Release with
  per-OS artifacts). GitHub Releases are now the canonical binary source.
- Re-pointed the in-app updater (`services/updater.py`) at the GitHub Releases API with
  robust version parsing.

### Fixes

- **Bug:** `open_file` was called in `ui/library.py` but never imported (would raise
  `NameError` when opening a file/folder). Now imported.
- **Bug:** workspace/playlist fetch errors captured the `except ... as e` variable inside a
  deferred `self.after(...)` lambda; in Python 3 the variable is deleted at block end, so
  the error toast would raise `NameError`. Captured the message before deferring.
- **Liked filter (upstream #3):** extracted per-song filtering into a pure, unit-tested
  `song_passes_filters()` predicate (robust Liked detection across `is_liked`/reaction/vote)
  and removed the now-dead inline filter-flag block.
- **Race safety (upstream #6):** added a concurrency regression test confirming
  `reserve_unique_path()` (already used by the downloader) prevents same-name overwrites.
- Hardened `sanitize_filename()`: NFC Unicode normalization, Windows reserved-name handling,
  never-empty output (upstream #7 §5.2).
- Replaced deprecated `datetime.utcnow()` usage in the manifest.
- Guarded Windows-only `ctypes.windll` calls behind `sys.platform == "win32"`.
- **Security (upstream #7 §4.3):** Sentry now initializes with `send_default_pii=False`
  and a unit-tested `before_send` scrubber (`services/telemetry.py`) that redacts
  token/cookie/secret values from crash reports (defensive — telemetry is off by default).

### Added

- Embed the original Suno creation date as ID3 `TIT3` + a `SUNO_CREATED_AT` tag
  (upstream #2).
- Test suite (`tests/`, 41 tests) covering filters, filename safety, UUID round-trip,
  manifest CRUD/migration/quarantine, data-dir migration, and version parsing.
- Tooling config: `ruff` (lint) and `mypy` (typing) in `pyproject.toml`.

See `TODO.md` for the remaining roadmap (secure token storage, sidecar config, smart
auto-sync, theming, and more).
