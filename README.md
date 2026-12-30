---
this_file: README.md
---

# Sunatra

You have two thousand songs on Suno. Which of them are on your disk? Sunatra answers that, and fixes the difference. It is a Chrome extension, a desktop app and a command-line tool that share the same two JSON files. It is unofficial and not affiliated with [Suno](https://suno.com).

## Set up

1. Download the archive for your system and `Sunatra-chrome.zip` from a release. To run from source instead, install [uv](https://docs.astral.sh/uv/) and run `uv run --python 3.14 python -m sunatra`.
1. In Chrome 116 or later, open `chrome://extensions/`, turn on **Developer mode**, choose **Load unpacked** and pick the `chrome_extension` folder.
1. Sign in to Suno and click Sunatra in the toolbar.

## Use it

Sunatra keeps your songs in **`Music/Suno`**. Choose another folder in the app if you like; the command line follows.

1. **Scan** your library in the side panel, then **Export JSON**. Leave the file in Downloads, where the app finds the newest one by itself.
1. **Open the app.** It scans your folder on launch and shows what is on disk and what is missing.
1. **Tell Chrome what you have.** Press **Save index for Chrome** in the app and **Load index** in the panel. Or skip the app and use **Read my folder** in the panel, which goes by filenames.
1. **Download** from the panel's **Missing** list. Songs land in `Downloads/Suno` and spend no Suno download credits. A song you have downloaded stops counting as missing.
1. **Move them home.** The app notices new songs in `Downloads/Suno` and offers to move them. It skips songs you already have and never replaces a file.
1. **Tag files** writes titles, lyrics and other details into MP3, WAV, M4A/MP4 and FLAC. You see the changes first. Audio and unrelated tags stay as they were.

Songs are matched by Suno clip ID, from a tag or the filename, never by title. Downloads are named `YYMMDDHHMMSS - Title [clip-UUID].ext`, in UTC.

## Command line

```bash
sunatra-cli scan-local                             # index JSON for the extension, from Music/Suno
sunatra-cli scan-local ~/Songs --output sunatra-local.json
sunatra-cli status                                 # on Suno, on disk, missing, waiting in Downloads
sunatra-cli songs --show missing --search piano    # all, on-disk, missing, liked, duplicates
sunatra-cli collect                                # preview the move from Downloads/Suno
sunatra-cli collect --apply
sunatra-cli tag                                    # preview tag changes
sunatra-cli tag --apply
sunatra-cli scan-suno --output sunatra-library.json
sunatra-cli download <song-ID>
```

`scan-local` writes exactly what the app's **Save index for Chrome** writes. JSON goes to standard output and messages to standard error, so the commands pipe cleanly. `tag` and `collect` change nothing without `--apply`. Run `sunatra-cli COMMAND --help` for the options.

`scan-suno` and `download` drive the extension in Sunatra's own Chrome for Testing profile. They need Python 3.12 or later and the browser extra:

```bash
uv sync --python 3.14 --extra browser
uv run sunatra-cli browser      # sign in once
```

If PlaywrightAuthor cannot find Chrome for Testing, run `npx --yes @puppeteer/browsers install chrome@stable --path "$HOME/.cache/puppeteer"`.

`sunatra-cli credits` and `scan-suno --account` read your account through an existing, authorized `mcx-suno-mcpo` on your PATH. The app has the same two actions in its **Suno** menu.

The library JSON may contain private titles and lyrics. The local index contains clip IDs only.

## Upgrading from Sunatra 3.1

The revival retires the Firefox add-on, browser-to-desktop token transfer, direct bulk downloader, built-in player, prompt vault and legacy background integrations. Keep any old configuration or prompt files you need for reference. To bring forward existing downloads, choose their folder in the app. A legacy `SUNO_UUID` tag or an ID in the filename can identify the file.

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
