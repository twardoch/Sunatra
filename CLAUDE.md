---
this_file: CLAUDE.md
---

# Sunatra developer guide

The Chrome extension works with a signed-in Suno tab. The desktop application works with library JSON and local audio. Both ship from this repository.

## Where to work

- `chrome_extension/` is the unpacked Manifest V3 extension. The toolbar opens its library in Chrome’s native side panel. Library discovery, normalization and filtering live in this directory.
- `sunatra/app.py` is the GUI-script entry point and also backs `python -m sunatra`. `sunatra/revival.py` owns the Tk desktop workflow.
- `sunatra/catalogue.py` parses the JSON exchange. `sunatra/tagging.py` matches UUIDs and previews and applies Mutagen tag updates.
- `sunatra/suno_account.py` handles the optional existing external account-reader integration. Keep its calls read-only.

## Exchange formats

- Library JSON uses `schema: sunatra.library.v1` and a `clips` object keyed by lowercase UUID. Optional metadata includes title, artist, lyrics, creation date, tags, cover URL, duration, model and liked status. Keep credentials, browser diagnostics and stream URLs out of the export.
- Local index JSON uses `schema: sunatra.local.v1` and `clip_ids`, an array of lowercase UUIDs present in the selected local audio directory.
- A Suno song-page link takes users to Suno's own download flow. Refresh local presence by rescanning the local files after transfer.

## Checks and builds

```bash
uv sync --python 3.14 --extra dev
uv run pytest
uv run ruff check .
node --test chrome_extension/tests/
uv run python -m sunatra
./build.py
```

Test the two JSON handoffs using an unpacked Chrome extension and sanitized fixtures. Reopen tagged files and verify their metadata and audio. Track live signed-in checks separately from synthetic checks and use existing read-only access. See the [build guide](docs/building.md) for artifacts.
