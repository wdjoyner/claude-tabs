#!/usr/bin/env bash
# Start claude_tabs.py.
#
#   ./claude-tabs.sh        start it in the background, quietly
#   ./claude-tabs.sh --fg   run it in this terminal, so error messages show
#
# Uses the first Python that has PyQt6 installed: the one in
# ~/claude-tabs-env, then python, then python3.

# Find the folder this script really lives in, even when run by a shortcut.
src="${BASH_SOURCE[0]}"
while [ -L "$src" ]; do
    dir="$(cd -P "$(dirname "$src")" && pwd)"
    src="$(readlink "$src")"
    [[ "$src" != /* ]] && src="$dir/$src"
done
here="$(cd -P "$(dirname "$src")" && pwd)"

# Use the first Python that has PyQt6 installed.
py=""
for candidate in "$HOME/claude-tabs-env/bin/python" python python3; do
    found="$(command -v "$candidate" 2>/dev/null)" || continue
    if "$found" -c "import PyQt6.QtWebEngineWidgets" > /dev/null 2>&1; then
        py="$found"
        break
    fi
done
if [ -z "$py" ]; then
    echo "No Python with PyQt6 was found." >&2
    echo "Install it with:  pip install -r \"$here/requirements.txt\"" >&2
    echo "(see the README), then run this again." >&2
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
