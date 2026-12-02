#!/bin/sh
# Starts the game: ./play.sh
# On the first run it installs uv, which downloads the right Python and
# everything the game needs. Later runs start straight away.
# Extra arguments are passed on, e.g. "./play.sh view --edit --map mymap".
set -e
cd "$(dirname "$0")"

if [ ! -f pyproject.toml ]; then
    echo "The game's files are not here. Extract the whole ZIP first, then run ./play.sh from the folder it made." >&2
    exit 1
fi

if ! command -v uv >/dev/null 2>&1; then
    echo "Installing uv, the tool that runs the game. This happens only once."
    if command -v curl >/dev/null 2>&1; then
        curl -LsSf https://astral.sh/uv/install.sh | sh || true
    elif command -v wget >/dev/null 2>&1; then
        wget -qO- https://astral.sh/uv/install.sh | sh || true
    else
        echo "Cannot install uv: neither curl nor wget is installed. Install one of them (for example with your package manager) and run ./play.sh again." >&2
        exit 1
    fi
    PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"
    if ! command -v uv >/dev/null 2>&1; then
        echo "uv could not be installed, so the game cannot start. Check your internet connection and run ./play.sh again. See GETTING_STARTED.md, section \"Problems\"." >&2
        exit 1
    fi
fi

# Offers once to add the game to the app menu and the Desktop. The answer
# is remembered; without a terminal to ask in, nothing is added.
ASKED="${XDG_CONFIG_HOME:-${HOME:?}/.config}/sch5n/shortcuts-asked"
if [ "$(uname)" = Linux ] && [ ! -f "$ASKED" ] && [ -t 0 ] && [ "$#" -eq 0 ]; then
    printf 'Add the game to your apps menu? [y/N] '
    read -r menu || menu=n
    printf 'Add a shortcut to your Desktop? [y/N] '
    read -r desk || desk=n
    mkdir -p "$(dirname "$ASKED")"
    echo "menu=$menu desktop=$desk" > "$ASKED"
    case "$menu$desk" in
        *[yY]*) ;;
        *) echo "No shortcuts added. ./install-desktop.sh adds them later." ;;
    esac
    case "$desk" in
        y | Y | yes | Yes)
            ./install-desktop.sh --desktop || true
            case "$menu" in
                y | Y | yes | Yes) ;;
                *) rm -f "${XDG_DATA_HOME:-$HOME/.local/share}/applications/sch5n.desktop" ;;
            esac
            ;;
        *)
            case "$menu" in
                y | Y | yes | Yes) ./install-desktop.sh || true ;;
            esac
            ;;
    esac
fi

exec uv run --no-dev --python 3.15 sch5n "$@"
