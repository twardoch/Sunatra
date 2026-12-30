---
this_file: DEPENDENCIES.md
---

# Dependencies

| Dependency                              | Use                                                              |
| --------------------------------------- | ---------------------------------------------------------------- |
| Python 3.10+ with Tcl/Tk                | Desktop app and its native toolkit                               |
| Mutagen                                 | Read and write tags in MP3, WAV, M4A/MP4 and FLAC files          |
| Python Fire                             | The `sunatra-cli` command line                                   |
| platformdirs                            | Locate the Music, Downloads and settings folders on every system |
| sv-ttk, darkdetect                      | Desktop theme that follows the system's light or dark mode       |
| Google Chrome with Manifest V3          | Library export and local index comparison                        |
| `mcx-suno-mcpo` (optional)              | Existing authorized, read-only external library import           |
| lamejs (bundled, LGPL)                  | MP3 encoding in the extension worker                             |
| Playwright and Chromium (tests only)    | Offline extension smoke test                                     |
| ffmpeg (tests only)                     | Synthetic audio for the smoke test                               |
| uv                                      | Resolve the lockfile, run the app and build the Python artifacts |
| pytest, pytest-cov, Ruff, mypy, Node.js | Test, lint and type check                                        |
| Hatchling and Hatch VCS                 | Build and derive Python distribution versions from Git tags      |
| PyInstaller                             | Standalone desktop builds                                        |
| Hatch and gitnextver                    | Clean build artifacts and manage release tagging                 |
