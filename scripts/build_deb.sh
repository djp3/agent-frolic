#!/bin/bash
# Copyright (C) 2026 Don Patterson
# SPDX-License-Identifier: GPL-3.0-or-later
# Build the Linux package, dist/agent-frolic_<VERSION>_amd64.deb, for Ubuntu 24.04 and what is
# made from it (Linux Mint 22). The counterpart of build_app.sh, around the same Python core.
#   scripts/build_deb.sh                    # AGENT_FROLIC_DIST_DIR=<folder> puts it elsewhere
set -euo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
cd "$ROOT"
PY=${PYTHON:-./.venv/bin/python3}

fail() { printf 'build_deb: %s\n' "$*" >&2; exit 1; }

[ "$(uname -s)" = Linux ] || fail "Linux is required"
[ "$(dpkg --print-architecture 2>/dev/null || true)" = amd64 ] || fail "amd64 is required"
scripts/check_python.sh "$PY"
command -v dpkg-deb >/dev/null || fail "dpkg-deb is required"

version=$(tr -d '\r\n' < VERSION)
[[ "$version" =~ ^[0-9]+(\.[0-9]+){1,3}([.+~-][A-Za-z0-9.+~:-]+)?$ ]] || fail "VERSION is not a Debian-compatible version: $version"
dist_dir=${AGENT_FROLIC_DIST_DIR:-$ROOT/dist}
mkdir -p "$dist_dir"
deb="$dist_dir/agent-frolic_${version}_amd64.deb"
work=$(mktemp -d "${TMPDIR:-/tmp}/agent-frolic-deb.XXXXXX")
trap 'rm -rf "$work"' EXIT

step() { printf '\n==> %s\n' "$*"; }
step "Build the Python core"
"$PY" -m PyInstaller --noconfirm --clean --log-level WARN \
    --distpath "$work/dist" --workpath "$work/work" packaging/agent-frolic-core.spec
core="$work/dist/agent-frolic-core/agent-frolic-core"
[ -x "$core" ] || fail "PyInstaller did not create the core executable"
AGENT_FROLIC_VERSION="$version" "$core" --selfcheck || fail "the packaged core failed its self-check"

step "Stage Debian package"
stage="$work/root"
app="$stage/usr/lib/agent-frolic"
doc="$stage/usr/share/doc/agent-frolic"
# 512x512 is the largest size the icon theme of Ubuntu 24.04 has a folder for: in one of
# 1024x1024 the icon would not be looked for. The picture may be larger than its folder says.
icons="$stage/usr/share/icons/hicolor/512x512/apps"
install -d "$stage/DEBIAN" "$app" "$doc" "$icons" "$stage/usr/share/applications"
cp -a "$work/dist/agent-frolic-core" "$app/"
install -m 755 linux/host.py "$app/host.py"
install -m 644 VERSION "$app/VERSION"
install -m 644 linux/net.djp3.agent-frolic.desktop "$stage/usr/share/applications/net.djp3.agent-frolic.desktop"
install -m 644 resources/icon.png "$icons/agent-frolic.png"
install -m 644 LICENSE "$doc/copyright"
install -m 644 NOTICE "$doc/NOTICE"
# Where the icon's artwork came from, and the licenses it is shared under, which ask that their
# text go with every copy.
install -d "$doc/credits"
install -m 644 credits/*.txt "$doc/credits/"
scripts/check_credits.sh "$doc/credits"
sed "s/@VERSION@/$version/g" packaging/debian/control > "$stage/DEBIAN/control"

step "Build and verify Debian package"
dpkg-deb --build --root-owner-group "$stage" "$deb" >/dev/null
dpkg-deb --info "$deb" >/dev/null
dpkg-deb --contents "$deb" >/dev/null
printf 'Built %s\n' "$deb"
