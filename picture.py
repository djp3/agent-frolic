# Copyright (C) 2026 Don Patterson
# SPDX-License-Identifier: GPL-3.0-or-later
"""
The picture, as plain data: everything the board draws, worked out from GitHub's pull
requests (pulls.py), the rule for who must act (standing.py), and the agents on each pull
request. Nothing here touches the screen or the network, so all of it is tested directly.

  • TWO KINDS OF ACTOR. Humans (GitHub logins; the viewer reads as "you") and agents. An
    agent runs under one human, its operator, and is always drawn beneath that human.
  • WHERE AN AGENT IS, `placed()`. The agent-grange on this computer reports the team's agents
    (grange.py), each as three words: who runs it, its name, and what it is doing. Which
    pull request it is on is in its name alone: the repository and the pull request's
    number, "acme-web-pr-98" for pull request 98 of acme/web (`said`). What the pull
    request's branch and title say plays no part. An agent whose name fits two is on
    neither, since they are not guessed between; one that names no repository on the
    list is not drawn. `astray` says why, for a name that tried.
  • AN AGENT WITH NO PULL REQUEST YET says the repository alone, as a word of its own:
    "acme-web reflow fix" (`early`). It is drawn on a line of its own under that
    repository, and kept with the other agents under the pull request number 0, which no
    pull request has. Idle, it is at its prompt: there is nobody else for it to wait on.
    The viewer's own, at its prompt, is something only they can get moving (`asking`).
  • AN AGENT NAMED FOR A PULL REQUEST THAT IS NOT OPEN, one still to be opened or one
    merged or closed since, is drawn the same way: its name is read as if it said the
    repository alone, once that repository has been read (`early`, `Agent.named`). It
    moves onto the pull request when a reading has it.
  • AN AGENT'S NUMBER, "agent 07", counts among all the agents its human has on the board,
    whichever pull request or repository each is on: it says one session of theirs. A
    human's numbers run from 01 to however many agents they have there, with none left
    out (`numbered`).
  • WHAT AN AGENT IS DOING is the farm's word, turned into one of four (`Agent.state`). An
    idle one is "at its prompt" when its pull request waits on the human who runs it, and
    "waiting" when it waits on someone else: the farm cannot tell those apart, and only
    the first is something its human can get moving.
  • WHAT MOVES. Before an agent at work a wheel turns, green, and a green light passes
    through its name and its state's word. An idle one that waits on a command it started
    (the farm's "shell": a test run, a watch on the checks) has the same in white, and
    "command" for its word (`Agent.command`). That is how it is drawn and nothing more:
    it is idle still, wherever idle is asked about, since a command left running would
    otherwise read as work for ever. Copilot, while it reviews, is drawn as an agent at
    work is. `inks` says the colors; where the wheel and the light stand is the board's.
  • TEAMS. A review can be asked of a GitHub team ("team/org/slug", see pulls.py). A team
    the viewer is on is the viewer's to act for (`acts_as`): its request is drawn as
    "● you" is, under the team's name, and the team has a card of its own. One request is
    one job, so it shows once, on the team, and on no member's card. While the viewer's
    teams are still being read (`held`), a team's request is nobody's yet (`undecided`).
  • ORGANIZATIONS. When an author may not merge or ask for a review, the move is the
    maintainer's, named by the repository's owner (standing.py). If that owner is an
    organization and the viewer's own rights in the repository allow the move, the viewer
    acts for the organization as for a team they are on (`maintains`): drawn as
    "you @ Acme" with the yellow dot, with a card of its own among the viewer's teams.
  • THE TREE, `tree()`: repo, then base branch (the default branch first), then the commit
    of that branch a pull request stands on, then the pull requests in stack order.
  • COLUMN 1, `cells()`: owner | state | waits on, as many lines as a pull request needs.
    The owner is the author. When the author must act the state says "to act" and waits on
    is empty; when reviewers must act each is a line under waits on; a queued pull request
    shows "#12 →" and then whoever that one waits on; with checks running and no reviewer
    asked, nobody must act.
  • YELLOW (theme.WAITING) marks one thing: a move that is the viewer's, their own or
    through a team or an organization they act for.
  • WHAT NEEDS EFFORT, `needs_effort()`: every pull request that waits on a human, most
    urgent first: idle agents because of it, then how long it has been quiet.
  • THE HUMANS for the cards, `humans()`: the viewer, everyone else who has agents, then
    the ones with none: the viewer's teams, and whoever holds up something of the
    viewer's. Anyone else something waits on is in the list, and has no card.
  • FOCUS, `focuses()` / `in_focus()`: everyone, a human with their agents (a crew), the
    human alone, one agent.
  • WHAT CHANGED, `changes()`: between two readings of a repository, which pull requests
    changed and one line to say about each.
  • A PULL REQUEST'S HISTORY, `history()`: what happened on it and when, oldest first, each
    line under the mark that stands for it on the pull request's row, and last how it
    stands now. It is what the marks say, in words and with their times.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone, tzinfo
from typing import Iterable, Mapping, NamedTuple, Protocol

from canvas import Lit, Segments, cell_len, cut, seg_len
from pulls import PullRequest, RepoPulls, Review, Step, is_team, known_as, reviews_at_once, team_slug
from standing import Standing, settle
from theme import (AXIS, CRIT, GOOD, INK, INK2, LIGHT_AT_WORK, LIGHT_ON_COMMAND, MUTED, SERIOUS, WAITING,
                   WARN)

# The wheel that turns where an agent is at work or waits on a command it started, and where
# Copilot is reviewing: seven of a cell's eight dots, and the gap goes round.
SPIN = "⣾⣽⣻⢿⡿⣟⣯⣷"
Key = tuple[str, int]             # a pull request: (repository in lower case, number)

REVIEW_MARK = {"approved": ("✓", GOOD), "changes": ("✗", SERIOUS), "commented": ("◆", GOOD),
               "dismissed": ("–", MUTED)}
REVIEW_SAID = {"approved": "approved", "changes": "asked for changes", "commented": "commented",
               "dismissed": "had their review dismissed"}
CHECK_MARK = {"pass": ("✓", GOOD), "fail": ("✗", CRIT), "running": ("…", WARN), "none": ("·", AXIS),
              "unpaid": ("$", CRIT)}
CHECK_SAID = {"pass": "checks pass", "fail": "checks fail", "running": "checks running", "none": "no checks",
              "unpaid": "checks not run: GitHub is not paid"}
TRAIL = 4                         # the most marks drawn for one reviewer; a longer trail starts with …


def key_of(pull: PullRequest) -> Key:
    return (pull.repo.lower(), pull.number)


# ---- agents ----------------------------------------------------------------------------

@dataclass
class Agent:
    operator: str                 # the login of the human it runs under
    serial: str                   # "07": its number among all its human's agents on the board
    repo: str
    number: int                   # the pull request it is on; 0 while it is on none (`early`)
    role: str                     # "author": works on it for its author; "review": reviews it
    state: str                    # "working" | "at its prompt" | "waiting" | "unknown"
    note: str = ""                # what it is doing, in its human's words: what its name goes on to say
    ident: str = ""               # what tells it from its human's other agents, from one report to the
                                  # next: its session's name. Its serial is for the eye (`numbered`)
    command: bool = False         # idle, and a command it started still runs: its wheel turns, in white
    named: int = 0                # on none, the pull request its name says all the same: that one is
                                  # not open, and the agent is drawn as one that has none yet

    @property
    def name(self) -> str:
        return f"agent {self.serial}"

    @property
    def working(self) -> bool:
        return self.state == "working"

    @property
    def idle(self) -> bool:
        """Known to be doing nothing. One whose state is unknown is neither this nor working."""
        return self.state in ("at its prompt", "waiting")

    @property
    def early(self) -> bool:
        """It is on no pull request: it is at work in its repository, on a line of its own.
        It has none yet, or the one its name says is not open (`named`)."""
        return self.number == 0

    @property
    def key(self) -> tuple[str, str, int, str]:
        """What the focus holds on to. By `ident` when it has one: a serial is free for
        another agent once its own has gone."""
        return (self.operator.lower(), self.repo.lower(), self.number, self.ident or self.serial)


@dataclass(frozen=True)
class Look:
    """How one state of an agent is drawn, wherever it is drawn."""
    mark: str                     # before its name; "" for the wheel that turns (SPIN)
    word: str                     # in the state column
    order: int                    # on its human's card: the ones at a prompt first, then at work, ...
    said: str                     # in the drawer, after its name; "" for the state's own word (`said_of`)


# The one place that says how each state is drawn: the row, the card, the drawer and the order
# on a card all read it. The colors are theirs, since they differ by where it is and whose it is.
LOOKS = {
    "at its prompt": Look("▷", "at prompt", 0, "at its prompt"),
    "working": Look("", "working", 1, "at work"),
    "waiting": Look("·", "waiting", 3, "waiting"),
    "unknown": Look("?", "unknown", 4, ""),
}
# An idle agent that waits on a command it started, whichever of the idle states it is in.
ON_COMMAND = Look("", "command", 2, "waiting on a command")


def look(agent: Agent) -> Look:
    """How this agent is drawn: by its state, or, when it waits on a command it started,
    as that. A state that has no look of its own is drawn as unknown: a drawing that
    fails is swallowed where the screen is drawn, and the board would stand still with
    nothing to say why."""
    return ON_COMMAND if agent.command else LOOKS.get(agent.state, LOOKS["unknown"])


def mark_of(agent: Agent, spin: str = SPIN[0]) -> str:
    """The mark before an agent's name: its state's, or the turning wheel while it works
    or waits on a command."""
    return look(agent).mark or spin


def said_of(agent: Agent) -> str:
    """What an agent is doing, in the drawer's words. A state that has no look of its own
    is said as it is: its word is all there is to say of it."""
    return look(agent).said or agent.state


def inks(agent: Agent) -> tuple[str, Lit, Lit] | None:
    """The colors of an agent whose wheel turns: of the wheel, of its name and of its
    state's word. The words are `Lit`: a light passes through them, green at work and
    white on a command, over an ink faint enough for the light to show. None for an
    agent that is still, which is inked by where it is drawn and whose it is."""
    if agent.working:
        return GOOD, Lit(INK, LIGHT_AT_WORK), Lit(INK2, LIGHT_AT_WORK)
    if agent.command:
        return INK, Lit(INK2, LIGHT_ON_COMMAND), Lit(MUTED, LIGHT_ON_COMMAND)
    return None


class Report(Protocol):
    """An agent as the grange reports it (grange.Reported)."""
    owner: str                    # the GitHub login of the human who runs it
    name: str                     # the session's name: where it says which pull request it is on
    state: str                    # the farm's word for what it is doing
    stale: bool                   # its farm has gone quiet: that word is its last, some time ago


# An agent's name says which pull request it is on: "<owner>-<repo>-pr-<number>", the
# repository as GitHub names it with its "/" written "-", in either case, and the number
# padded or not ("acme-web-pr-0098"). It is a word of the name, or the start of one: the
# name's first, or one that follows a space. See `said`. An agent that has no pull request
# yet says the repository alone, as a whole word: "acme-web reflow fix". One whose name says
# a pull request that is not open is read as if it said the repository alone. See `early`.
_WORD = re.compile(r"\S+")
_NUMBERED = re.compile(r"-pr-0*([0-9]+)(?![0-9])", re.IGNORECASE)
# The farm's words for what an agent is doing. One that is not here is "unknown": the farm
# may have new words before this app does.
AT_WORK = frozenset({"busy"})
ASKING = frozenset({"waiting"})   # it asked its human something, and stops until it is answered
IDLE = frozenset({"idle", "shell"})   # done for now, or waiting on a command it started: a command
                                  # left running would otherwise read as work for ever
COMMAND = frozenset({"shell"})    # the idle ones that wait on a command: drawn so (`Agent.command`)
GONE = frozenset({"dead"})        # the session has ended: it is on no pull request any more


class Said(NamedTuple):
    """One way to read an agent's name as "<owner>-<repo>-pr-<number>"."""
    repo: str                     # the repository as the name writes it, in lower case: "acme-web"
    number: int                   # the pull request's
    end: int                      # where in the name the reading ends: what follows is the human's own words


