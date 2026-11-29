---
this_file: docs/extension.md
title: Chrome extension
nav_order: 3
---

# Chrome extension

From the source checkout, `uv run --python 3.14 --extra browser python -m sunatra.browser` opens the Suno Library in Sunatra's persistent Chrome for Testing profile. Use that same window for all steps below.

1. In Chrome, open `chrome://extensions/`, turn on **Developer mode**, and choose **Load unpacked**. Select the `chrome_extension` folder from the source checkout or from the extracted Chrome ZIP.
2. Sign in to `suno.com` as usual. Open Sunatra from Chrome's toolbar and start a library scan in its side panel.
3. Save the library JSON once the scan completes. It can contain private song titles and lyrics.
4. Import the JSON into the Sunatra desktop app and scan your audio folder. Export a local index from the app and load it in the extension.
5. Filter for songs absent from the local index. Tick one track, several, or **All**, then press **Download**. Songs save into `Downloads/Suno` unless you change the folder. Choose **Original** for the untouched file, or **MP3 320 kbps** to convert.
6. Put the downloaded files in your audio folder, rescan it in Sunatra, and load the refreshed index in Chrome.

## What the download does

Sunatra licenses the song and fetches its encrypted media through your signed-in Suno tab, decrypts it in the extension, and saves it. This is the player's own streamed file, so it does not spend Suno's download credits and needs no confirmation dialog. Songs download one at a time; a failure names its reason and the rest carry on. Saved songs are unticked, and whatever stays ticked is what did not make it.

**Original** saves the decrypted file with the extension its own first bytes call for. **MP3** decodes that audio and encodes it with the bundled LAME encoder, writing the title into the file. An existing file is never overwritten; Chrome adds a number.

**Open in Suno ↗** still opens the track and prepares Suno's own Download menu when you want the official flow. That one asks for a format and spends a download credit.

Downloads need the Suno Library tab in the same window. A batch stops seeing the tab if it is closed mid-run; songs still pending then fail individually.

If you have an authorized `mcx-suno-mcpo` installation on your PATH, use **Check download credits** in the desktop app to read the remaining download credits. Suno tracks generation credits separately.

[Suno download help](https://help.suno.com/en/articles/2409921)
