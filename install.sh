#!/bin/sh
# Install the pinned NLMacro beta for the current user, without sudo or FUSE.
set -eu

fail() {
    printf 'NLMacro Beta: %s\n' "$1" >&2
    exit 1
}

main() {
    umask 077
    version='0.1.5-beta.30.1'
    expected='396797b9cfed907034d8332510e46439fd0c3c25ee1cf99b73b7e5630486e539'
    asset='NLMacro-Beta-x86_64.AppImage'
    url="https://github.com/nonezy/NLMacro/releases/download/v$version/$asset"

    [ "$(uname -s)" = Linux ] && [ "$(uname -m)" = x86_64 ] ||
        fail 'This AppImage requires Linux x86_64.'
    [ "$(id -u)" != 0 ] || fail 'Run as your regular user without sudo.'
    for tool in curl sha256sum mktemp; do
        command -v "$tool" >/dev/null 2>&1 || fail "Please install $tool first."
    done
    case "${HOME:-}" in
        /*) ;;
        *) fail 'HOME must be an absolute path.' ;;
    esac
    case "${XDG_DATA_HOME:-}" in
        /*) ;;
        *) XDG_DATA_HOME="$HOME/.local/share" ;;
    esac
    export XDG_DATA_HOME
    mkdir -p -- "$XDG_DATA_HOME"
    work=$(mktemp -d "$XDG_DATA_HOME/.nlmacro-install.XXXXXXXX")
    trap 'rm -rf -- "$work"' 0
    trap 'exit 1' HUP INT TERM
    image="$work/$asset"

    printf 'Downloading NLMacro Beta %s…\n' "$version"
    curl -q -fsSL --proto '=https' --proto-redir '=https' --retry 3 \
        --connect-timeout 15 --max-time 900 --output "$image" "$url" ||
        fail 'Download failed. Check your connection and try again.'
    actual=$(sha256sum < "$image")
    [ "${actual%% *}" = "$expected" ] ||
        fail 'SHA-256 mismatch. The downloaded file will not be run.'
    printf 'SHA-256 OK\n'
    chmod 700 "$image"
    TMPDIR="$work" "$image" --appimage-extract-and-run --install
    printf 'Open NLMacro Beta from your application menu.\n'
}

main "$@"
