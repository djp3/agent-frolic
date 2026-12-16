# Copyright (C) 2026 Don Patterson
# SPDX-License-Identifier: GPL-3.0-or-later
"""The Linux app's window for real: linux/host.py under the system's python3, on a screen that is
not there (Xvfb). Only on Linux, with what DEVELOPMENT.md says to install."""
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
pytestmark = [
    pytest.mark.skipif(sys.platform != "linux", reason="the window is GTK's, on Linux"),
    pytest.mark.skipif(any(shutil.which(tool) is None for tool in ("xvfb-run", "xprop", "dbus-run-session")),
                       reason="needs xvfb, x11-utils and dbus-daemon"),
]


def on_a_screen(tmp_path, core: str, then: str) -> subprocess.CompletedProcess:
    """Open the window around a made-up core, then run some shell with $HOST its process. The
    screen and the session bus, on which a second start finds the first, are the test's own."""
    program = tmp_path / "core"
    program.write_text(f"#!/bin/sh\n{core}\n")
    program.chmod(0o755)
    script = tmp_path / "script"
    script.write_text(f'''export GDK_BACKEND=x11
start() {{ /usr/bin/python3 "{ROOT}/linux/host.py" "{program}"; }}
start & HOST=$!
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
