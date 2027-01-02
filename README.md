# claude-tabs for Claude and ChatGPT

A personal PyQt6 browser for macOS and Linux, unaffiliated with Anthropic
or OpenAI. Keep Claude and ChatGPT conversations side by side in the tab
bar. The left pane follows the selected service. Each site uses its own
web sign-in. No API key is needed.

Existing installations keep the same launcher, profile and settings.
Claude opens first on a fresh install. Choose **New ChatGPT** to sign in
on the right. After sign-in, click **Load ChatGPT history after sign-in**
or **Refresh list**. This extra step once per launch prevents the left
pane from starting another sign-in at the same time. If ChatGPT
collapses history, use the menu in the upper left. Resizing the pane can
also help. The app loads each service only when you open a tab for it.

## What it does

- **One chat list, many tabs.** Clicking a chat in the left pane shows it in
  the current tab, as a browser would, or jumps to its tab if it is already
  open. Cmd/Ctrl-click opens it in a new tab.
- **Model in the tab label.** Each tab reads like `Fable 5.2 · Chat title`, and
  the label follows along when you switch models.
- **New chats keep the model.** The app tries to match the current model when
  opening a new chat on the same service. Check the picker before sending.
- **External links.** Links to other sites open in your normal browser.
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

**For ChatGPT, use the method that works for your account.** Try email
here only if it works in a private browser window. Google, Apple and Microsoft
sign-in leave the app for your external browser. Signing in there does
not sign you in here. Accounts requiring those providers may be unable to
sign in. For Claude, try an email link if Google refuses the embedded
browser.

To stop the program, close its window. To get a newer version later, run
`git pull` in the `claude-tabs` folder and start it again.

## Using it

| Action | How |
| --- | --- |
| Show a chat in the current tab | Click it in the left pane |
| Open a chat in a new tab | Cmd/Ctrl-click it in the left pane |
| New Claude tab | **New Claude** or Cmd-Option-C (Mac) or Ctrl-Alt-C (Linux) |
| New ChatGPT tab | **New ChatGPT** or Cmd-Option-G (Mac) or Ctrl-Alt-G (Linux) |
| New tab on the current service | Cmd/Ctrl-T |
| New chat in the current tab | Claude **+ New** in the left pane, or ChatGPT **New chat** in the right pane |
| Transfer text | **Transfer…** or Cmd/Ctrl-Shift-T |
| Close a tab | Toolbar **Close tab**, or Cmd/Ctrl-W |
| Reload a tab | Toolbar **Reload**, or Cmd/Ctrl-R |
| Refresh the chat list | Toolbar **Refresh list**, or Cmd/Ctrl-L |

Saved conversations stay in the service's account history. Tab order and
open tabs are local to each computer. Temporary chats may be lost on close.

## Transfer a proof or a reply to another tab

1. Open the destination conversation and leave its message box empty.
   Return to the source tab and wait for the response to finish.
2. Highlight a passage if desired, then choose **Transfer…**. Choose the
   destination by tab number, service and title.
3. Choose **Selected text**, **Last AI response** or **Loaded conversation**.
   Only available choices appear. Switching choices resets the editable
   preview. Check the text, remove anything private and optionally append
   an instruction such as “Please referee the proof, checking each bound.”
4. Click **Insert draft**. The destination site can now read or save the
   draft. Check the text and any existing attachments before you press
   **Send** yourself. Cancel before inserting to share nothing.

The app transfers plain text once, without using the clipboard or saving
a transfer history. It skips files and images. Loaded conversations include
only messages the page currently renders. Older turns may be missing.
When available, the app uses embedded KaTeX source for equations in replies
and conversations. Check formulas, tables and code indentation in the
preview. If the site changes its markup, try selecting a passage manually.

## Settings

The settings are the constants at the top of `claude_tabs.py`:

| Name | Meaning |
| --- | --- |
| `HOME` | The page a new tab opens |
| `LIST` | The page shown in the left pane |
| `SIDEBAR_WIDTH` | Starting width of the left pane, in pixels |
| `CLAUDE_HOSTS`, `GPT_HOSTS` | Sites the window may visit; everything else goes to your browser |
| `MAX_LABEL` | Longest tab label, in characters |
| `POLL_MS` | How often the tab labels refresh, in milliseconds |
| `SELECT_TRIES` | How many times a new chat tries to switch to the wanted model |

## Known limits

- **Voice.** The app does not grant ChatGPT microphone access. Use text
  input. Claude retains its existing permission behavior.
- **Links between services.** A link from Claude to ChatGPT or vice versa
  opens in your normal browser. Use the toolbar to work inside the app.
- **Tab labels.** The service name appears until the picker is detected
  and briefly while the model is checked again after navigation.

- **It reads the visible model picker on each site.** There is no official hook for the model name
  or for choosing a model, so the script finds the model button on the page.
  If the site's layout changes, the model may vanish from the tab labels, or new
  chats may stop keeping the model, until the picker scripts are updated.
  ChatGPT may show only a mode such as Thinking. The label reflects the
  visible selection, which may differ from the model serving a response. Tabs and the chat list keep working either way.
- **Models in a submenu.** If a model sits inside a submenu of the model menu,
  a new chat may not be able to switch to it.
- **Testing.** Run `python -m unittest test_tabs` with the dependencies
  installed. Offline fixtures cover routing, switching services, tab restore,
  a sample ChatGPT picker, and transfers in both directions. Live sign-in, history, model changes, clipboard
  and downloads need checking on both desktops.
- **The left pane is narrow.** claude.ai shows its small-window layout there,
  with its menu behind a toggle in the upper left. Widen the pane by dragging
  the divider.
- **Human-verification pages.** If either site's "Just a moment..." check never
  clears in this window, use a dedicated browser profile instead.

## License

GPL-3.0; see `LICENSE`. PyQt6, which this script uses, is also GPL-licensed.

## Credits

Written by David Joyner with Claude (Anthropic).
