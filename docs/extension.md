---
this_file: docs/extension.md
title: Chrome extension
nav_order: 3
---

# Chrome extension

1. In Chrome, open `chrome://extensions/`, turn on **Developer mode**, and choose **Load unpacked**. Select the `chrome_extension` folder from the source checkout or from the extracted Chrome ZIP.
2. Sign in to `suno.com` as usual. Open Sunatra from Chrome's toolbar and start a library scan in its side panel.
3. Save the library JSON once the scan completes. It can contain private song titles and lyrics.
4. Import the JSON into the Sunatra desktop app and scan your audio folder. Export a local index from the app and load it in the extension.
5. Filter for songs absent from the local index. To download one, open it on Suno from the side panel. Use the song's **Download** menu and review and confirm any credit charge in Suno's own dialog.
6. When a download completes, put the file in your audio folder, rescan in the desktop app, and load the refreshed index in Chrome.

If you have an authorized `mcx-suno-mcpo` installation on your PATH, use **Check download credits** in the desktop app to read the remaining download credits. Suno tracks generation credits separately.

[Suno download help](https://help.suno.com/en/articles/2409921)