def said(name: str) -> tuple[Said, ...]:
    """Every way an agent's name reads as "<owner>-<repo>-pr-<number>": none, for a name
    that does not try to say a pull request.

    The first word of the name that has "-pr-<number>" in it, after something, is the one
    that counts, and all that comes before "-pr-" in that word is the repository. Nothing
    here knows which repositories there are: "acme-web-pr-98" reads as pull request 98 of
    "acme-web", and whether that is acme/web is for `fits` to say. A word has more than
    one reading only when "-pr-<number>" is in it more than once, as it is for a
    repository named "acme/notes-pr-2024": "acme-notes-pr-2024-pr-7"."""
    for word in _WORD.finditer(name):
        read = tuple(Said(word[0][:found.start()].lower(), int(found[1]), word.start() + found.end())
                     for found in _NUMBERED.finditer(word[0]) if found.start())
        if read:
            return read
    return ()


def written(repo: str) -> str:
    """A repository as an agent's name writes it: "acme/web" is "acme-web". Two
    repositories may be written alike ("acme/web-api" and "acme-web/api"): see `fits`."""
    return repo.replace("/", "-")


def agent_name(pull: PullRequest) -> str:
    """The name that puts an agent on this pull request: "acme-web-pr-98". It may go on
    to say more, after a space."""
    return f"{written(pull.repo)}-pr-{pull.number}"


Named = dict[tuple[str, int], list[PullRequest]]    # pull requests by how a name says them (`by_name`)


def by_name(pulls: Iterable[PullRequest]) -> Named:
    """These pull requests by what a name must say to mean each: the repository as a name
    writes it, in lower case, and the number. Two under one key are two a name cannot
    tell apart."""
    out: Named = {}
    for pull in pulls:
        out.setdefault((written(pull.repo).lower(), pull.number), []).append(pull)
    return out


def fits(name: str, named: Named) -> list[PullRequest]:
    """Every one of these pull requests an agent's name could mean. One is the pull
    request it is on. More than one cannot be told apart by the name, and none is guessed."""
    return [pull for read in said(name) for pull in named.get((read.repo, read.number), [])]


def words(name: str, pull: PullRequest | None = None) -> str:
    """What a name goes on to say after the pull request it names: its human's own words
    for what the agent is at ("fix tests"). "" when there is nothing more, or only a
    number. Given the pull request the agent is on, it is what follows the reading that
    led there; without one, what follows the first."""
    read = [one for one in said(name)
            if pull is None or (one.repo, one.number) == (written(pull.repo).lower(), pull.number)]
    return _rest(name, read[0].end) if read else ""


def _rest(name: str, end: int) -> str:
    """A name from `end` on, without what joins it to what came before."""
    rest = name[end:].strip(" -_:·")
    return "" if rest.isdigit() else rest


def located(reported: Iterable[Report], pulls: Iterable[PullRequest],
            known: Iterable[PullRequest] = ()) -> list[tuple[Report, PullRequest]]:
    """Each reported agent that is on one of these pull requests, with the one it is on, in
    the order reported. On it means: its name says the pull request's repository and its
    number (`said`), and no other pull request that has been read is said the same way.
    What the pull request's branch and title say plays no part. An agent whose session
    has ended is on nothing.

    `known` is whatever else has been read: the pull requests of repositories now hidden.
    No agent is put on one of those, but they count when asking whether a pull request is
    alone: two a name fits are a tie, and hiding one of them does not say which was
    meant. (A hidden repository is not read again, so its side of a tie is as it was
    when it was last shown: that errs toward drawing no agent, never toward a wrong one.)"""
    pulls = list(pulls)
    shown = {id(pull) for pull in pulls}
    named = by_name(pulls + [pull for pull in known if id(pull) not in shown])
    out = []
    for one in reported:
        there = [] if one.state in GONE else fits(one.name, named)
        if len(there) == 1 and id(there[0]) in shown:
            out.append((one, there[0]))
    return out


def located_in(reported: Iterable[Report], names: Iterable[str],
               pulls: Mapping[str, RepoPulls]) -> list[tuple[Report, PullRequest]]:
    """`located`, from what the app holds: each reported agent that is on a pull request of
    the repositories named (the ones shown), told among all that have been read. The one
    place that says which pull requests count, for the picture and for the setup's tally."""
    shown = [pull for name in names if name.lower() in pulls for pull in pulls[name.lower()].pulls]
    return located(reported, shown, [pull for got in pulls.values() for pull in got.pulls])


def _spelled(repos: Iterable[str]) -> dict[str, list[str]]:
    """Repositories by how a name writes them, in lower case: "acme-web" -> ["acme/web"].
    Each once, as it is first spelled. Two under one key are two a name cannot tell apart."""
    out: dict[str, list[str]] = {}
    seen: set[str] = set()
    for repo in repos:
        if repo.lower() not in seen:
            seen.add(repo.lower())
            out.setdefault(written(repo).lower(), []).append(repo)
    return out


def _at_work_in(name: str, spelled: Mapping[str, list[str]],
                pulls: Mapping[str, RepoPulls] | None = None, named: Named | None = None) -> tuple[list[str], int, int]:
    """The repositories an agent's name says it is at work in while it is on no pull
    request, where in the name what says so ends, and the pull request it names all the
    same (0 for none). No repository, for a name that says none of this.

    A name that says no pull request (`said`) says its repository with its first word
    that is, whole, a repository as a name writes it ("acme-web").

    A name that says a pull request ("acme-web-pr-98") says the repository before
    "-pr-", when that pull request is not open there: still to be opened, or merged or
    closed since. That is known from the readings alone. `pulls` is what has been read,
    by repository in lower case, and `named` its pull requests by how a name says them
    (`by_name`). A name that fits one of those is on it, or is a tie between two
    (`fits`): it is not at work with none. And while a repository the name could mean
    has not been read, nothing is said of it: that one may have the pull request, for
    all that is known. Without the readings no such name says anything here."""
    readings = said(name)
    if not readings:
        for word in _WORD.finditer(name):
            repos = spelled.get(word[0].lower())
            if repos:
                return repos, word.end(), 0
        return [], 0, 0
    if pulls is None or named is None or fits(name, named):
        return [], 0, 0
    meant = [(repo, read) for read in readings for repo in spelled.get(read.repo, [])]
    if not meant or any(repo.lower() not in pulls for repo, _ in meant):
        return [], 0, 0
    return [repo for repo, _ in meant], meant[0][1].end, meant[0][1].number


class Early(NamedTuple):
    """A reported agent that is on no pull request, and where it is at work."""
    one: Report
    repo: str                     # the repository, as the list spells it
    end: int                      # where in its name what says so ends: the rest is its human's own words
    named: int = 0                # the pull request its name says, which is not open; 0 when it says none


def early(reported: Iterable[Report], names: Iterable[str], listed: Iterable[str] = (),
          pulls: Mapping[str, RepoPulls] | None = None) -> list[Early]:
    """Each reported agent that is on no pull request and says which of the shown
    repositories it is at work in: with that repository, as the list spells it, and where
    in its name what says so ends, in the order reported.

    One that has no pull request yet has the repository as a word of its own,
    "<owner>-<repo>", in either case: "acme-web reflow fix" is at work in acme/web, and
    "acme-web-reflow-fix" is not, since where the repository's name ends in that cannot
    be told without a guess.

    One whose name says a pull request that is not open ("acme-web-pr-98", and acme/web
    has no pull request 98 open) is at work in that repository just the same, with the
    number it names (`Early.named`): the pull request may be still to open, or merged
    since, and the agent is there either way. This is asked of `pulls`, what has been
    read, and only of a repository that has been read (`_at_work_in`); without `pulls`
    there are none of these.

    `names` are the repositories shown and `listed` every repository on the user's list.
    An agent is put only in one that is shown, and never in one of two written alike,
    shown or not: as for a pull request, hiding one of them does not say which was meant.
    One whose session has ended is nowhere."""
    names = list(names)
    shown = {name.lower() for name in names}
    spelled = _spelled([*listed, *names])
    named = by_name(pull for got in pulls.values() for pull in got.pulls) if pulls is not None else None
    out = []
    for one in reported:
        repos, end, number = ([], 0, 0) if one.state in GONE else _at_work_in(one.name, spelled, pulls, named)
        if len(repos) == 1 and repos[0].lower() in shown:
            out.append(Early(one, repos[0], end, number))
    return out


