---
this_file: CLAUDE.md
---

# Sunatra developer guide

The Chrome extension works with a signed-in Suno tab. The desktop application works with library JSON and local audio. Both ship from this repository.

## Where to work

- `chrome_extension/` is the unpacked Manifest V3 extension. The toolbar opens its library in Chrome’s native side panel. Library discovery, normalization and filtering live in this directory.
- `chrome_extension/suno-tab.mjs` runs inside the Suno tab and returns a clip’s fresh media URL with its rights license. `transfer.mjs` licenses, fetches, decrypts, optionally MP3-encodes and saves each song; `naming.mjs` cleans names and disambiguates repeated titles.
- `chrome_extension/crypto.mjs`, `audio.mjs`, `mp3-worker.js` and `vendor/lame.min.js` are ported from `vendor/Suno-Song-Downloader` and stay MIT by the author's permission. Keep their notices in `chrome_extension/vendor/NOTICE.txt`.
- `sunatra/app.py` is the GUI-script entry point and also backs `python -m sunatra`. `sunatra/revival.py` owns the Tk desktop workflow.
- `sunatra/catalogue.py` parses the JSON exchange. `sunatra/tagging.py` matches UUIDs and previews and applies Mutagen tag updates.
- `sunatra/suno_account.py` handles the optional existing external account-reader integration. Keep its calls read-only.

## Exchange formats

- Library JSON uses `schema: sunatra.library.v1` and a `clips` object keyed by lowercase UUID. Optional metadata includes title, artist, lyrics, creation date, tags, cover URL, duration, model and liked status. Keep credentials, browser diagnostics and stream URLs out of the export.
- Local index JSON uses `schema: sunatra.local.v1` and `clip_ids`, an array of lowercase UUIDs present in the selected local audio directory.
- Panel downloads save through `chrome.downloads` into `Downloads/<folder>` and spend no Suno download credits. The Suno song-page menu handoff remains for the official flow. Refresh local presence by rescanning the local files after transfer.

## Checks and builds

```bash
uv sync --python 3.14 --extra dev
uv run pytest
uv run ruff check .
node --test chrome_extension/tests/
uv run --no-project --with playwright --with cryptography python tests/smoke_extension_panel.py
uv run python -m sunatra
./build.py
```

`tests/smoke_extension_panel.py` drives the loaded extension against a faked Suno (licensed clip, encrypted media) and checks the decrypted bytes and MP3 conversion. It needs Chrome for Testing and ffmpeg. Test the two JSON handoffs using an unpacked Chrome extension and sanitized fixtures. Reopen tagged files and verify their metadata and audio. Track live signed-in checks separately from synthetic checks and use existing read-only access. See the [build guide](docs/building.md) for artifacts.
