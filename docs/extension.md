---
this_file: docs/extension.md
title: Chrome extension
nav_order: 3
---

# Chrome extension

From the source checkout, `uv run --python 3.14 --extra browser python -m sunatra.browser` opens the Suno Library in Sunatra's persistent Chrome for Testing profile. Use that same window for all steps below.

1. In Chrome, open `chrome://extensions/`, turn on **Developer mode**, and choose **Load unpacked**. Select the `chrome_extension` folder from the source checkout or from the extracted Chrome ZIP.
1. Sign in to `suno.com` as usual. Open Sunatra from Chrome's toolbar and start a library scan in its side panel.
1. Save the library JSON once the scan completes. It can contain private song titles and lyrics.
1. Tell the panel what you have. **Read my folder** takes song IDs from filenames. **Load index** takes `sunatra-local.json` from the desktop app or `sunatra-cli scan-local`, which also read tags.
1. Choose **Missing**. Tick one track, several, or **Select all**, then press **Download**. Songs save into `Downloads/Suno` unless you change the folder. Choose **Original** for the untouched file, or **MP3 320 kbps** to convert.
1. Open the desktop app and choose **Move here**, or run `sunatra-cli collect --apply`, to bring the downloads into your library folder.

Downloaded songs stop counting as missing straight away. If you delete one, press **Forget** and load your index again. If Suno rate-limits a scan or a download, the panel pauses and continues from the same page or song.

## What the download does

Sunatra licenses the song and fetches its encrypted media through your signed-in Suno tab, decrypts it in the extension, and saves it. This is the player's own streamed file, so it does not spend Suno's download credits and needs no confirmation dialog. Songs download one at a time; a failure names its reason and the rest carry on. If Suno still refuses after three pauses, the batch stops there and the remaining songs stay ticked. Saved songs are unticked, and whatever stays ticked is what did not make it.

**Original** saves the decrypted file with the extension its own first bytes call for. **MP3** decodes that audio and encodes it with the bundled LAME encoder, writing the title into the file. An existing file is never overwritten; Chrome adds a number.

**Open in Suno ↗** still opens the track and prepares Suno's own Download menu when you want the official flow. That one asks for a format and spends a download credit.

Downloads need an open Suno Library tab. A batch stops seeing the tab if it is closed mid-run; songs still pending then fail individually.

If you have an authorized `mcx-suno-mcpo` installation on your PATH, use **Suno › Check Download Credits** in the desktop app or `sunatra-cli credits` to read the remaining download credits. Suno tracks generation credits separately.

[Suno download help](https://help.suno.com/en/articles/2409921)
