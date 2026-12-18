# Container Keyring Setup Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add one helper script to install GNOME Keyring dependencies and open an unlocked D-Bus shell for app development in Debian/Ubuntu containers.

**Architecture:** A Bash script validates the OS and interactive terminal, installs apt packages with root or sudo, prepares a private keyring data directory, then starts an interactive D-Bus session and GNOME Keyring. The developer launches the app from the shell the script opens.

**Tech Stack:** Bash, apt-get, dbus-run-session, gnome-keyring-daemon.

**Spec:** `docs/superpowers/specs/2026-12-18-container-keyring-setup-design.md`

## Global Constraints

- Target Debian/Ubuntu containers with `apt-get`.
- Do not change app credential-storage behavior or add a plaintext fallback.
- Do not include the keyring password in the script, command line, logs, or environment.
- Keep the keyring directory private.
- Keyring persistence across container recreation is provided by external volume configuration, not this repo.

## Review Focus

- Unsupported OS or missing `apt-get`: fail with a useful message before attempting installation.
- Non-root execution without `sudo`: fail clearly without partial setup.
- Non-interactive stdin: refuse to prompt for the keyring password.
- Install or keyring unlock failure: stop rather than leave an app shell that appears configured.
- Fresh container with no existing login keyring: verify first-use keyring initialization works without a GUI prompt.

---

### Task 1: Add and verify the container keyring helper

**Files:**
- Create: `scripts/container_keyring.sh`

**Interfaces:**
- Consumes: the current container user's HOME, terminal stdin, Debian/Ubuntu apt tooling.
- Produces: an interactive shell inside a D-Bus session with GNOME Keyring's Secret Service available and unlocked.

- [ ] **Step 1: Implement the script**

Add a Bash script that:
- checks Debian/Ubuntu via `/etc/os-release`, checks `apt-get`, and requires a TTY;
- installs `dbus`, `dbus-x11`, `gnome-keyring`, and `libsecret-tools`, using `sudo` only when not root;
- creates `~/.local/share/keyrings` with mode `0700`;
- starts `dbus-run-session`, then inside that session prompts silently for the keyring password and passes it only via stdin to `gnome-keyring-daemon --unlock --components=secrets`;
- unsets the shell variable after unlock and leaves the developer in an interactive shell within that same D-Bus session;
- exits on setup failures and prints instructions to run the app from the opened shell.

- [ ] **Step 2: Check shell syntax**

Run: `bash -n scripts/container_keyring.sh`
Expected: exit status 0.

- [ ] **Step 3: Exercise guarded paths with command stubs**

Use temporary stub commands and a controlled environment to verify unsupported OS, non-TTY, and missing-privilege paths fail before invoking package installation. Do not install packages or use a real keyring in these checks.

- [ ] **Step 4: Verify the fresh-container flow**

In a disposable Debian/Ubuntu container with a TTY, run the script, verify `busctl --user list` shows `org.freedesktop.secrets` from its shell, and verify an app token can be saved and read without printing the token. Confirm no password is written to the script, logs, command arguments, or environment.
