#!/usr/bin/env bash
# Build the Linux amd64 core and stage an installable Debian package.
set -euo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
cd "$ROOT"

fail() { printf 'build_linux_deb: %s\n' "$*" >&2; exit 1; }

[ "$(uname -s)" = Linux ] || fail "Linux is required"
[ "$(dpkg --print-architecture 2>/dev/null || true)" = amd64 ] || fail "amd64 is required"
[ -x .venv/bin/python ] || fail "create the development environment first (.venv/bin/python is missing)"
[ -x .venv/bin/pyinstaller ] || fail "install the locked build dependencies first (.venv/bin/pyinstaller is missing)"
command -v dpkg-deb >/dev/null || fail "dpkg-deb is required"

version=$(tr -d '\r\n' < VERSION)
[[ "$version" =~ ^[0-9]+(\.[0-9]+){1,3}([.+~-][A-Za-z0-9.+~:-]+)?$ ]] || fail "VERSION is not a Debian-compatible version: $version"
dist_dir=${AGENT_FROLIC_DIST_DIR:-$ROOT/dist}
mkdir -p "$dist_dir"
deb="$dist_dir/agent-frolic_${version}_amd64.deb"
[ ! -e "$deb" ] || fail "refusing to overwrite existing package: $deb"
work=$(mktemp -d "${TMPDIR:-/tmp}/agent-frolic-deb.XXXXXX")
trap 'rm -rf "$work"' EXIT

step() { printf '\n==> %s\n' "$*"; }
step "Build the Python core"
AGENT_FROLIC_VERSION="$version" .venv/bin/pyinstaller --noconfirm --clean \
    --distpath "$work/dist" --workpath "$work/work" packaging/agent-frolic-core.spec
core="$work/dist/agent-frolic-core/agent-frolic-core"
[ -x "$core" ] || fail "PyInstaller did not create the core executable"
AGENT_FROLIC_VERSION="$version" "$core" --selfcheck || fail "the packaged core failed its self-check"

step "Stage Debian package"
stage="$work/root"
install -d "$stage/DEBIAN" \
    "$stage/usr/lib/agent-frolic" \
    "$stage/usr/share/applications" \
    "$stage/usr/share/icons/hicolor/1024x1024/apps" \
    "$stage/usr/share/doc/agent-frolic"
cp -a "$work/dist/agent-frolic-core" "$stage/usr/lib/agent-frolic/"
install -m 755 linux/host.py "$stage/usr/lib/agent-frolic/host.py"
install -m 644 VERSION "$stage/usr/lib/agent-frolic/VERSION"
install -m 644 linux/agent-frolic.desktop "$stage/usr/share/applications/agent-frolic.desktop"
install -m 644 linux/agent-frolic.png "$stage/usr/share/icons/hicolor/1024x1024/apps/agent-frolic.png"
install -m 644 LICENSE "$stage/usr/share/doc/agent-frolic/copyright"
install -m 644 NOTICE "$stage/usr/share/doc/agent-frolic/NOTICE"
sed "s/@VERSION@/$version/g" packaging/linux/control > "$stage/DEBIAN/control"

step "Build and verify Debian package"
dpkg-deb --build --root-owner-group "$stage" "$deb" >/dev/null
dpkg-deb --info "$deb" >/dev/null
dpkg-deb --contents "$deb" >/dev/null
printf 'Built %s\n' "$deb"
