# Copyright (C) 2026 Don Patterson
# SPDX-License-Identifier: GPL-3.0-or-later
"""The Linux app's window for real: linux/host.py under the system's python3, on a screen that is
not there (Xvfb). Only on Linux, with what DEVELOPMENT.md says to install."""
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
pytestmark = [
    pytest.mark.skipif(sys.platform != "linux", reason="the window is GTK's, on Linux"),
    pytest.mark.skipif(any(shutil.which(tool) is None for tool in ("xvfb-run", "xprop", "dbus-run-session", "xdotool")),
                       reason="needs xvfb, x11-utils, dbus-daemon and xdotool"),
]


def on_a_screen(tmp_path, core: str, then: str, opened: bool = True) -> subprocess.CompletedProcess:
    """Open the window around a made-up core, then run some shell with $HOST its process
    (or have the shell open it, when not `opened`). The
    screen and the session bus, on which a second start finds the first, are the test's own."""
    program = tmp_path / "core"
    program.write_text(f"#!/bin/sh\n{core}\n")
    program.chmod(0o755)
    script = tmp_path / "script"
    script.write_text(f'''export GDK_BACKEND=x11
start() {{ /usr/bin/python3 "{ROOT}/linux/host.py" "{program}"; }}
{'start & HOST=$!' if opened else ''}
{then}
''')
    return subprocess.run(["xvfb-run", "-a", "dbus-run-session", "--", "bash", str(script)], capture_output=True,
                          text=True, timeout=60, cwd=tmp_path)


def test_the_window_has_the_boards_title_and_the_menu_entrys_name(tmp_path):
    done = on_a_screen(tmp_path, r"printf '\033]0;a made-up title\007'; exec sleep 40", """
for _ in $(seq 100); do xprop -name 'a made-up title' WM_CLASS 2>/dev/null && break; sleep 0.2; done
kill $HOST""")
    assert 'WM_CLASS(STRING) = "net.djp3.agent-frolic", "net.djp3.agent-frolic"' in done.stdout, done.stderr


def test_the_window_closes_when_the_board_is_quit(tmp_path):
    done = on_a_screen(tmp_path, "sleep 1", 'wait $HOST; echo "ended with $?"')
    assert "ended with 0" in done.stdout, done.stderr


def test_the_window_stays_when_the_board_stopped_on_its_own(tmp_path):
    done = on_a_screen(tmp_path, f'echo started >> "{tmp_path}/starts"; exit 3', f"""
for _ in $(seq 100); do [ -f "{tmp_path}/starts" ] && break; sleep 0.2; done
sleep 3; kill -0 $HOST && echo "still open"; kill $HOST""")
    assert "still open" in done.stdout, done.stderr
    assert (tmp_path / "starts").read_text() == "started\n"                # and it was not started again unasked


def test_starting_it_again_opens_no_second_window_and_starts_no_second_board(tmp_path):
    done = on_a_screen(tmp_path, f'echo started >> "{tmp_path}/starts"; exec sleep 40', f"""
for _ in $(seq 100); do [ -f "{tmp_path}/starts" ] && break; sleep 0.2; done
timeout 20 bash -c "$(declare -f start); start"; echo "the second ended with $?"
sleep 1; kill -0 $HOST && echo "the first is open"; pkill -P $HOST; kill $HOST""")
    assert "the second ended with 0" in done.stdout and "the first is open" in done.stdout, done.stderr
    assert (tmp_path / "starts").read_text() == "started\n"



# Runs the window in this process, so as to reach it: its close button is pressed once the board
# has made the file that says it is ready.
CLOSED_BY_ITS_BUTTON = """
import sys
from pathlib import Path
root, core, ready = sys.argv[1:]
sys.path.insert(0, root)
import linux.host as host
from gi.repository import Gio, GLib

def press():
    if not Path(ready).exists():
        return True
    window, = Gio.Application.get_default().get_windows()
    window.close()
    GLib.timeout_add(500, lambda: print("on screen:", window.get_visible(), flush=True))
    return False

GLib.timeout_add(100, press)
sys.exit(host.run([core], Path("/nowhere"), one_copy=False))
"""