class Astray(NamedTuple):
    """A reported agent whose name tries to say where it is, and that is drawn nowhere."""
    one: Report
    why: str                      # in plain words, to follow the agent's name
    tie: str = ""                 # what its name fits two of, when it does and none is guessed:
                                  # "pull requests" or "repositories"


def astray(reported: Iterable[Report], names: Iterable[str], pulls: Mapping[str, RepoPulls],
           listed: Iterable[str] = ()) -> list[Astray]:
    """Each reported agent whose name has "-pr-<number>" in it and that is drawn nowhere,
    with why, in the order reported: what the setup lists, so that a name that was
    mistyped does not simply go missing. It goes by `said` and `fits`, as `located` does.
    `names` are the repositories shown, `pulls` what has been read, and `listed` every
    repository on the user's list, shown or hidden.

    And each one on no pull request whose name fits two repositories written alike
    (`early`), one of them at least shown: it is drawn in neither.

    Not here: an agent whose session has ended; one on a pull request of a hidden
    repository (it is hidden with it); one that names a pull request that is not open in
    a repository on the list, which is drawn in that repository as one with none
    (`early`), or hidden with it; and one that names a repository not read yet, which may
    have that pull request for all that is known."""
    names = list(names)
    shown = {name.lower() for name in names}
    named = by_name(pull for got in pulls.values() for pull in got.pulls)
    every: dict[str, str] = {}                               # every repository known, by its name in lower case
    for name in [*listed, *names, *(got.repo for got in pulls.values())]:
        every.setdefault(name.lower(), name)
    bare: dict[str, list[str]] = {}                          # by its name without its owner: "web"
    for low, name in every.items():
        bare.setdefault(low.rpartition("/")[2], []).append(name)
    spelled = _spelled(every.values())                       # and by how a name writes it: "acme-web"
    out = []
    for one in reported:
        if one.state in GONE:
            continue
        read = said(one.name)
        there = fits(one.name, named)
        if len(there) > 1 and any(pull.repo.lower() in shown for pull in there):
            out.append(Astray(one, "fits " + " and ".join(f"{pull.repo} #{pull.number}" for pull in there),
                              "pull requests"))
        if there:                                            # a tie, or one it is on, shown or hidden
            continue
        repos = _at_work_in(one.name, spelled, pulls, named)[0]
        if len(repos) > 1 and any(repo.lower() in shown for repo in repos):
            out.append(Astray(one, "fits " + " and ".join(repos), "repositories"))
        if not read or any(spelled.get(r.repo) for r in read):
            continue                                         # it says no pull request, or a repository on the list
        whose = [f"{written(name)}-pr-{r.number}" for r in read for name in bare.get(r.repo, [])]
        out.append(Astray(one, "say whose repository: " + " or ".join(whose) if whose
                          else "names no repository on your list"))
    return out


Numbers = dict[str, dict[str, int]]    # a human, in lower case -> the number of each of their agents
                                       # on the board, by `Agent.ident` (`numbered`)


def _ident(name: str, nth: int) -> str:
    """What the nth of a human's sessions with this name is known by (`Agent.ident`): the
    name, for the first. A later one is known by the name and its place among them, set
    apart by a character no name can have (control characters are taken out of all the
    grange sends): written with ordinary ones, it could be a third's name."""
    return name if nth == 1 else f"{name}\x00{nth}"


def numbered(idents: Iterable[str], before: Mapping[str, int]) -> dict[str, int]:
    """The numbers of one human's agents on the board, by what each is known by
    (`Agent.ident`): 1 to however many there are, each once and none left out. That comes
    first. An agent's number is its own only as far as that allows.

    `idents` are their agents on the board, in the order to number new ones in. `before`
    is what this answered for them last time.

    An agent keeps its number while that is no higher than the count of them. A new one
    takes the lowest number that is free: the next one up, or the one an agent has just
    left. A session that was renamed cannot be told from one that ended as another began;
    this way it keeps its number through the new name. When agents have gone and left
    numbers free below, the ones whose numbers are now too high take those, so one that
    goes costs one other its number and no more.

    An agent that is not on the board has no number, whatever is reported of it: a number
    kept for it would be one the board does not show."""
    idents = list(idents)
    held: dict[str, int] = {}
    for ident in idents:
        n = before.get(ident, 0)
        if 1 <= n <= len(idents) and n not in held.values():
            held[ident] = n
    free = (n for n in range(1, len(idents) + 1) if n not in set(held.values()))
    new = [ident for ident in idents if ident not in before]
    high = sorted((ident for ident in idents if ident in before and ident not in held), key=lambda ident: before[ident])
    for ident in [*new, *high]:
        held[ident] = next(free)
    return held


def placed(picture: "Picture", reported: Iterable[Report], numbers: Numbers | None = None) -> dict[Key, list[Agent]]:
    """The reported agents as the picture has them: each on its pull request (`located`),
    working for its author when the author runs it and reviewing otherwise, doing what
    `doing` makes of the farm's word, and noted with what its name goes on to say
    (`words`). On a pull request the author's agents come first.

    The agents that are on no pull request (`early`) are here too, each under its
    repository and the number 0, which no pull request has: kept and found as the others
    are. One of them whose name says a pull request that is not open has that number as
    its `named`.

    Each is numbered among all the agents the same human has on the board, whichever pull
    request or repository each is on: "agent 07" is one session of theirs, and no other.
    A human's numbers run from 01 to however many agents they have on the board, with
    none left out (`numbered`). What an agent is known by from one report to the next is
    its name (`Agent.ident`), so a focus on it stays on it. Its number is for the eye.
    Given `numbers`, the numbers from before, an agent keeps its own as far as leaving
    none out allows. `numbers` is brought up to date here, for the next report; it is the
    caller's to keep. (With nobody reported this is not asked at all, and the picture
    forgets every number itself.) Without it every agent is new each time. New ones are
    numbered down the board: by repository as shown, in each the ones on no pull request
    and then by the pull request's number, and by name on one pull request.

    Two sessions with one name cannot be told apart: they are numbered by what they are
    doing, so nothing moves on screen when they trade."""
    seats: list[tuple[Key, Report, PullRequest | None, str, str, int]] = []
    for one, pull in located_in(reported, picture.names, picture.pulls):
        seats.append((key_of(pull), one, pull, pull.repo, words(one.name, pull), 0))
    for one, repo, end, named in early(reported, picture.names, picture.known(), picture.pulls):
        seats.append(((repo.lower(), 0), one, None, repo, _rest(one.name, end), named))
    crews: dict[str, list[int]] = {}                         # each human's seats, by where each is in `seats`
    for at, seat in enumerate(seats):
        crews.setdefault(seat[1].owner.lower(), []).append(at)
    down = {name.lower(): at for at, name in enumerate(picture.names)}
    known: dict[int, tuple[str, int]] = {}                   # a seat -> what its agent is known by, and its number
    for owner, crew in crews.items():
        crew.sort(key=lambda at: (
            down.get(seats[at][0][0], len(down)), seats[at][0][1], seats[at][1].name, seats[at][1].state))
        seen: dict[str, int] = {}
        idents = []
        for at in crew:
            name = seats[at][1].name
            seen[name] = seen.get(name, 0) + 1
            idents.append(_ident(name, seen[name]))
        held = numbered(idents, numbers.get(owner, {}) if numbers is not None else {})
        if numbers is not None:
            numbers[owner] = held
        for at, ident in zip(crew, idents):
            known[at] = (ident, held[ident])
    if numbers is not None:
        for gone in [who for who in numbers if who not in crews]:    # none of theirs is on the board now
            del numbers[gone]
    out: dict[Key, list[tuple[int, Agent]]] = {}
    for at, (key, one, pull, repo, note, named) in enumerate(seats):
        if pull is None:                                     # on no pull request: it works for its human
            number, role, state = 0, "author", doing_alone(one)
        else:
            number, role = pull.number, "author" if one.owner.lower() == pull.author.lower() else "review"
            state = doing(picture, one, pull, role)
        ident, serial = known[at]
        # A farm gone quiet said "shell" some time ago: whether the command still runs is not known.
        out.setdefault(key, []).append((serial, Agent(one.owner, f"{serial:02d}", repo, number, role, state,
                                                      note, ident, one.state in COMMAND and not one.stale, named)))
    return {key: [agent for _, agent in sorted(crew, key=lambda seat: (
        seat[1].role != "author", seat[1].operator.lower(), seat[0]))] for key, crew in out.items()}


def doing(picture: "Picture", one: Report, pull: PullRequest, role: str) -> str:
    """An agent's state, from the farm's word for it and from where its pull request
    stands. A farm gone quiet said its word some time ago: what the agent does now is
    unknown. An idle agent is at its prompt when the move is its human's to make, and
    waiting otherwise. Whether a move is the viewer's the picture knows (`acts_as`: by
    name, through a team they are on, or as maintainer). Of anyone else it knows less:
    theirs by name, or, for one that reviews, a team's that was asked, since which teams
    they are on is not known."""
    if one.stale:
        return "unknown"
    if one.state in AT_WORK:
        return "working"
    if one.state in ASKING:
        return "at its prompt"
    if one.state in IDLE:
        here = picture.stand(pull)
        if here.queued:
            return "waiting"
        if picture.is_viewer(one.owner):
            theirs = any(picture.acts_as(who, pull) for who in here.who)
        else:
            theirs = any(who.lower() == one.owner.lower() or (role == "review" and is_team(who))
                         for who in here.who)
        return "at its prompt" if theirs else "waiting"
    return "unknown"


