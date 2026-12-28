# Developing agent-frolic

The app is one Python program (Textual), the same on every system, inside a native window of
each system's own. [README.md](README.md) says what it does; this says how it is put together,
built and released.

## Layout

| path | what it is |
|------|------------|
| `main.py` | the app: its state, the setup screen, and everything that talks to the outside |
| `board.py`, `canvas.py`, `rows.py`, `theme.py` | the board, and how it is drawn: whole, but sent to the screen only where it changed |
| `picture.py`, `standing.py` | what the board draws, worked out from what was read: who must act, the stacks, the agents |
| `githubapi.py`, `pulls.py` | GitHub: its API, and the pull requests read from it |
| `webhook.py`, `tunnel.py` | GitHub's webhooks: the receiver on this computer, and the ngrok tunnel that leads to it |
| `grange.py`, `address.py` | the team's agents, read from an agent-grange: the one on this computer, or one at another address |
| `grange_tls.py` | the encrypted connection to a grange, and holding the grange to the key a person confirmed |
| `signkey.py`, `signing.py` | the key the calls to a grange are signed with: opening its file, whose it is, and signing |
| `settings.py`, `repos.py`, `keychain.py`, `apppaths.py` | the settings, the list of repositories, the secrets, and where files go |
| `desktop.py`, `mac_desktop.py`, `linux_desktop.py` | what differs between systems: see [Platforms](#platforms) |
| `macos/` | the Mac's window (Swift, SwiftTerm, Sparkle) |
| `linux/` | Linux's window (GTK 4, VTE) and its menu entry |
| `docs/` | the guide to everything on the board, and the README's picture |
| `resources/`, `credits/` | the icon's artwork, which both apps carry, and where it came from |
| `packaging/` | the PyInstaller spec, which both builds use; `macos/` and `debian/` have what only one needs |
| `scripts/` | the builds (`build_app.sh`, `build_deb.sh`), the release (`release.sh`, `attach_deb.sh`) and what they use |
| `.github/workflows/` | `macos-ci.yml` and `linux-ci.yml`, on every pull request; `linux-package.yml`, for a release |

## Running from source

The app is built with Python 3.14, and is best run from source with the same:

    python3.14 -m venv .venv
    .venv/bin/pip install --require-hashes -r requirements.lock          # on Linux see below
    .venv/bin/python main.py
    .venv/bin/python -m pytest                # no network, no real Keychain, no real clipboard

From a checkout everything the app writes stays next to the code, and git ignores it.

## Platforms

What differs between the Mac and Linux is behind `desktop.py`, and no other module looks at
`sys.platform` (a test holds every module to that). `Desktop` says what the app needs:

- where the packaged app keeps its logs and its settings (`app_log_dir`, `app_data_dir`);
- the system's own store for secrets (`secrets`), named outright: never the first one found,
  which could be a plain file;
- opening a page that has been checked (`open_page`) and copying a line (`copy`);
- what to call things on screen: "this Mac", "your Keychain", and the command a user can run for
  the token `gh` has. The app never runs `gh` itself.

`mac_desktop.py` and `linux_desktop.py` each provide it, and `current()` picks one. On a system
that has none it raises, and does not take it for one of these. A platform module imports
nothing of agent-frolic's but `desktop.py`.

The shared tests run as on the Mac wherever they run (`one_platform` in `tests/conftest.py`), so
that the words on screen can be written down in them. Each platform's own are in
`tests/test_mac_desktop.py` and `tests/test_linux_desktop.py`.

**The windows** tell the board, through its terminal, two things a terminal has no word for:

- the pointer has left: one more move, to the window's edge;
- nobody can see the window (minimized, wholly behind others, on another desktop), and later that
  it can be seen again: the keys F34 and F35, which no keyboard has. In between the board draws
  nothing, which is most of its work, and reads GitHub as ever (`Frolic.see`). A terminal that
  says nothing of it, iTerm2 say, has a board that always draws.

**Another system**, Windows say, is a sibling of these two:

- a `windows_desktop.py`, named in `current()`;
- a window in `windows/`, around the same Python core;
- a build script, what it needs in `packaging/windows/`, and a lock for packages only it uses;
- a workflow, the twin of the other two.

One place in the shared code still assumes a system like Unix: `Frolic.on_mount` quits cleanly on
`SIGHUP`, which Windows does not have.

## Linux

For Ubuntu 24.04 or Linux Mint 22.3. The window runs under the system's own `python3`, which
GTK's and VTE's bindings are made for. The app inside it needs Python 3.14, which Ubuntu 24.04
does not have: it is in the deadsnakes PPA.

    sudo add-apt-repository ppa:deadsnakes/ppa
    sudo apt install python3.14 python3.14-venv python3-gi gir1.2-gtk-4.0 gir1.2-vte-3.91 \
        xvfb xauth x11-utils dbus-daemon xdotool mutter             # the last six for the tests
    python3.14 -m venv .venv
    .venv/bin/pip install --require-hashes -r requirements.lock -r requirements-linux.lock
    /usr/bin/python3 linux/host.py           # the window, around the app from this checkout
    scripts/build_deb.sh                     # -> dist/agent-frolic_<version>_amd64.deb

Both locks go in one command: `keyring` asks for the packages of the second there, and pip
refuses one that no lock names.

### Trying it on a desktop

The tests open the real window and unpack the real package, but have no desktop around them. A
change to the Linux app is tried on one before it is released. The package of every pull request
is on the page of its **Linux** run, under Artifacts. Install it, and check that:

1. **agent-frolic** is in the applications menu with its icon, and the dock shows the same icon
   for the window.
2. `t` takes a token, and it is still there after the app is closed and opened again.
3. `o` opens a pull request in the browser. With the browser closed beforehand, it stays open
   after the app is quit.
4. `c` copies an agent's name, which then pastes into another window. Try it on Wayland and on
   X11.
5. The board is drawn whole: the lines meet, the wheel turns, and nothing is a box where a
   character should be.
6. `q` closes the window, and so does its close button, and some seconds later no
   `agent-frolic-core` is left running.
7. Chosen from the menu while it is open, it comes forward, and there is still one window.
8. The history of a pull request comes up where the pointer rests for two seconds, and does not
   when the pointer has left the window.
9. With an agent at work, `top` shows `agent-frolic-core` using a few percent of a processor. Some
   ten seconds after the window is minimized, wholly covered by another, or left on another
   workspace, it uses next to none, and the board is up to date and moving the moment the window is
   back. Try it on Wayland and on X11. (On X11 a covered window may go on as before.)

## Building the Mac app

    scripts/build_app.sh                     # -> dist/agent-frolic.app

It is signed with the Developer ID in the keychain, or ad hoc when there is none. A copy built so
does not update itself: only a release carries the address of the updates.

The window has SwiftTerm draw with Metal, which SwiftTerm calls experimental. When something looks
wrong, see whether it still does with **View ▸ Draw with Metal** off. After an update of SwiftTerm,
look at the board both ways, on a Retina screen and on an ordinary one, and switch **View ▸ Font
Smoothing** by itself: the letters should change as it is switched.

## Dependencies

`requirements.txt` pins what the app uses and `requirements-build.txt` what builds and tests it.
`requirements.lock` has all of it, with the hash of every file. What only Linux needs is in
`requirements-linux.txt` and its own lock: PyInstaller would put it in the Mac app otherwise.
Each of the two files says how to make its lock again.

## Releasing

On `develop`, set `VERSION`, write `release-notes/<version>.md` for the people who use the app,
and commit. Bring `main` up to it, push both, and from a Mac run:

    scripts/release.sh

It builds, signs and notarizes the Mac app, publishes it on GitHub with the feed that installed
copies read, and tags it. Then it has GitHub build the Linux package from that tag, and waits
until the release carries it. The top of the script says what has to be set up once.

If the Linux package fails, the Mac app stays out. Try again with:

    scripts/attach_deb.sh v<version>
