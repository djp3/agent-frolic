# Linux Support Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a graphical Linux desktop app and source-run support while preserving macOS behavior, distributed initially as an amd64 Debian package for Linux Mint 22.3 / Ubuntu 24.04 base.

**Architecture:** Keep `main.py` and the Python/Textual UI as the shared core. Add a GTK 3/VTE host that runs the core in a terminal widget, adapt platform services for Linux, and build a `.deb` with `dpkg-deb`; Linux upgrades are through APT only.

**Tech Stack:** Python 3, Textual, PyInstaller, GTK 3, VTE 2.91, Debian packaging tools (`dpkg-deb`), pytest.

**Spec:** `docs/superpowers/specs/2026-12-04-linux-support-design.md`

## Global Constraints

- The first packaged target is amd64 on Linux Mint 22.3 / Ubuntu 24.04 base, distributed as a Debian `.deb`.
- Linux updates are delivered through APT/package upgrades only; Linux will not have an in-app updater in this milestone.
- The existing Python/Textual program remains the shared application core; Linux must not fork or reimplement the board UI.
- Secrets must not fall back to plaintext files.
- Packaged settings/repositories use `$XDG_CONFIG_HOME/agent-frolic` (default `~/.config/agent-frolic`); logs use `$XDG_STATE_HOME/agent-frolic` (default `~/.local/state/agent-frolic`).
- Keep the macOS SwiftTerm/Sparkle host, its bundle, and release checks unchanged.
- GTK/VTE and other host-level libraries are Debian package dependencies, not privately bundled system libraries.

## Review Focus

- A Linux session without an unlocked Secret Service must fail secret operations safely, never store secrets in plaintext; test absent/locked backend behavior in Task 2.
- A Wayland session with no X11 display must choose a usable clipboard provider or return an error; test provider selection and failure in Task 2.
- A malformed/non-GitHub URL must remain rejected on all operating systems; retain and run existing URL validation tests in Task 2.
- A frozen Linux package must use XDG paths while a source checkout keeps checkout-local paths and environment overrides; test all three modes in Task 1.
- Closing the desktop window or the core exiting must not leave the other process orphaned; test child lifecycle in Task 3 and installed-package smoke behavior in Task 4.

---

### Task 1: Platform-aware paths and certificate trust

**Files:**
- Modify: `apppaths.py`
- Modify: `main.py` (`use_macos_trust`, `selfcheck`, `main`)
- Test: `tests/test_apppaths.py` (create)
- Test: `tests/test_app.py`
- Modify: `tests/test_check_min_macos.py` (portable Mach-O fixture)
- Modify: `tests/test_icon.py`, `tests/test_release.py`, `tests/test_sparkle_key.py` (macOS-only tests skipped on Linux)

**Interfaces:**
- Produces: `apppaths.data_dir() -> Path` returns checkout root for source runs, macOS Application Support for frozen macOS, and XDG config directory for frozen Linux; `apppaths.log_dir() -> Path` returns checkout `logs/`, macOS Logs, or XDG state directory respectively.
- Existing path overrides `AGENT_FROLIC_SETTINGS` and `AGENT_FROLIC_REPOS` remain authoritative in `settings.py` and `repos.py`.

- [ ] **Step 1: Write path tests** for checkout-local paths; frozen Linux defaults and explicit `XDG_CONFIG_HOME` / `XDG_STATE_HOME`; frozen macOS paths; unset XDG values defaulting to `~/.config` and `~/.local/state`; and existing settings/repository environment overrides.
- [ ] **Step 2: Run the focused tests and verify failure.** Run: `.venv/bin/python -m pytest tests/test_apppaths.py tests/test_settings.py tests/test_repos.py -q`. Expected: Linux frozen-path assertions fail against the current macOS-only paths.
- [ ] **Step 3: Implement platform-aware `data_dir()` and `log_dir()` in `apppaths.py`.** Keep source behavior unchanged; use config XDG for app settings and repository list and state XDG for logs when frozen on Linux.
- [ ] **Step 4: Add platform trust tests** asserting macOS uses `truststore.extract_from_ssl()` and Linux leaves the Python/OpenSSL default trust path in place; assert Linux self-check does not import the macOS keyring backend.
- [ ] **Step 5: Make `main.py` trust/self-check platform-specific.** Keep macOS certificate trust and explicit macOS keyring import on Darwin; Linux uses standard certificate trust and its own backend validation; source startup on Linux must not require macOS modules.
- [ ] **Step 6: Make macOS-only integration tests platform-aware.** Skip icon/release/Sparkle-key tests that require macOS executables on Linux; replace the test suite's real `/bin/ls` Mach-O assumption with a synthetic Mach-O fixture so portable `check_min_macos` parser tests still run.
- [ ] **Step 7: Run focused and Linux-compatible full tests.** Run: `.venv/bin/python -m pytest tests/test_apppaths.py tests/test_settings.py tests/test_repos.py tests/test_app.py -q`, then `.venv/bin/python -m pytest`. Expected: PASS; macOS-only external-tool tests are reported as skipped on Linux.

