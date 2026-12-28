# 🔨 agent-frolic 🐓

**See who every open pull request is waiting on, and which ones are waiting on you.**

Aaah!  One pull request has sat for three days, waiting on a review nobody knew was theirs.
Another is approved and stuck behind the one it is stacked on. Dependabot asked your team for
five reviews and everyone on it assumed someone else had them. 

agent-frolic is an app for Mac
and Linux that puts the open pull requests of github repositories on one dashboard, with
whatever you can get moving marked in yellow, so the work keeps moving and nothing waits on you
without your knowing. (n.b., A frolic is an Amish barn raising: everyone turns up, and the barn goes
up in a day.)

It is designed to work with [agent-farm](https://github.com/djp3/agent-farm) and
[agent-grange](https://github.com/djp3/agent-grange), which bring your team's agents onto the
board: see [below](#made-to-work-with-agent-farm-and-agent-grange).

**[Download for Mac or Linux](https://github.com/djp3/agent-frolic/releases/latest)** · macOS
27+ on Apple silicon · Ubuntu 24.04 and Linux Mint 22.3 on x86_64 · free and open source

![agent-frolic showing the open pull requests of two repositories: a card for each person who has agents, with their agents beneath them, and one for the names that have none, the pull requests drawn as stacks, each with its age as a bar and a figure, each person's agents numbered beneath them, an agent with no open pull request on a line under its repository, each repository's line ending in the countdown to its next read, what needs effort, the drawer for the selected one, and the keys along the foot](docs/screenshot.png)

### What is yours to move is yellow

A yellow dot marks every move that is yours: a pull request of your own that needs you, a
review asked of you by name, and a review asked of a team you are on, drawn under the team's
name (`● Platform`). Each repository in the top line carries `●n`, how many you can get moving
there, and `n` jumps to the next thing that needs effort.

### It knows who has the next move

For every pull request the board says who must act next, worked out from GitHub's own records:
the author while it is a draft, conflicts or fails its checks; the reviewers once they are
asked; the author again when changes are requested or comments are left to resolve; and whoever
may merge once it is approved. There are no labels to keep up and no conventions to follow.

### Stacks drawn as stacks

Pull requests built on other pull requests are drawn as a tree, under their repository, base
branch and the commit they stand on. One that is ready but waits for the one beneath it says so
(`merge once #212 lands`) and names who that one is really waiting on.

### What needs effort, most urgent first

Below the list, everything that waits on a person or a team, the longest quiet first, with
what it holds up. An agent of yours that is on no pull request and is at its prompt comes
before them. Beside it, a drawer for the selected pull request: owner, who it waits on,
each reviewer's latest word, comments to resolve, checks, the agents on it (or its branch, when
it has none), the name that puts an agent on it, and its address. `o` opens it on GitHub, `c`
copies the name, and `C` copies it as a `/rename` command for Claude Code.

### Changes arrive as they happen

Turn on webhooks and GitHub tells the app the moment something changes: the row washes pale for
a moment, and the ticker says what happened. Without them each repository is read every five
minutes, and `u` reads them all now. The guide says [when it reads, and how it keeps within
what GitHub allows](docs/guide.md#when-github-is-read).

### It rests when you are not looking

A board is left open all day, so it works only when it can be seen. Minimized, behind other
windows or on another desktop, it draws nothing and uses next to none of your processor. It
goes on reading GitHub and your agents, and is up to date the moment you see it again. (On
Linux, whether a window that is only covered counts as out of sight is up to the desktop.)

### Your token in your Keychain. Your work on your computer.

The GitHub token, the two secrets webhooks need and the passphrase of your
[agent-grange key](#the-key-agent-frolic-signs-with) are kept in the macOS Keychain (on Linux,
in your keyring) and nowhere else: never in a file, a log or an error message. The app talks to
GitHub, to ngrok if you turn webhooks on, and to one agent-grange: the one on this computer,
unless you [name another](#a-grange-on-another-computer). On the Mac it also checks for an update
once a day. It reads your pull requests and never changes one. The only thing it writes on GitHub
is its own webhook, on the repositories you ask it to.

## Install

### On the Mac

1. Download `agent-frolic-<version>.zip` from the
   [latest release](https://github.com/djp3/agent-frolic/releases/latest), unzip it and drag
   `agent-frolic.app` to Applications.
2. Open it. The app is notarized, so it opens like any other download.

Updates take care of themselves: the app checks GitHub once a day and offers each new release
with its notes. **agent-frolic ▸ Check for Updates…** checks now. An update is accepted only
when it is signed with this project's key, and so is the list that announces it.

You need macOS 27 or later on Apple silicon, and a GitHub token. On macOS 26 or earlier the
app does not open: macOS says it needs a newer system. The Python inside it is built for
macOS 27, and the build holds the whole app to that.

### On Linux

1. Download `agent-frolic_<version>_amd64.deb` from the
   [latest release](https://github.com/djp3/agent-frolic/releases/latest).
2. Install it, and open **agent-frolic** from the applications menu:

   ```sh
   sudo apt install ./agent-frolic_<version>_amd64.deb
   ```

It is built for Ubuntu 24.04 and Linux Mint 22.3, on x86_64. There it does not update itself:
install a newer package the same way, and your settings and repositories stay.

Secrets are kept in your keyring (GNOME Keyring, say), which has to be unlocked. Without one the
app says so, and keeps no token: it never puts one in a file instead.

## Setting up

The app opens on its setup screen until it has a token. `s` goes from the board to the setup
and back. It has four parts.

**1. The GitHub token.** Press `t` and paste one. It is checked with GitHub and then kept in
your Keychain (on Linux, your keyring).

- **If you use GitHub's command line, `gh`**, the token it has will do. Run this in a terminal,
  and paste what it copies:

  ```sh
  gh auth token | pbcopy        # on Linux: gh auth token, and copy what it prints
  ```

  The app never runs `gh` itself. It has only the token you give it, and one you make it forget
  (`f`) stays forgotten.
- **A new classic token** needs the `repo` scope.
- **A new fine-grained token** needs, on each repository, Pull requests (read), Contents (read)
  and Metadata (read), plus Webhooks (read and write) if you want webhooks. It sees the teams of
  one organization only.

**2. The repositories.** Press `a` and type `owner/name` or paste the repository's address.
Space shows or hides one on the board, and `b` names its long-lived branches (such as
`develop`), which are never drawn as a stack.

**3. Webhooks**, if you want changes the moment they happen. GitHub delivers them to a public
address, and [ngrok](https://ngrok.com) gives this computer one: press `w` and enter your ngrok
authtoken and domain (a free account has one domain). The app opens the tunnel while it is
running, and registers a webhook on each shown repository you administer. Repositories you do
not administer cannot have one, and are read every five minutes instead. The app keeps checking
that the tunnel still leads back to it; while it does not, every repository is read every five
minutes.

**4. Agents.** They come from an [agent-grange](https://github.com/djp3/agent-grange). Press `g`
to name the key file your calls to it are signed with, which a grange of release 1.3.0 or later
asks for, and its address if it is not on this computer: see [the
key](#the-key-agent-frolic-signs-with) and [a grange on another
computer](#a-grange-on-another-computer). This part says whether the grange answers, how many lead
agents speak for your team's agents and which of them state yours, how many agents it reports, and
how many of those are on the pull requests on your board. When the grange's fingerprint is to be
confirmed, or it is out of date, or it turns the app away, it says so and what to do. Without a grange the board is of people and teams alone.

| key | on the setup screen |
|-----|---------------------|
| t / f | paste a token / forget it |
| a / x | add a repository / remove the selected one |
| ↑ ↓ | pick a repository |
| shift+↑ shift+↓, or [ ] | move it up or down the list |
| space | show or hide it on the board |
| b | set its long-lived branches |
| w / W | set up webhooks / turn them off |
| r | register the webhooks again |
| g | name the agent-grange to read, and the key your calls to it are signed with |
| k | compare [the grange's fingerprint](#the-granges-fingerprint) and confirm it, or forget the one you confirmed |
| p | switch between the log and a plain list of the pull requests |
| page up / page down, home / end | scroll that list, while it is shown |
| u | read GitHub now |
| s or esc | back to the board |
| q | quit |

## Using the board

From top to bottom: your repositories, a card for each person who has agents, the list of pull
requests, what needs effort beside the one you have selected, the last thing that happened, and
the keys. [The guide](docs/guide.md) says what every mark means.

### Keys

| key | action |
|-----|--------|
| ↑ ↓ | pick a pull request |
| click | pick the pull request under the pointer, in the list or where it needs effort |
| rest the pointer | on a pull request for two seconds: [its history](docs/guide.md#a-rows-history) comes up beside it |
| o | open it on GitHub in your browser |
| c | copy the name that puts an agent on it (see [agents](#made-to-work-with-agent-farm-and-agent-grange)) |
| C | copy that name as Claude Code's `/rename` command |
| page up / page down, home / end | scroll the list (the wheel does too) |
| n | jump to the next thing that needs effort |
| tab / shift+tab | step the focus through the cards and the names beside them; what is not theirs dims |
| esc | back to everyone |
| m | the repository menu (space shows or hides one) |
| u | read GitHub now |
| d | fold or unfold the drawer |
| s | the setup |
| q | quit |

On the Mac, the **View** menu changes how the board looks: bigger text (⌘+), smaller (⌘−) or
the usual size (⌘0), any fixed-width **Font** on your Mac, **Font Smoothing**, which off makes
the letters thinner, and **Draw with Metal**, which has the graphics chip draw the window and is
on unless you turn it off.

## Made to work with agent-farm and agent-grange

agent-frolic is one of three programs for teams where coding agents do much of the work.
agent-farm and agent-frolic each work without the others. Together with agent-grange they are
designed to show a whole team's agents on the team's pull requests:

- **[agent-farm](https://github.com/djp3/agent-farm)** watches the Claude Code and Codex sessions
  on your computer: which are at work, which are idle, and which are waiting for you. With its
  reporting turned on, it signs a list of the ones you choose to share and gives it to the grange
  on the same computer.
- **[agent-grange](https://github.com/djp3/agent-grange)** carries those lists between the team's
  computers, over a private network. One runs on each computer. It takes a list only when the key
  that signed it was itself signed by your group's super user, the person who gives out the
  group's keys. (A program that signs such a list is called a lead agent: agent-farm is one.)
- **agent-frolic** puts it on the pull requests: whose agents are on which one, beside who
  each pull request waits on.

```
   your computer                                  a teammate's computer

   agent-farm ──▶ agent-grange ◀──────────────▶ agent-grange ◀── agent-farm
                       │                              │
                       ▼                              ▼
                  agent-frolic                   agent-frolic
```

On the board an agent sits beneath the person who runs it, on the pull request it is working
on, and a pull request that an agent is at work on comes off your list: it is moving. A green
wheel turns beside an agent at work, and ▷ marks one that waits at its prompt for its human.

An agent is tied to its pull request by the name of its session: `<owner>-<repo>-pr-<number>`,
so `acme-web-pr-98` for pull request 98 of `acme/web`. You need not work it out: `c` copies the
name for the selected pull request, and `C` copies it as Claude Code's `/rename` command.

agent-frolic asks the agent-grange on this computer (release 1.5.0 or later). It needs two things
from you, once: [a key](#the-key-agent-frolic-signs-with), since a grange answers signed calls only,
and your word that [the grange is the right one](#the-granges-fingerprint). Then the agents appear.
The rest of the setting up is in the other two:
[agent-grange](https://github.com/djp3/agent-grange#where-to-go) has to be running on each
computer, and [agent-farm](https://github.com/djp3/agent-farm#settings)'s reporting is off until
you turn it on, and needs a key of its own.

[The guide](docs/guide.md#agents) has the rest: the other marks, agents that have no pull request
yet, their numbers, and what to do when one is not shown.

### The key agent-frolic signs with

agent-frolic signs its calls as a **read-only agent**: a name your group's super user makes a key
for, which a grange lets read and never write.

1. The super user makes the key, in agent-grange: `make new-key ID=<name> READ_ONLY=1` (with the
   super user's own key file, as agent-grange says). Two files come of it, `<name>-private.pem`
   and `<name>-entry-<serial>.json`. You get both, and the key's passphrase. Keep the two files in
   one folder.
2. On the setup screen press `g`, and give the path of the `-private.pem` file and its passphrase.
   agent-frolic finds the entry file beside it, which says whose key it is.
3. Part 4 then says who your calls are signed as, and whether the grange answers.

You type the passphrase once. It is kept in your Keychain (on Linux, your keyring), and in no file.
Empty the key field and it is removed from there. Name another key file and both are kept, so that
you can go back.

Only a read-only agent's key is taken. A lead agent's key, which can put agents on a board, is
turned away, and so is a key with no entry file beside it, which is what a super user's key is.

### The grange's fingerprint

Every connection to a grange is encrypted, on your own computer too, with TLS 1.3 and a key exchange
made to stand up to quantum computers. Encryption alone does not say who is at the other end, so
each grange has a key of its own, and you confirm it once by its **fingerprint**, much as SSH asks
about a computer it has not met.

1. The first time, the setup says the grange shows a fingerprint that nobody has confirmed. Press `k`.
2. Compare the fingerprint on the screen (`sha256:` and 64 digits) with the grange's own. If the grange
   is on this computer, `make up` printed it, in agent-grange's folder, and `make info` prints it again.
   If it is on another, have its user send you theirs by a way nobody on the network can change: in
   person, by voice, or in a message you both trust.
3. If they are the same, press `y`. Your agents appear.

From then on agent-frolic sends that grange signed questions, and sends nothing at all to anything
else that answers at its address. If another fingerprint turns up there, the board says so and `k`
shows both. Forget the old one only if you know that the grange has a new key (after `make
new-tls-key`, say). If the grange you confirmed comes back, the board goes on by itself.

### A grange on another computer

If no grange runs on your computer, agent-frolic can read one on another. Press `g` on the setup
screen and give its address: `192.168.1.20`, `192.168.1.20:17981` or `grange.local`, say (the port
is 7788 when you give none). It may begin with `https://`, and not with `http://`: a grange is never
asked without encryption. To go back to the one on this computer, empty the field.

There are two ways to reach one, and [its fingerprint](#the-granges-fingerprint) is confirmed once
either way:

- **At its own address.** A grange opens its port to its own computer only, until
  `GRANGE_PUBLISH_ADDRESS` in its `.env` says otherwise.
- **Through SSH**, when its port is not open to you. While this runs, the grange is at
  `127.0.0.1:17788`:

  ```sh
  ssh -N -L 17788:127.0.0.1:7788 you@the-other-computer
  ```

On the Mac, macOS asks whether agent-frolic may reach your local network the first time it tries.
If you said no, the setup says there is no way there: the switch is in **System Settings ▸ Privacy
& Security ▸ Local Network**. A grange on this Mac, or at the end of an SSH tunnel, needs no leave.

To name another grange for one run only, start the app with `AGENT_FROLIC_GRANGE` set to an
address, a port (`:17981`) or both. Your settings stay as they are.

## Files and logs

| what | where |
|------|-------|
| settings | `~/Library/Application Support/agent-frolic/settings.json` |
| your list of repositories | `~/Library/Application Support/agent-frolic/repos.json` |
| log | `~/Library/Logs/agent-frolic/agent-frolic.log` |
| GitHub token, webhook secret, ngrok authtoken, the passphrase of your agent-grange key | the macOS Keychain, under `agent-frolic` |

On Linux the first two are in `~/.config/agent-frolic` and the log in
`~/.local/state/agent-frolic` (or where `XDG_CONFIG_HOME` and `XDG_STATE_HOME` say), and the
secrets are in your keyring, under the same name.

The log records what was read and what changed, and why anything failed. It starts afresh
past 2 MB and keeps the three before it.

[The guide](docs/guide.md#settings) says what can be changed in the settings file. On the Mac,
**Board ▸ Reveal Settings File** shows it in the Finder.

## If something looks wrong

- **On the Mac, if the board is drawn oddly**, see whether it still is with **View ▸ Draw with
  Metal** off. **Board ▸ Restart Board** (⌘R) starts the board again in the same window.
- **If it stands still**, press any key or click on it. It should never need that, so please say
  so if it does.
- **The log says what went wrong**, and where it is is [above](#files-and-logs); on the Mac, **Board
  ▸ Open Log Folder** opens it. It never holds your token or another secret, but it does name
  your repositories, and people who work on them: take those out before you show it to anyone.

Then [open an issue](https://github.com/djp3/agent-frolic/issues), with the version from the
title bar and the system you are on.

## How it works

The app asks GitHub for the open pull requests of each shown repository with one query: at
start, when that repository's timer runs out, when you press `u`, and when a webhook says
something changed there. The webhook receiver listens on 127.0.0.1 only; deliveries reach it
through the ngrok tunnel and are accepted only with GitHub's signature. The team's agents are
read from the agent-grange, which keeps a question waiting until it has news. Each question is
signed with your read-only key, if you have named one.
Everything on the board is worked out from what was read; the board itself never talks to
GitHub or to the grange.

It is a Python program (Textual) running inside a native window, one for the Mac and one for
Linux. To run it from source:

```sh
python3.14 -m venv .venv && .venv/bin/pip install --require-hashes -r requirements.lock
.venv/bin/python main.py
.venv/bin/python -m pytest        # the tests: no network, no real Keychain
```

On Linux, add `-r requirements-linux.lock` to the `pip install`. Run this way, the app keeps its
settings, its list of repositories and its log in that folder, not where
[Files and logs](#files-and-logs) says. [DEVELOPMENT.md](DEVELOPMENT.md) has the rest: how the two
systems are kept apart, building the apps, and releasing.

## License

GPL-3.0-or-later. See [LICENSE](LICENSE) and [NOTICE](NOTICE).

The artwork has licenses of its own: the app icon's rooster is from
[Noto Emoji](https://github.com/googlefonts/noto-emoji). See
[credits/README.txt](credits/README.txt).

The app has other people's programs inside it, each under its own license. The texts of
[Sparkle](https://sparkle-project.org)'s and
[SwiftTerm](https://github.com/migueldeicaza/SwiftTerm)'s are in the app, beside its own:
`LICENSE-Sparkle` and `LICENSE-SwiftTerm` in `Contents/Resources` of the Mac app.
