#!/usr/bin/env bash
# Start claude_tabs.py.
#
#   ./claude-tabs.sh        start it in the background, quietly
#   ./claude-tabs.sh --fg   run it in this terminal, so error messages show
#
# Uses the Python in ~/claude-tabs-env if that environment exists,
# otherwise python3 (or python).

# Find the folder this script really lives in, even when run by a shortcut.
src="${BASH_SOURCE[0]}"
while [ -L "$src" ]; do
    dir="$(cd -P "$(dirname "$src")" && pwd)"
    src="$(readlink "$src")"
    [[ "$src" != /* ]] && src="$dir/$src"
done
here="$(cd -P "$(dirname "$src")" && pwd)"

if [ -x "$HOME/claude-tabs-env/bin/python" ]; then
    py="$HOME/claude-tabs-env/bin/python"
else
    py="$(command -v python3 || command -v python)"
fi
if [ -z "$py" ]; then
    echo "No Python found. See the README for install steps." >&2
    exit 1
fi

# On Linux, Anaconda can point Qt at keyboard files that do not exist,
# which crashes the program at startup. Use the system's files instead.
if [ "$(uname)" = "Linux" ] && [ -d /usr/share/X11/xkb ]; then
    export XKB_CONFIG_ROOT=/usr/share/X11/xkb
fi

if [ "$1" = "--fg" ]; then
    exec "$py" "$here/claude_tabs.py"
fi

nohup "$py" "$here/claude_tabs.py" > /dev/null 2>&1 &
echo "Claude Tabs started (process $!). To stop it, close its window."
