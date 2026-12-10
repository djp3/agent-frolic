# Copyright (C) 2026 Don Patterson
# SPDX-License-Identifier: GPL-3.0-or-later
"""The Linux build produces an amd64 Debian package with its desktop runtime."""
import os
import platform
import shlex
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(platform.system() != "Linux", reason="the Linux package is built on Linux")
def test_linux_deb_contains_metadata_launcher_core_and_notices(tmp_path):
    if not shutil.which("dpkg-deb"):
        pytest.skip("dpkg-deb is not installed")
    output = tmp_path / "dist"
    env = {**os.environ, "AGENT_FROLIC_DIST_DIR": str(output)}

    subprocess.run([str(ROOT / "scripts/build_linux_deb.sh")], cwd=ROOT, env=env,
                   check=True, timeout=600, capture_output=True, text=True)

    version = (ROOT / "VERSION").read_text().strip()
    package = output / f"agent-frolic_{version}_amd64.deb"
    assert package.is_file()
    fields = subprocess.run(["dpkg-deb", "-f", str(package)], check=True, capture_output=True,
                            text=True).stdout
    assert f"Version: {version}" in fields
    assert "Architecture: amd64" in fields
    assert "python3-gi" in fields and "gir1.2-vte-2.91" in fields

    files = subprocess.run(["dpkg-deb", "--contents", str(package)], check=True, capture_output=True,
                           text=True).stdout
    for installed in ("/usr/lib/agent-frolic/host.py", "/usr/lib/agent-frolic/VERSION",
                      "/usr/lib/agent-frolic/agent-frolic-core/agent-frolic-core",
                      "/usr/share/applications/agent-frolic.desktop",
                      "/usr/share/icons/hicolor/1024x1024/apps/agent-frolic.png",
                      "/usr/share/doc/agent-frolic/copyright",
                      "/usr/share/doc/agent-frolic/NOTICE"):
        assert installed in files

    extracted = tmp_path / "installed"
    subprocess.run(["dpkg-deb", "-x", str(package), str(extracted)], check=True)
    desktop = (extracted / "usr/share/applications/agent-frolic.desktop").read_text()
    exec_line = next(line.removeprefix("Exec=") for line in desktop.splitlines()
                     if line.startswith("Exec="))
    command = shlex.split(exec_line)
    core = extracted / command[2].lstrip("/")
    assert command[:2] == ["/usr/bin/python3", "/usr/lib/agent-frolic/host.py"]
    assert core.is_file() and os.access(core, os.X_OK)


def test_linux_pyinstaller_spec_selects_the_platform_keyring_backend():
    spec = (ROOT / "packaging/agent-frolic-core.spec").read_text()
    assert 'sys.platform == "darwin"' in spec
    assert 'sys.platform == "linux"' in spec
    assert '"keyring.backends.macOS"' in spec
    assert '"keyring.backends.SecretService"' in spec


def test_linux_package_declares_gtk_vte_and_secret_service_runtime_dependencies():
    control = (ROOT / "packaging/linux/control").read_text()
    for dependency in ("python3-gi", "gir1.2-gtk-3.0", "gir1.2-vte-2.91", "gnome-keyring"):
        assert dependency in control


def test_linux_lock_includes_secret_service_dependencies():
    lock = (ROOT / "requirements.lock").read_text()
    assert "secretstorage==" in lock.lower()
    assert "jeepney==" in lock.lower()
