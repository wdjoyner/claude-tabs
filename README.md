# claude-tabs

An unofficial, personal tool, not affiliated with Anthropic. You can use Claude in tabs now :-)

`claude_tabs.py` is a small Claude-only browser: one chat list on the left,
tabbed chats on the right, and each tab labeled with the model it is using.

```
+-----------+--------------------------------------------------+
| New chat  Close tab  Reload  Refresh list                    |
+-----------+--------------------------------------------------+
|           | Fable 5.2 · Baseball book | Opus 5.6 · Referee | |
| chat list +--------------------------------------------------+
|           |                                                  |
| (click a  |              the chat in this tab                |
|  chat to  |                                                  |
|  open it) |                                                  |
+-----------+--------------------------------------------------+
```

## What it does

- **One chat list, many tabs.** Clicking a chat in the left pane shows it in
  the current tab, as a browser would, or jumps to its tab if it is already
  open. Cmd/Ctrl-click opens it in a new tab.
- **Model in the tab label.** Each tab reads like `Fable 5.2 · Chat title`, and
  the label follows along when you switch models.
- **New chats keep the model.** A new chat starts with the model of the tab you
  were in.
- **Claude only.** Links to other sites open in your normal browser.
- **Downloads ask where to save.** A download opens the usual "Save As"
  window, starting in the folder you used last.
- **Refresh the list.** The chat list does not update by itself; the
  **Refresh list** button reloads it.
- **Remembers things.** Your sign-in and your open tabs come back after a restart.

## Install

You need Python 3.9 or later, and git to get the files:

```
git clone https://github.com/wdjoyner/claude-tabs
cd claude-tabs
```

Then install the two packages it needs.

macOS:

```
pip install -r requirements.txt
```

Linux (a virtual environment avoids the "externally managed" pip error):

```
python3 -m venv ~/claude-tabs-env
~/claude-tabs-env/bin/pip install -r requirements.txt
```

If the `venv` line fails and mentions `ensurepip`, run
`sudo apt install python3-venv` and repeat it.

On a Wayland desktop (most current Linux desktops), copying needs one more
package:

```
sudo apt install wl-clipboard
```

There, text copied in the window (a copy button, Ctrl+C, the right-click menu)
may never reach the desktop's clipboard, so the program hands it to the
desktop's own clipboard command, `wl-copy`, which that package provides.

## Run

The launcher starts it in the background, quietly, and keeps it running after
the terminal closes:

```
./claude-tabs.sh
```

To run it in the terminal instead, so that error messages show:

```
./claude-tabs.sh --fg
```

The launcher uses the first Python that has PyQt6 installed: the one in
`~/claude-tabs-env`, then `python`, then `python3`. You can also start the
program directly with `python claude_tabs.py`.

### Linux with Anaconda

If the program crashes at startup with lines like

```
xkbcommon: ERROR: failed to add default include path .../anaconda3/share/X11/xkb
qt.qpa.wayland: failed to create xkb context
Segmentation fault
```

Anaconda is pointing Qt at keyboard files that do not exist. The launcher
already works around this. To start the program directly, use:

```
XKB_CONFIG_ROOT=/usr/share/X11/xkb ~/claude-tabs-env/bin/python claude_tabs.py
```

Sign in with the email-link option. Google sign-in often refuses embedded
browsers such as this one.

To stop the program, close its window. To get a newer version later, run
`git pull` in the `claude-tabs` folder and start it again.

## Using it

| Action | How |
| --- | --- |
| Show a chat in the current tab | Click it in the left pane |
| Open a chat in a new tab | Cmd/Ctrl-click it in the left pane |
| New chat in a new tab | Toolbar **New chat**, or Cmd/Ctrl-T |
| New chat in the current tab | **+ New** in the left pane's own menu |
| Close a tab | Toolbar **Close tab**, or Cmd/Ctrl-W |
| Reload a tab | Toolbar **Reload**, or Cmd/Ctrl-R |
| Refresh the chat list | Toolbar **Refresh list**, or Cmd/Ctrl-L |

A chat you close or replace is not lost. It stays in the chat list.

## Settings

The settings are the constants at the top of `claude_tabs.py`:

| Name | Meaning |
| --- | --- |
| `HOME_URL` | The page a new tab opens |
| `SIDEBAR_URL` | The page shown in the left pane |
| `SIDEBAR_WIDTH` | Starting width of the left pane, in pixels |
| `ALLOWED_HOSTS` | Sites the window may visit; everything else goes to your browser |
| `MAX_LABEL` | Longest tab label, in characters |
| `POLL_MS` | How often the tab labels refresh, in milliseconds |
| `SELECT_TRIES` | How many times a new chat tries to switch to the wanted model |

## Known limits

- **It reads claude.ai's page.** There is no official hook for the model name
  or for choosing a model, so the script finds the model button on the page.
  If the site's layout changes, the model may vanish from the tab labels, or new
  chats may stop keeping the model, until `MODEL_JS` and `SELECT_JS` near the
  top of the file are updated. Tabs and the chat list keep working either way.
- **Models in a submenu.** If a model sits inside a submenu of the model menu,
  a new chat may not be able to switch to it.
- **Lightly tested.** It has been run on one Mac and one Ubuntu-based Linux
  laptop.
- **The left pane is narrow.** claude.ai shows its small-window layout there,
  with its menu behind a toggle in the upper left. Widen the pane by dragging
  the divider.
- **Human-verification pages.** If claude.ai's "Just a moment..." check never
  clears in this window, use a dedicated browser profile instead.

## License

GPL-3.0; see `LICENSE`. PyQt6, which this script uses, is also GPL-licensed.

## Credits

Written by David Joyner with Claude (Anthropic).
