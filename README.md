---
this_file: README.md
---

# Sunatra

Sunatra pairs a Chrome extension that exports your Suno library with a desktop app that matches and tags audio you already have. It is an unofficial tool for [Suno](https://suno.com).

## Set up

- From a revival release, extract the desktop archive for your OS and the separate `Sunatra-chrome.zip`. Open the desktop app. To run from a source checkout instead, install [uv](https://docs.astral.sh/uv/) and run `uv run --python 3.14 python -m sunatra` from the checkout.
- In Chrome 116 or later, go to `chrome://extensions/`, turn on **Developer mode**, and choose **Load unpacked**. Select the extracted `chrome_extension` folder, or that folder in the source checkout.
- From the source checkout, run `uv run --python 3.14 --extra browser python -m sunatra.browser` to open the Suno Library in Sunatra's persistent Chrome for Testing profile. The desktop's browser action uses the same profile when the browser extra is installed.
- Sign in to Suno yourself, then click Sunatra in that Chrome window's toolbar to open the side panel. If Chrome does not show the icon, load the extension in that profile using the previous step.

If PlaywrightAuthor cannot find Chrome for Testing, install it into a cache it searches with `npx --yes @puppeteer/browsers install chrome@stable --path "$HOME/.cache/puppeteer"` and run the browser command again.

The standalone desktop app supports JSON import and local tagging. Use a source or wheel installation with the browser extra for **Open Suno browser**.

## Export, match, and tag

1. Scan your library in the extension. When the scan completes, save the library JSON. It contains clip IDs and available metadata, including lyrics.
1. In the desktop app, import the JSON and select the folder containing your audio. Sunatra matches files by the UUID in a supported tag or filename. Files with ambiguous identities stay out of tagging. If Suno saved a title-only filename, verify which clip it is, copy the ID from the desktop catalogue, append the ID to the filename before its extension, and rescan.
1. Preview the tag changes and apply them when ready. Supported formats are MP3, WAV, M4A/MP4 and FLAC. The original audio and unrelated tags are preserved during successful updates.
1. Export the desktop app's local index and import it into the extension. Use the missing filter to find songs absent from that scan of your files.
1. Select tracks in the side panel — one, several, or **All** — and press **Download**. Songs save into `Downloads/Suno` unless you change it; choose **Original** for the untouched file or **MP3 320 kbps**. This licenses the player's stream, so it spends no download credits. **Open in Suno** still offers Suno's own Download menu when you prefer it. Move the saved files into your audio folder, rescan it in Sunatra, and refresh the extension's local index. [Suno download help](https://help.suno.com/en/articles/2409921)

The full library JSON may include private song titles and lyrics. Share it only with people you intend to give that information to. The local index contains clip IDs.

Sunatra builds download filenames as `YYMMDDHHMMSS - Title [clip-UUID].ext`, using the track’s UTC creation time. The title is omitted when empty, and `000000000000` marks an unknown creation time. The desktop app reads the full clip ID from the filename, including when Chrome adds a copy number.

The desktop **Import via account adapter** action is optional. It reads the library through an existing, authorized `mcx-suno-mcpo` installation on your PATH. The **Check download credits** action uses that same installation to read the account’s remaining download credits, which Suno tracks separately from generation credits. Use the Chrome export if the external reader is unavailable.

## Upgrading from Sunatra 3.1

The revival retires the Firefox add-on, browser-to-desktop token transfer, direct bulk downloader, built-in player, prompt vault and legacy background integrations. Keep any old configuration or prompt files you need for reference. To bring forward existing downloads, select their folder and run the matching workflow. A legacy `SUNO_UUID` tag or an ID in the filename can identify the file.

## Development

```bash
uv sync --python 3.14 --extra dev
uv run pytest
uv run ruff check .
node --test chrome_extension/tests/
uv run --no-project --with playwright --with cryptography python tests/smoke_extension_panel.py
uv run python -m sunatra
./build.py
```

See [build instructions](docs/building.md) for individual artifacts and [the developer guide](CLAUDE.md) for the file exchange and source layout.

## License

MIT, like the rest of Sunatra. The Chrome extension carries code from the Milestone Suno Song Downloader by DrSaeedHub, reused with the author's permission; see [the notice](chrome_extension/vendor/NOTICE.txt). Sunatra was originally based on SunoSync by @InternetThot. [License](LICENSE)