def test_closing_the_window_lets_the_board_take_its_time_to_end(tmp_path):
    """This board takes four seconds. It had two, and was made to end in the middle."""
    board = f"""trap 'sleep 4; echo "by itself" > "{tmp_path}/ended"; exit 0' TERM
touch "{tmp_path}/ready"
while :; do sleep 0.1; done"""
    (tmp_path / "driver.py").write_text(CLOSED_BY_ITS_BUTTON)
    done = on_a_screen(tmp_path, board, f"""
/usr/bin/python3 "{tmp_path}/driver.py" "{ROOT}" "{tmp_path}/core" "{tmp_path}/ready"
echo "it ended with $?"
""",
                       opened=False)
    assert "on screen: False" in done.stdout and "it ended with 0" in done.stdout, done.stderr
    assert (tmp_path / "ended").read_text() == "by itself\n"


def test_the_board_hears_that_the_pointer_has_left(tmp_path):
    """The board writes down what its terminal sends it; it asks for the pointer's moves as
    Textual does."""
    board = f"""stty raw -echo
printf '\\033[?1003h\\033[?1006h\\033]0;a made-up title\\007'
touch "{tmp_path}/ready"
exec cat > "{tmp_path}/heard\""""
    on_a_screen(tmp_path, board, f"""
for _ in $(seq 100); do [ -f "{tmp_path}/ready" ] && break; sleep 0.2; done
ID=$(xdotool search --sync --onlyvisible --name 'a made-up title' | tail -1)
xdotool windowmove $ID 0 0 windowsize $ID 600 400; sleep 1
xdotool mousemove 300 200; sleep 0.5; xdotool mousemove 320 210; sleep 0.5
xdotool mousemove 1000 700; sleep 1; pkill -P $HOST; kill $HOST""")
    heard = (tmp_path / "heard").read_bytes()
    *_, first, second, last = heard.split(b"\x1b[<")             # (moving the window told of a move as well)
    assert first != second and b"35;1;1M" not in (first, second), heard     # the two over the board,
    assert last == b"35;1;1M", heard                                       # and the one as it left


def test_a_drag_out_of_the_window_is_the_boards_until_the_button_is_let_go(tmp_path):
    board = f"""stty raw -echo
printf '\\033[?1003h\\033[?1006h\\033]0;a made-up title\\007'
touch "{tmp_path}/ready"
exec cat > "{tmp_path}/heard\""""
    on_a_screen(tmp_path, board, f"""
for _ in $(seq 100); do [ -f "{tmp_path}/ready" ] && break; sleep 0.2; done
ID=$(xdotool search --sync --onlyvisible --name 'a made-up title' | tail -1)
xdotool windowmove $ID 0 0 windowsize $ID 600 400; sleep 1
xdotool mousemove 300 200; sleep 0.5; xdotool mousedown 1; sleep 0.5; xdotool mousemove 320 260; sleep 0.5
xdotool mousemove 1000 700; sleep 1; cp "{tmp_path}/heard" "{tmp_path}/held"
xdotool mouseup 1; sleep 1; pkill -P $HOST; kill $HOST""")
    held = (tmp_path / "held").read_bytes()
    _, pressed = held.split(b"\x1b[<0;", 1)
    assert b"\x1b[<32;" in pressed and b"35;1;1M" not in pressed, held        # it moved, and has not left
    assert b"35;1;1M" in (tmp_path / "heard").read_bytes()[len(held):]


def test_return_starts_a_board_again_that_stopped_on_its_own(tmp_path):
    board = f"""echo started >> "{tmp_path}/starts"
[ $(wc -l < "{tmp_path}/starts") = 1 ] && exit 3
stty raw -echo; exec cat > "{tmp_path}/heard\""""
    done = on_a_screen(tmp_path, board, f"""
for _ in $(seq 100); do [ -f "{tmp_path}/starts" ] && break; sleep 0.2; done; sleep 2
xdotool windowfocus $(xdotool search --onlyvisible --name agent-frolic | tail -1); sleep 0.5
xdotool key a; sleep 1; cp "{tmp_path}/starts" "{tmp_path}/after-a"
xdotool key Return; sleep 2; xdotool key Return; xdotool key x; sleep 1; pkill -P $HOST; kill $HOST""")
    assert (tmp_path / "after-a").read_text() == "started\n", done.stderr
    assert (tmp_path / "starts").read_text() == "started\n" * 2
    assert (tmp_path / "heard").read_bytes() == b"\rx"                        # from then on the keys are the board's


def test_a_board_that_cannot_be_started_is_said_so_and_the_app_ends_once_that_is_read(tmp_path):
    done = on_a_screen(tmp_path, "", f"""
/usr/bin/python3 "{ROOT}/linux/host.py" /nowhere/core & HOST=$!
sleep 4; kill -0 $HOST && echo "it waits"
for ID in $(xdotool search --onlyvisible --name '.*'); do xdotool windowfocus $ID; xdotool key Escape; done
wait $HOST; echo "ended with $?\"""", opened=False)
    assert "it waits" in done.stdout and "ended with 0" in done.stdout, done.stderr


