# Linux Support Design

**Status:** Proposed; awaiting user review
**Date:** 2026-12-04

## Goal and scope

Add Linux support while preserving the existing macOS app and its release process. The first Linux milestone must provide both a source-run development experience and an installable graphical desktop app, with behavior comparable to the macOS app's window and launcher.

The first packaged target is amd64 on Linux Mint 22.3 / Ubuntu 24.04 base, distributed as a Debian `.deb`. Linux updates are delivered through APT/package upgrades only; Linux will not have an in-app updater in this milestone. Other distributions and CPU architectures are explicitly out of scope until added later.

## Architecture

The existing Python/Textual program remains the shared application core and owns application behavior, including GitHub reads, repository polling, webhook handling, agent-grange integration, setup, and board rendering. Linux must not fork or reimplement the board UI.

Add a Linux desktop host using GTK and VTE. It opens a graphical window containing the existing Textual interface in a terminal widget and launches the Python core as a child process attached to a PTY, following the same host/core boundary as the macOS SwiftTerm shell. Closing the window must terminate the child cleanly and stop its background services. The host provides the Linux desktop entry point, while direct source execution remains available for development.

Keep the macOS SwiftTerm/Sparkle host, its bundle, and its release checks unchanged. Linux build and packaging are a separate path; do not make a Linux package depend on macOS release signing or Sparkle.

## Linux platform integrations

- **Secrets:** Keep the existing keychain abstraction. On Linux, use the system Secret Service via the platform keyring backend. Secrets must not fall back to plaintext files. When no usable Secret Service backend is available (for example, no unlocked desktop keyring in the user session), surface the existing secret-store failure path and explain that a compatible keyring is needed.
- **Application data:** For the packaged app, store `settings.json` and `repos.json` under `$XDG_CONFIG_HOME/agent-frolic` (default `~/.config/agent-frolic`) and logs under `$XDG_STATE_HOME/agent-frolic` (default `~/.local/state/agent-frolic`), rather than macOS `~/Library` paths. Preserve the existing `AGENT_FROLIC_SETTINGS` and `AGENT_FROLIC_REPOS` overrides and source-checkout behavior.
- **Desktop actions:** Open pull-request links through the desktop's default URL handler. Support clipboard copy with available Linux clipboard tooling (Wayland/X11 as appropriate); if no clipboard provider exists, report the operation as unavailable instead of silently claiming success.
- **TLS:** Use the Linux system/Python certificate trust path. macOS-specific `truststore` behavior must remain specific to macOS, including the packaged self-check.
- **Optional services:** Keep webhook/ngrok and agent-grange behavior shared with the core; their presence must not be required to launch the desktop app.

## Packaging and updates

Produce a `.deb` for amd64 with a desktop launcher and application icon. GTK/VTE and other host-level libraries should be declared as system package dependencies rather than copied as private system libraries into the package. The package should install the Linux host and Python core in appropriate locations, and follow normal Debian package conventions for user data and application launch.

APT is the only Linux update mechanism for this milestone. Do not port Sparkle or add an application-managed updater. Keep package versioning aligned with the project's existing `VERSION` and release notes, while keeping Linux packaging steps independent from macOS app assembly.

## Validation

- Retain the existing offline pytest suite and run it on Linux and macOS where available.
- Add unit tests for Linux path selection, keyring selection/failure behavior, URL opening, and clipboard-provider selection using stand-ins; tests must not require a real Secret Service, desktop session, or network.
- Test Linux source startup and `--selfcheck` in the reference Linux environment.
- Build and install the `.deb` on Linux Mint 22.3 / Ubuntu 24.04 base amd64, verify the desktop launcher opens a graphical window with the existing TUI, exercise setup/secret storage and desktop open/copy behavior, and verify clean exit and subsequent APT upgrade behavior.
- Confirm macOS tests/build checks and existing macOS behavior remain unchanged.

## Non-goals

- Linux distributions other than the Mint 22.3 / Ubuntu 24.04-base target, and architectures other than amd64.
- An in-app Linux updater, Flatpak, Snap, AppImage, RPM, or Linux software repository service.
- Replacing the Textual UI with a second native widget-based board.
- Changing the macOS app shell, updater, signing, or release process.
