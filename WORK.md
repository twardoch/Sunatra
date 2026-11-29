---
this_file: WORK.md
---

# Sunatra revival work log

## Issue 201 integration

The previous app bundled a direct downloader, a two-stage download/library manifest, playback, a prompt vault, browser token handoff, telemetry, Discord Rich Presence, global media keys and release update checks. The Firefox and Chrome add-ons shared the token handoff. Historical source and tests remain in Git.

The revival feeds a UUID-keyed catalogue from Chrome into a Tk desktop app. A separate local index lets Chrome distinguish local files from missing songs. The desktop app identifies existing audio through tags or filenames. Legacy config, cache, manifests, and vault data are left on disk and do not drive the revival workflow.

Processing stays within the issue 202 download constraints. The browser hands off to Suno's song page. Users complete and confirm the download on Suno, and the next local scan determines whether the file is present.

The optional desktop account import uses the pre-existing `mcx-suno-mcpo library-list` read command in noninteractive mode. It supplies the same catalogue schema as the Chrome export. The Chrome export remains available without this CLI. The desktop credit check uses the adapter’s read-only account request and displays `download_credits_remaining`. Suno’s song page handles download confirmation.

## Verification

- The pre-retirement Python baseline passed. After cutover, 48 Python and four Chrome fixture tests passed. Ruff, mypy and compilation checks passed.
- On macOS arm64 with CPython 3.14.10, the source checkout and separate installed wheel and source distribution each opened the Tk window. The installed artifacts opened through both `python -m sunatra` and the `sunatra` command.
- The PyInstaller macOS app opened its desktop window. Consecutive Chrome ZIP builds matched byte-for-byte. The ZIP contains the side-panel manifest and its referenced page, and the source distribution includes the unpacked extension.
- A local uv-managed CPython 3.12.12 failed to resolve Tcl’s `init.tcl`. CI and the build guide use Python 3.14, which passed the launch and packaging checks.
- Hosted CI, tagged release delivery and signed-in account verification are tracked in [TODO.md](TODO.md).
