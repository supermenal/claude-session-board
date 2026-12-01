# Claude Code Session Board

One window that shows every Claude Code session open on your Mac, and tells you which ones
**need you**, which are **still working** and which are **done**.

![The board in action: sessions finish, ask for input and move between columns](docs/session-board-demo.gif)

## Why

Once you run more than three or four Claude sessions at once, you lose track. A tab finishes
and nobody notices. Another one sits for an hour waiting for a yes. You click through every
terminal tab to find the one you wanted. The board puts all of them on one screen, sorted by
what to do next.

## What you get

- **Four columns**: red Needs you, blue Running, green Done, grey Parked. Cards move by themselves.
- **One click to jump**: Go to tab brings that iTerm tab to the front.
- **Search**: press Cmd+F (or /) and type a few letters of a tab's name, project or last message. Enter goes to the tab, or resumes it if it is parked.
- **New until you look**: a finished card says NEW until you open its tab or click Checked, then it fades.
- **Park**: closes a tab you are not using and keeps a card. Resume reopens the same conversation.
- **Delete**: closes the tab and leaves no card, in one click (from any column but Running).
- **Your names win**: rename a tab in iTerm (double-click its title) and the card takes that name, even after Park and Resume.
- **Your week**: a strip shows which projects used the most of your Claude week, in %. Click it
  for the biggest tabs and the split by model.
- **Alerts** (optional): a Mac notification when a session finishes or needs you.
- **Safe across restarts**: when you restart your Mac, every open session lands in Parked, ready to resume.
- **Two views**: Kanban (above) or one card per project (below). Drag cards to rank them.

![The board in Projects view](docs/board-projects.png)

## Install (2 minutes)

You need a Mac, **Claude Code** in the terminal, **iTerm2** and **Google Chrome**.

**Easiest: let Claude do it.** Open Claude Code in iTerm and paste:

> Install the Claude Code Session Board from https://gitlab.archipel-web.com/acquisition/claude-session-board : clone it into ~/claude-session-board, run ./install.sh and tell me what it says.

(If cloning asks for a login, download the ZIP from that page instead, unzip it into your
home folder as `claude-session-board`, and ask Claude to run `./install.sh` in it.)

**Or by hand**, in iTerm:

```
git clone https://gitlab.archipel-web.com/acquisition/claude-session-board.git ~/claude-session-board
~/claude-session-board/install.sh
```

The board opens straight away. Later, press **Cmd+Space**, type **Session Board** and press
Enter. To keep it in your Dock, open Finder > Go > Home > Applications and drag
**Claude Code Session Board** onto the Dock.

The first time you click Go to tab, macOS asks whether the board may control iTerm. Click OK.
To get alerts, click **Alerts off** in the header and allow notifications.

## How a card picks its column

- **Running**: Claude is working.
- **Needs you**: Claude stopped and is waiting for you (a permission prompt, a question it asked, or a tab you just opened and have not typed in yet).
- **Done**: Claude finished and asked nothing. It shows NEW until you have looked at it.
- **Parked**: you closed the tab with Park, or the tab closed (restart, iTerm quit).

Claude got it wrong? Drag the card between Needs you and Done, or use the buttons on the card.

**Tip:** add this line to `~/.claude/CLAUDE.md` and Claude will flag the cards where you have
something to do, with the action shown on the card:

```
When I have to do something myself, put it on its own line starting with "You need to:".
```

## Group sessions your way (optional)

Out of the box, sessions are grouped by the folder Claude was started in. To group them into
your own projects with colours and emoji, ask Claude Code:

> Set up my Session Board projects. Copy ~/claude-session-board/projects.example.json to
> ~/.claude/session-board/projects.json and fill it with these projects: ...

Each project has a `name`, a `hint` (what it is about), the folders that belong to it (`cwd`),
an `area` (`work` or `personal`), an `icon` (emoji) and a `color`. Sessions started outside
those folders are sorted by their title, using Claude Haiku through your own Claude Code (a
tiny amount of usage). Projects listed in `private_projects` show their sessions as
"Private session" on screen. `new_tab` sets the label and the start folder of the
New Claude tab button.

## Show your weekly limit (optional)

The week strip can also show how much of your weekly limit you have used, and start the week
when your limit resets. Claude Code only tells this to your status line, so ask Claude Code:

> Add this line to my status line script, right after it reads its input into `input`:
> `echo "$input" | ~/claude-session-board/board/limits-tap.sh`

Without it, the strip still shows the split, counted from Wednesday 12:00. The split is an
estimate from API prices per model: Anthropic does not publish how the weekly limit counts.

## Privacy

Everything stays on your Mac. The board reads Claude Code's own list of sessions and their
transcripts in `~/.claude`, and serves the page only to your own computer (127.0.0.1). The only
thing that leaves your Mac is the project sorting above, and only if you set up projects.

## Update, uninstall, help

- **Update**: `cd ~/claude-session-board && git pull && ./install.sh`
- **Uninstall**: `~/claude-session-board/uninstall.sh`, then delete the folder. Your Claude sessions are not touched.
- **Settings and board memory** live in `~/.claude/session-board/`.
- **Something looks wrong**: the log is `~/.claude/session-board/board.log`. Ask Claude Code to read it.
- **Not on iTerm2?** The board still lists your sessions, but Go to tab, Park, Resume and New tab only work with iTerm2.