### Task 2: Linux keyring and desktop actions

**Files:**
- Modify: `keychain.py`
- Modify: `main.py` (`open_page`, `copy_text`, platform-specific help text)
- Test: `tests/test_keychain.py`
- Test: `tests/test_app.py`

**Interfaces:**
- Consumes: none; platform selection remains local to each adapter.
- Produces: `keychain.backend()` explicitly selects the macOS Keychain on Darwin and Linux Secret Service on Linux; `main.open_page(url: str) -> None` retains GitHub-only validation; `main.copy_text(text: str) -> None` uses an available Linux clipboard command or raises `OSError`.

- [ ] **Step 1: Add failing backend-selection tests** for explicit macOS selection, Linux Secret Service selection, and unavailable Secret Service raising the existing `KeychainError` path without any file fallback.
- [ ] **Step 2: Run the keyring tests.** Run: `.venv/bin/python -m pytest tests/test_keychain.py -q`. Expected: Linux backend selection tests fail; existing macOS and memory-store tests pass.
- [ ] **Step 3: Implement Linux Secret Service selection in `keychain.backend()`.** Use the platform keyring's Secret Service backend explicitly; preserve `use(store)` for test isolation and preserve sanitized `KeychainError` messages.
- [ ] **Step 4: Add failing desktop-action tests** for `webbrowser` opening on Linux; clipboard preference for `wl-copy` in Wayland and `xclip` in X11; no provider and nonzero/timeout command errors; preserve rejection of invalid URLs.
- [ ] **Step 5: Implement Linux desktop actions in `main.py`.** Open validated URLs using the desktop handler; select clipboard tools without a shell, pass text on stdin, and raise `OSError` if no supported provider works. Keep `/usr/bin/open` and `pbcopy` behavior on macOS.
- [ ] **Step 6: Make user-facing setup/help strings platform-neutral where they describe Keychain or Mac-only operations.** Preserve the macOS wording on macOS; explain Linux Secret Service requirements on Linux.
- [ ] **Step 7: Run focused and full tests.** Run: `.venv/bin/python -m pytest tests/test_keychain.py tests/test_app.py -q`, then `.venv/bin/python -m pytest`. Expected: PASS.

### Task 3: GTK/VTE Linux desktop host