def doing_alone(one: Report) -> str:
    """The state of an agent that is on no pull request, from the farm's word for it. It
    has nobody but its human to wait on: idle, it is at its prompt, as one that asked them
    something is."""
    if one.stale:
        return "unknown"
    if one.state in AT_WORK:
        return "working"
    return "at its prompt" if one.state in ASKING | IDLE else "unknown"


def on_none(picture: "Picture", agent: Agent) -> str:
    """What is said of an agent that is on no pull request, where its line ends: that it
    has none yet, or, when its name says one, that that one is not open ("#98 is not
    open"). A repository with more open than are read (pulls.MOST) may have it open all
    the same, past the ones shown: of that one it is said only that it is not among them."""
    if not agent.named:
        return "no pull request yet"
    got = picture.pulls.get(agent.repo.lower())
    if got is not None and got.total > len(got.pulls):
        return f"#{agent.named} is not among those shown"
    return f"#{agent.named} is not open"


# ---- the picture -----------------------------------------------------------------------

@dataclass
class Picture:
    names: list[str]                               # the shown repositories, in the user's order
    pulls: dict[str, RepoPulls]                    # repository (lower case) -> what was read from it
    viewer: str = ""                               # the viewer's GitHub login, "" when unknown
    agents: dict[Key, list[Agent]] = field(default_factory=dict)    # the agents on each pull request:
                                                   # given as they are, or worked out from `reported`.
                                                   # One or the other: both is a mistake, and is refused
    notes: dict[str, str] = field(default_factory=dict)    # repository (lower case) -> a line to
                                                           # show under it: reading…, or why it failed
    teams: Mapping[str, str] = field(default_factory=dict)     # the teams the viewer is on: "team/org/
                                                           # slug" in lower case -> the name people read
    held: bool = False                             # the viewer's teams are still being read: until
                                                   # they are known, a team's request is nobody's
    reported: tuple[Report, ...] = ()              # the agents the grange reports: given these,
                                                   # `agents` is worked out from them (`placed`)
    numbers: Numbers | None = field(default=None, repr=False, compare=False)    # the numbers their agents
                                                   # had before, kept by whoever builds one picture after
                                                   # another (`placed` brings it up to date)
    standings: dict[Key, Standing] = field(default_factory=dict, repr=False)
    efforts: list[Effort] | None = field(default=None, repr=False, compare=False)   # needs_effort's
                                                   # answer, once something has asked for it
    twins: set[str] | None = field(default=None, repr=False, compare=False)         # the labels two teams
                                                   # asked here would share (lower case), once asked for
    orgs: dict[str, bool] = field(default_factory=dict, repr=False, compare=False)  # the organizations that
                                                   # own a shown repository (lower case) -> whether the
                                                   # viewer has rights in one of them to act for it
    listed: tuple[str, ...] = ()                   # every repository on the user's list, shown or hidden:
                                                   # an agent is not put in one of two written alike (`early`)

    def __post_init__(self) -> None:
        for got in self.read():
            for number, standing in settle(got.pulls).items():
                self.standings[(got.repo.lower(), number)] = standing
            if got.org:
                owner = got.repo.split("/", 1)[0].lower()
                self.orgs[owner] = self.orgs.get(owner, False) or any(got.rights)
        if self.reported:
            if self.agents:
                raise ValueError("a picture is given its agents, or the reports they are worked out from: not both")
            # Last, when the standings and the organizations are settled: `placed` asks the
            # picture where each pull request stands and whether a move is the viewer's, and
            # nothing it asks reads the agents it is about to set.
            self.agents = placed(self, self.reported, self.numbers)
        elif self.numbers:
            self.numbers.clear()                  # nobody is reported: every number is free again

    def known(self) -> list[str]:
        """Every repository the picture knows of: on the user's list, shown, or read."""
        return [*self.listed, *self.names, *(got.repo for got in self.pulls.values())]

    def early(self, repo: str) -> list[Agent]:
        """The agents at work in this repository that are on no pull request."""
        return self.agents.get((repo.lower(), 0), [])

    def read(self) -> list[RepoPulls]:
        """What was read, for the shown repositories that have been read, in order."""
        return [self.pulls[name.lower()] for name in self.names if name.lower() in self.pulls]

    def all(self) -> list[PullRequest]:
        return [pull for got in self.read() for pull in got.pulls]

    def find(self, key: Key | None) -> PullRequest | None:
        if key is None or key not in self.standings:
            return None
        return self.standings[key].pull

    def stand(self, pull: PullRequest) -> Standing:
        return self.standings[key_of(pull)]

    def on(self, pull: PullRequest) -> list[Agent]:
        return self.agents.get(key_of(pull), [])

    def is_viewer(self, login: str) -> bool:
        return bool(self.viewer) and login.lower() == self.viewer.lower()

    def shown(self, login: str, pull: PullRequest | None = None) -> str:
        """A login as it reads on screen: the viewer is "you", a bot goes by the name GitHub
        shows for it, and a team by its name when the viewer is on it. No other team's
        name is known: it reads "team/slug". Two teams asked here that would read alike,
        one in each of two organizations, read "Acme/Platform" or "team/Acme/platform".
        An organization the viewer acts for reads "you @ Acme": on `pull`, where they may
        make its move there (`maintains`); with no pull request named, where they have
        rights in it (`yours`)."""
        if self.is_viewer(login):
            return "you"
        if self.is_org(login) and (self.maintains(login, pull) if pull is not None else self.yours(login)):
            return f"you @ {login}"
        if is_team(login):
            label = self._team_label(login)
            if label.lower() not in self._twins():
                return label
            # Two teams asked here would read alike: each says whose it is, as two repositories
            # of one name keep their owners (`labels`).
            return f"{login.split('/')[1]}/{label}" if self.on_team(login) else login
        return known_as(login)

    def _team_label(self, team: str) -> str:
        return self.teams[team.lower()] if self.on_team(team) else team_slug(team)

    def _twins(self) -> set[str]:
        """The labels that more than one of the teams asked in this picture would have."""
        if self.twins is None:
            keys: dict[str, set[str]] = {}
            for pull in self.all():
                for who in pull.asked:
                    if is_team(who):
                        keys.setdefault(self._team_label(who).lower(), set()).add(who.lower())
            self.twins = {label for label, teams in keys.items() if len(teams) > 1}
        return self.twins

    def on_team(self, who: str) -> bool:
        """`who` is a team the viewer is on. With no viewer there is no such team."""
        return bool(self.viewer) and who.lower() in self.teams

    def is_org(self, who: str) -> bool:
        """`who` is the organization that owns one of the shown repositories."""
        return who.lower() in self.orgs

    def yours(self, who: str) -> bool:
        """The viewer, a team the viewer is on, or an organization they have rights in: in
        one of its shown repositories they may at least ask for a review."""
        return self.is_viewer(who) or self.on_team(who) or (bool(self.viewer) and self.orgs.get(who.lower(), False))

    def maintains(self, who: str, pull: PullRequest) -> bool:
        """The move on `pull` is the maintainer's (its author may not make it, standing.py),
        `who` is the organization that owns the repository and so stands as its maintainer,
        and the viewer's own rights there allow that move: merging takes write access or
        more, asking for a review triage or more. A person's repository is not so: its
        maintainer is that person, and is the viewer or is not."""
        here = self.standings.get(key_of(pull))
        got = self.pulls.get(pull.repo.lower())
        if not self.viewer or here is None or here.by != "maintainer" or got is None or not got.org:
            return False
        if who.lower() != pull.repo.split("/", 1)[0].lower():
            return False
        may_ask, may_merge = got.rights
        return may_merge if here.what == "merge" else may_ask

    def undecided(self, who: str, pull: PullRequest | None = None) -> bool:
        """A team, while the viewer's teams are not known yet: whether its requests are the
        viewer's cannot be said, so for now they are neither theirs nor anyone else's.
        On a pull request the viewer wrote it can be said already: not theirs, whichever
        team it is (`acts_as`). With no pull request named, the team as such is meant."""
        if not (self.held and is_team(who)):
            return False
        return pull is None or not self.is_viewer(pull.author)

    def acts_as(self, who: str, pull: PullRequest) -> bool:
        """Whether a move on `pull` that is `who`'s is the viewer's to make: `who` is the
        viewer, a team they are on, or the organization they may act for as its maintainer
        (`maintains`). A team's is not theirs on a pull request the viewer wrote: GitHub
        lets no author review their own, so a request to their team is for the others on it."""
        if self.is_viewer(who) or self.maintains(who, pull):
            return True
        return self.on_team(who) and not self.is_viewer(pull.author)

    def working(self, pull: PullRequest) -> list[Agent]:
        """The agents at work where this pull request's wait ends."""
        standing = self.stand(pull)
        end = (standing.end or standing).pull
        return [a for a in self.on(end) if a.working]

    def mine(self, pull: PullRequest) -> bool:
        """The viewer is one of those who must act for it to move, themselves or through a
        team or an organization they act for, and no agent is on it."""
        here = self.stand(pull)
        end = (here.end or here).pull                    # where the wait ends: whose move it is
        return not self.working(pull) and any(self.acts_as(who, end) for who in here.movers)


# ---- the tree --------------------------------------------------------------------------

