# Copyright (C) 2026 Don Patterson
# SPDX-License-Identifier: GPL-3.0-or-later
"""What the two builds (scripts/build_app.sh, scripts/build_deb.sh) share and what keeps them
apart: one Python, a lock of packages each, and a workflow each that runs them."""
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
LINUX_ONLY = {"cffi", "cryptography", "jeepney", "pycparser", "secretstorage"}


def locked(name: str) -> dict[str, str]:
    """The packages a lock names, each with its version."""
    return dict(re.findall(r"^([a-z0-9._-]+)==([^\s\\]+)", (ROOT / name).read_text(), re.MULTILINE | re.IGNORECASE))


def build_python() -> str:
    return re.search(r"^BUILD_PYTHON=(\S+)$", (ROOT / "scripts" / "check_python.sh").read_text(), re.MULTILINE)[1]


# ---- the packages ------------------------------------------------------------------------

def test_what_only_linux_needs_has_a_lock_of_its_own():
    """In one lock with the rest they were installed for the Mac's build as well, and PyInstaller
    would have put them in the Mac app: it follows keyring's Linux backend to them."""
    shared, linux = locked("requirements.lock"), locked("requirements-linux.lock")
    assert len(shared) > 20 and not LINUX_ONLY & set(shared)
    assert set(linux) == LINUX_ONLY
    venv = (ROOT / "scripts" / "locked_venv.sh").read_text()
    assert '[ "$(uname -s)" != Linux ] || LOCKS+=(-r requirements-linux.lock)' in venv


@pytest.mark.parametrize("lock", ["requirements.lock", "requirements-linux.lock"])
def test_every_package_in_a_lock_has_its_hashes(lock):
    text = (ROOT / lock).read_text()
    entries = re.split(r"(?m)^(?=[a-z0-9._-]+==)", text, flags=re.IGNORECASE)[1:]
    assert entries and all("--hash=sha256:" in entry for entry in entries)


def test_every_pin_is_in_its_lock_at_that_version():
    for pins, lock in (("requirements.txt", "requirements.lock"), ("requirements-build.txt", "requirements.lock"),
                       ("requirements-linux.txt", "requirements-linux.lock")):
        named = dict(re.findall(r"^([A-Za-z0-9._-]+)==(\S+)", (ROOT / pins).read_text(), re.MULTILINE))
        assert named and named.items() <= locked(lock).items(), pins


# ---- the Python --------------------------------------------------------------------------

@pytest.mark.parametrize("version, passes", [("3.14", True), ("3.12", False), ("3.15", False)])
def test_a_build_stops_on_any_python_but_the_one(tmp_path, version, passes):
    assert build_python() == "3.14"
    python = tmp_path / "python3"
    python.write_text(f"#!/bin/sh\necho {version}\n")
    python.chmod(0o755)
    done = subprocess.run([str(ROOT / "scripts" / "check_python.sh"), str(python)], capture_output=True, text=True,
                          timeout=30)
    assert (done.returncode == 0) is passes
    assert passes or (f"is {version}" in done.stderr and "python3.14 -m venv" in done.stderr)


def test_both_builds_look_at_the_python_before_they_use_it():
    for build in ("build_app.sh", "build_deb.sh"):
        text = (ROOT / "scripts" / build).read_text()
        assert text.index('scripts/check_python.sh "$PY"') < text.index("PyInstaller --noconfirm"), build