def test_the_board_hears_when_its_window_goes_out_of_sight_and_comes_back(tmp_path):
    """The window is taken off the screen, as minimizing does, and put back. (The pointer is moved
    off it first: it would be told of that as well.)"""
    board = f"""stty raw -echo
printf '\\033]0;a made-up title\\007'
touch "{tmp_path}/ready"
exec cat > "{tmp_path}/heard\""""
    done = on_a_screen(tmp_path, board, f"""
for _ in $(seq 100); do [ -f "{tmp_path}/ready" ] && break; sleep 0.2; done
ID=$(xdotool search --sync --onlyvisible --name 'a made-up title' | tail -1)
xdotool windowmove $ID 0 0 windowsize $ID 600 400; xdotool mousemove 1000 700
sleep 12; cp "{tmp_path}/heard" "{tmp_path}/in-sight"
xdotool windowunmap $ID; sleep 2; cp "{tmp_path}/heard" "{tmp_path}/gone"
xdotool windowmap $ID; sleep 2; cp "{tmp_path}/heard" "{tmp_path}/back"
pkill -P $HOST; kill $HOST""")

    def said(when):
        return re.findall(rb"\x1b\[5739[78]u", (tmp_path / when).read_bytes())

    assert said("in-sight") == [], done.stderr                     # it looked twice, and it can be seen
    assert said("gone") == [b"\x1b[57397u"], done.stderr
    assert said("back") == [b"\x1b[57397u", b"\x1b[57398u"], done.stderr


@pytest.mark.skipif(shutil.which("mutter") is None, reason="needs mutter, GNOME's window manager")
def test_a_window_wholly_behind_another_is_out_of_sight_on_wayland(tmp_path):
    """On GNOME's own desktop, with no monitor. It stops having such a window painted, and says it
    is suspended; GTK 4.14 does not pass that on (linux/host.py, look)."""
    board = f"""stty raw -echo
printf '\\033]0;a made-up title\\007'
touch "{tmp_path}/ready"
( while sleep 0.2; do printf '\\033[H%s' $RANDOM; done ) &
exec cat > "{tmp_path}/heard\""""
    program, cover, script = tmp_path / "core", tmp_path / "cover.py", tmp_path / "script"
    program.write_text(f"#!/bin/bash\n{board}\n")
    program.chmod(0o755)
    cover.write_text("""import gi
gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk
app = Gtk.Application()
def up(_app):
    window = Gtk.ApplicationWindow(application=app)
    window.fullscreen()
    window.present()
    GLib.timeout_add_seconds(14, app.quit)
app.connect("activate", up)
app.run(None)
""")
    (tmp_path / "run").mkdir(mode=0o700)
    script.write_text(f"""export XDG_RUNTIME_DIR="{tmp_path}/run" LIBGL_ALWAYS_SOFTWARE=1
mutter --headless --wayland --no-x11 --wayland-display=made-up --virtual-monitor 1280x800 & DESKTOP=$!
for _ in $(seq 50); do [ -S "{tmp_path}/run/made-up" ] && break; sleep 0.2; done
export WAYLAND_DISPLAY=made-up GDK_BACKEND=wayland
/usr/bin/python3 "{ROOT}/linux/host.py" "{program}" & HOST=$!
for _ in $(seq 100); do [ -f "{tmp_path}/ready" ] && break; sleep 0.2; done
sleep 12; cp "{tmp_path}/heard" "{tmp_path}/in-sight"
/usr/bin/python3 "{cover}" & COVER=$!
sleep 13; cp "{tmp_path}/heard" "{tmp_path}/covered"
wait $COVER; sleep 3; cp "{tmp_path}/heard" "{tmp_path}/back"
pkill -P $HOST; kill $HOST $DESKTOP""")
    done = subprocess.run(["dbus-run-session", "--", "bash", str(script)], capture_output=True, text=True, timeout=90,
                          cwd=tmp_path)

    def said(when):
        return re.findall(rb"\x1b\[5739[78]u", (tmp_path / when).read_bytes())

    assert said("in-sight") == [], done.stderr
    assert said("covered") == [b"\x1b[57397u"], done.stderr
    assert said("back") == [b"\x1b[57397u", b"\x1b[57398u"], done.stderr
