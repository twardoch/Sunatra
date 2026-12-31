---
this_file: WORK.md
---

# Sunatra revival work log

## 4.1.1: rate-limited downloads

- The smoke test loads the extension in Chrome for Testing against a faked Suno that refuses the first song request and the first license request. The panel asked for pauses of 30 and 60 seconds, which the test fast-forwards, then saved the song. An earlier run waited the full 90 seconds.
- An independent review found three command-line defects, all fixed before release. No download has run against live Suno since the change.

## 4.1.0: app, command line and panel

- `sunatra-cli scan-local` output matched the desktop app's index byte for byte on a library of 2,085 files, from the checkout, an installed wheel and a frozen macOS build. The extension's own parser accepted it.
- `sunatra-cli scan-suno` read a complete signed-in library of 2,403 songs, read-only, in 59 seconds. An earlier attempt was rate-limited, which led to the pause-and-resume logic. That logic is covered by unit tests, not by a live rate limit.
- The desktop workflow (create folder, scan, collect, save index, tag, rerun) ran on disposable copies of real files. `collect` and `tag` have not been applied to the real library.
- An independent review reported ten defects. Nine were resolved, eight in code and one by documenting **Forget**. 4.1.1 resolved the tenth, the rate-limited download batch.

## Issue 201 integration

The previous app bundled a direct downloader, a two-stage download/library manifest, playback, a prompt vault, browser token handoff, telemetry, Discord Rich Presence, global media keys and release update checks. The Firefox and Chrome add-ons shared the token handoff. Historical source and tests remain in Git.

The revival feeds a UUID-keyed catalogue from Chrome into a Tk desktop app. A separate local index lets Chrome distinguish local files from missing songs. The desktop app identifies existing audio through tags or filenames. Legacy config, cache, manifests, and vault data are left on disk and do not drive the revival workflow.

Processing stays within the issue 202 download constraints. The browser hands off to Suno's song page. Users complete and confirm the download on Suno, and the next local scan determines whether the file is present.

## Issue 203 direct download

The panel no longer only hands off. It carries the Suno Song Downloader's per-track pipeline into Sunatra: a rights license requested inside the signed-in tab, an HTTPS fetch of the encrypted media, AES-128-CTR decryption with Web Crypto, optional LAME MP3 encoding in a worker, and a `chrome.downloads` save. That is the stream the web player already plays, so a batch spends no download credits.

Ported from `vendor/Suno-Song-Downloader` as `crypto.mjs`, `audio.mjs`, `mp3-worker.js` and `vendor/lame.min.js`; that code is MIT here by the author's permission, with the notice in `chrome_extension/vendor/NOTICE.txt`. `suno-tab.mjs` resolves a fresh media URL from `/api/clip/{id}` and requests the license; `transfer.mjs` owns the pipeline and the sequential batch; `naming.mjs` owns file names. The official menu handoff survives as **Open in Suno**.

The optional desktop account import uses the pre-existing `mcx-suno-mcpo library-list` read command in noninteractive mode. It supplies the same catalogue schema as the Chrome export. The Chrome export remains available without this CLI. The desktop credit check uses the adapter’s read-only account request and displays `download_credits_remaining`. Direct panel downloads do not depend on that balance; Suno’s song page still handles the official, credit-spending confirmation when asked for it.

## Verification

- Filename migration: verified a complete catalogue against a recursive desktop rescan and reopened the regenerated local index. The loaded unpacked Chrome extension saved a fixture under its expected UTC timestamp, title and UUID. Python reopened the saved fixture and matched its ID, and its audio bytes matched the original.
- Issue 203: the Node suite passed with 27 tests, including license unwrapping against real AES-GCM fixtures, AES-CTR round trip, container sniffing, name cleaning, batch continuation after failure, and media response rejection. `tests/smoke_extension_panel.py` then ran the loaded extension in Chrome for Testing against a faked Suno: the saved file matched the decrypted plaintext byte for byte, and the MP3 run produced a tagged MP3 with no console errors. The Chrome ZIP was rebuilt and contains the vendored encoder. A live signed-in batch was not run in this session.
- The pre-retirement Python baseline passed. After cutover, 48 Python and four Chrome fixture tests passed. Ruff, mypy and compilation checks passed.
- On macOS arm64 with CPython 3.14.10, the source checkout and separate installed wheel and source distribution each opened the Tk window. The installed artifacts opened through both `python -m sunatra` and the `sunatra` command.
- The PyInstaller macOS app opened its desktop window. Consecutive Chrome ZIP builds matched byte-for-byte. The ZIP contains the side-panel manifest and its referenced page, and the source distribution includes the unpacked extension.
- A local uv-managed CPython 3.12.12 failed to resolve Tcl’s `init.tcl`. CI and the build guide use Python 3.14, which passed the launch and packaging checks.
- Hosted CI, tagged release delivery and signed-in account verification are tracked in [TODO.md](TODO.md).