@dataclass
class Row:
    kind: str                     # "repo" | "note" | "agent" | "base" | "commit" | "pull"
    lead: str                     # the connector to draw before it
    repo: str
    pull: PullRequest | None = None
    label: str = ""               # repo: its name; base: the branch; commit: "tip" or ""; note: its words
    sha: str = ""                 # commit: the short hash
    total: int | None = None      # repo: how many pull requests are open there, None while it is unread
    listed: int = 0               # repo: how many of them the list holds (the most recent, past the most read)
    agent: Agent | None = None    # agent: one at work in the repository that is on no pull request


def tree(picture: Picture) -> list[Row]:
    """The shown repositories as one tree, top to bottom:

        owner/name
        └ main
          ┬ 2a69e7e tip
          ├ #12 …                    a pull request standing on that commit
          │ └ #13 …                  one stacked on it
          ┼ 18deb8e
          └ #9 …
        └ release-0.2
          ┬ 6935c77
          └ #24 …

    A repository that has not been read, or could not be read, gets a note row saying so.
    One with nothing open gets none: its own row carries how many are open (`total`, 0
    here), which the board writes on it, and a line more would only make the list longer.

    Each agent at work in a repository that is on no pull request has a row of its own
    under the repository's, before its branches: it stands on none of them."""
    rows: list[Row] = []
    for name in picture.names:
        low = name.lower()
        got = picture.pulls.get(low)
        rows.append(Row("repo", "", got.repo if got else name, label=got.repo if got else name,
                        total=got.total if got else None, listed=len(got.pulls) if got else 0))
        if low in picture.notes:
            rows.append(Row("note", "", name, label=picture.notes[low]))
        elif got is None:
            rows.append(Row("note", "", name, label="not read yet"))
        rows += [Row("agent", "", got.repo if got else name, agent=agent) for agent in picture.early(name)]
        if got is None:
            continue
        by_number = {p.number: p for p in got.pulls}             # (none open: nothing more is added)
        roots = [p for p in got.pulls if not p.parent]
        bases = sorted({p.base for p in roots}, key=lambda b: (b != got.default_branch, b))
        for base in bases:
            rows.append(Row("base", "└ ", got.repo, label=base))
            commits: dict[str, list[PullRequest]] = {}
            for root in (p for p in roots if p.base == base):
                commits.setdefault(root.base_oid, []).append(root)

            def newest(oid: str) -> float:
                return max((p.updated.timestamp() if p.updated else 0.0) for p in commits[oid])

            is_tip = {oid: bool(got.tip) and base == got.default_branch and oid == got.tip for oid in commits}
            order = sorted(commits, key=lambda oid: (not is_tip[oid], -newest(oid)))
            for i, oid in enumerate(order):
                rows.append(Row("commit", "  ┬ " if i == 0 else "  ┼ ", got.repo,
                                label="tip" if is_tip[oid] else "", sha=oid[:7]))
                hanging = commits[oid]
                for j, root in enumerate(hanging):
                    last = i == len(order) - 1 and j == len(hanging) - 1
                    _visit(rows, by_number, root, "  ", last, got.repo)
    return rows


def _visit(rows: list[Row], by_number: dict[int, PullRequest], pull: PullRequest, lead: str,
           last: bool, repo: str) -> None:
    rows.append(Row("pull", lead + ("└ " if last else "├ "), repo, pull))
    for i, number in enumerate(pull.children):
        _visit(rows, by_number, by_number[number], lead + ("  " if last else "│ "),
               i == len(pull.children) - 1, repo)


# ---- column 1: owner | state | waits on ------------------------------------------------

def human_cell(picture: Picture, login: str, yours_to_act: bool, pull: PullRequest | None = None,
               spin: str = SPIN[0]) -> Segments:
    """A human, a team, or an organization standing as maintainer: a two-cell mark, then
    the name. The mark is the yellow dot when the move is the viewer's: this is the viewer,
    or a team or an organization they act for. `pull` is the one whose move it is. On a
    program that is reviewing it (`at_work`), the mark is the wheel that turns and a light
    passes through the name, as on an agent at work."""
    name = picture.shown(login, pull)
    if yours_to_act:
        return [("● ", WAITING), (name, f"bold {INK}")]
    if pull is not None and at_work(pull, login):
        return [(spin + " ", GOOD), (name, Lit(INK, LIGHT_AT_WORK))]
    return [("  ", MUTED), (name, INK if picture.yours(login) else INK2)]


def onlooker_cell(picture: Picture, login: str, pull: PullRequest | None = None) -> Segments:
    """A human the pull request does not wait on, who has an agent on it all the same. In
    the faintest ink, the viewer too: the names it waits on are the ones to read first."""
    return [("  ", MUTED), (picture.shown(login, pull), MUTED)]


def agent_cell(picture: Picture, agent: Agent, spin: str = SPIN[0]) -> Segments:
    """An agent, beneath its human. The mark turns while it works, and while it waits on
    a command it started (`inks`); ▷ is an agent at its prompt, · one that waits. It is
    never yellow: the yellow dot is on the human above."""
    moving = inks(agent)
    if moving is not None:
        return [("  └ ", AXIS), (mark_of(agent, spin) + " ", moving[0]), (agent.name, moving[1])]
    yours = picture.is_viewer(agent.operator)
    yours_to_answer = yours and agent.state == "at its prompt"
    style = INK if agent.working or yours_to_answer else MUTED
    name = INK if agent.working or yours_to_answer else INK2
    return [("  └ ", AXIS), (mark_of(agent, spin) + " ", style), (agent.name, name)]


def agent_state(picture: Picture, agent: Agent) -> Segments:
    moving = inks(agent)
    if moving is not None:
        return [(look(agent).word, moving[2])]
    yours = picture.is_viewer(agent.operator)
    if agent.state == "at its prompt":
        style = INK if yours else INK2
    else:
        style = INK2 if agent.working else MUTED
    return [(look(agent).word, style)]


def cells(picture: Picture, pull: PullRequest, spin: str = SPIN[0]) -> list[tuple[Segments, Segments, Segments]]:
    """Column 1 for one pull request: a list of (owner, state, waits on), one per line. The
    owner side (the author, then the author's agents) and the waits-on side (each party,
    then that party's agents) stack independently."""
    return [(owner, state, waits) for owner, state, waits, _ in _lines(picture, pull, spin)]


def line_agents(picture: Picture, pull: PullRequest) -> list[list[Agent]]:
    """The agents drawn on each line of `cells`, in step with it."""
    return [agents for *_, agents in _lines(picture, pull)]


def _lines(picture: Picture, pull: PullRequest,
           spin: str = SPIN[0]) -> list[tuple[Segments, Segments, Segments, list[Agent]]]:
    """Each line of column 1: (owner, state, waits on, the agents drawn on it). The one
    layout `cells` and `line_agents` both read, so they cannot fall out of step."""
    here = picture.stand(pull)
    end = here.end or here
    mine = picture.mine(pull)
    own_agents = [a for a in picture.on(pull) if a.role == "author"]
    left: list[tuple[Segments, Segments, list[Agent]]] = []
    by_author = here.by == "author" and not here.queued
    owner = human_cell(picture, pull.author, mine and by_author)
    if own_agents:
        state: Segments = []
    elif here.queued or here.others:
        state = [("waiting", MUTED)]
    elif here.by == "nobody":
        state = [("checks running", INK2)]
    else:
        state = [("to act", f"bold {INK}" if mine else INK2)]
    left.append((owner, state, []))
    for agent in own_agents:
        left.append((agent_cell(picture, agent, spin), agent_state(picture, agent), [agent]))

    right: list[tuple[Segments, list[Agent]]] = []
    if here.queued:
        more = " … →" if len(here.chain) > 1 else " →"
        right.append(([("  ", MUTED), (f"#{here.chain[0]}", INK2), (more, MUTED)], []))
    if here.queued or here.others:
        if end.by == "nobody":
            right.append(([("  ", MUTED), ("checks running", MUTED)], []))
        for who in end.who:
            yours = mine and picture.acts_as(who, end.pull)
            right.append((human_cell(picture, who, yours, end.pull, spin), []))
            right += [(agent_cell(picture, a, spin), [a]) for a in reviewing(picture, end.pull, who)]
    # An agent here that none of the above drew: its human is not one of those it waits on (they
    # reviewed already, or came unasked), or this one waits on another. It still counts as an
    # agent on this pull request, so it is on the row: after those waited on, beneath its human.
    drawn = {id(agent) for _, agents in right for agent in agents}
    rest = [a for a in picture.on(pull) if a.role == "review" and id(a) not in drawn]
    for operator in dict.fromkeys(a.operator.lower() for a in rest):
        theirs = [a for a in rest if a.operator.lower() == operator]
        right.append((onlooker_cell(picture, theirs[0].operator, pull), []))
        right += [(agent_cell(picture, a, spin), [a]) for a in theirs]
    lines = max(len(left), len(right))
    left += [([], [], [])] * (lines - len(left))
    right += [([], [])] * (lines - len(right))
    return [(owner, state, waits, own + theirs)
            for (owner, state, own), (waits, theirs) in zip(left, right)]


def reviewing(picture: Picture, pull: PullRequest, who: str) -> list[Agent]:
    """The reviewing agents on `pull` that belong beneath `who`, one of those it waits on.
    Beneath a reviewer: the agents they operate. Beneath a team: the ones whose operator
    was not asked by name. Which team such an operator is on is not known, so when several
    teams are asked the agent is beneath each of them."""
    named = {w.lower() for w in picture.stand(pull).who if not is_team(w)}
    return [a for a in picture.on(pull) if a.role == "review"
            and (a.operator.lower() not in named if is_team(who) else a.operator.lower() == who.lower())]


def move_words(picture: Picture, pull: PullRequest) -> str:
    """The pull request's next move in words, for the line under it and the drawer."""
    here = picture.stand(pull)
    if here.queued:
        return f"{here.what} once #{here.chain[0]} lands"
    return here.what


# ---- what GitHub shows, as marks and words ---------------------------------------------

