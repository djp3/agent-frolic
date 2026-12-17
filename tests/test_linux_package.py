# Copyright (C) 2026 Don Patterson
# SPDX-License-Identifier: GPL-3.0-or-later
"""The Linux package: what it asks for, and, on Linux, the package itself, built and unpacked."""
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
VERSION = (ROOT / "VERSION").read_text().strip()


def control() -> dict[str, list[str]]:
    fields = dict(line.split(": ", 1) for line in (ROOT / "packaging/debian/control").read_text().splitlines()
                  if ": " in line and not line.startswith(" "))
    return {name: [one.strip() for one in value.split(",")] for name, value in fields.items()}


def test_the_package_brings_what_the_app_cannot_do_without_and_recommends_the_rest():
    """Without a clipboard tool c and C do nothing but say so, and without a keyring no token can
    be kept: apt installs what is recommended unless told not to."""
    asks = control()
    assert {"python3", "python3-gi", "gir1.2-gtk-4.0 (>= 4.12)", "gir1.2-vte-3.91", "xdg-utils", "ca-certificates"} \
        <= set(asks["Depends"])
    assert asks["Recommends"] == ["gnome-keyring", "wl-clipboard", "xclip"]
    assert asks["Maintainer"] == ["djp3"]


def test_the_core_is_packed_with_the_platforms_own_store_for_secrets():
    spec = (ROOT / "packaging/agent-frolic-core.spec").read_text()
    assert '"keyring.backends.macOS"' in spec and '"keyring.backends.SecretService"' in spec


# ---- the package itself ------------------------------------------------------------------

on_linux = pytest.mark.skipif(sys.platform != "linux" or shutil.which("dpkg-deb") is None,
                              reason="the package is built on Linux")


@pytest.fixture(scope="module")
def unpacked(tmp_path_factory):
    folder = tmp_path_factory.mktemp("deb")
    subprocess.run([str(ROOT / "scripts/build_deb.sh")], cwd=ROOT, check=True, timeout=900,
                   env={**os.environ, "AGENT_FROLIC_DIST_DIR": str(folder), "PYTHON": sys.executable})
    package = folder / f"agent-frolic_{VERSION}_amd64.deb"
    subprocess.run(["dpkg-deb", "-x", str(package), str(folder / "root")], check=True)
    fields = subprocess.run(["dpkg-deb", "-f", str(package)], check=True, capture_output=True, text=True).stdout
    return folder / "root", fields


@on_linux
def test_the_package_is_this_version_and_holds_the_app_its_menu_entry_and_its_icon(unpacked):
    root, fields = unpacked
    assert f"Version: {VERSION}\n" in fields and "Architecture: amd64" in fields
    entry = (root / "usr/share/applications/net.djp3.agent-frolic.desktop").read_text()
    command = shlex.split(re.search(r"^Exec=(.*)$", entry, re.MULTILINE)[1])
    assert command[0] == "/usr/bin/python3"
    assert all(os.access(root / part.lstrip("/"), os.X_OK) for part in command[1:]), command
    assert (root / "usr/lib/agent-frolic/VERSION").read_text().strip() == VERSION


@on_linux
def test_the_icon_is_in_a_folder_the_systems_theme_looks_in(unpacked):
    root, _ = unpacked
    icon, = (root / "usr/share/icons/hicolor").rglob("agent-frolic.png")
    folder = icon.parent.relative_to(root / "usr/share/icons/hicolor").as_posix()
    theme = Path("/usr/share/icons/hicolor/index.theme").read_text()
    assert f"[{folder}]" in theme, folder


@on_linux
def test_the_licenses_of_the_artwork_go_with_it(unpacked):
    root, _ = unpacked
    doc = root / "usr/share/doc/agent-frolic"
    assert (doc / "copyright").read_text() == (ROOT / "LICENSE").read_text() and (doc / "NOTICE").is_file()
    assert {path.name for path in (doc / "credits").iterdir()} == {path.name for path in (ROOT / "credits").iterdir()}


@on_linux
def test_the_core_starts_from_where_the_package_puts_it_and_is_whole(unpacked, tmp_path):
    root, _ = unpacked
    core = root / "usr/lib/agent-frolic/agent-frolic-core/agent-frolic-core"
    env = {"PATH": "/usr/bin:/bin", "HOME": str(tmp_path), "LANG": "C.UTF-8"}
    done = subprocess.run([str(core), "--selfcheck"], capture_output=True, text=True, env=env, timeout=120)
    assert done.returncode == 0 and f"agent-frolic {VERSION}: self-check passed" in done.stdout, done.stderr