**Files:**
- Create: `linux/host.py`
- Create: `linux/agent-frolic.desktop`
- Create: `linux/agent-frolic.png` (derive from the repository's existing icon artwork)
- Test: `tests/test_linux_host.py` (create)

**Interfaces:**
- Consumes: Task 1 platform-aware `--selfcheck`.
- Produces: `linux/host.py` launches a core command supplied as an argument (the installed `.deb` supplies `/usr/lib/agent-frolic/agent-frolic-core`; source mode supplies the checkout's `.venv/bin/python main.py`) attached to VTE, exposes a graphical GTK window, and shuts down the core process on window close; `.desktop` entry launches the host with the installed core path.

- [ ] **Step 1: Write host lifecycle tests** around a separable `CoreProcess` helper: launch command construction, core exit closing the host, host close terminating and waiting for the child, and startup failure being shown to the user.
- [ ] **Step 2: Run the host tests and verify failure.** Run: `.venv/bin/python -m pytest tests/test_linux_host.py -q`. Expected: import/helper tests fail because the Linux host does not exist.
- [ ] **Step 3: Implement the GTK 3/VTE host.** Use PyGObject GTK 3 and VTE 2.91; launch the bundled core with VTE's PTY spawn API, pass `AGENT_FROLIC_VERSION`, and route the child exit/window close through one shutdown path. Avoid shell command construction.
- [ ] **Step 4: Add a source-development mode** that starts the current checkout's `.venv/bin/python main.py` in the same VTE window when no packaged-core path is supplied.
- [ ] **Step 5: Add desktop entry and icon.** Set desktop entry `Exec` to the installed host, `Terminal=false`, and use the installed icon name. Keep the desktop entry installable without modifying user files.
- [ ] **Step 6: Run host tests and Linux self-check.** Run: `.venv/bin/python -m pytest tests/test_linux_host.py -q` and `.venv/bin/python main.py --selfcheck`. Expected: PASS; GUI smoke test opens a window and exiting it leaves no core process.

### Task 4: Linux PyInstaller build and Debian package

**Files:**
- Modify: `packaging/agent-frolic-core.spec`
- Modify: `requirements.lock`
- Create: `packaging/linux/control`
- Create: `scripts/build_linux_deb.sh`
- Test: `tests/test_linux_package.py` (create)

**Interfaces:**
- Consumes: Task 1 Linux self-check and Task 3 host/desktop entry.
- Produces: `scripts/build_linux_deb.sh` builds `dist/agent-frolic_<version>_amd64.deb` with `dpkg-deb`; package installs the host, PyInstaller onedir core, desktop entry, icon, license and notices, and declares GTK/VTE/runtime package dependencies.

- [ ] **Step 1: Write packaging tests** that inspect the generated `.deb` control metadata and file list, confirm `Architecture: amd64`, version from `VERSION`, dependency declarations, desktop entry, icon, license and notices, and verify macOS's existing PyInstaller hidden imports remain enabled only for the macOS build.
- [ ] **Step 2: Run package tests and verify failure.** Run: `.venv/bin/python -m pytest tests/test_linux_package.py -q`. Expected: build-script/package assertions fail because Linux packaging is not implemented.
- [ ] **Step 3: Make `packaging/agent-frolic-core.spec` select hidden imports by build platform.** Preserve the explicit macOS keyring imports for macOS; collect/include Linux Secret Service dependencies for Linux without collecting pytest into the executable.
- [ ] **Step 4: Regenerate a cross-platform hash lock.** Use the documented `pip-compile --generate-hashes --strip-extras --allow-unsafe` workflow to add SecretStorage/jeepney and their Linux dependencies with hashes while retaining the existing Darwin dependencies; verify `pip install --require-hashes -r requirements.lock` succeeds in clean Linux and macOS environments.
- [ ] **Step 5: Add Debian control metadata.** Declare amd64 and dependencies available on the target Mint/Ubuntu base for GTK 3, VTE 2.91 introspection, PyGObject host runtime, and Secret Service integration; include package description/version substitutions from the build script.
- [ ] **Step 6: Implement `scripts/build_linux_deb.sh`.** Require Linux amd64, build the onedir Python core with the current version and Linux spec, stage files under standard `/usr` locations, set executable permissions, install control metadata, and run `dpkg-deb --build`. Fail clearly on wrong OS/architecture or missing required build tools.
- [ ] **Step 7: Add package smoke checks.** Have the build script or package tests verify the staged executable's `--selfcheck` before package assembly and validate the resulting package with `dpkg-deb --info` and `dpkg-deb --contents`.
- [ ] **Step 8: Run package tests and build.** Run: `.venv/bin/python -m pytest tests/test_linux_package.py -q` and `scripts/build_linux_deb.sh`. Expected: PASS and a `.deb` at the documented output path.

### Task 5: Installed-app validation and project documentation

**Files:**
- Modify: `README.md`
- Modify: `CLAUDE.md`
- Test: `tests/test_linux_package.py`
- Test: full `tests/` suite

**Interfaces:**
- Consumes: completed platform adapters, Linux host, and `.deb` from Tasks 1–4.
- Produces: user-facing Linux setup/build/install guidance; repository guidance that distinguishes Linux from macOS commands and architecture.

- [ ] **Step 1: Add install and development documentation** to `README.md`: Linux Mint 22.3 / Ubuntu 24.04-base amd64 target, required Secret Service session, `.deb` installation and APT update expectation, GTK/VTE dependency requirements, source-run command, Linux build command, and macOS requirements kept intact.
- [ ] **Step 2: Update `CLAUDE.md`** to remove macOS-only assumptions where superseded and document Linux source run, test, build/package commands, platform split, and GUI host/core architecture.
- [ ] **Step 3: Add/adjust integration assertions** for installed path resolution, desktop entry command, and package version alignment with `VERSION` and release notes.
- [ ] **Step 4: Run full automated tests.** Run: `.venv/bin/python -m pytest`. Expected: PASS, offline, with no real Secret Service or desktop requirement.
- [ ] **Step 5: Build and install on the reference environment.** Build with `scripts/build_linux_deb.sh`; install the resulting amd64 `.deb` on Mint 22.3; launch from the desktop menu; verify UI, token storage in Secret Service, browser opening, clipboard copy, clean shutdown, then install a newer test package using APT to verify upgrade behavior.
- [ ] **Step 6: Run macOS regression checks** on macOS: the existing pytest suite and `scripts/build_app.sh` self-check. Expected: no change to the macOS host, Keychain, trust, signing, or Sparkle behavior.

## Commit sequence

Commit each task after its tests pass, using focused messages such as `feat: add Linux XDG paths`, `feat: support Linux desktop integrations`, `feat: add GTK terminal host`, and `build: package Linux app as deb`. Do not combine Linux and macOS release changes in one commit.