def mark(picture: Picture, pull: PullRequest) -> tuple[str, str, str]:
    """(icon, color, label) for where a pull request is in its review. Color is the icon's.
    This is about the review alone: an approved pull request stays "approved" while its
    checks fail or run, though the next move (standing.py) is then about the checks.
    A review asked for comes before changes requested, as in standing.py: GitHub keeps
    "changes requested" until the reviewer reviews again, and once the author has asked
    them to, the pull request waits on that re-review."""
    if pull.draft:
        return "◌", MUTED, "draft"
    if pull.mergeable == "conflict":
        return "⚠", CRIT, "merge conflict"
    if pull.asked:
        reviewed = {r.who for r in pull.reviews}
        if all(who in reviewed for who in pull.asked):
            return "↻", WARN, "re-review asked"
        return "◔", WARN, "in review"
    if pull.decision == "changes":
        return "✗", SERIOUS, "changes requested"
    if pull.decision == "approved" or (pull.decision == "" and pull.reviews and not pull.comments_open):
        if pull.checks in ("pass", "none", "unpaid") and pull.mergeable == "yes" and not pull.comments_open:
            return "▲", GOOD, "ready to merge"
        said = pull.decision == "approved" or any(r.state == "approved" for r in pull.reviews)
        return "✓", GOOD, "approved" if said else "reviewed"
    if pull.reviews:                                             # somebody has looked; it is not settled
        return "◔", WARN, "in review"
    return "○", MUTED, "open, no review asked"


def step_mark(step: Step) -> tuple[str, str]:
    """(icon, color) for one step of a reviewer's trail. A step that only commented shows
    whether anything it raised is still to resolve: an open orange ◇ while something is
    (the same ◇ that counts the comments to resolve), a filled green ◆ once nothing is.
    A step that asked for changes is the orange ✗ until every thread begun in it is
    resolved, and then a green ●: that is not yet an approval, so it is not the ✓."""
    if step.state == "commented" and step.open:
        return "◇", SERIOUS
    if step.state == "changes" and step.threads and not step.open:
        return "●", GOOD
    return REVIEW_MARK[step.state]


def _capped(marks: list[tuple[str, str]]) -> list[tuple[str, str]]:
    return marks if len(marks) <= TRAIL else [("…", MUTED)] + marks[1 - TRAIL:]


def review_marks(review: Review) -> list[tuple[str, str]]:
    """A reviewer's trail as marks, oldest first: ●✓ is "asked for changes, all of it
    resolved, then approved". The last mark is where they stand now."""
    steps = review.trail or [Step(review.state, review.threads, review.open)]
    return _capped([step_mark(step) for step in steps])


def at_work(pull: PullRequest, who: str) -> bool:
    """Whether `who` is reviewing `pull` at this moment, as far as GitHub's records tell: a
    reviewer that is a program (Copilot), asked and not yet answered. Such a one sets to
    work as soon as it is asked, and is asked no longer once it has answered. GitHub says
    only that it was asked: not that it has begun, nor that it is stuck."""
    return who in pull.asked and reviews_at_once(who)


def reviewers(picture: Picture, pull: PullRequest,
              spin: str = SPIN[0]) -> list[tuple[list[tuple[str, str]], str, str]]:
    """Everyone with a say in the review, as drawn: (marks, name, words). Those who have
    reviewed come first, oldest word first; then those asked and not yet answered, whose
    trail (when they reviewed before) ends in ◔. A program that is reviewing it now
    (`at_work`) has the wheel that turns in ◔'s place, and is said to be reviewing."""
    out = [(review_marks(r), picture.shown(r.who), review_said(r)) for r in pull.reviews if r.who not in pull.asked]
    for who in pull.asked:
        before = next((r for r in pull.reviews if r.who == who), None)
        busy = at_work(pull, who)
        marks = (review_marks(before) if before is not None else []) + [(spin if busy else "◔", WARN)]
        if busy:
            words = "reviewing again" if before is not None else "reviewing"
        else:
            words = "asked again, no answer yet" if before is not None else "asked, no answer yet"
        out.append((_capped(marks), picture.shown(who), words))
    return out


def review_said(review: Review) -> str:
    """A reviewer's latest word: "commented, 2 to resolve", "asked for changes, all
    resolved", "approved". """
    said = REVIEW_SAID[review.state]
    if review.open:
        return f"{said}, {review.open} to resolve"
    if review.state in ("commented", "changes") and review.threads:
        return f"{said}, all resolved"
    return said


def fit(names: list[str], letters: int) -> list[str] | None:
    """The names cut to share `letters` cells: the widest gives way first, and a cut name
    ends in …. None when they could not keep three cells each. Cells, not characters: a
    login is plain ASCII, but a team's name is whatever its people typed, and a character
    of a wide script takes two cells."""
    widths = [cell_len(name) for name in names]
    if sum(min(n, 3) for n in widths) > letters:
        return None
    while sum(widths) > letters:
        widths[widths.index(max(widths))] -= 1
    return [name if cell_len(name) == n else cut(name, n) for name, n in zip(names, widths)]


def review_cell(picture: Picture, pull: PullRequest, names: bool, room: int, spin: str = SPIN[0]) -> Segments:
    """Each reviewer's trail of marks and their name, then who is still asked, then ◇ the
    comments to resolve. Names that do not fit are cut to fit; only when even that fails
    are the marks left alone. `spin` is where the turning wheel stands now (`reviewers`)."""
    tail: Segments = [("◇", MUTED), (str(pull.comments_open), INK)] if pull.comments_open else []
    found = reviewers(picture, pull, spin)
    if not found and not tail:
        return [("·", AXIS)]
    if names:                                                    # the marks, a space, the name, two spaces
        letters = room - sum(len(marks) + 3 for marks, _, _ in found) - seg_len(tail) + (0 if tail else 2)
        fitted = fit([who for _, who, _ in found], letters)
        if fitted is not None:
            long: Segments = []
            for (marks, _, _), who in zip(found, fitted):
                long += marks + [(f" {who}  ", INK2)]
            return long + tail
    apart = any(len(marks) > 1 for marks, _, _ in found)         # trails need a gap to tell them apart
    brief: Segments = []
    for marks, _, _ in found:
        brief += ([(" ", MUTED)] if apart and brief else []) + marks
    return brief + ([(" ", MUTED)] if brief and tail else []) + tail


def progress(picture: Picture, pull: PullRequest) -> tuple[str, int, int]:
    """(word, done, total): how far along it is. Tried in this order:

        in progress      an agent is at work on it (with the comments resolved, of the total)
        stalled          some review comments are resolved and some are still open
        ready to merge   merging is the next move
        queued           merging is the next move, once the one it is stacked on lands
        resolved         every review comment is resolved, and something else holds it up
        not started      none of the above

    done and total are 0 when there is no count to show."""
    done = pull.comments_total - pull.comments_open
    if any(a.working for a in picture.on(pull)):
        return "in progress", done, pull.comments_total
    if pull.comments_open and done > 0:
        return "stalled", done, pull.comments_total
    here = picture.stand(pull)
    if here.what == "merge":
        return ("queued" if here.queued else "ready to merge"), 0, 0
    if pull.comments_total and not pull.comments_open:
        return "resolved", done, pull.comments_total
    return "not started", 0, 0


def quiet(pull: PullRequest, now: datetime | None = None) -> str:
    """How long the pull request has been quiet, as the app says it wherever it does: the
    figure of its age, in days and hours ("128d 11h", "21h", "0h" within the hour). Nothing
    when GitHub did not say when it last changed."""
    seconds = silence(pull, now)
    return "" if seconds is None else age_said(seconds)


AGE_BAR = 12                      # cells in the bar of an age, and in the bar of a repository's timer
AGE_FIGURE = 8                    # cells the figure after a bar takes at the most: "128d 11h"
QUIET = AGE_BAR + 1 + AGE_FIGURE + 1             # the age column: the bar, the figure, a cell before the edge
_SPANS = ((60, 3600), (3600, 86400), (86400, 7 * 86400), (7 * 86400, 90 * 86400))   # minutes, hours, days, weeks


