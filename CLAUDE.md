# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working in this repository.

## Commands

Run from the repository root.

```sh
# Create the development environment (runtime + build/test tools)
python3 -m venv .venv
.venv/bin/pip install --require-hashes -r requirements.lock

# Run the shared Textual core directly
.venv/bin/python main.py

# On Linux, run the GTK/VTE desktop host (requires system GTK/VTE introspection packages)
/usr/bin/python3 linux/host.py

# Run all tests, one test module, or one test
.venv/bin/python -m pytest
.venv/bin/python -m pytest tests/test_pulls.py
.venv/bin/python -m pytest tests/test_pulls.py::test_name

# Build the amd64 Linux Debian package (Linux only)
scripts/build_linux_deb.sh

# Build the native macOS app (macOS only)
scripts/build_app.sh
```

Linux desktop-host development requires `python3-gi`, GTK 3 introspection, and VTE 2.91 introspection (on Ubuntu/Mint: `python3-gi gir1.2-gtk-3.0 gir1.2-vte-2.91`). The Linux package declares these host libraries as Debian dependencies. There is no configured lint command or linter. Tests use offline stand-ins for GitHub, keyring, tunnel, browser, clipboard, and agent-grange integrations; the Linux package test also builds and inspects a local `.deb`. To build macOS releases, see `scripts/release.sh`; release builds use a fresh hash-checked environment rather than the local `.venv`.

## Architecture

agent-frolic is a Python/Textual terminal UI hosted in a native desktop window. `main.py` owns setup and board screens, coordinates reads and background services, and assembles derived board state. macOS uses the SwiftTerm/Sparkle shell in `macos/Sources/AgentFrolic`; Linux uses the GTK 3/VTE host in `linux/host.py`, which runs the same Python core in a terminal widget. `scripts/build_app.sh` packages the Python core with the macOS shell; `scripts/build_linux_deb.sh` packages the core and Linux host as an amd64 `.deb`. `macos/Package.swift` pins shell dependencies through `macos/Package.resolved`.

The main data flow is deliberately layered:

- `githubapi.py` handles GitHub API calls and GitHub-side setup such as webhook registration. `pulls.py` fetches/parses pull-request data and represents reviews, checks, events, and stacks.
- `grange.py` reads agent status from the local agent-grange service. `webhook.py` receives and verifies GitHub deliveries; `tunnel.py` manages the optional ngrok route to that local receiver.
- `picture.py` derives people, agents, pull-request ownership/waiting state, stack rows, urgency, history, and change descriptions. `board.py` renders the board and its layout. `canvas.py` and `theme.py` provide terminal-cell/text and styling helpers.
- `main.py` coordinates those services and passes derived state to the UI; the board/rendering layer is not responsible for fetching GitHub or grange data.
- `settings.py`, `repos.py`, `keychain.py`, and `apppaths.py` own preferences, repository configuration, secrets, and filesystem paths. Secrets use macOS Keychain on Darwin and Linux Secret Service; there is no plaintext fallback.

Tests in `tests/` cover modules and integration behavior. `tests/conftest.py` sets isolated file paths and installs stand-ins globally, so tests should not need real credentials or external services. Build/release checks and scripts live in `scripts/`, while `packaging/agent-frolic-core.spec` defines the bundled Python executable and selects platform-specific hidden imports.

## Project-specific constraints

- Supported targets: macOS 27+ on Apple silicon and Linux Mint 22.3 / Ubuntu 24.04-base on amd64. macOS native app and core are built together; `scripts/check_min_macos.py` enforces its declared minimum. Linux host libraries are package dependencies, not privately bundled.
- Linux app updates are APT/package-manager only; do not add an in-app updater. The macOS Sparkle updater and release process remain macOS-only.
- Runtime dependencies are pinned in `requirements.txt`; update `requirements.lock` with the documented `pip-compile` command in `requirements.txt`. Keep the lock hash-complete for Linux Secret Service and macOS Keychain build dependencies.
- Source runs store data beside the checkout. Frozen Linux uses `$XDG_CONFIG_HOME/agent-frolic` (default `~/.config/agent-frolic`) for settings/repositories and `$XDG_STATE_HOME/agent-frolic` (default `~/.local/state/agent-frolic`) for logs. Frozen macOS uses Application Support and Logs. See `apppaths.py` and the README's “Files and logs” section.
