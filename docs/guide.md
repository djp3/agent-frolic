# The agent-frolic guide

What everything on the board means, and the rules behind it. [The README](../README.md) says what
the app is for, how to install it and how to set it up.

- [The board](#the-board), from top to bottom
- [Reading a row](#reading-a-row): every mark, and the age
- [A row's history](#a-rows-history)
- [Teams](#teams)
- [Who has the next move](#who-has-the-next-move)
- [When GitHub is read](#when-github-is-read)
- [Agents](#agents): their marks, their names and their numbers
- [Settings](#settings)

## The board

From top to bottom:

- **The top line**: every repository in your list, the ones on screen underlined, each with
  `●n` (what you can get moving there) and `○n` (other people and teams something there waits
  on).
- **The cards**: you first, then everyone else who has agents, each with their agents beneath
  their name. After them come the names of those who have no agents, one under another: the
  teams you are on that something waits on, then whoever holds up a pull request you wrote or
  have an agent on, the longest wait first. A yellow dot means something there is yours to act
  on.
  - Someone with no agents whose wait is not yours to chase has no place there. That is the
    author whose own pull request waits on them, and the reviewer of somebody else's. They are
    still in the list, in what needs effort, and in the `○n` counts.
  - The names never take room from your agents. They stand as tall as the cards already are,
    five to a column at the most. When the window is too narrow for them all, the last ones
    give way and a line says how many (`3 more`).
- **The list**, in two columns. On the left, who: owner, state, and who it waits on. On the
  right, the tree: repository, base branch, commit, then the pull requests in stack order, each
  with its reviews, checks, progress and age. Each repository's line ends in its own timer:
  a thin bar whose white is the time left until that repository is next read, and after it
  the minutes left, counted up to nought (`-4m`).
- **The band**: what needs effort, and the drawer for the selected pull request.
- **The ticker**: the last thing that happened.
- **The foot**: the keys, each lit, with what it does beside it. In a narrow window the least
  needed are left out; the way to the setup and the way out always stay.

The title bar reads 🐓 agent-frolic and the version, then one 🔨 for each repository being
watched (on screen, with a token GitHub has accepted), so the Dock, Mission Control and the
window switcher show how many the board is keeping an eye on.

## Reading a row

Each pull request starts with one mark for where it is in its review:

| mark | meaning |
|------|---------|
| ◌ | a draft |
| ⚠ | it has a merge conflict |
| ○ | open, and no review has been asked |
| ◔ | in review |
| ↻ | a re-review has been asked of everyone who reviewed before |
| ✗ | changes requested |
| ✓ | approved, or reviewed with nothing left to do |
| ▲ | ready to merge |

The **review** column shows each reviewer's trail, oldest first, then their name:

| mark | that reviewer |
|------|---------------|
| ✓ | approved |
| ✗ | asked for changes that are not all resolved yet |
| ● (green) | asked for changes, and everything they raised is resolved |
| ◇ | left comments that are still to resolve |
| ◆ | left comments, and none is left to resolve |
| ◔ | has been asked, and has not answered |
| ⣾ (turning) | is Copilot, asked and not answered yet: it is reviewing now |
| – | had their review dismissed |

`◇2` at the end of the column counts the comments still to resolve on the pull request.

Copilot sets to work the moment it is asked, so while its review is awaited its mark turns, as
an agent's does while it works: in this column, before its name where the pull request waits
on it, by its name among the cards at the top, and in the drawer, which says "reviewing". Where
the pull request waits on it and among the cards the wheel is green and a green light runs
through its name, as for an agent at work. (It is named among the cards while it reviews a
pull request you wrote or have an agent on.) GitHub says only that Copilot was asked, not how far along it
is: the wheel turns until its review arrives.

The **ci** column is `✓` when the checks pass, `✗` when they fail, `…` while they run, `·`
when there are none, and `$` when GitHub did not run them because the account could not pay
for them, which is nobody's to fix in the code.

**Age** is how long since the pull request last changed: a thin bar, then the figure in days
and hours (`128d 11h`, `21h`, and `0h` within the hour). The bar fills from the left, in
violet, a quarter of it each for minutes, hours, days and weeks, and is full at three months.
Within the hour, where the figure is `0h` throughout, the bar still tells roughly how long:
none of it is filled for the first four minutes, one cell until a quarter of an hour, two
until the hour. A narrowing window gives up progress first, then the age's bar, then its
figure. A repository's line keeps its bar and its countdown for as long as they fit there.

The column is time from an event or to one, and the filled part of a bar is anchored at the
event. A pull request's starts at its last change, at the left, and grows away from it. A
repository's ends at its next read, at the right, and shrinks toward it: when it is gone and the
figure is `0m`, the repository is read again. The two time different things, so they are not
one color: an age is violet, a repository's timer white.

## A row's history

Leave the pointer on a pull request for two seconds, on any of its lines in the list or on its
line where it needs effort, and its history comes up beside it:

```
╭──────────────────────────────────────────────────────────────────────────╮
│ #12 GraphQL client                                                       │
│ time          event                            status                    │
│ Nov 10 09:00  ○ you opened it                                            │
│ Nov 12 10:00  ◔ you asked bob to review                                  │
│ Nov 12 10:05  ◇ bob commented                  5 comments, 3 to resolve  │
│ Nov 13 15:00  ◔ you asked bob to review again  no answer yet             │
│        14:00  ✓ latest commit b1b2c3d          checks pass               │
│          now  ↻ re-review asked                waits on bob to re-review │
╰──────────────────────────────────────────────────────────────────────────╯
```

Each line begins with the mark that stands for it on the row, so the row's marks can be read
off it, each with when it came about and what came of it:

- when the pull request was opened, and each time it was made a draft or marked ready;
- each time someone was asked to review, and whether they have answered;
- each step of each reviewer's trail, with the comments begun in it and how many of those are
  still to resolve;
- its latest commit, under the mark of the checks that ran on it;
- last, how it stands now, and who it waits on.

Times are by your computer's local clock: the hour alone for today, and with its day before that.

- **It waits two seconds** so that a pointer on its way across the board brings nothing up.
  Each move starts them over.
- **It stays** while the pointer is on that pull request, and goes when the pointer leaves it.
- **It leaves the row in sight**: it goes under the row, or over it where there is no room
  under.
- **A key, a click or a turn of the wheel puts it away** until the pointer moves again.

It is GitHub's record, so it is as old as the last reading. A long history keeps how it began
and its latest lines, and says how many are left out between.

## Teams

A review asked of a team you are on is yours to give, so it is drawn as yours, under the
team's name, and the team is named among the cards, first of the names that have no agents. It
is under the team's name there and under nobody else's: one request is one job. A team you are not on reads `team/slug` and is
someone else's. So is a request to your own team on a pull request you wrote, since GitHub
does not let you review your own.

The app asks GitHub only which teams you are on, never who else is on them, once when the
token is accepted and again on `u`. The list is kept in memory and written to no file.

## Who has the next move

The rule, checked top to bottom. The first line that fits decides.

| what GitHub shows | who must act | their move |
|-------------------|--------------|------------|
| it is a draft | the author | finish the draft |
| it has a merge conflict | the author | resolve the conflict |
| its checks are failing | the author | fix the checks |
| reviewers were asked and have not answered | those reviewers | review, or re-review |
| its checks are still running | nobody | |
| changes were requested, or comments are left to resolve | the author | resolve them |
| it is approved, or nothing is left to do | the author | merge (after the one it is stacked on) |
| nobody was asked and nobody has reviewed | the author | request a review |

Someone whose pull request comes from a fork can neither merge nor ask for a review, so those
two moves pass to the repository's maintainer. When an organization owns the repository and
your access there lets you make the move, it is yours: it shows as "you @ Acme" (the
organization's name) with the yellow dot.

## When GitHub is read

Turn on webhooks and GitHub tells the app the moment something changes; the row washes pale
for a moment and the ticker says what happened. When GitHub says which pull request changed
(a review asked for or given, a comment, a check, new commits), that one is read on its own,
within seconds: it costs a small part of what reading the repository does, so the board keeps
up with a review as it goes. What names no pull request (a push to a branch, a branch made or
deleted) has the whole repository read, in its turn. All the reads GitHub's messages ask for
are held to half of what GitHub allows the token in an hour, shared among the repositories
shown, so a busy run of checks cannot use it up.

Each repository also has a timer of its own: one GitHub sends no webhooks for is read again
every five minutes, and one it does, every half hour, to catch a delivery that never came.
Any read of the whole repository starts its timer again, and `u` reads them all now.

The half hour is for a repository whose webhook can be relied on. It is back to five minutes
while its last read failed, while GitHub is still working out whether a pull request there can
merge (it sends no webhook when it knows), and while the tunnel does not lead back to the app.
After the computer has slept, the repositories with webhooks are read at once: what GitHub sent
meanwhile reached nobody.

## Agents

On the board an agent sits beneath the person who runs it, on the pull request it is working
on, and a pull request that an agent is at work on comes off your list: it is moving. Someone
the pull request does not wait on, who has an agent on it all the same, is listed after those
it waits on, in fainter ink.

| mark | that agent |
|------|------------|
| ⣾ (turning, green) | is at work |
| ⣾ (turning, white) | is idle, and waits on a command it started that is still running: a test run, a watch on the checks |
| ▷ | is at its prompt: it has asked its human something, or it is idle and the pull request's next move is its human's |
| · | is idle, and the pull request waits on someone else |
| ? | cannot be said: its lead agent says something of it that this version does not know |

An agent whose wheel turns is the one thing on the board that moves, so it is found at a
glance: the wheel goes round once a second, and a light runs through the agent's name and its
state's word, in the wheel's color. The state's word is "working" for the green one and
"command" for the white.

A command is not work. An agent that waits on one is idle as far as the rest of the board
goes: its pull request stays on your list when the next move is yours, with the yellow dot,
and the agent is counted among those that sit idle for it. A command can run for hours, a
server left up or a watch on something, and it would otherwise read as work for as long.

An agent is tied to its pull request by the name of its session, which says the repository and
the pull request's number: `<owner>-<repo>-pr-<number>`. An agent on pull request 98 of
`acme/web` is named `acme-web-pr-98`.

- The owner is the user or organization the repository belongs to, whoever runs the agent.
- Upper and lower case are the same.
- It may come anywhere in the name, as long as it starts the name or follows a space.
- Whatever the name goes on to say (`acme-web-pr-98 fix tests`) is shown on the agent's line,
  as what it is at.
- What the pull request's branch and title say plays no part.

Nobody has to work the name out. The drawer shows it for the selected pull request, and `c`
copies it, ready to paste where the session is named. `C` copies the whole command that
names a Claude Code session so, `/rename acme-web-pr-98`: paste it at the agent's prompt and
press return.

**Before there is a pull request**, an agent's name says the repository alone, as a word of
its own: `acme-web`, or `acme-web reflow fix`. (Run on with more, as in `acme-web-reflow-fix`,
it is not read: where the repository's name ends could only be guessed.)

- The agent is drawn on a line of its own under that repository's heading, with the person who
  runs it, what it is doing, and what its name goes on to say.
- Idle, it is at its prompt: it has nobody but its human to wait on. Your own, at its prompt,
  counts among what you can get moving (●) and is first in the list of what needs effort.
- It is not a pull request, so the arrows and `n` pass it by.
- When you open a pull request in a repository where you have such an agent, the ticker gives
  the name to rename its session to, and the board selects the new pull request, so `c` copies
  that name and `C` the `/rename` command with it. The agent moves onto the pull request once
  its session has the new name. (When an agent of yours is on the new pull request already,
  named ahead of it, there is nothing to rename, and the ticker says only that you opened it.)

**A name that says a pull request that is not open** is read as its repository alone. That is
an agent named ahead of the pull request it is about to open, or one still named for a pull
request that has merged or closed: `acme-web-pr-98`, when `acme/web` has no pull request 98
open.

- The agent is drawn under the repository's heading, as one with no pull request yet is, and
  all of the above goes for it too. The end of its line says which pull request is not open
  (`#98 is not open`).
- It moves onto the pull request as soon as GitHub has been read and the pull request is open.
- Until a repository has been read at all, nothing is known of its pull requests, and an agent
  named for one of them is not drawn yet.

**Each agent has a number**, shown beside it: `agent 07`. Each person's agents are numbered
together across the whole board, whichever pull request or repository each is on. Yours run
from 01 to however many you have on the board, with none left out, and so do a teammate's.
"you · answer agent 07" means one session of yours.

- A new agent takes the next number.
- When an agent leaves the board, the one with the highest number takes the number it left, so
  no number is ever missing. Every other agent keeps its own.
- An agent keeps its number when it moves: onto its pull request when that opens, and back
  under its repository when that has merged.
- A session you rename keeps its number, when the board draws it under both names: the new name
  takes the number the old one left.
- An agent that is not drawn has no number. One whose repository you hide gives its number up,
  and takes the next one when it is back.
- The numbers are this board's own. A teammate's board may number the same agents differently,
  and the numbers start again when agent-frolic does.

An agent whose name says neither a pull request nor a repository is not drawn, and nothing is
wrong with it. One whose name has `-pr-<number>` in it and is still drawn nowhere is listed in
part 4 of the setup, with why: the repository is not on your list, or the name leaves out
whose repository it is.

Two repositories can be written the same way (`acme/web-api` and `acme-web/api` are both
`acme-web-api`). If each has an open pull request of the same number, a name fits both. The
agent is then drawn on neither, since the board does not guess. For as long as that lasts, the
end of the ticker's line says an agent is not shown, and the setup says which two pull requests
its name fits. The same goes for an agent on no pull request whose name fits two such
repositories.

agent-frolic asks one agent-grange: the one on this computer, unless you [name
another](../README.md#a-grange-on-another-computer). It has to be of release 1.5.0 or later. Every
connection to it is encrypted, and it is asked only once you have confirmed [its
fingerprint](../README.md#the-granges-fingerprint). Every question is signed, with [a key your group's
super user makes](../README.md#the-key-agent-frolic-signs-with). When it answers, the agents appear. The
grange holds each question until something changes, so an agent that starts or stops shows within
moments.

What the grange holds is a list of agents from each lead agent: the program that speaks for the
agents on one computer and signs what it says of them. A lead agent that stops (its computer
is closed, say) is not marked: its agents stay as it last said until its list runs out, which
is a time the lead agent sets, and then they leave the board.

A grange may carry several groups. It answers with the agents of one: the group your key is for.

Part 4 of the setup says what the grange reports: how many lead agents, in how many groups, and
which lead agents state agents of yours. The grange does not check whose an agent is said to be, so
if the board shows an agent of yours that you do not know, it came from one of those.

- **No grange on this computer**, and no other named: the board shows people and teams, from
  GitHub's records alone.
- **A grange you named that cannot be reached** shows no agents. The setup says what the network
  said of it.
- **A grange whose fingerprint nobody has confirmed** is sent nothing. `k` on the setup screen shows
  it, to compare and confirm. agent-frolic looks again every quarter of a minute, so what `k` shows is
  what the grange has now.
- **A grange that shows another fingerprint than the one you confirmed** is sent nothing either: it
  has a new key, or something else answers there. agent-frolic looks again every quarter of a minute,
  and goes on by itself once the confirmed one is back. `k` shows both, and forgets the old one when
  you say so.
- **No key to sign with**: none is named, or its passphrase is missing. Nothing is sent until there is
  one, and `g` names it.
- **A grange that turns agent-frolic away** answers, but not to this key. The setup says why and what
  puts it right: the key was removed or replaced, it is for a group the grange does not carry, or
  the two computers' clocks are more than a minute apart. A grange that has just started may not have
  heard of your key yet: that passes by itself.
- **A grange that stops answering**: what it last reported stays for a minute, and is then
  taken off the board.
- **A grange that is out of date** says so itself, and shows no agents until it is updated. The setup
  shows the command to run in the grange's folder (`make update`).
- **What does not speak TLS** is sent nothing: it is a grange from before release 1.5.0, which
  `make update` brings up to date, or some other server on that port. agent-frolic never falls back
  to a connection that is not encrypted.

In every one of these cases but the first the board says so at the end of the ticker's line, for
as long as it lasts: without their agents, pull requests that agents are at work on look as if
nobody were on them. Where you have named no grange and no key, what does not speak TLS may be some
other program, so there the board only asks, in fainter ink, whether it is an older grange.

Part 4 also counts the agents reported, how many of them are on the pull requests shown and
how many have no open pull request, and lists the ones that are not shown though their names
say where they are.

## Settings

The settings file is where [the README](../README.md#files-and-logs) says.

`poll_minutes` in the settings is how many minutes a repository's timer runs: 5 unless you
change it, from 1 to 1440. A repository with a webhook that can be relied on is read every six
times that.

`grange_host` and `grange_port` are where the agent-grange is: `127.0.0.1` and 7788 unless you
change them. The port is `GRANGE_PORT` in the grange's `.env`. `grange_key_file` is the file of the
key the calls to it are signed with. `g` on the setup screen sets all three, and `AGENT_FROLIC_GRANGE`
in the environment names another address, port or both for one run. `grange_tls_keys` has the
fingerprint you confirmed for each grange, by its address and port, and `k` changes it.