def age_said(seconds: float) -> str:
    """An age in days and hours, and nothing finer: "128d 11h". Under a day it is the hours
    alone ("21h"), and under an hour that is "0h". Past 999 days it is the days alone
    ("1000d"): the hours would not fit in AGE_FIGURE cells, and say nothing by then."""
    hours = max(0, int(seconds // 3600))
    if hours < 24:
        return f"{hours}h"
    days = hours // 24
    return f"{days}d" if days > 999 else f"{days}d {hours % 24:02d}h"


def age_reach(seconds: float) -> float:
    """How much of its bar an age fills, from 0 to 1: a quarter each for minutes, hours, days
    and weeks, and within each by the logarithm, so that its first doubling counts for as
    much as its last. A minute or less is 0, three months or more is 1.

    The figure says nothing finer than the hour, so within the hour the bar is all there is
    to tell two ages apart, and it does so roughly: drawn in AGE_BAR cells it has three
    steps to each unit, so none of it is white for some four minutes, a cell until a
    quarter of an hour, two until the hour."""
    for unit, (low, high) in enumerate(_SPANS):
        if seconds < high:
            return (unit + math.log(max(seconds, low) / low) / math.log(high / low)) / len(_SPANS)
    return 1.0


def silence(pull: PullRequest, now: datetime | None = None) -> float | None:
    """How many seconds the pull request has been quiet. None when GitHub did not say when
    it last changed."""
    if pull.updated is None:
        return None
    return max(0.0, ((now or datetime.now(timezone.utc)) - pull.updated).total_seconds())


# ---- a pull request's history ----------------------------------------------------------

class Moment(NamedTuple):
    """One line of a pull request's history."""
    at: datetime | None           # when it happened; None for how it stands now, and where GitHub gives no time
    mark: tuple[str, str]         # the mark that stands for it on the pull request's row, and its color
    said: str                     # what happened
    status: str = ""              # what came of it, as it stands now
    now: bool = False             # this is not something that happened: it is how the pull request stands


def comments_said(threads: int, still: int) -> str:
    """The comments begun in a review and what has become of them: "5 comments to resolve",
    "5 comments, 2 to resolve", "5 comments, all resolved". Nothing for a review with none."""
    if not threads:
        return ""
    count = f"{threads} comment{'' if threads == 1 else 's'}"
    if still >= threads:
        return f"{count} to resolve"
    return f"{count}, {still} to resolve" if still else f"{count}, {'resolved' if threads == 1 else 'all resolved'}"


def history(picture: Picture, pull: PullRequest) -> list[Moment]:
    """What happened on a pull request, oldest first, and last how it stands now. Each line
    has the mark that stands for it on the pull request's row, so the row's marks can be
    read off it, with their times:

        ○ ◌     it was opened (◌ as a draft), made a draft again, or marked ready
        ◔       someone was asked to review, and whether they have answered
        ✓ ✗ ◇ … each step of each reviewer's trail (`step_mark`), with the comments begun in
                it and how many of those are still to resolve
        ✓ ✗ …   its latest commit, under the mark of the checks that ran on it
        the pull request's own mark (`mark`), last: how it stands, and who it waits on

    All of it is GitHub's record (pulls.py), so it is as old as the last reading. A time
    GitHub did not give is None, and that line comes after the ones with a time. Someone
    asked to review whose asking GitHub did not send has such a line: they are waited on
    all the same."""
    shown = picture.shown

    def same(login: str) -> str:                                 # a bot goes by two logins (pulls.KNOWN_AS)
        return known_as(login).lower()

    steps = {same(review.who): review.trail or [Step(review.state, review.threads, review.open, review.at)]
             for review in pull.reviews}
    # When each first reviewed. Not the time of their trail's first step: a step that stands for
    # a run of reviews has the time of the last of them, which may be after they were asked again.
    began = {same(review.who): review.first or review.at for review in pull.reviews}
    out: list[Moment] = []

    drafts = [event for event in pull.events if event.kind != "asked"]
    # Whether it was opened as a draft is told by what happened first: marked ready, it was one.
    # With the earliest of what happened not read, it is not known, and not said.
    as_draft = not pull.events_cut and (drafts[0].kind == "ready" if drafts else pull.draft)
    out.append(Moment(pull.created, ("◌" if as_draft else "○", MUTED), f"{shown(pull.author)} opened it",
                      "as a draft" if as_draft else ""))
    if pull.events_cut:
        out.append(Moment(pull.created, ("…", MUTED), "what happened first is not read"))

    last_ask = {same(event.who): at for at, event in enumerate(pull.events) if event.kind == "asked"}
    waited_on = {same(who) for who in pull.asked}
    for at, event in enumerate(pull.events):
        by = shown(event.by)
        if event.kind == "ready":
            out.append(Moment(event.at, ("○", MUTED), f"{by} marked it ready for review"))
        elif event.kind == "draft":
            out.append(Moment(event.at, ("◌", MUTED), f"{by} made it a draft"))
        else:
            who = same(event.who)
            again = began.get(who) is not None and event.at is not None and began[who] < event.at
            status = ""
            if last_ask[who] == at and who in waited_on:        # the asking they are waited on for
                status = "reviewing" if at_work(pull, event.who) else "no answer yet"
            out.append(Moment(event.at, ("◔", WARN),
                              f"{by} asked {shown(event.who, pull)} to review{' again' if again else ''}", status))
    for who in pull.asked:                                       # asked, by GitHub's list, and no asking was read
        if same(who) not in last_ask:
            was = "were" if picture.is_viewer(who) else "was"
            out.append(Moment(None, ("◔", WARN), f"{shown(who, pull)} {was} asked to review",
                              "reviewing" if at_work(pull, who) else "no answer yet"))

    for review in pull.reviews:
        for step in steps[same(review.who)]:
            out.append(Moment(step.at, step_mark(step), f"{shown(review.who)} {REVIEW_SAID[step.state]}",
                              comments_said(step.threads, step.open)))
    if pull.committed is not None:
        out.append(Moment(pull.committed, CHECK_MARK[pull.checks], f"latest commit {pull.head_oid[:7]}",
                          CHECK_SAID[pull.checks]))

    far_past = datetime.min.replace(tzinfo=timezone.utc)
    out.sort(key=lambda moment: (moment.at is None, moment.at or far_past))     # in the order written, where two tie
    icon, color, label = mark(picture, pull)
    return out + [Moment(None, (icon, color), label, waits_words(picture, pull), now=True)]


def clock(at: datetime, now: datetime, zone: tzinfo | None = None) -> str:
    """When something happened, as a history says it, by the clock of `zone`, or of this computer
    when none is named: the time alone when it was today ("10:05"), with its day when it
    was not ("Nov 30 10:05", "Dec  2 10:05"), and its day and year when it was most of a
    year ago or longer ("Nov 30 2025"): by then the hour says little, and the month alone
    would mislead.

    Each time is told by the clock as it stood at that time, not as it stands now: where
    the clocks change with the season, an hour before they last changed is not what today's
    distance from GitHub's time would make of it. So `at` and `now` are each put on the
    clock by themselves. (This computer's time now, as Python gives it, carries today's distance
    and nothing of the zone's rules: a time put on the clock by that is an hour out
    wherever the clocks have changed since.)"""
    at, now = at.astimezone(zone), now.astimezone(zone)
    if at.date() == now.date():
        return f"{at:%H:%M}"
    day = f"{at:%b} {at.day:>2}"
    return f"{day} {at:%H:%M}" if abs((now - at).days) < 300 else f"{day} {at.year}"


# ---- what needs effort -----------------------------------------------------------------

@dataclass
class Effort:
    pull: PullRequest             # the pull request where the wait ends
    standing: Standing
    mine: bool                    # the viewer is one of those who must act
    who: str                      # who must act, as shown: "you", "bob, carol", "Platform"
    undecided: bool = False       # a team is among those it waits on, the viewer's teams are not
                                  # known yet, and it is not the viewer's already: whether it will
                                  # be cannot be said, so for now it is nobody's
    behind: list[PullRequest] = field(default_factory=list)     # the ones queued behind it
    waiting: int = 0              # idle agents: the ones on it, and the ones queued behind
    quiet: str = ""

    @property
    def urgency(self) -> str:
        held = f"{self.waiting} agent{'' if self.waiting == 1 else 's'} waiting · " if self.waiting else ""
        return f"{held}quiet {self.quiet}"


def needs_effort(picture: Picture, now: datetime | None = None) -> list[Effort]:
    """Every pull request that waits on a human and that no agent is working on, most
    urgent first: whether any agent sits idle because of it, then how long it has been
    quiet. Pull requests queued behind another are counted with the one they wait on.

    Worked out once per picture: the counts, the cards and the focus all ask for it on
    every draw. Only an answer for a given `now` is worked out afresh (and not kept)."""
    if now is not None:
        return _needs_effort(picture, now)
    if picture.efforts is None:
        picture.efforts = _needs_effort(picture, datetime.now(timezone.utc))
    return list(picture.efforts)


def _needs_effort(picture: Picture, now: datetime) -> list[Effort]:
    found: dict[Key, Effort] = {}
    queued: list[PullRequest] = []
    for pull in picture.all():
        here = picture.stand(pull)
        if here.queued:
            queued.append(pull)
        elif here.who and not picture.working(pull):
            idle = sum(a.idle for a in picture.on(pull))
            mine = picture.mine(pull)
            found[key_of(pull)] = Effort(pull, here, mine, ", ".join(picture.shown(w, pull) for w in here.who),
                                         undecided=not mine and any(picture.undecided(w, pull) for w in here.who),
                                         waiting=idle, quiet=quiet(pull, now))
    for pull in queued:
        end = picture.stand(pull).end
        effort = found.get(key_of(end.pull)) if end is not None else None
        if effort is not None:
            effort.behind.append(pull)
            effort.waiting += sum(a.idle for a in picture.on(pull))
    far = datetime.max.replace(tzinfo=timezone.utc)
    return sorted(found.values(), key=lambda e: (e.waiting == 0, e.pull.updated or far))


def asking(picture: Picture) -> list[Agent]:
    """The viewer's own agents that are on no pull request and are at their prompt, in the
    order of the list. Each is something only the viewer can get moving, as a pull request
    that waits on them is: it is counted as theirs, and said where what needs effort is.
    It is not one of `needs_effort`'s, which are pull requests, each with where it stands."""
    return [agent for name in picture.names for agent in picture.early(name)
            if agent.state == "at its prompt" and picture.is_viewer(agent.operator)]


# ---- the humans ------------------------------------------------------------------------

@dataclass
class Person:
    """Who a card is for: a human, or a team a review was asked of."""
    login: str                    # a team's is "team/org/slug"
    name: str                     # as shown: "you" for the viewer, a team's name
    to_act: list[PullRequest] = field(default_factory=list)     # what waits on them
    agents: list[Agent] = field(default_factory=list)           # the agents they operate
    kind: str = "human"           # "human" | "team" | "org" (an organization, as maintainer)
    viewer: bool = False          # the viewer's own card. Told by this, never by the name: a
                                  # team may be called anything, "you" included
    yours: bool = False           # the viewer, a team the viewer is on, or an organization they
                                  # have rights in
    dot: bool = False             # something here is the viewer's to act on
    at_work: bool = False         # a program that is reviewing something now (`at_work`)
    holds: bool = False           # something of the viewer's waits on them: a pull request the viewer
                                  # wrote or has an agent on, or one queued behind what waits on them

    @property
    def bare(self) -> bool:
        """A name and nothing under it: not the viewer, and no agents. The bare ones share
        a card, their names one under another (board.lay_cards)."""
        return not self.viewer and not self.agents


def humans(picture: Picture) -> list[Person]:
    """Who has a place among the cards, in the order they stand there.

    The viewer first. Then everyone else who has agents, each with a card of their own.
    Then the ones with none, who are a name and no more (`Person.bare`): the viewer's teams
    that something waits on (with the organizations they have rights in), and whoever
    holds up something of the viewer's (`Person.holds`). Within each, the one waited on
    longest first.

    Someone with no agents whose wait is no business of the viewer's has no place: on a
    repository with many contributors that is every author whose own pull request waits
    on them, and they would crowd out the viewer's own agents. They are in the list, and
    in what needs effort, as before. Someone nothing waits on has none either: on a real
    repository that is every stranger who ever left a review.

    A team has a place as a human has; what waits on it is on its name alone, not on its
    members'. A team that is still undecided has none."""
    found: dict[str, Person] = {}
    if picture.viewer:
        found[picture.viewer.lower()] = Person(picture.viewer, "you", viewer=True, yours=True)

    def card(who: str) -> Person:
        kind = "team" if is_team(who) else "org" if picture.is_org(who) else "human"
        return found.setdefault(who.lower(), Person(who, picture.shown(who), yours=picture.yours(who), kind=kind))

    def of_viewer(pull: PullRequest) -> bool:
        """The viewer wrote it, or has an agent on it."""
        return picture.is_viewer(pull.author) or any(picture.is_viewer(a.operator) for a in picture.on(pull))

    for effort in needs_effort(picture):
        held = any(of_viewer(pull) for pull in [effort.pull, *effort.behind])
        for who in effort.standing.who:
            if picture.undecided(who):
                continue
            person = card(who)
            person.to_act.append(effort.pull)
            person.dot = person.dot or picture.acts_as(who, effort.pull)
            person.at_work = person.at_work or at_work(effort.pull, who)
            person.holds = person.holds or held
    for agents in picture.agents.values():
        for agent in agents:
            card(agent.operator).agents.append(agent)
    if asking(picture):                                      # theirs to answer: the dot is on their card
        found[picture.viewer.lower()].dot = True
    far = datetime.max.replace(tzinfo=timezone.utc)

    def longest(person: Person) -> datetime:
        return min((p.updated or far for p in person.to_act), default=far)

    def own_team(person: Person) -> bool:
        return person.kind in ("team", "org") and person.yours

    viewer = [p for p in found.values() if p.viewer]
    crews = sorted((p for p in found.values() if not p.viewer and p.agents), key=longest)
    teams = sorted((p for p in found.values() if p.bare and own_team(p) and p.to_act), key=longest)
    others = sorted((p for p in found.values() if p.bare and not own_team(p) and p.holds), key=longest)
    return viewer + crews + teams + others


# ---- focus -----------------------------------------------------------------------------

@dataclass(frozen=True)
class Focus:
    kind: str = "all"             # "all" | "crew" (a human and their agents) | "human" | "agent"
    human: str = ""               # the login, lower case; for a team's card, its "team/org/slug"
    agent: tuple | None = None    # Agent.key, for kind "agent"


def focuses(picture: Picture) -> list[Focus]:
    """The steps of the focus key: everyone; then, for each of `humans`, the human with
    their agents (a crew), and when they have agents, the human alone and each agent. One
    with no agents, a team among them, is one step: what waits on them."""
    out = [Focus()]
    for person in humans(picture):
        out.append(Focus("crew", person.login.lower()))
        if person.agents:
            out.append(Focus("human", person.login.lower()))
            out += [Focus("agent", person.login.lower(), agent.key) for agent in person.agents]
    return out


def in_focus(picture: Picture, pull: PullRequest, focus: Focus) -> bool:
    """Whether a pull request belongs to what is in focus. A human's are the ones they
    wrote and the ones that wait on them; a crew adds the ones their agents are on; an
    agent's are the one it is on and the ones queued behind that one. It is the card in
    focus that the movers are compared with, never the viewer: what waits on a team is in
    that team's focus, and in no member's."""
    if focus.kind == "all":
        return True
    here = picture.stand(pull)
    if focus.kind == "agent":
        end = (here.end or here).pull
        return any(a.key == focus.agent for a in picture.on(pull) + picture.on(end))
    theirs = (pull.author.lower() == focus.human
              or any(w.lower() == focus.human for w in here.movers + here.who))
    if focus.kind == "human":
        return theirs
    return theirs or any(a.operator.lower() == focus.human for a in picture.on(pull))


def agent_in_focus(agent: Agent, focus: Focus) -> bool:
    """Whether an agent that is on no pull request belongs to what is in focus: everyone,
    its human with their agents, or itself. The human alone is their pull requests."""
    if focus.kind == "agent":
        return agent.key == focus.agent
    return focus.kind == "all" or (focus.kind == "crew" and agent.operator.lower() == focus.human)


# ---- the top line's counts -------------------------------------------------------------

def counts(picture: Picture, repo: str) -> tuple[int, int]:
    """For one repository: (what the viewer can get moving, other people and teams that
    something there waits on). The first is the pull requests that wait on the viewer and
    their own agents there that have no pull request yet and are at their prompt
    (`asking`). A team the viewer acts for is not one of the others, and an undecided one
    is not counted either way."""
    low = repo.lower()
    found = [e for e in needs_effort(picture) if e.pull.repo.lower() == low]
    people = {w.lower() for e in found for w in e.standing.who
              if not picture.acts_as(w, e.pull) and not picture.undecided(w, e.pull)}
    return sum(e.mine for e in found) + sum(a.repo.lower() == low for a in asking(picture)), len(people)


def labels(names: list[str]) -> dict[str, str]:
    """A short name for each repository: the part after the slash, unless two repositories
    share it (a fork and the repository it came from), which keep their owners."""
    short = [name.split("/", 1)[-1].lower() for name in names]
    return {name: (name.split("/", 1)[-1] if short.count(name.split("/", 1)[-1].lower()) == 1 else name)
            for name in names}


# ---- what changed between two readings -------------------------------------------------

def fingerprint(picture: Picture, pull: PullRequest) -> tuple:
    """The facts about a pull request that show on screen. Two readings with the same
    fingerprint look the same."""
    here = picture.stand(pull)
    return (pull.title, pull.draft, pull.mergeable, pull.checks, pull.decision, tuple(pull.asked),
            tuple((r.who, r.state, r.open, tuple((s.state, s.threads, s.open) for s in r.trail))
                  for r in pull.reviews), pull.comments_open, pull.comments_total,
            pull.base, pull.parent, tuple(here.movers), here.move, tuple(here.chain))


def waits_words(picture: Picture, pull: PullRequest) -> str:
    """ "waits on bob to review", "waits on you to merge", "checks running". """
    here = picture.stand(pull)
    if not here.movers:
        return here.move
    end = (here.end or here).pull                       # whose move it is: where the wait ends
    who = ", ".join(picture.shown(w, end) for w in here.movers)
    through = f" (behind #{here.chain[0]})" if here.queued else ""
    return f"waits on {who} to {here.move}{through}"


@dataclass
class Change:
    key: Key
    said: str                     # one line: "#12 bob approved · waits on you to merge"
    pull: PullRequest | None      # None when it is no longer open
    opened: bool = False          # it was opened since the reading before: not one open all along
                                  # that has only now come into what is read


CLOCKS_APART = timedelta(minutes=2)    # how far this computer's clock and GitHub's are allowed to disagree


def changes(before: Picture | None, after: Picture, repo: str) -> list[Change]:
    """What changed in one repository between two readings: new pull requests, ones no
    longer open, and ones whose facts on screen changed, each with a line to say.

    A pull request that was not in the reading before is not always one just opened
    (`Change.opened`). A repository with many open is read only as far as its most recent,
    and an older one comes into that when another closes; and one that was never held may
    be read on its own, when a webhook names it. So it is newly opened only when GitHub
    says it was created since the reading before was taken, less CLOCKS_APART. That
    allowance errs the safe way: one created within it and missing from that reading was
    opened since all the same. When GitHub does not say when, it is not taken for new."""
    if before is None:
        return []
    low = repo.lower()
    old = {key_of(p): p for p in before.all() if p.repo.lower() == low}
    new = {key_of(p): p for p in after.all() if p.repo.lower() == low}
    if low not in before.pulls:                   # the first reading: everything is new, nothing changed
        return []
    out: list[Change] = []
    since = before.pulls[low].at - CLOCKS_APART
    for key, pull in new.items():
        if key not in old:
            out.append(Change(key, f"#{pull.number} opened by {after.shown(pull.author)} · "
                                   f"{waits_words(after, pull)}", pull,
                              pull.created is not None and pull.created >= since))
        elif fingerprint(before, old[key]) != fingerprint(after, pull):
            out.append(Change(key, f"#{pull.number} {_difference(before, old[key], after, pull)}", pull))
    for key, pull in old.items():
        if key not in new:
            out.append(Change(key, f"#{pull.number} is no longer open (merged or closed)", None))
    return out


def _difference(before: Picture, old: PullRequest, after: Picture, new: PullRequest) -> str:
    """The first thing that changed, in words, then where the pull request stands now."""
    said = ""
    was = {r.who: r.state for r in old.reviews}
    for review in new.reviews:
        if was.get(review.who) != review.state:
            said = f"{after.shown(review.who)} {REVIEW_SAID[review.state]}"
            break
    if not said:
        asked = [w for w in new.asked if w not in old.asked]
        if asked:
            said = f"{', '.join(after.shown(w) for w in asked)} asked to review"
        elif new.comments_open != old.comments_open:
            n = new.comments_open
            said = f"{n} comment{'' if n == 1 else 's'} to resolve" if n else "all comments resolved"
        elif new.checks != old.checks:
            said = CHECK_SAID[new.checks]
        elif new.draft != old.draft:
            said = "is a draft again" if new.draft else "is ready for review"
        elif new.mergeable != old.mergeable:
            said = "has a merge conflict" if new.mergeable == "conflict" else "no longer conflicts"
        elif new.title != old.title:
            said = "was renamed"
    now = waits_words(after, new)
    return f"{said} · {now}" if said else f"now {now}"
