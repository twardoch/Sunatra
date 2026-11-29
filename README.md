---
this_file: README.md
---

# Sunatra

Sunatra pairs a Chrome extension that exports your Suno library with a desktop app that matches and tags audio you already have. It is an unofficial tool for [Suno](https://suno.com).

## Set up

- From a revival release, extract the desktop archive for your OS and the separate `Sunatra-chrome.zip`. Open the desktop app. To run from a source checkout instead, install [uv](https://docs.astral.sh/uv/) and run `uv run --python 3.14 python -m sunatra` from the checkout.
- In Chrome 116 or later, go to `chrome://extensions/`, turn on **Developer mode**, and choose **Load unpacked**. Select the extracted `chrome_extension` folder, or that folder in the source checkout.
- Sign in at `suno.com` as usual. Open Sunatra from the Chrome toolbar to show its side panel while the Suno tab is available.

## Export, match, and tag

1. Scan your library in the extension. When the scan completes, save the library JSON. It contains clip IDs and available metadata, including lyrics.
2. In the desktop app, import the JSON and select the folder containing your audio. Sunatra matches files by the UUID in a supported tag or filename. Files with ambiguous identities stay out of tagging. If Suno saved a title-only filename, verify which clip it is, copy the ID from the desktop catalogue, append the ID to the filename before its extension, and rescan.
3. Preview the tag changes and apply them when ready. Supported formats are MP3, WAV, M4A/MP4 and FLAC. The original audio and unrelated tags are preserved during successful updates.
4. Export the desktop app's local index and import it into the extension. Use the missing filter to find songs absent from that scan of your files.
5. From the Chrome side panel, open a missing song on Suno. Use the song’s **Download** menu and review and confirm any credit charge in Suno’s own dialog. Save completed files into your audio folder, rescan it in Sunatra, and refresh the extension's local index. [Suno download help](https://help.suno.com/en/articles/2409921)

The full library JSON may include private song titles and lyrics. Share it only with people you intend to give that information to. The local index contains clip IDs.

The desktop **Import via account adapter** action is optional. It reads the library through an existing, authorized `mcx-suno-mcpo` installation on your PATH. The **Check download credits** action uses that same installation to read the account’s remaining download credits, which Suno tracks separately from generation credits. Use the Chrome export if the external reader is unavailable.

## Upgrading from Sunatra 3.1

The revival retires the Firefox add-on, browser-to-desktop token transfer, direct bulk downloader, built-in player, prompt vault and legacy background integrations. Keep any old configuration or prompt files you need for reference. To bring forward existing downloads, select their folder and run the matching workflow. A legacy `SUNO_UUID` tag or an ID in the filename can identify the file.

## Development

```bash
uv sync --python 3.14 --extra dev
uv run pytest
uv run ruff check .
node --test chrome_extension/tests/
uv run python -m sunatra
./build.py
```

See [build instructions](docs/building.md) for individual artifacts and [the developer guide](CLAUDE.md) for the file exchange and source layout.

## License

MIT. Sunatra was originally based on SunoSync by @InternetThot. [License](LICENSE)
