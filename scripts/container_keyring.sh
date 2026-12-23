#!/usr/bin/env bash
set -euo pipefail

fail() {
    printf 'container_keyring: %s\n' "$*" >&2
    exit 1
}

if [[ ! -r /etc/os-release ]]; then
    fail "cannot identify this Linux distribution; expected Debian or Ubuntu"
fi
# shellcheck disable=SC1091
. /etc/os-release
case " ${ID:-} ${ID_LIKE:-} " in
    *" debian "*|*" ubuntu "*) ;;
    *) fail "unsupported distribution '${ID:-unknown}'; expected Debian or Ubuntu" ;;
esac

command -v apt-get >/dev/null 2>&1 || fail "apt-get is required"
[[ -t 0 && -t 1 ]] || fail "run this script from an interactive terminal"
[[ -n "${HOME:-}" ]] || fail "HOME is not set"

if (( EUID == 0 )); then
    apt=(apt-get)
else
    command -v sudo >/dev/null 2>&1 || fail "run as root or install sudo"
    apt=(sudo apt-get)
fi

"${apt[@]}" update
"${apt[@]}" install -y dbus dbus-x11 gnome-keyring libsecret-tools

keyring_dir="${HOME}/.local/share/keyrings"
mkdir -p "$keyring_dir"
chmod 700 "$keyring_dir"

printf '\nStarting a private D-Bus session for GNOME Keyring.\n'
printf 'Enter the GNOME Keyring password when prompted; input will not be echoed.\n'
printf 'After the shell opens, start the app there. Type exit when finished.\n\n'

exec dbus-run-session -- bash -c '
    set -eu
    read -r -s -p "Keyring password: " keyring_password
    printf "\n"

    if ! keyring_environment=$(printf "%s\n" "$keyring_password" |
        gnome-keyring-daemon --unlock --components=secrets); then
        unset keyring_password
        printf "Could not unlock GNOME Keyring; check the password and try again.\n" >&2
        exit 1
    fi
    unset keyring_password

    if [[ -n "$keyring_environment" ]]; then
        eval "$keyring_environment"
    fi
    unset keyring_environment

    printf "GNOME Keyring session is ready. Start the app from this shell.\n"
    exec bash -i
'
