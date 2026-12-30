---
this_file: docs/building.md
title: Build from source
nav_order: 4
---

# Build from source

Install [uv](https://docs.astral.sh/uv/) and use a Python distribution with Tk support.

```bash
uv sync --python 3.14 --extra dev
uv run python -m sunatra
uv run pytest
uv run ruff check .
node --test chrome_extension/tests/
```

Build artifacts into `dist/`.

```bash
./build.py            # wheel, sdist, standalone app and Chrome ZIP
./build.py --wheel    # Python wheel and sdist
./build.py --exe      # standalone desktop app and sunatra-cli
./build.py --chrome   # unpacked Chrome extension ZIP
```

On macOS or Linux, build and install the `sunatra` and `sunatra-cli` commands with the recommended Python version.

```bash
UV_PYTHON=3.14 ./install.py
```

To install an existing wheel on any supported platform, run `uv tool install --python 3.14 <wheel-path>`.

The standalone app is a `.app` on macOS and a one-file executable on Windows and Linux. `sunatra-cli` is a one-file executable everywhere. The source distribution includes the Chrome extension. Extract the ZIP to load the extension directly.

A tagged release builds the platform archives and the Chrome ZIP. Python distribution versions derive from Git tags via Hatch VCS.
