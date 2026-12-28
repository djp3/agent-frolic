# Copyright (C) 2026 Don Patterson
# SPDX-License-Identifier: GPL-3.0-or-later
"""The team's agents, from what the agent-grange reports to where they are drawn: which
pull request an agent is on, what it is doing there, and how the app keeps asking."""
import random
import time
from dataclasses import replace
from datetime import datetime, timezone

import pytest

import board
import grange
import keychain
import main
from canvas import Lit, plain
from grange import GrangeError, Lead, Reading, Reported, out_of_date
import picture as pictures
from picture import (LOOKS, ON_COMMAND, SPIN, Agent, Focus, Person, Picture, agent_cell, agent_name, agent_state,
                     asking, astray, cells, doing, early, focuses, inks, line_agents, located, located_in, look,
                     needs_effort, placed, progress, said_of, words)
from pulls import RepoPulls, parse_pull, stack
from repos import RepoStore
from settings import Settings
from standins import (SOON, TOKEN, FakeClipboard, FakeGrange, FakePulls, age, drive, screen, settle, team, to_setup,
                      until)
from test_pulls import node, review
from theme import GOOD, INK, INK2, LIGHT_AT_WORK, LIGHT_ON_COMMAND, MUTED, WAITING

NOW = datetime(2026, 11, 14, 16, 0, tzinfo=timezone.utc)
TIP = "a1" * 20
ASK = lambda *who: {"nodes": [{"requestedReviewer": {"__typename": "User", "login": w}} for w in who]}  # noqa: E731
APPROVED = lambda who: {"nodes": [review(who, "APPROVED", "2026-11-12T10:00:00Z")]}                      # noqa: E731
ASK_TEAM = lambda slug: {"nodes": [{"requestedReviewer": {"__typename": "Team", "slug": slug}}]}        # noqa: E731


def app_nodes():
    return [
        node(98, "proj-86-fix-tests", author={"login": "djp3"}, baseRefOid=TIP,
             reviewRequests=ASK("bob")),                                         # waits on bob
        node(102, "proj-91-more-tests", base="proj-86-fix-tests", author={"login": "djp3"},
             reviewDecision="APPROVED", latestOpinionatedReviews=APPROVED("bob")),   # to merge, once 98 lands
        node(99, "limits", author={"login": "djp3"}, baseRefOid=TIP, title="PROJ-87: rate limits",
             isDraft=True),                                                      # djp3: finish the draft
        node(7, "proj-12-docs", author={"login": "mira"}, baseRefOid=TIP,
             reviewRequests=ASK("djp3")),                                        # waits on djp3
        node(40, "sec-4-bump-a", author={"login": "dependabot"}, baseRefOid=TIP,
             reviewRequests=ASK_TEAM("platform")),                               # waits on a team
    ]


def web_nodes():
    return [node(98, "ops-3-deploy", author={"login": "kenji"}, baseRefOid=TIP)]


def read(name, nodes):
    return RepoPulls(name, "main", stack([parse_pull(name, n) for n in nodes], "main"), len(nodes), NOW, TIP)


def picture(*reported, viewer="djp3", teams=None):
    return Picture(["o/app", "o/web"], {"o/app": read("o/app", app_nodes()), "o/web": read("o/web", web_nodes())},
                   viewer, reported=tuple(reported), teams=teams or {})


def where(*reported):
    """(repository, number) for each reported agent that is on a pull request."""
    pic = picture()
    return [(pull.repo, pull.number) for _, pull in located(reported, pic.all())]


def said(pic, repo, number):
    """Column 1 of a pull request, a line at a time: owner | state | waits on."""
    return [" | ".join(plain(cell).rstrip() for cell in row).rstrip()
            for row in cells(pic, pic.find((repo, number)))]


# ---- which pull request an agent is on -------------------------------------------------

@pytest.mark.parametrize("name, read", [
    ("o-app-pr-98 fix tests", [("o-app", 98)]), ("O-App-PR-98", [("o-app", 98)]),
    ("acme-web-pr-0017-01", [("acme-web", 17)]), ("review of o-app-pr-3", [("o-app", 3)]),
    ("o-app-pr-98 then o-web-pr-98", [("o-app", 98)]),               # the first word that says one is the one
    ("fix tests", []), ("pr-98", []), ("-pr-98", []), ("o-app-pr-", []), ("o-app-pr-x9", []),
    ("o-app pr-98", []), ("o-app-pr 98", []), ("", []),
    ("app-pr-98", [("app", 98)]),                                    # it reads: whether it fits is another matter
    ("see:o-app-pr-98", [("see:o-app", 98)]),                        # a word runs from one space to the next
    ("acme-notes-pr-2024-pr-7 tidy", [("acme-notes", 2024), ("acme-notes-pr-2024", 7)])])
def test_a_name_says_a_repository_and_a_pull_requests_number(name, read):
    assert [(one.repo, one.number) for one in pictures.said(name)] == read


def test_the_repository_in_the_name_says_whose_pull_request_98_it_is():
    """Both repositories have a pull request 98."""
    assert where(Reported("djp3", "o-app-pr-98 fix tests", "busy")) == [("o/app", 98)]
    assert where(Reported("kenji", "O-WEB-PR-98", "busy")) == [("o/web", 98)]


def test_a_ticket_in_a_branch_or_a_title_plays_no_part():
    """#98's branch has "proj-86" in it and #99's title "PROJ-87". A name that says a ticket
    and a number is on neither, and one that says the repository needs no ticket."""
    assert where(Reported("djp3", "proj-86-pr-98", "busy"), Reported("djp3", "proj-87-pr-99", "busy")) == []
    assert where(Reported("djp3", "o-app-pr-99", "busy")) == [("o/app", 99)]


def test_a_name_that_does_not_say_whose_repository_is_on_nothing():
    """A teammate's board may show another repository of that name: the owner is never guessed."""
    assert where(Reported("djp3", "app-pr-98", "busy"), Reported("djp3", "web-pr-98", "busy")) == []


def test_the_repository_is_read_from_where_its_word_begins():
    """"my-o-app" is another owner's repository for all the name says, not o/app."""
    assert where(Reported("djp3", "my-o-app-pr-98", "busy"), Reported("djp3", "see:o-app-pr-98", "busy")) == []
    assert where(Reported("djp3", "see: o-app-pr-98", "busy")) == [("o/app", 98)]


def test_an_agent_that_names_no_pull_request_here_is_on_none():
    assert where(Reported("djp3", "scratch", "busy"), Reported("djp3", "o-app-pr-5", "busy"),
                 Reported("djp3", "o-docs-pr-98", "busy")) == []


def test_an_agent_whose_session_has_ended_is_on_nothing():
    assert where(Reported("djp3", "o-app-pr-98", "dead")) == []


def alike(first=5, second=5):
    """Two repositories a name writes the same way ("acme-web-api"), each with one pull request."""
    return {"acme/web-api": read("acme/web-api", [node(first, "a", author={"login": "djp3"}, baseRefOid=TIP)]),
            "acme-web/api": read("acme-web/api", [node(second, "b", author={"login": "kenji"}, baseRefOid=TIP)])}


def test_two_pull_requests_a_name_fits_are_not_guessed_between():
    both = alike()
    pic = Picture(list(both), both, "djp3")
    assert located([Reported("djp3", "acme-web-api-pr-5", "busy")], pic.all()) == []


def test_two_repositories_written_alike_are_told_apart_when_only_one_has_the_number():
    both = alike(5, 6)
    reported = (Reported("djp3", "acme-web-api-pr-5", "busy"), Reported("djp3", "acme-web-api-pr-6", "busy"))
    assert sorted(Picture(list(both), both, "djp3", reported=reported).agents) == [
        ("acme-web/api", 6), ("acme/web-api", 5)]


def test_hiding_one_of_two_a_name_fits_does_not_say_which_was_meant():
    both = alike()
    busy = (Reported("djp3", "acme-web-api-pr-5", "busy"),)
    for shown in (list(both), ["acme/web-api"], ["acme-web/api"]):
        pic = Picture(shown, both, "djp3", reported=busy)
        assert pic.agents == {}, shown
        assert all(pic.mine(pull) == Picture(shown, both, "djp3").mine(pull) for pull in pic.all())


def test_a_repository_that_is_not_shown_has_no_agents():
    pic = Picture(["o/web"], {"o/app": read("o/app", app_nodes()), "o/web": read("o/web", web_nodes())}, "djp3",
                  reported=(Reported("djp3", "o-app-pr-98", "busy"),))
    assert pic.agents == {}


def test_a_repository_with_pr_and_a_number_in_its_own_name_has_its_agents():
    """Its word reads two ways, and only one of them is a pull request that is there."""
    pulls = {"acme/notes-pr-2024": read("acme/notes-pr-2024", [node(7, "x", author={"login": "djp3"})])}
    pic = Picture(list(pulls), pulls, "djp3", reported=(Reported("djp3", "acme-notes-pr-2024-pr-7 tidy", "busy"),))
    assert [(a.number, a.note) for a in pic.agents[("acme/notes-pr-2024", 7)]] == [(7, "tidy")]


def test_the_name_to_use_puts_an_agent_on_its_pull_request():
    pic = picture()
    assert agent_name(pic.find(("o/app", 98))) == "o-app-pr-98"
    assert agent_name(parse_pull("Acme/Web.Console", node(3, "x"))) == "Acme-Web.Console-pr-3"    # as GitHub spells it
    for pull in pic.all():
        one = Reported("bob", agent_name(pull), "busy")
        assert located([one], pic.all()) == [(one, pull)]


# ---- why an agent is on none --------------------------------------------------------------

def lost(*names, shown=("o/app", "o/web"), pulls=None, state="busy"):
    """(name, why) for each of djp3's agents so named that tried to say a pull request and
    is on none. o/docs is on the list too, and has never been read."""
    if pulls is None:
        pulls = {"o/app": read("o/app", app_nodes()), "o/web": read("o/web", web_nodes())}
    reported = [Reported("djp3", name, state) for name in names]
    return [(one.one.name, one.why) for one in astray(reported, shown, pulls, ["o/app", "o/web", "o/docs"])]


def test_a_name_that_tried_and_is_on_nothing_is_given_with_why():
    assert lost("app-pr-98", "o-tools-pr-3", "proj-86-pr-98") == [
        ("app-pr-98", "say whose repository: o-app-pr-98"),
        ("o-tools-pr-3", "names no repository on your list"),
        ("proj-86-pr-98", "names no repository on your list")]


def test_an_agent_that_is_where_it_says_or_says_nothing_is_not_astray():
    assert lost("o-app-pr-98", "O-Web-PR-98 deploy", "scratch", "pr-98") == []
    assert lost("o-app-pr-5 fix") == []                      # not open: it is drawn in o/app, as one with none
    assert lost("o-app-pr-5", state="dead") == []                                 # its session has ended


def test_an_agent_of_a_hidden_repository_is_hidden_with_it_and_not_astray():
    assert lost("o-app-pr-98", "o-app-pr-5", shown=("o/web",)) == []


def test_a_repository_not_read_yet_may_have_the_pull_request_for_all_that_is_known():
    assert lost("o-docs-pr-3") == []                                              # on the list, never read
    only = {"o/web": read("o/web", web_nodes())}
    assert lost("o-app-pr-98", pulls=only) == []                                  # shown, and its read still to come


def test_a_name_that_fits_two_pull_requests_is_a_tie_and_says_which():
    both, one = alike(), [Reported("djp3", "acme-web-api-pr-5", "busy")]
    assert [(got.why, got.tie) for got in astray(one, list(both), both, list(both))] == [
        ("fits acme/web-api #5 and acme-web/api #5", "pull requests")]
    hidden = astray(one, ["acme/web-api"], both, list(both))                      # hiding one settles nothing
    assert [got.tie for got in hidden] == ["pull requests"]
    assert astray(one, [], both, list(both)) == []                                # both hidden: it is hidden with them


def test_a_name_without_its_owner_is_told_every_repository_it_could_mean():
    both, one = alike(), [Reported("djp3", "api-pr-5", "busy")]
    assert [got.why for got in astray(one, list(both), both, ["acme-web/api", "bob/api"])] == [
        "say whose repository: acme-web-api-pr-5 or bob-api-pr-5"]


def test_every_agent_whose_name_tries_is_on_its_pull_request_or_in_its_repository_or_astray_and_only_one():
    reported = [Reported("djp3", name, "busy") for name in (
        "o-app-pr-98", "o-app-pr-5", "app-pr-98", "o-tools-pr-3", "scratch", "o-web-pr-98 deploy")]
    pulls = {"o/app": read("o/app", app_nodes()), "o/web": read("o/web", web_nodes())}
    on = [one.name for one, _ in located_in(reported, ["o/app", "o/web"], pulls)]
    alone = [found.one.name for found in early(reported, ["o/app", "o/web"], (), pulls)]
    off = [one.one.name for one in astray(reported, ["o/app", "o/web"], pulls)]
    assert sorted(on + alone + off) == sorted(one.name for one in reported if pictures.said(one.name))
    assert alone == ["o-app-pr-5"] and len(set(on + alone + off)) == len(on + alone + off)


# ---- an agent that has no pull request yet -------------------------------------------------

def early_in(*reported, shown=("o/app", "o/web"), listed=("o/app", "o/web", "o/docs")):
    """(name, repository, what the name goes on to say) for each agent at work with no pull
    request yet. o/docs is on the list too, and hidden."""
    return [(one.name, repo, one.name[end:]) for one, repo, end, _ in early(reported, shown, listed)]


def test_an_agent_with_no_pull_request_yet_says_its_repository_as_a_word_of_its_own():
    names = ("o-app reflow fix", "O-App", "notes on o-web deploy", "o-app o-web")
    assert early_in(*(Reported("djp3", name, "busy") for name in names)) == [
        ("o-app reflow fix", "o/app", " reflow fix"), ("O-App", "o/app", ""),
        ("notes on o-web deploy", "o/web", " deploy"), ("o-app o-web", "o/app", " o-web")]    # the first such word


def test_a_repository_run_on_with_other_words_is_not_read_as_one():
    """Where the repository's name ends in "o-app-reflow-fix" cannot be told without a guess."""
    names = ("o-app-reflow-fix", "my-o-app", "app", "o-app:", "o/app", "scratch", "")
    assert early_in(*(Reported("djp3", name, "busy") for name in names)) == []


def test_a_name_that_says_a_pull_request_is_read_that_way_and_not_by_a_repository_it_also_says():
    """"o-web o-app-pr-98" says pull request 98 of o/app, though "o-web" is a word of it too:
    the agent is on that pull request, and not at work in o/web with none."""
    said = (Reported("djp3", "o-web o-app-pr-98", "busy"), Reported("djp3", "o-web o-app-pr-5", "busy"))
    assert early_in(*said) == []                             # without the readings, no such name says where
    pic = picture(*said)
    assert [(a.number, a.early) for a in pic.agents[("o/app", 98)]] == [(98, False)]
    assert [(a.named, a.note) for a in pic.early("o/app")] == [(5, "")] and pic.early("o/web") == []


def test_an_agent_with_none_yet_is_put_only_in_a_repository_that_is_shown():
    assert early_in(Reported("djp3", "o-app", "busy"), shown=("o/web",)) == []            # hidden with it
    assert early_in(Reported("djp3", "o-docs", "busy")) == []                             # on the list, and hidden
    assert early_in(Reported("djp3", "o-tools", "busy")) == []                            # not on the list at all
    assert early_in(Reported("djp3", "o-app", "dead")) == []                              # its session has ended
    assert lost("o-app", "o-docs", "o-tools", shown=("o/web",)) == []                     # and none of them is astray


def test_an_agent_is_not_put_in_one_of_two_repositories_written_alike_and_is_said_to_fit_both():
    both, one = alike(), [Reported("djp3", "acme-web-api reflow", "busy")]
    for shown in (list(both), ["acme/web-api"], ["acme-web/api"]):
        assert early(one, shown, list(both)) == [], shown                                 # hiding one does not say which
        assert [(got.why, got.tie) for got in astray(one, shown, both, list(both))] == [
            ("fits acme/web-api and acme-web/api", "repositories")], shown
    assert astray(one, [], both, list(both)) == []                                        # both hidden: hidden with them
    assert Picture(list(both), both, "djp3", reported=tuple(one)).agents == {}
    # The other may be hidden and never read: the picture knows of it from the list.
    only = {"acme/web-api": both["acme/web-api"]}
    assert Picture(["acme/web-api"], only, "djp3", reported=tuple(one), listed=tuple(both)).agents == {}
    assert list(Picture(["acme/web-api"], only, "djp3", reported=tuple(one)).agents) == [("acme/web-api", 0)]


def test_an_agent_with_none_yet_is_kept_under_its_repository_and_the_number_nought():
    pic = picture(Reported("djp3", "o-app reflow fix", "idle"), Reported("djp3", "o-app", "busy"),
                  Reported("bob", "o-web deploy", "waiting"), Reported("bob", "o-web", "pondering"),
                  Reported("djp3", "o-app-pr-98", "busy"))
    assert [(a.operator, a.serial, a.number, a.role, a.state, a.note, a.early) for a in pic.early("O/App")] == [
        ("djp3", "01", 0, "author", "working", "", True),
        ("djp3", "02", 0, "author", "at its prompt", "reflow fix", True)]
    assert [(a.serial, a.state, a.note) for a in pic.early("o/web")] == [
        ("01", "unknown", ""), ("02", "at its prompt", "deploy")]
    assert [(a.serial, a.early) for a in pic.agents[("o/app", 98)]] == [("03", False)]    # numbered on with those
    assert pic.on(pic.find(("o/app", 98))) == pic.agents[("o/app", 98)]                   # and no pull request's agents


@pytest.mark.parametrize("word, state", [
    ("busy", "working"), ("waiting", "at its prompt"), ("idle", "at its prompt"),
    ("shell", "at its prompt"), ("dozing", "unknown")])
def test_an_idle_agent_with_none_yet_is_at_its_prompt_since_it_waits_on_nobody_else(word, state):
    assert [a.state for a in picture(Reported("bob", "o-app", word)).early("o/app")] == [state]


def test_an_agent_with_none_yet_is_numbered_as_the_others_are():
    numbers = {}

    def numbered_in(*names):
        pic = Picture(["o/app"], {"o/app": read("o/app", app_nodes())}, "djp3", numbers=numbers,
                      reported=tuple(Reported("djp3", f"o-app {name}", "busy") for name in names))
        return {agent.note: agent.serial for agent in pic.early("o/app")}

    assert numbered_in("a", "b", "c") == {"a": "01", "b": "02", "c": "03"}
    assert numbered_in("b", "c") == {"b": "02", "c": "01"}                        # a has ended: the last takes its number
    assert numbers == {"djp3": {"o-app b": 2, "o-app c": 1}}
    assert numbered_in() == {} and numbers == {}


def test_an_agent_with_none_yet_has_a_row_under_its_repository_before_its_branches():
    pic = picture(Reported("djp3", "o-app reflow", "busy"), Reported("bob", "o-web", "busy"))
    kinds = [(row.kind, row.repo) for row in pictures.tree(pic)]
    assert kinds[:3] == [("repo", "o/app"), ("agent", "o/app"), ("base", "o/app")]
    assert kinds[kinds.index(("repo", "o/web")) + 1] == ("agent", "o/web")
    assert [row.agent.note for row in pictures.tree(pic) if row.kind == "agent"] == ["reflow", ""]
    unread = Picture(["o/docs"], {}, "djp3", reported=(Reported("djp3", "o-docs", "busy"),))
    assert [row.kind for row in pictures.tree(unread)] == ["repo", "note", "agent"]       # a repository not read yet
    assert [row.kind for row in pictures.tree(picture())].count("agent") == 0


def test_the_viewers_own_agent_with_none_yet_at_its_prompt_is_theirs_to_get_moving():
    reported = (Reported("djp3", "o-web hotfix", "idle"), Reported("bob", "o-web deploy", "idle"),
                Reported("djp3", "o-web", "busy"))
    before, pic = picture(), picture(*reported)
    assert [(a.operator, a.note) for a in pictures.asking(pic)] == [("djp3", "hotfix")]   # not bob's, nor one at work
    yours, others = pictures.counts(before, "o/web")
    assert pictures.counts(pic, "o/web") == (yours + 1, others)                           # counted as theirs there,
    assert pictures.counts(pic, "o/app") == pictures.counts(before, "o/app")              # and nowhere else
    assert [key for key in map(lambda e: (e.pull.repo, e.pull.number), needs_effort(pic))] == [
        (e.pull.repo, e.pull.number) for e in needs_effort(before)]                       # which are pull requests
    only = {"o/web": read("o/web", web_nodes())}                                          # nothing there waits on them
    assert not pictures.humans(Picture(["o/web"], only, "djp3"))[0].dot
    assert pictures.humans(Picture(["o/web"], only, "djp3", reported=reported))[0].dot    # but their agent does


def test_an_agent_with_none_yet_is_a_stop_of_the_focus_and_in_focus_with_its_human():
    pic = picture(Reported("bob", "o-web deploy", "busy"))
    agent, = pic.early("o/web")
    stop = Focus("agent", "bob", agent.key)
    assert stop in focuses(pic)
    assert all(pictures.agent_in_focus(agent, focus) for focus in (Focus(), Focus("crew", "bob"), stop))
    assert not any(pictures.agent_in_focus(agent, focus) for focus in (
        Focus("human", "bob"), Focus("crew", "djp3"), Focus("agent", "bob", ("bob", "o/web", 0, "another"))))
    assert not any(pictures.in_focus(pic, pull, stop) for pull in pic.all())              # it is on no pull request


# ---- an agent named for a pull request that is not open -----------------------------------

def both_read():
    return {"o/app": read("o/app", app_nodes()), "o/web": read("o/web", web_nodes())}


def named_in(*names, shown=("o/app", "o/web"), pulls=None, state="busy"):
    """(name, repository, the pull request it names, what the name goes on to say) for each of
    djp3's agents so named that is at work on no pull request. o/docs is on the list too,
    hidden and never read."""
    reported = [Reported("djp3", name, state) for name in names]
    found = early(reported, shown, ("o/app", "o/web", "o/docs"), both_read() if pulls is None else pulls)
    return [(one.name, repo, named, one.name[end:]) for one, repo, end, named in found]


def test_an_agent_named_for_a_pull_request_that_is_not_open_is_at_work_in_its_repository():
    """It was drawn nowhere: named for a pull request still to be opened, or for one merged
    since, an agent went missing from the board. o/app has no pull request 5 open, and
    o/web no 7."""
    assert named_in("o-app-pr-5 fix tests", "O-Web-PR-0007", "notes on o-app-pr-5", "o-app o-app-pr-5") == [
        ("o-app-pr-5 fix tests", "o/app", 5, " fix tests"), ("O-Web-PR-0007", "o/web", 7, ""),
        ("notes on o-app-pr-5", "o/app", 5, ""), ("o-app o-app-pr-5", "o/app", 5, "")]
    assert named_in("o-app-pr-98", "o-web-pr-98 deploy") == []                # open: each is on its pull request
    assert lost("o-app-pr-5 fix tests", "O-Web-PR-0007", "notes on o-app-pr-5") == []     # and none is astray


def test_one_named_for_a_pull_request_is_put_nowhere_until_its_repository_has_been_read():
    """A repository not read yet may have that pull request, for all that is known: when the
    app starts, every agent on a pull request would stand under its repository first."""
    one = [Reported("djp3", "o-app-pr-5", "busy")]
    assert early(one, ["o/app", "o/web"], ["o/app", "o/web"]) == []           # without the readings
    assert early(one, ["o/app", "o/web"], ["o/app", "o/web"], {}) == []       # nothing read yet
    only_web = {"o/web": read("o/web", web_nodes())}
    assert named_in("o-app-pr-5", pulls=only_web) == [] and lost("o-app-pr-5", pulls=only_web) == []
    nothing_open = {"o/app": read("o/app", [])}                               # read, and nothing is open: that is known
    assert named_in("o-app-pr-98", pulls=nothing_open) == [("o-app-pr-98", "o/app", 98, "")]
    unread = Picture(["o/app"], {}, "djp3", reported=tuple(one))
    assert unread.agents == {} and [row.kind for row in pictures.tree(unread)] == ["repo", "note"]


def test_one_named_for_a_pull_request_that_is_not_open_is_put_only_where_one_with_none_would_be():
    assert named_in("o-app-pr-5", shown=("o/web",)) == []                     # hidden with its repository,
    assert lost("o-app-pr-5", shown=("o/web",)) == []                         # and not astray
    assert named_in("o-docs-pr-5") == [] and lost("o-docs-pr-5") == []        # on the list, hidden and never read
    assert named_in("o-app-pr-5", state="dead") == []                         # its session has ended
    assert named_in("o-tools-pr-5", "app-pr-5", "my-o-app-pr-5") == []        # no repository on the list says so:
    assert [why for _, why in lost("o-tools-pr-5", "app-pr-5")] == [          # astray, as it was
        "names no repository on your list", "say whose repository: o-app-pr-5"]


def test_one_named_for_a_pull_request_open_in_neither_of_two_repositories_written_alike_is_in_neither():
    both, one = alike(5, 6), [Reported("djp3", "acme-web-api-pr-7 reflow", "busy")]
    for shown in (list(both), ["acme/web-api"], ["acme-web/api"]):
        assert early(one, shown, list(both), both) == [], shown               # hiding one does not say which
        assert [(got.why, got.tie) for got in astray(one, shown, both, list(both))] == [
            ("fits acme/web-api and acme-web/api", "repositories")], shown
    assert astray(one, [], both, list(both)) == []                            # both hidden: hidden with them
    assert Picture(list(both), both, "djp3", reported=tuple(one)).agents == {}
    # One of the two is still to be read: it may have pull request 7, and nothing is said until then.
    only = {"acme/web-api": both["acme/web-api"]}
    assert early(one, list(both), list(both), only) == [] and astray(one, list(both), only, list(both)) == []


def test_a_repository_with_pr_and_a_number_in_its_own_name_has_its_agent_named_for_one_not_open():
    """Its word reads two ways, and one of them names the repository that is on the list."""
    pulls = {"acme/notes-pr-2024": read("acme/notes-pr-2024", [node(7, "x", author={"login": "djp3"})])}
    pic = Picture(list(pulls), pulls, "djp3", reported=(Reported("djp3", "acme-notes-pr-2024-pr-8 tidy", "busy"),))
    assert [(a.number, a.named, a.note) for a in pic.early("acme/notes-pr-2024")] == [(0, 8, "tidy")]


def test_one_named_for_a_pull_request_that_is_not_open_is_kept_as_one_with_none_and_says_which():
    pic = picture(Reported("djp3", "o-app-pr-5 fix tests", "idle"), Reported("djp3", "o-app reflow", "busy"),
                  Reported("bob", "o-app-pr-5", "shell"), Reported("djp3", "o-app-pr-98", "busy"))
    there = pic.early("o/app")
    assert [(a.operator, a.serial, a.number, a.named, a.role, a.state, a.note, a.early) for a in there] == [
        ("bob", "01", 0, 5, "author", "at its prompt", "", True),
        ("djp3", "01", 0, 0, "author", "working", "reflow", True),            # numbered among the same human's
        ("djp3", "02", 0, 5, "author", "at its prompt", "fix tests", True)]   # there that are on none
    assert [pictures.on_none(pic, a) for a in there] == ["#5 is not open", "no pull request yet", "#5 is not open"]
    assert there[0].command and not there[2].command                          # a command it started still runs
    assert [(a.number, a.named) for a in pic.agents[("o/app", 98)]] == [(98, 0)]          # open: it is on it
    assert [a.note for a in pictures.asking(pic)] == ["fix tests"]            # the viewer's, at its prompt: theirs
    assert [(row.kind, row.agent.named) for row in pictures.tree(pic)[1:4]] == [("agent", 5), ("agent", 0), ("agent", 5)]


def test_a_repository_with_more_open_than_are_read_may_have_that_pull_request_all_the_same():
    """Only the most recent are read: "is not open" would be more than is known."""
    got = read("o/app", app_nodes())
    pic = Picture(["o/app"], {"o/app": replace(got, total=got.total + 400)}, "djp3",
                  reported=(Reported("djp3", "o-app-pr-5", "busy"),))
    agent, = pic.early("o/app")
    assert pictures.on_none(pic, agent) == "#5 is not among those shown"


def test_one_named_ahead_of_its_pull_request_moves_onto_it_when_a_reading_has_it_and_back_when_it_closes():
    numbers = {}
    ahead = (Reported("djp3", "o-web-pr-31 hotfix", "busy"),)

    def drawn(nodes):
        pic = Picture(["o/web"], {"o/web": read("o/web", nodes)}, "djp3", reported=ahead, numbers=numbers)
        return {key: [(a.number, a.named, a.role, a.note) for a in agents] for key, agents in pic.agents.items()}

    assert drawn(web_nodes()) == {("o/web", 0): [(0, 31, "author", "hotfix")]}
    assert numbers == {"djp3": {"o-web-pr-31 hotfix": 1}}
    opened = web_nodes() + [node(31, "hotfix", author={"login": "djp3"}, baseRefOid=TIP)]
    assert drawn(opened) == {("o/web", 31): [(31, 0, "author", "hotfix")]}
    assert numbers == {"djp3": {"o-web-pr-31 hotfix": 1}}                     # its number goes with it
    assert drawn(web_nodes()) == {("o/web", 0): [(0, 31, "author", "hotfix")]}            # merged: it is not gone
    assert numbers == {"djp3": {"o-web-pr-31 hotfix": 1}}


def test_an_agent_keeps_its_number_onto_its_pull_request_and_back_under_its_repository():
    """Its number was its place on one pull request, or among those on none in one
    repository: named ahead of its pull request, it was numbered again when that opened,
    and again when it merged. Here it stands above the one on #98 until its own opens,
    and below it then: its number is not where it stands."""
    numbers = {}

    def serials(nodes, *names):
        pic = Picture(["o/web"], {"o/web": read("o/web", nodes)}, "djp3", numbers=numbers,
                      reported=tuple(Reported("djp3", name, "busy") for name in names))
        return {a.ident: (a.number, a.serial) for agents in pic.agents.values() for a in agents}

    opened = web_nodes() + [node(120, "hotfix", author={"login": "djp3"}, baseRefOid=TIP)]
    assert serials(web_nodes(), "o-web-pr-120", "o-web-pr-98") == {"o-web-pr-120": (0, "01"), "o-web-pr-98": (98, "02")}
    assert serials(opened, "o-web-pr-120", "o-web-pr-98") == {
        "o-web-pr-120": (120, "01"), "o-web-pr-98": (98, "02")}                           # #120 opens: on it, agent 01 still
    assert serials(web_nodes(), "o-web-pr-120", "o-web-pr-98") == {
        "o-web-pr-120": (0, "01"), "o-web-pr-98": (98, "02")}                             # and merges


def test_a_pull_request_is_newly_opened_only_when_it_was_created_since_the_reading_before():
    """One that was not in the reading before may have been open all along: a repository with
    many open is read only as far as its most recent, and an older one comes into that when
    another closes."""
    before = Picture(["o/web"], {"o/web": read("o/web", web_nodes())}, "djp3")       # taken at NOW: the 14th, 16:00

    def opened(created):
        nodes = web_nodes() + [node(31, "hotfix", author={"login": "djp3"}, createdAt=created)]
        change, = pictures.changes(before, Picture(["o/web"], {"o/web": read("o/web", nodes)}, "djp3"), "o/web")
        return change.opened

    assert opened("2026-11-14T16:05:00Z")                    # since that reading was taken
    assert opened("2026-11-14T15:58:30Z")                    # a moment before it, by a clock that disagrees a little:
    assert not opened("2026-11-14T15:57:00Z")                # it was not in that reading, so it is new all the same
    assert not opened("2026-01-05T09:00:00Z")                # open all along
    assert not opened(None)                                  # GitHub did not say when: not taken for new
    assert pictures.CLOCKS_APART.total_seconds() == 120


# ---- who it works for, and its number ---------------------------------------------------

def test_the_authors_agent_works_for_them_and_anyone_elses_reviews():
    pic = picture(Reported("DJP3", "o-app-pr-98 fix tests", "busy"), Reported("bob", "o-app-pr-98 review", "busy"))
    assert [(a.operator, a.role, a.serial) for a in pic.on(pic.find(("o/app", 98)))] == [
        ("DJP3", "author", "01"), ("bob", "review", "01")]


def test_agents_keep_their_numbers_whatever_order_they_are_reported_in():
    one, two = Reported("djp3", "o-app-pr-98 a", "busy"), Reported("djp3", "o-app-pr-98 b", "idle")
    for order in ((one, two), (two, one)):
        pic = picture(*order, Reported("bob", "o-app-pr-98", "busy"))
        assert [(a.operator, a.serial, a.note) for a in pic.agents[("o/app", 98)]] == [
            ("djp3", "01", "a"), ("djp3", "02", "b"), ("bob", "01", "")]


@pytest.mark.parametrize("name, said", [
    ("o-app-pr-98 fix tests", "fix tests"), ("O-APP-PR-98: Fix tests ", "Fix tests"),
    ("o-app-pr-98-fix-tests", "fix-tests"), ("o-app-pr-98", ""), ("acme-web-pr-0017-01", ""),
    ("review of o-app-pr-98", ""), ("scratch", "")])
def test_what_a_name_goes_on_to_say_is_what_the_agent_is_at(name, said):
    assert words(name) == said


def test_what_an_agent_is_at_is_said_on_its_line_of_the_list():
    pic = picture(Reported("djp3", "o-app-pr-98 fix tests", "busy"))
    assert [a.note for a in pic.agents[("o/app", 98)]] == ["fix tests"]


def test_two_sessions_with_one_name_are_two_agents():
    twice = Reported("djp3", "o-app-pr-98", "busy")
    assert [(a.serial, a.key) for a in picture(twice, twice).agents[("o/app", 98)]] == [
        ("01", ("djp3", "o/app", 98, "o-app-pr-98")), ("02", ("djp3", "o/app", 98, "o-app-pr-98\x002"))]


def test_no_two_agents_are_known_by_the_same_thing_whatever_they_are_named():
    """The second of two sessions with one name was known as "name ·2", and a third session
    may be named exactly that: two agents with one key, and tab could not step past them."""
    named = ("o-app-pr-98", "o-app-pr-98", "o-app-pr-98 ·2", "o-app-pr-98 2", "o-app-pr-98 ·2")
    pic = picture(*(Reported("djp3", name, "busy") for name in named))
    agents = pic.agents[("o/app", 98)]
    assert len(agents) == 5 and len({a.key for a in agents}) == 5
    steps = [f for f in focuses(pic) if f.kind == "agent"]
    assert len(steps) == len(set(steps)) == 5                                     # each a stop of its own


def test_an_agent_is_known_by_its_name_when_one_before_it_ends_so_a_focus_on_it_stays():
    a, b, c = (Reported("djp3", f"o-app-pr-98 {letter}", "busy") for letter in "abc")
    before, after = picture(a, b, c), picture(b, c)                               # a ends
    was = {agent.note: agent for agent in before.agents[("o/app", 98)]}
    now = {agent.note: agent for agent in after.agents[("o/app", 98)]}
    assert (was["b"].serial, now["b"].serial) == ("02", "01")                     # its place moves up
    assert was["b"].key == now["b"].key and was["c"].key == now["c"].key          # what it is known by does not
    held = Focus("agent", "djp3", was["b"].key)
    assert held in focuses(before) and held in focuses(after)
    assert Focus("agent", "djp3", was["a"].key) not in focuses(after)             # the one that ended is let go


def numbered(numbers, *names):
    """{what its name goes on to say: its number} for djp3's sessions on #98, built with `numbers`."""
    pic = Picture(["o/app"], {"o/app": read("o/app", app_nodes())}, "djp3", numbers=numbers,
                  reported=tuple(Reported("djp3", f"o-app-pr-98 {name}", "busy") for name in names))
    return {agent.note: agent.serial for agent in pic.agents.get(("o/app", 98), [])}


def test_a_humans_numbers_run_from_01_with_none_left_out_whoever_comes_and_goes():
    """An agent kept its number for as long as its session was reported, and one that ended
    left a number out: an agent 02 and an agent 03 on the board, and no agent 01."""
    numbers = {}
    assert numbered(numbers, "a", "b", "c") == {"a": "01", "b": "02", "c": "03"}
    assert numbered(numbers, "b", "c") == {"b": "02", "c": "01"}                  # a has ended: the last takes its number
    assert numbered(numbers, "c", "b") == {"b": "02", "c": "01"}                  # in whatever order they come
    assert numbered(numbers, "aa", "b", "c") == {"aa": "03", "b": "02", "c": "01"}    # a new one takes the next
    assert numbered(numbers, "aa", "c", "d") == {"aa": "03", "c": "01", "d": "02"}    # one comes as one goes: its number
    assert numbered(numbers, "c") == {"c": "01"}
    assert numbered(numbers, "a", "c") == {"a": "02", "c": "01"}                  # a is back: as a new one is


def test_numbers_are_forgotten_with_the_agents_that_had_them():
    numbers = {}
    numbered(numbers, "a", "b")
    assert numbers == {"djp3": {"o-app-pr-98 a": 1, "o-app-pr-98 b": 2}}
    assert numbered(numbers, "b") == {"b": "01"} and numbers == {"djp3": {"o-app-pr-98 b": 1}}
    Picture(["o/app"], {"o/app": read("o/app", app_nodes())}, "djp3", numbers=numbers,
            reported=(Reported("mira", "o-app-pr-7", "busy"),))              # djp3 has none on the board any more
    assert numbers == {"mira": {"o-app-pr-7": 1}}
    assert numbered(numbers, "b") == {"b": "01"} and list(numbers) == ["djp3"]


def across(numbers, *reported, names=("o/app", "o/web"), viewer="djp3"):
    """The picture of these reports on the board of two repositories, built with `numbers`,
    and {the agent's name as its session has it: its number} for everyone's agents on it."""
    pulls = {"o/app": read("o/app", app_nodes()), "o/web": read("o/web", web_nodes())}
    pic = Picture(list(names), pulls, viewer, numbers=numbers, listed=("o/app", "o/web"),
                  reported=tuple(Reported(*one) if isinstance(one, tuple) else Reported("djp3", one, "busy")
                                 for one in reported))
    return pic, {agent.ident: agent.serial for agents in pic.agents.values() for agent in agents}


def test_a_humans_agents_are_numbered_across_the_whole_board():
    """Numbered on each pull request alone, every agent that had one to itself was "agent
    01": eleven sessions, eleven of them. "you · answer agent 01" said none of them."""
    mine = ["o-web-pr-98 deploy", "o-app-pr-102", "o-app-pr-7 review", "o-app reflow", "o-app-pr-98 a",
            "o-web", "o-app-pr-99", "o-app-pr-98 b", "o-app-pr-40", "o-web spike", "o-app tidy"]
    pic, serials = across(None, *mine, ("bob", "o-app-pr-98 review", "busy"), ("bob", "o-web-pr-98", "idle"),
                          ("mira", "o-app-pr-7", "busy"))
    yours = [agent for agents in pic.agents.values() for agent in agents if agent.operator == "djp3"]
    assert sorted(agent.serial for agent in yours) == [f"{n:02d}" for n in range(1, 12)]     # agent 01 to agent 11
    # Down the board: a repository's with no pull request yet, then by its pull requests' numbers.
    assert [name for name, _ in sorted(serials.items(), key=lambda one: one[1]) if name in mine] == [
        "o-app reflow", "o-app tidy", "o-app-pr-7 review", "o-app-pr-40", "o-app-pr-98 a", "o-app-pr-98 b",
        "o-app-pr-99", "o-app-pr-102", "o-web", "o-web spike", "o-web-pr-98 deploy"]
    # Everyone's are numbered on their own: two people may each have an agent 01, never one person.
    assert (serials["o-app-pr-98 review"], serials["o-web-pr-98"], serials["o-app-pr-7"]) == ("01", "02", "01")
    # On a pull request the author's come first, in their numbers, and then the others'.
    assert [(a.operator, a.serial) for a in pic.agents[("o/app", 98)]] == [("djp3", "05"), ("djp3", "06"), ("bob", "01")]
    assert [(a.operator, a.serial) for a in pic.agents[("o/app", 7)]] == [("mira", "01"), ("djp3", "03")]
    assert [a.serial for a in pic.early("o/app")] == ["01", "02"] and [a.serial for a in pic.early("o/web")] == ["09", "10"]


def test_the_line_that_says_which_agent_to_answer_says_one_session():
    """ "you · answer agent 01", on a board where the viewer had an agent 01 on every pull
    request: the line named them all."""
    pic, _ = across(None, ("djp3", "o-app-pr-98", "busy"), ("djp3", "o-app-pr-99", "busy"),
                    ("djp3", "o-web hotfix", "idle"), ("djp3", "o-app tidy", "waiting"))
    waiting = asking(pic)
    assert [(agent.name, agent.note) for agent in waiting] == [("agent 01", "tidy"), ("agent 04", "hotfix")]
    for agent in waiting:
        assert [a.ident for agents in pic.agents.values() for a in agents if a.name == agent.name] == [agent.ident]


def test_one_that_goes_costs_one_other_its_number_and_no_more():
    numbers = {}
    _, serials = across(numbers, "o-app-pr-98", "o-app-pr-99", "o-web-pr-98", "o-web late")
    assert serials == {"o-app-pr-98": "01", "o-app-pr-99": "02", "o-web late": "03", "o-web-pr-98": "04"}
    _, serials = across(numbers, "o-app-pr-99", "o-web-pr-98", "o-web late")      # the one on o/app #98 has ended
    assert serials == {"o-web-pr-98": "01", "o-app-pr-99": "02", "o-web late": "03"}      # agent 04 is agent 01 now
    _, serials = across(numbers, "o-app-pr-99", "o-web-pr-98", "o-web late", "o-app-pr-7", "o-app spike")
    assert serials == {"o-web-pr-98": "01", "o-app-pr-99": "02", "o-web late": "03",
                       "o-app spike": "04", "o-app-pr-7": "05"}                   # new ones take the next, down the board
    _, serials = across(numbers, "o-web-pr-98", "o-app-pr-7", "o-app spike", ("bob", "o-app-pr-99", "busy"))
    assert serials == {"o-web-pr-98": "01", "o-app spike": "02", "o-app-pr-7": "03",
                       "o-app-pr-99": "01"}                                       # bob's, with a name djp3's had
    assert numbers == {"djp3": {"o-web-pr-98": 1, "o-app spike": 2, "o-app-pr-7": 3}, "bob": {"o-app-pr-99": 1}}


def test_an_agent_that_is_not_on_the_board_has_no_number_so_none_is_left_out():
    """A number was kept for a session that was reported and not drawn, its repository
    hidden: the board showed an agent 03 and an agent 04, and no agent 01 or 02."""
    numbers = {}
    mine = ["o-app-pr-98", "o-web-pr-98", "o-app-pr-99"]
    assert across(numbers, *mine)[1] == {"o-app-pr-98": "01", "o-app-pr-99": "02", "o-web-pr-98": "03"}
    _, serials = across(numbers, *mine, "o-web late", names=("o/web",))           # o/app is hidden
    assert serials == {"o-web late": "01", "o-web-pr-98": "02"} and set(numbers["djp3"]) == set(serials)
    _, serials = across(numbers, *mine, "o-web late")                             # shown again: they take the next
    assert serials == {"o-web late": "01", "o-web-pr-98": "02", "o-app-pr-98": "03", "o-app-pr-99": "04"}
    # One that was never drawn takes none.
    _, serials = across(numbers, *mine, "o-web late", "scratch", "x-y-pr-5")
    assert sorted(serials.values()) == ["01", "02", "03", "04"] and set(numbers["djp3"]) == set(serials)
    # A session that has ended is reported as dead for a while: its number is given up at once.
    _, serials = across(numbers, ("djp3", "o-web late", "dead"), *mine)
    assert serials == {"o-app-pr-99": "01", "o-web-pr-98": "02", "o-app-pr-98": "03"}


def test_a_session_that_is_renamed_keeps_its_number():
    """The grange reports names, and a session with a new name is a new one for all the
    board can tell: one name goes and one comes, in one report. The one that comes takes
    the number the other left."""
    numbers = {}
    assert across(numbers, "o-app-pr-98", "o-app spike", "o-web-pr-98")[1] == {
        "o-app spike": "01", "o-app-pr-98": "02", "o-web-pr-98": "03"}
    assert across(numbers, "o-app-pr-98", "o-app-pr-99 spike", "o-web-pr-98")[1] == {
        "o-app-pr-99 spike": "01", "o-app-pr-98": "02", "o-web-pr-98": "03"}          # named for the pull request it opened
    # Two renamed at once take the two numbers left, down the board.
    assert across(numbers, "o-app-pr-98", "o-app-pr-7", "o-web")[1] == {
        "o-app-pr-7": "01", "o-app-pr-98": "02", "o-web": "03"}
    # Renamed to a name the board does not draw, it has no number: the last takes the one it
    # left. Drawn again, it is a new one, and takes the next.
    assert across(numbers, "o-app-pr-98", "lunch", "o-web")[1] == {"o-web": "01", "o-app-pr-98": "02"}
    assert across(numbers, "o-app-pr-98", "o-app-pr-7 back", "o-web")[1] == {
        "o-web": "01", "o-app-pr-98": "02", "o-app-pr-7 back": "03"}


def test_two_sessions_with_one_name_have_two_numbers_among_the_rest():
    numbers = {}
    twice = ("djp3", "o-app-pr-99", "busy")
    pic, serials = across(numbers, "o-app-pr-98", twice, twice, "o-web-pr-98")
    assert serials == {"o-app-pr-98": "01", "o-app-pr-99": "02", "o-app-pr-99\x002": "03", "o-web-pr-98": "04"}
    assert len({agent.key for agents in pic.agents.values() for agent in agents}) == 4
    _, serials = across(numbers, "o-app-pr-98", twice, "o-web-pr-98")                 # one of the two has ended
    assert serials == {"o-app-pr-98": "01", "o-app-pr-99": "02", "o-web-pr-98": "03"}


def test_a_hundred_agents_of_one_human_are_in_the_order_of_their_numbers():
    """Sorted as words, agent 100 came before agent 11."""
    pic, _ = across(None, *(f"o-app-pr-98 {n:03d}" for n in range(1, 121)))
    assert [agent.serial for agent in pic.agents[("o/app", 98)]] == [f"{n:02d}" for n in range(1, 121)]
    assert pic.agents[("o/app", 98)][99].name == "agent 100"


def test_numbers_are_worked_out_from_what_they_were_and_who_is_on_the_board():
    assert pictures.numbered(["a", "b"], {}) == {"a": 1, "b": 2}
    assert pictures.numbered(["b"], {"a": 1, "b": 2}) == {"b": 1}                              # a has gone: b takes 1
    assert pictures.numbered(["a", "c"], {"a": 1, "b": 2, "c": 3}) == {"a": 1, "c": 2}         # past the count: it moves down
    assert pictures.numbered(["a", "b", "c"], {"a": 1, "b": 2}) == {"a": 1, "b": 2, "c": 3}    # a new one takes the next
    assert pictures.numbered(["a", "c", "d"], {"a": 1, "b": 2, "c": 3}) == {"a": 1, "c": 3, "d": 2}   # d comes as b goes
    assert pictures.numbered(["e", "d", "c"], {"a": 1, "b": 2, "c": 3, "d": 4, "f": 5}) == {"c": 3, "e": 1, "d": 2}
    assert pictures.numbered([], {"a": 1}) == {}
    # Whatever it is given, the answer is 1 to the count, each once.
    assert pictures.numbered(["a", "b", "c"], {"a": 2, "b": 2, "c": 0}) == {"a": 2, "c": 1, "b": 3}


def test_however_agents_come_and_go_the_numbers_are_01_to_the_count_and_few_change():
    """Three hundred reports, each with some of these sessions, in any order, with o/app
    shown or hidden. After every one: a human's numbers are 01 to however many agents
    they have on the board, each once; and an agent that was there before, whose number
    the count still reaches, has the number it had."""
    names = ["o-app tidy", "o-app-pr-7", "o-app-pr-98 a", "o-app-pr-98 b", "o-app-pr-99", "o-app-pr-102",
             "o-web", "o-web-pr-98", "o-web-pr-31 ahead", "scratch"]
    rng = random.Random(24)
    numbers, last, most = {}, {}, 0
    for _ in range(300):
        now = [name for name in names if rng.random() < 0.6]
        rng.shuffle(now)
        twice = [("djp3", "o-app-pr-99", "idle")] if "o-app-pr-99" in now and rng.random() < 0.3 else []
        _, serials = across(numbers, *now, *twice, names=("o/app", "o/web") if rng.random() < 0.8 else ("o/web",))
        count = len(serials)
        assert sorted(serials.values()) == [f"{n:02d}" for n in range(1, count + 1)], (now, serials)
        assert all(serials[ident] == had for ident, had in last.items() if ident in serials and int(had) <= count)
        last, most = serials, max(most, count)
    assert most == 10                                             # every one of them on the board at once, some time

def test_when_nobody_is_reported_every_number_is_free_again():
    """The numbers were brought up to date only when there was someone to place: with
    nobody, they stayed as they were, and b came back alone as agent 02."""
    numbers = {}
    assert numbered(numbers, "a", "b") == {"a": "01", "b": "02"}
    assert numbered(numbers) == {} and numbers == {}                              # both have ended
    assert numbered(numbers, "b") == {"b": "01"}


def test_without_numbers_kept_agents_are_numbered_by_name_each_time():
    assert numbered(None, "b", "c") == {"b": "01", "c": "02"}


def test_two_sessions_with_one_name_do_not_move_on_screen_when_they_trade_what_they_do():
    busy, idle = Reported("djp3", "o-app-pr-98", "busy"), Reported("djp3", "o-app-pr-98", "idle")
    one, other = picture(busy, idle).agents[("o/app", 98)], picture(idle, busy).agents[("o/app", 98)]
    assert [(a.serial, a.state, a.key) for a in one] == [(a.serial, a.state, a.key) for a in other]


# ---- what it is doing --------------------------------------------------------------------

def state(owner, name, word):
    pic = picture(Reported(owner, name, word))
    return [a.state for agents in pic.agents.values() for a in agents]


def test_an_agent_the_farm_calls_busy_is_working():
    assert state("djp3", "o-app-pr-98", "busy") == ["working"]


def test_an_agent_that_asked_its_human_something_is_at_its_prompt_wherever_the_pull_request_stands():
    assert state("djp3", "o-app-pr-98", "waiting") == ["at its prompt"]         # though #98 waits on bob


@pytest.mark.parametrize("word", ["idle", "shell"])
def test_an_idle_agent_is_at_its_prompt_only_when_the_move_is_its_humans(word):
    assert state("djp3", "o-app-pr-99", word) == ["at its prompt"]              # djp3: finish the draft
    assert state("djp3", "o-app-pr-98", word) == ["waiting"]                    # it waits on bob
    assert state("bob", "o-app-pr-98", word) == ["at its prompt"]               # and bob's own is at its prompt
    assert state("djp3", "o-app-pr-102", word) == ["waiting"]                   # queued behind #98
    assert state("kenji", "o-app-pr-7", word) == ["waiting"]                    # nobody asked kenji


def test_an_idle_agent_that_reviews_for_a_team_that_was_asked_is_at_its_prompt():
    """Which team its human is on is not known: a team was asked, and it is not the author's."""
    assert state("bob", "o-app-pr-40", "idle") == ["at its prompt"]
    assert state("dependabot", "o-app-pr-40", "idle") == ["waiting"]


def test_the_viewers_own_idle_agent_is_at_its_prompt_for_a_team_only_when_they_are_on_it():
    """The yellow on their card says a move is theirs: for a team they are not on, it is not."""
    mine = Reported("djp3", "o-app-pr-40 review", "idle")                        # #40 is asked of team platform
    off, on = picture(mine), picture(mine, teams={"team/o/platform": "Platform"})
    assert [a.state for a in off.agents[("o/app", 40)]] == ["waiting"] and not off.mine(off.find(("o/app", 40)))
    assert [a.state for a in on.agents[("o/app", 40)]] == ["at its prompt"] and on.mine(on.find(("o/app", 40)))


def test_the_viewers_idle_agent_is_at_its_prompt_where_they_may_act_as_maintainer():
    """An outsider's approved pull request waits on the organization to merge it."""
    def state(access):
        nodes = [node(41, "ops-9-hotfix", author={"login": "wen"}, authorAssociation="CONTRIBUTOR", baseRefOid=TIP,
                      reviewDecision="APPROVED", latestOpinionatedReviews=APPROVED("kenji"))]
        got = RepoPulls("acme/app", "main", stack([parse_pull("acme/app", n) for n in nodes], "main"), 1, NOW, TIP,
                        access=access, org=True)
        pic = Picture(["acme/app"], {"acme/app": got}, "djp3", reported=(Reported("djp3", "acme-app-pr-41", "idle"),))
        return [a.state for a in pic.agents[("acme/app", 41)]]

    assert state("admin") == ["at its prompt"] and state("read") == ["waiting"]


@pytest.mark.parametrize("word", ["unknown", "pondering", "", "BUSY"])
def test_a_word_this_app_does_not_know_is_unknown_and_never_work(word):
    assert state("djp3", "o-app-pr-98", word) == ["unknown"]


def test_an_agent_is_doing_what_its_lead_agent_last_said_whichever_lead_agent_that_is():
    """Nothing says a lead agent has gone quiet: what it stated stands until the grange drops it."""
    for lead in ("", "mira-farm", "djp3-farm"):
        pic = picture(Reported("mira", "o-app-pr-7", "busy", lead))
        assert [a.state for a in pic.agents[("o/app", 7)]] == ["working"]


def test_doing_is_asked_of_the_farms_word_and_the_standing_alone():
    pic = picture()
    assert doing(pic, Reported("djp3", "anything", "busy"), pic.find(("o/app", 98)), "author") == "working"


# ---- what it changes on the board -------------------------------------------------------

def test_a_pull_request_an_agent_is_at_work_on_is_moving_and_off_the_list_of_what_needs_effort():
    quiet, busy = picture(), picture(Reported("mira", "o-app-pr-7 review fixes", "busy"))
    seven = quiet.find(("o/app", 7))
    assert quiet.mine(seven) and ("o/app", 7) in {(e.pull.repo, e.pull.number) for e in needs_effort(quiet, NOW)}
    assert not busy.mine(seven) and ("o/app", 7) not in {(e.pull.repo, e.pull.number) for e in needs_effort(busy, NOW)}
    assert progress(busy, seven)[0] == "in progress"


@pytest.mark.parametrize("word, idle", [("idle", 1), ("waiting", 1), ("pondering", 0), ("", 0)])
def test_an_agent_that_is_not_known_to_be_working_takes_nothing_off_the_list(word, idle):
    """And only one known to be idle is counted as waiting for it: of the rest nothing is known."""
    pic = picture(Reported("mira", "o-app-pr-7", word))
    effort = {(e.pull.repo, e.pull.number): e for e in needs_effort(pic, NOW)}
    assert pic.mine(pic.find(("o/app", 7))) and effort[("o/app", 7)].waiting == idle


def test_each_agent_is_drawn_beneath_its_human_with_what_it_is_doing():
    pic = picture(Reported("djp3", "o-app-pr-98 a", "busy"), Reported("djp3", "o-app-pr-98 b", "idle"),
                  Reported("bob", "o-app-pr-98 review", "waiting"), Reported("mira", "o-app-pr-7", "pondering"))
    assert said(pic, "o/app", 98) == ["  you |  |   bob", "  └ ⣾ agent 01 | working |   └ ▷ agent 01",
                                      "  └ · agent 02 | waiting |"]
    assert said(pic, "o/app", 7) == ["  mira |  | ● you", "  └ ? agent 01 | unknown |"]


def test_an_agent_whose_human_is_not_waited_on_is_on_the_row_all_the_same():
    """It takes the pull request off the list of what needs effort: the row must say why."""
    pic = picture(Reported("kenji", "o-app-pr-7 poke", "busy"))                 # #7 waits on djp3; nobody asked kenji
    seven = pic.find(("o/app", 7))
    assert not pic.mine(seven) and said(pic, "o/app", 7) == ["  mira | waiting |   you", " |  |   kenji",
                                                             " |  |   └ ⣾ agent 01"]
    assert [[a.operator for a in line] for line in line_agents(pic, seven)] == [[], [], ["kenji"]]
    assert MUTED in {style for _, style in cells(pic, seven)[1][2]}               # kenji: the faintest ink


def test_a_reviewers_agent_stays_on_the_row_when_the_move_goes_back_to_the_author():
    pic = picture(Reported("bob", "o-app-pr-99 review", "idle"))                # #99 is djp3's draft to finish
    assert said(pic, "o/app", 99) == ["● you | to act |   bob", " |  |   └ · agent 01"]


def test_an_agent_on_a_pull_request_that_waits_on_the_one_below_is_on_its_own_row():
    pic = picture(Reported("kenji", "o-app-pr-102", "busy"), Reported("bob", "o-app-pr-98", "busy"))
    assert said(pic, "o/app", 102) == ["  you | waiting |   #98 →", " |  |   bob", " |  |   └ ⣾ agent 01",
                                       " |  |   kenji", " |  |   └ ⣾ agent 01"]


def test_no_agent_is_drawn_twice_on_a_row():
    pic = picture(Reported("bob", "o-app-pr-98 review", "busy"), Reported("djp3", "o-app-pr-98", "busy"))
    drawn = [a.key for line in line_agents(pic, pic.find(("o/app", 98))) for a in line]
    assert sorted(drawn) == sorted(a.key for a in pic.agents[("o/app", 98)]) and len(drawn) == 2


def test_an_agent_whose_state_is_unknown_has_its_place_on_a_card_and_in_the_order():
    unknown = picture(Reported("mira", "o-app-pr-7", "pondering")).agents[("o/app", 7)][0]
    assert plain(board.agent_line(unknown, yours=False)) == "? #7"
    assert look(unknown).order > LOOKS["waiting"].order


def test_every_state_is_drawn_from_the_one_table_wherever_it_is_drawn():
    """Its mark, its word and its place on a card were written out in five places."""
    pic = picture()
    for state, its in LOOKS.items():
        agent = Agent("djp3", "01", "o/app", 98, "author", state)
        mark = its.mark or "⣾"
        assert plain(agent_cell(pic, agent)) == f"  └ {mark} agent 01" and plain(agent_state(pic, agent)) == its.word
        assert plain(board.agent_line(agent, yours=True)) == f"{mark} #98"
    card = board.make_card(Person("djp3", "you", agents=[Agent("djp3", f"{n:02d}", "o/app", n, "author", state)
                                                         for n, state in enumerate(reversed(list(LOOKS)), 1)]), 1)
    assert [plain(line).split()[0] for line, _ in card.cols[0]] == ["▷", "⣾", "·", "?"]   # in the table's order


def test_an_idle_agent_that_waits_on_a_command_it_started_is_drawn_so():
    """The farm's "shell": a wheel in white, "command" for its word, and its place on a
    card after the ones at work."""
    pic = picture(Reported("djp3", "o-app-pr-98 a", "shell"), Reported("djp3", "o-app-pr-98 b", "idle"),
                  Reported("djp3", "o-app-pr-99", "shell"), Reported("mira", "o-app-pr-7", "shell", "mira-farm"))
    assert said(pic, "o/app", 98) == ["  you |  |   bob", f"  └ {SPIN[0]} agent 01 | command |",
                                      "  └ · agent 02 | waiting |"]
    assert said(pic, "o/app", 99) == ["● you |  |", f"  └ {SPIN[0]} agent 03 | command |"]   # the move is theirs still
    on, idle = pic.agents[("o/app", 98)]
    assert on.command and not idle.command and look(on) is ON_COMMAND and said_of(on) == "waiting on a command"
    assert LOOKS["working"].order < ON_COMMAND.order < LOOKS["waiting"].order
    assert plain(board.agent_line(on, yours=True)) == f"{SPIN[0]} #98"
    theirs, = pic.agents[("o/app", 7)]                           # a teammate's, as its lead agent states it
    assert theirs.command and said(pic, "o/app", 7)[1].startswith(f"  └ {SPIN[0]} agent 01")


@pytest.mark.parametrize("word", ["idle", "shell"])
def test_an_agent_on_a_command_is_idle_still_wherever_idle_is_asked_about(word):
    """How it is drawn is all that a command changes: one left running would otherwise
    read as work for ever. Its pull request needs effort as before, it is counted among
    the agents that sit idle for it, and the viewer's own with no pull request yet is
    theirs to answer."""
    pic = picture(Reported("djp3", "o-app-pr-99", word), Reported("mira", "o-app-pr-7 a", word),
                  Reported("djp3", "o-app tidy", word))
    draft, seven = pic.find(("o/app", 99)), pic.find(("o/app", 7))
    assert [a.state for a in pic.on(draft)] == ["at its prompt"] and [a.state for a in pic.on(seven)] == ["waiting"]
    assert [a.command for a in pic.on(draft) + pic.on(seven)] == [word == "shell"] * 2
    assert not pic.working(draft) and not pic.working(seven) and progress(pic, draft)[0] != "in progress"
    effort = {(e.pull.repo, e.pull.number): e for e in needs_effort(pic, NOW)}
    assert effort[("o/app", 99)].waiting == 1 and effort[("o/app", 7)].waiting == 1
    assert [(a.state, a.note) for a in asking(pic)] == [("at its prompt", "tidy")]


def test_the_colors_of_an_agent_whose_wheel_turns_are_said_in_one_place():
    """Green at work, white on a command: the wheel, and the light through the name and
    the state's word, over an ink the light shows on. A still agent has none of it."""
    pic = picture()
    at_work = Agent("djp3", "01", "o/app", 98, "author", "working")
    on_command = Agent("djp3", "02", "o/app", 98, "author", "at its prompt", command=True)
    still = Agent("djp3", "03", "o/app", 98, "author", "at its prompt")
    for agent, wheel, light, rest in ((at_work, GOOD, LIGHT_AT_WORK, (INK, INK2)),
                                      (on_command, INK, LIGHT_ON_COMMAND, (INK2, MUTED))):
        mark, name, word = inks(agent)
        assert mark == wheel and (name, word) == rest and name.shine == word.shine == light
        assert agent_cell(pic, agent)[1:] == [(f"{SPIN[0]} ", wheel), (agent.name, name)]
        assert isinstance(agent_cell(pic, agent)[2][1], Lit) and agent_state(pic, agent) == [(look(agent).word, word)]
        assert board.agent_line(agent, yours=True) == [(f"{SPIN[0]} ", wheel), ("#98", word)]
        assert board.agent_line(agent, yours=True)[1][1].shine == light
    assert LIGHT_AT_WORK != GOOD and LIGHT_ON_COMMAND != INK                 # each lighter than its ink at rest
    assert inks(still) is None and not any(isinstance(style, Lit) for _, style in agent_cell(pic, still))
    assert board.agent_line(still, yours=True)[0] == ("▷ ", WAITING)           # yellow: at its prompt, and theirs
    assert board.agent_line(on_command, yours=True)[0][1] != WAITING           # the wheel is never yellow


def test_a_state_with_no_look_of_its_own_is_drawn_as_unknown_and_never_fails():
    """A drawing that fails is swallowed where the screen is drawn: the board would stand
    still, with nothing to say why."""
    pic, odd = picture(), Agent("djp3", "01", "o/app", 98, "author", "dozing")
    assert plain(agent_cell(pic, odd)) == "  └ ? agent 01" and plain(agent_state(pic, odd)) == "unknown"
    assert plain(board.agent_line(odd, yours=False)) == "? #98" and look(odd) is LOOKS["unknown"]
    board.make_card(Person("djp3", "you", agents=[odd]), 1)


@drive
async def test_a_state_with_no_look_of_its_own_does_not_stop_the_board(isolated, monkeypatch):
    monkeypatch.setattr(pictures, "doing", lambda picture, one, pull, role: "dozing")
    a_board()
    app = main.Frolic()
    async with app.run_test(size=(170, 46)) as pilot:
        await settle(app, pilot)
        FakeGrange.answers.put(team(("djp3", "o-app-pr-98 fix tests", "busy")))
        await until(pilot, lambda: app.reported)
        for _ in range(3):
            await pilot.press("down")                            # to #98, so that the drawer has it
            await pilot.pause(0.1)
            if app.board.sel == ("o/app", 98):
                break
        await pilot.pause(0.3)
        drawn = screen(app)
        assert "└ ? agent 01" in drawn and "? #98" in drawn and "you › ? agent 01 dozing" in drawn


def test_a_picture_is_given_its_agents_or_the_reports_they_come_from_not_both():
    """Given both it kept the second and dropped the first, without a word."""
    reported = (Reported("djp3", "o-app-pr-98", "busy"),)
    given = picture(*reported).agents
    with pytest.raises(ValueError, match="not both"):
        Picture(["o/app"], {"o/app": read("o/app", app_nodes())}, "djp3", given, reported=reported)
    assert Picture(["o/app"], {"o/app": read("o/app", app_nodes())}, "djp3", given).agents == given


def test_the_setups_tally_and_the_picture_go_by_the_same_rule():
    reported = (Reported("djp3", "o-app-pr-98", "busy"), Reported("kenji", "o-web-pr-98", "busy"),
                Reported("djp3", "scratch", "idle"))
    pulls = {"o/app": read("o/app", app_nodes()), "o/web": read("o/web", web_nodes())}
    for names in (["o/app", "o/web"], ["o/app"], ["O/Web"], []):
        pic = Picture(names, pulls, "djp3", reported=reported)
        assert len(located_in(reported, names, pulls)) == sum(len(agents) for agents in pic.agents.values()), names


def test_placed_is_what_the_picture_holds():
    reported = (Reported("djp3", "o-app-pr-98", "busy"),)
    assert picture(*reported).agents == placed(picture(), reported)


# ---- the app: asking, and what it does with the answers --------------------------------

def a_board(port=None):
    keychain.put(keychain.GITHUB_TOKEN, TOKEN)
    store = RepoStore()
    store.add("o/app", admin=True)
    store.add("o/web", admin=True)
    FakePulls.tips = {"o/app": TIP, "o/web": TIP}
    FakePulls.open_ = {"o/app": app_nodes(), "o/web": web_nodes()}
    if port is not None:
        Settings(grange_port=port).save()


def watch_clock(monkeypatch) -> list:
    """The clock the watch counts a silent grange's minute on, in the test's hands: `[0]` is
    the time by it. (The watch still waits between its tries by the real one.)"""
    clock = [1000.0]
    monkeypatch.setattr(grange, "now", lambda: clock[0])
    return clock


def failing(kind: str, said: str, **more) -> None:
    """From now on every question to the grange fails so, and is asked again at once."""
    FakeGrange.failing = GrangeError(kind, said, retry=0.01, **more)


def ticker(app) -> str:
    """The board's ticker line, as drawn (the line above the hints)."""
    return screen(app).splitlines()[-2].rstrip()


THE_TEAM = (("djp3", "o-app-pr-98 fix tests", "busy"), ("djp3", "scratch", "idle"),
            ("mira", "o-app-pr-7 docs", "busy"), ("kenji", "o-billing-pr-7", "busy"))


@drive
async def test_the_board_draws_the_agents_the_grange_reports(isolated):
    a_board()
    app = main.Frolic()
    async with app.run_test(size=(170, 46)) as pilot:
        await settle(app, pilot)
        assert app.grange_state == "asking" and "agent 01" not in screen(app)
        FakeGrange.answers.put(team(*THE_TEAM, cursor=4))
        await until(pilot, lambda: app.reported)
        await pilot.pause(0.3)                                   # the board draws several times a second
        assert app.grange_state == "ok" and len(app.reported) == 4
        assert {key: [(a.operator, a.state) for a in agents] for key, agents in app.board.pic.agents.items()} == {
            ("o/app", 98): [("djp3", "working")], ("o/app", 7): [("mira", "working")]}
        drawn = screen(app)
        assert drawn.count("agent 01") >= 2 and "working" in drawn
        assert any(line.split("│")[0].split()[:4] == ["└", line.split("│")[0].split()[1], "agent", "01"]
                   for line in drawn.splitlines() if "agent 01" in line and "│" in line)


@drive
async def test_each_question_carries_the_cursor_of_the_last_answer(isolated):
    a_board()
    app = main.Frolic()
    async with app.run_test(size=(150, 40)) as pilot:
        await settle(app, pilot)
        FakeGrange.answers.put(team(*THE_TEAM, cursor=4))
        await until(pilot, lambda: len(FakeGrange.asked) == 2)
        FakeGrange.answers.put(team(cursor=9))
        await until(pilot, lambda: len(FakeGrange.asked) == 3)
        assert FakeGrange.asked == [(7788, None), (7788, 4), (7788, 9)]


@drive
async def test_a_new_answer_replaces_the_last_whole(isolated):
    a_board()
    app = main.Frolic()
    async with app.run_test(size=(150, 40)) as pilot:
        await settle(app, pilot)
        FakeGrange.answers.put(team(*THE_TEAM, cursor=4))
        await until(pilot, lambda: len(app.reported) == 4)
        FakeGrange.answers.put(team(("mira", "o-app-pr-7 docs", "idle"), cursor=5))
        await until(pilot, lambda: len(app.reported) == 1)
        await pilot.pause(0.3)
        assert {key: [a.state for a in agents] for key, agents in app.board.pic.agents.items()} == {
            ("o/app", 7): ["waiting"]}


@drive
async def test_on_the_board_when_an_agent_ends_the_last_takes_its_number_and_the_rest_keep_theirs(isolated):
    a_board()
    app = main.Frolic()
    mine = [("djp3", f"o-app-pr-98 {letter}", "busy") for letter in "abc"]
    async with app.run_test(size=(150, 40)) as pilot:
        await settle(app, pilot)
        FakeGrange.answers.put(team(*mine, cursor=4))
        await until(pilot, lambda: len(app.reported) == 3)
        await pilot.pause(0.3)
        assert [(a.note, a.serial) for a in app.board.pic.agents[("o/app", 98)]] == [("a", "01"), ("b", "02"), ("c", "03")]
        FakeGrange.answers.put(team(*mine[1:], cursor=5))        # a has ended
        await until(pilot, lambda: len(app.reported) == 2)
        await pilot.pause(0.3)
        assert [(a.note, a.serial) for a in app.board.pic.agents[("o/app", 98)]] == [("c", "01"), ("b", "02")]
        shown = screen(app)
        assert "agent 01" in shown and "agent 02" in shown and "agent 03" not in shown    # none is left out
        app.forget_agents()                                      # the grange gone for good: nothing is kept
        assert app.agent_numbers == {}


@drive
async def test_on_the_board_each_of_your_agents_has_a_number_of_its_own(isolated):
    """One agent to a pull request, and each was drawn as "agent 01": the line that asks
    you to answer agent 01 could mean any of them."""
    a_board()
    app = main.Frolic()
    mine = [("djp3", "o-app-pr-98 fix", "busy"), ("djp3", "o-app-pr-99 limits", "busy"),
            ("djp3", "o-web-pr-98 deploy", "busy"), ("djp3", "o-web hotfix", "idle")]
    async with app.run_test(size=(150, 40)) as pilot:
        await settle(app, pilot)
        FakeGrange.answers.put(team(*mine, ("bob", "o-app-pr-98 review", "busy"), cursor=4))
        await until(pilot, lambda: len(app.reported) == 5)
        await pilot.pause(0.3)
        named = {a.ident: a.name for agents in app.board.pic.agents.values() for a in agents if a.operator == "djp3"}
        assert named == {"o-app-pr-98 fix": "agent 01", "o-app-pr-99 limits": "agent 02",
                         "o-web hotfix": "agent 03", "o-web-pr-98 deploy": "agent 04"}
        lines = screen(app).splitlines()
        # Each is drawn once, where it is; agent 03 once more, where it asks to be answered.
        assert {n: sum(f"agent {n}" in line for line in lines) for n in ("02", "03", "04")} == {"02": 1, "03": 2, "04": 1}
        assert any(line.count("agent 01") == 2 for line in lines)    # bob's on #98 is his agent 01, beside yours
        assert "you · answer agent 03 · hotfix" in screen(app) and any("agent 03  hotfix" in line for line in lines)
        FakeGrange.answers.put(team(*mine[1:], cursor=5))        # the one on #98 has ended: the last takes its number
        await until(pilot, lambda: len(app.reported) == 3)
        await pilot.pause(0.3)
        assert app.agent_numbers == {"djp3": {"o-web-pr-98 deploy": 1, "o-app-pr-99 limits": 2, "o-web hotfix": 3}}
        assert "you · answer agent 03 · hotfix" in screen(app) and "agent 04" not in screen(app)


def a_board_of_two_alike():
    """A board of two repositories a name writes the same way, each with a pull request 5."""
    keychain.put(keychain.GITHUB_TOKEN, TOKEN)
    store = RepoStore()
    store.add("acme/web-api", admin=True)
    store.add("acme-web/api", admin=True)
    FakePulls.tips = {"acme/web-api": TIP, "acme-web/api": TIP}
    FakePulls.open_ = {"acme/web-api": [node(5, "a", author={"login": "djp3"}, baseRefOid=TIP)],
                       "acme-web/api": [node(5, "b", author={"login": "kenji"}, baseRefOid=TIP)]}


@drive
async def test_a_repository_that_is_removed_takes_its_reading_with_it_and_settles_the_tie(isolated):
    """Hidden, a repository's reading is kept, and still counts when a name fits a pull
    request of each of two: hiding does not say which was meant. Removed, it is gone for good,
    its side of the tie with it, and a read of it that ends afterwards is not kept either."""
    a_board_of_two_alike()
    app = main.Frolic()
    async with app.run_test(size=(170, 46)) as pilot:
        await settle(app, pilot)
        FakeGrange.answers.put(team(("djp3", "acme-web-api-pr-5", "busy")))
        await until(pilot, lambda: app.reported)
        await pilot.pause(0.3)
        assert app.board.pic.agents == {}                        # it fits two: it is on neither
        app.show_repo("acme-web/api", False)
        await pilot.pause(0.3)
        assert app.board.pic.agents == {} and "acme-web/api" in app.pulls     # hidden: still a tie
        late = app.pulls["acme-web/api"]
        await to_setup(app, pilot)
        await pilot.press("down")
        assert app.selected().name == "acme-web/api"
        await pilot.press("x")
        await pilot.pause()
        await pilot.press("y")
        await settle(app, pilot)
        assert app.store.get("acme-web/api") is None and "acme-web/api" not in app.pulls
        app.pulls_known("acme-web/api", late, app.token_used)    # a read of it that ends only now
        assert "acme-web/api" not in app.pulls
        await pilot.press("s")
        await pilot.pause(0.3)
        assert list(app.board.pic.agents) == [("acme/web-api", 5)]     # removed: the tie is settled
        assert app.agents_tied() == ""


@drive
async def test_the_board_draws_an_agent_with_no_pull_request_yet_under_its_repository(isolated):
    a_board()
    app = main.Frolic()
    async with app.run_test(size=(170, 46)) as pilot:
        await settle(app, pilot)
        yours, others = pictures.counts(app.board.pic, "o/app")
        FakeGrange.answers.put(team(("djp3", "o-app reflow fix", "idle"), ("bob", "O-WEB deploy", "busy"),
                                    ("bob", "o-app-reflow", "busy")))
        await until(pilot, lambda: app.reported)
        await pilot.pause(0.3)
        rows = screen(app).splitlines()
        mine = rows[next(i for i, row in enumerate(rows) if "╪ o/app" in row) + 1]       # the line under the repository's
        assert mine.split("│")[0].split() == ["●", "you", "at", "prompt"]                # theirs to answer: the dot
        assert "▷ agent 01  reflow fix" in mine and mine.rstrip().endswith("no pull request yet")
        bobs = rows[next(i for i, row in enumerate(rows) if "╪ o/web" in row) + 1]
        assert bobs.split("│")[0].split() == ["bob", "working"] and "agent 01  deploy" in bobs
        assert "o-app-reflow" not in screen(app) and len(app.board.pic.agents) == 2      # run on: it is nowhere
        assert pictures.counts(app.board.pic, "o/app") == (yours + 1, others)
        assert "▷ app" in screen(app) and "web" in rows[3]                               # on the cards: where each is at work
        asked = next(row for row in rows if "you · answer agent 01 · reflow fix" in row)  # among what needs effort,
        assert asked.split()[:2] == ["●", "app"] and "no pull request yet" in asked       # first, and theirs
        assert app.board.effort_rows[0] is None                                           # a click on it goes nowhere
        # It is not a pull request: the arrows and n pass it by, and the drawer is the selected pull request's.
        assert all(number for _, number in app.board.keys())
        for key in ("down", "up", "n", "n", "n", "n"):
            await pilot.press(key)
            assert app.board.sel in app.board.keys(), key
        await to_setup(app, pilot)
        assert "3 reported · 0 on the pull requests shown here · 2 with no open pull request" in screen(app)
        assert "not shown" not in screen(app)


@drive
async def test_the_board_draws_an_agent_named_for_a_pull_request_that_is_not_open_under_its_repository(isolated):
    """It was drawn nowhere, and the setup listed it as not shown: an agent named for a pull
    request before it opened, or still named for one that had merged, was missing."""
    a_board()
    app = main.Frolic()
    async with app.run_test(size=(170, 46)) as pilot:
        await settle(app, pilot)
        FakeGrange.answers.put(team(("djp3", "o-app-pr-5 fix tests", "idle"), ("bob", "o-web-pr-31 deploy", "busy"),
                                    ("djp3", "o-app-pr-98", "busy")))
        await until(pilot, lambda: app.reported)
        await pilot.pause(0.3)
        rows = screen(app).splitlines()
        mine = rows[next(i for i, row in enumerate(rows) if "╪ o/app" in row) + 1]       # under the repository's line
        assert mine.split("│")[0].split() == ["●", "you", "at", "prompt"]                # theirs to answer: the dot
        assert "▷ agent 01  fix tests" in mine and mine.rstrip().endswith("#5 is not open")     # which one is not
        bobs = rows[next(i for i, row in enumerate(rows) if "╪ o/web" in row) + 1]
        assert bobs.split("│")[0].split() == ["bob", "working"] and "agent 01  deploy" in bobs
        assert bobs.rstrip().endswith("#31 is not open")
        asked = next(row for row in rows if "you · answer agent 01 · fix tests" in row)  # among what needs effort
        assert asked.split()[:2] == ["●", "app"] and "#5 is not open" in asked
        assert [a.named for a in app.board.pic.agents[("o/app", 98)]] == [0]             # open: that one is on it
        # Pull request 31 opens: from the next reading on, bob's agent is on it.
        FakePulls.open_["o/web"] = web_nodes() + [node(31, "deploy", author={"login": "bob"}, baseRefOid=TIP)]
        age(app, only=["o/web"])
        app.tick()
        await settle(app, pilot)
        await pilot.pause(0.3)
        assert app.board.pic.early("o/web") == []
        assert [(a.operator, a.note) for a in app.board.pic.agents[("o/web", 31)]] == [("bob", "deploy")]
        assert "#31 is not open" not in screen(app)
        await to_setup(app, pilot)
        assert "3 reported · 2 on the pull requests shown here · 1 with no open pull request" in screen(app)
        assert "not shown" not in screen(app)


@pytest.mark.parametrize("columns, more, why", [
    (120, 400, "#12345 is not among those shown"), (100, 400, None), (80, 400, None), (66, 400, None),
    (100, 0, "#12345 is not open"), (80, 0, None)])
@drive
async def test_what_to_do_about_an_agent_comes_before_why_it_is_on_no_pull_request(isolated, columns, more, why):
    """The words at the row's end were written at its right edge whatever their length, and
    what to do had the room that was left. In a narrow pane "you · answer agent 01" was cut
    away, and the longest of those words ran back over the repository's name and the dot."""
    a_board()
    FakePulls.more = {"o/app": more}                         # more open than are read: the longer words
    app = main.Frolic()
    async with app.run_test(size=(columns, 40)) as pilot:
        await settle(app, pilot)
        FakeGrange.answers.put(team(("djp3", "o-app-pr-12345", "idle")))
        await until(pilot, lambda: app.reported)
        await pilot.pause(0.3)
        row = str(app.board.effort()).splitlines()[1].rstrip()
        assert row.startswith("● app    you · answer agent 01"), row                      # whole, in every pane
        if why is None:
            assert row == "● app    you · answer agent 01", row                           # no room for both: it alone
        else:
            assert row.endswith("  " + why) and len(row) == app.board.query_one("#effort").content_size.width, row


@drive
async def test_what_did_not_fit_among_what_needs_effort_is_said_with_what_n_reaches(isolated):
    """The last row said "n steps through them all" of whatever did not fit. n steps through
    pull requests, and an agent with no pull request yet has none to go to."""
    a_board()
    app = main.Frolic()

    def last():
        return next(row.split("  ")[0] for row in map(str.strip, screen(app).splitlines()) if row.startswith("and "))

    async def with_agents(count, cursor):
        FakeGrange.answers.put(team(*(("djp3", f"o-app task {n}", "idle") for n in range(count)), cursor=cursor))
        await until(pilot, lambda: len(app.reported) == count)
        await pilot.pause(0.3)

    async with app.run_test(size=(170, 46)) as pilot:
        await settle(app, pilot)
        efforts = len(app.board.efforts)
        assert efforts == 5 and "and " not in [row.strip()[:4] for row in screen(app).splitlines()]    # they all fit
        await with_agents(5, cursor=2)                                    # ten in all: seven fit, the agents first
        assert last() == "and 3 more: n steps through them all"           # so pull requests alone are left out
        await with_agents(10, cursor=3)                                   # three of the agents do not fit either
        assert last() == "and 8 more: n steps through the pull requests, and the list has the agents"
        stops = set()
        for _ in range(2 * efforts):
            await pilot.press("n")
            stops.add(app.board.sel)
        assert len(stops) == efforts and all(number for _, number in stops)       # which is what n does
        assert sum("no pull request yet" in row.split("│")[-1] for row in screen(app).splitlines()) >= 10   # the list
        FakePulls.open_ = {"o/app": [], "o/web": []}                      # nothing open: agents alone
        age(app)
        app.tick()
        await settle(app, pilot)
        await pilot.pause(0.3)
        assert app.board.efforts == []
        assert last() == "and 3 more of your agents: each is in the list, under its repository"


@drive
async def test_an_agent_of_the_viewers_is_counted_in_a_repository_that_could_not_be_read(isolated):
    """The counts beside a repository's name were drawn only once it had been read. An agent
    with no pull request yet is known of without any reading: its own line had the yellow
    dot, and neither the top line nor the repository's heading counted it."""
    a_board()
    FakePulls.broken["o/web"] = "GitHub could not be reached."
    app = main.Frolic()

    def heading():
        return next(row for row in screen(app).splitlines() if "╪ o/web" in row)

    async with app.run_test(size=(170, 46)) as pilot:
        await settle(app, pilot)
        assert "o/web" not in app.pulls and "could not be read" in screen(app)
        assert screen(app).splitlines()[0].split() == ["app", "●2", "○2", "web"]         # nothing is known of it:
        assert "●" not in heading() and "open" not in heading()                           # no count, and no dot for none
        FakeGrange.answers.put(team(("bob", "o-web deploy", "idle")))                     # someone else's: not theirs
        await until(pilot, lambda: app.reported)
        await pilot.pause(0.3)
        assert screen(app).splitlines()[0].split() == ["app", "●2", "○2", "web"] and "●" not in heading()
        FakeGrange.answers.put(team(("djp3", "o-web hotfix", "idle"), cursor=2))          # their own, at its prompt
        await until(pilot, lambda: app.reported[0].owner == "djp3")
        await pilot.pause(0.3)
        assert screen(app).splitlines()[0].split() == ["app", "●2", "○2", "web", "●1"]
        assert "╪ o/web  ●1 ═" in heading() and "open" not in heading()                   # the count, and no number open


@drive
async def test_the_ticker_names_the_pull_request_the_viewer_opened_where_their_agent_had_none(isolated):
    """The agent shows on it only once its session is named for it: the ticker says the name,
    and the board selects the pull request, so that the drawer shows that name and c copies it."""
    a_board()
    app = main.Frolic()
    async with app.run_test(size=(170, 46)) as pilot:
        await settle(app, pilot)
        FakeGrange.answers.put(team(("djp3", "o-web hotfix", "busy"), ("bob", "o-app", "busy")))
        await until(pilot, lambda: app.reported)
        was = app.board.sel
        just_now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        FakePulls.open_["o/app"] = app_nodes() + [node(32, "more", author={"login": "djp3"}, baseRefOid=TIP,
                                                       createdAt=just_now)]
        age(app, only=["o/app"])
        app.tick()
        await settle(app, pilot)
        await pilot.pause(0.3)
        assert "app · #32 opened by you" in screen(app) and app.board.sel == was          # no agent of theirs there:
        # One of theirs that was open all along and has only now come into what is read  # said as any other is
        # (created on the 10th): it is not the one their agent has just opened.
        FakePulls.open_["o/web"] = web_nodes() + [node(30, "old-work", author={"login": "djp3"}, baseRefOid=TIP)]
        age(app, only=["o/web"])
        app.tick()
        await settle(app, pilot)
        await pilot.pause(0.3)
        assert "web · #30 opened by you" in screen(app) and app.board.sel == was
        assert not any("rename" in text for _, text, _ in app.lines)
        FakePulls.open_["o/web"] = FakePulls.open_["o/web"] + [
            node(31, "hotfix", author={"login": "djp3"}, baseRefOid=TIP,
                 createdAt=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))]
        age(app, only=["o/web"])
        app.tick()
        await settle(app, pilot)
        await pilot.pause(0.3)
        said = "you opened #31 · rename your agent there to o-web-pr-31 · c copies it, C as /rename"
        assert f"web · {said}" in screen(app) and app.board.sel == ("o/web", 31) != was
        assert "name     o-web-pr-31 · c copies it" in screen(app)                        # the drawer: the same name
        await pilot.press("c")
        await settle(app, pilot)
        assert FakeClipboard.copied == ["o-web-pr-31"]
        assert [text for _, text, _ in app.lines].count(f"o/web · {said}") == 1           # and the log keeps it
        FakePulls.open_["o/web"] = FakePulls.open_["o/web"] + [node(33, "deploy", author={"login": "bob"}, baseRefOid=TIP)]
        age(app, only=["o/web"])
        app.tick()
        await settle(app, pilot)
        await pilot.pause(0.3)
        assert "web · #33 opened by bob" in screen(app) and app.board.sel == ("o/web", 31)    # someone else's: as ever


@drive
async def test_the_ticker_names_the_pull_request_for_an_agent_still_named_for_one_that_is_not_open(isolated):
    """An agent that goes on to its next pull request is still named for the last, merged
    since: it stands under the repository as one with none, and is told the new name too."""
    a_board()
    app = main.Frolic()
    async with app.run_test(size=(170, 46)) as pilot:
        await settle(app, pilot)
        FakeGrange.answers.put(team(("djp3", "o-web-pr-7 hotfix", "busy")))
        await until(pilot, lambda: app.reported)
        FakePulls.open_["o/web"] = web_nodes() + [
            node(31, "hotfix", author={"login": "djp3"}, baseRefOid=TIP,
                 createdAt=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))]
        age(app, only=["o/web"])
        app.tick()
        await settle(app, pilot)
        await pilot.pause(0.3)
        said = "you opened #31 · rename your agent there to o-web-pr-31 · c copies it, C as /rename"
        assert f"web · {said}" in screen(app) and app.board.sel == ("o/web", 31)


@drive
async def test_the_ticker_asks_for_no_rename_when_an_agent_of_the_viewers_is_on_the_new_pull_request_already(isolated):
    """An agent named ahead of its pull request is on it from the reading that has it. The
    ticker told the viewer to rename another agent of theirs in that repository to the same
    name, and moved the selection to the new pull request."""
    a_board()
    app = main.Frolic()

    async def opens(number, branch):
        FakePulls.open_["o/web"] = FakePulls.open_["o/web"] + [
            node(number, branch, author={"login": "djp3"}, baseRefOid=TIP,
                 createdAt=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))]
        age(app, only=["o/web"])
        app.tick()
        await settle(app, pilot)
        await pilot.pause(0.3)

    async with app.run_test(size=(170, 46)) as pilot:
        await settle(app, pilot)
        FakeGrange.answers.put(team(("djp3", "o-web-pr-31 hotfix", "busy"), ("djp3", "o-web notes", "idle"),
                                    ("bob", "o-web-pr-34", "busy")))
        await until(pilot, lambda: app.reported)
        was = app.board.sel
        await opens(31, "hotfix")
        assert "web · #31 opened by you" in screen(app) and app.board.sel == was
        assert not any("rename" in text for _, text, _ in app.lines)
        assert [a.note for a in app.board.pic.agents[("o/web", 31)]] == ["hotfix"]        # it is on it, as named
        await opens(34, "more")                              # bob's agent is on this one, and none of the viewer's
        said = "you opened #34 · rename your agent there to o-web-pr-34 · c copies it, C as /rename"
        assert f"web · {said}" in screen(app) and app.board.sel == ("o/web", 34)


@drive
async def test_a_name_that_fits_two_repositories_is_said_quietly_too(isolated):
    a_board_of_two_alike()
    app = main.Frolic()
    async with app.run_test(size=(170, 46)) as pilot:
        await settle(app, pilot)
        FakeGrange.answers.put(team(("djp3", "acme-web-api reflow", "busy")))
        await until(pilot, lambda: app.reported)
        await pilot.pause(0.3)
        assert app.board.pic.agents == {}
        assert app.agents_tied() == "1 agent not shown: its name fits two repositories · s says which"
        assert app.board.ticker().plain.endswith(app.agents_tied())
        FakeGrange.answers.put(team(("djp3", "acme-web-api reflow", "busy"), ("djp3", "acme-web-api-pr-5", "busy"),
                                    cursor=2))
        await until(pilot, lambda: len(app.reported) == 2)
        await pilot.pause(0.3)
        assert app.agents_tied() == ("2 agents not shown: each name fits two pull requests or repositories"
                                     " · s says which")
        await to_setup(app, pilot)
        assert "djp3 › acme-web-api reflow   fits acme/web-api and acme-web/api" in screen(app)


TIED = "1 agent not shown: its name fits two pull requests · s says which"


@drive
async def test_a_name_that_fits_two_pull_requests_is_said_quietly_for_as_long_as_it_does(isolated):
    """The agent is on neither, and without a word it would simply be missing."""
    a_board_of_two_alike()
    app = main.Frolic()
    async with app.run_test(size=(170, 46)) as pilot:
        await settle(app, pilot)
        assert app.agents_tied() == "" and "not shown" not in screen(app)
        FakeGrange.answers.put(team(("djp3", "acme-web-api-pr-5 fix", "busy"), ("bob", "scratch", "idle")))
        await until(pilot, lambda: app.reported)
        await pilot.pause(0.5)                                   # drawn more than once
        ticker = app.board.ticker()
        assert ticker.plain.endswith("   " + TIED) and "✗" not in ticker.plain
        assert str(ticker.spans[-1].style) == MUTED              # fainter than what is amiss, and with no mark
        assert TIED in screen(app)
        said = "djp3's agent acme-web-api-pr-5 fix is not shown: its name fits acme/web-api #5 and acme-web/api #5"
        assert [(text, style) for _, text, style in app.lines if "not shown" in text] == [(said, main.INK)]   # once
        await to_setup(app, pilot)
        drawn = screen(app)
        assert "2 reported · 0 on the pull requests shown here" in drawn
        assert "not shown djp3 › acme-web-api-pr-5 fix   fits acme/web-api #5 and acme-web/api #5" in drawn
        await pilot.press("s")
        FakeGrange.answers.put(team(("bob", "scratch", "idle"), cursor=2))     # its session has ended
        await until(pilot, lambda: len(app.reported) == 1)
        await pilot.pause(0.3)
        assert app.agents_tied() == "" and TIED not in screen(app)


@drive
async def test_what_is_amiss_with_the_grange_is_said_before_a_name_that_fits_two(isolated):
    a_board_of_two_alike()
    app = main.Frolic()
    async with app.run_test(size=(170, 46)) as pilot:
        await settle(app, pilot)
        FakeGrange.answers.put(team(("djp3", "acme-web-api-pr-5", "busy"), ("bob", "acme-web-api-pr-5", "idle")))
        await until(pilot, lambda: app.reported)
        await pilot.pause(0.3)
        assert app.agents_tied() == "2 agents not shown: each name fits two pull requests · s says which"
        FakeGrange.answers.put(out_of_date({"error": "image out of date", "fix": "make update"}, retry=0.01))
        await until(pilot, lambda: app.grange_state == "stale")
        await pilot.pause(0.3)
        ticker = app.board.ticker().plain
        assert "✗ agent-grange is out of date" in ticker and "fits two" not in ticker


@drive
async def test_in_a_window_too_narrow_for_both_the_news_stays_and_the_quiet_notice_gives_way(isolated):
    a_board_of_two_alike()
    app = main.Frolic()
    async with app.run_test(size=(70, 40)) as pilot:
        await settle(app, pilot)
        FakeGrange.answers.put(team(("djp3", "acme-web-api-pr-5", "busy")))
        await until(pilot, lambda: app.reported)
        await pilot.pause(0.3)
        assert app.agents_tied() == TIED
        assert app.board.ticker().plain == app.board.happened().plain          # the line as it would be without it


@drive
async def test_the_grange_is_asked_on_the_port_in_the_settings(isolated):
    a_board(port=7790)
    app = main.Frolic()
    async with app.run_test(size=(150, 40)) as pilot:
        await settle(app, pilot)
        await until(pilot, lambda: FakeGrange.asked)
        assert FakeGrange.asked == [(7790, None)]
        await to_setup(app, pilot)
        assert "asking the agent-grange on this Mac (port 7790)…" in screen(app)


@drive
async def test_the_setup_says_what_the_grange_reports(isolated):
    a_board()
    app = main.Frolic()
    async with app.run_test(size=(170, 46)) as pilot:
        await settle(app, pilot)
        FakeGrange.answers.put(team(*THE_TEAM))
        await until(pilot, lambda: app.reported)
        await to_setup(app, pilot)
        drawn = screen(app)
        assert "4  Agents" in drawn and "✓ answers on 127.0.0.1:7788 as djp3" in drawn
        assert "team      3 lead agents in 1 group" in drawn
        assert "4 reported · 2 on the pull requests shown here" in drawn
        assert "not shown kenji › o-billing-pr-7   names no repository on your list" in drawn
        assert "scratch" not in drawn                            # it says no pull request: nothing is amiss with it
        counted = app.told_for
        app.setup.draw()
        assert app.told_for is counted                           # drawn again: not counted again
        assert all(kept is app.pulls[key] for kept, key in zip(counted[2], app.pulls))   # the readings themselves
        app.pulls["o/web"] = replace(app.pulls["o/web"])         # read again: the same within, another object
        app.setup.draw()
        assert app.told_for is not counted and app.told_for[2][1] is app.pulls["o/web"]
        app.show_repo("o/app", False)                            # a repository hidden: counted afresh
        await pilot.pause(0.1)
        assert "4 reported · 0 on the pull requests shown here" in screen(app)
        assert [said for _, said, _ in app.lines].count("agent-grange answers: 3 lead agents, 4 agents") == 1


@drive
async def test_a_lead_agent_that_speaks_in_two_groups_has_each_of_its_agents_on_the_board_once(isolated):
    """The grange lists it in each group, with the same agents: drawn from each, one session
    would be two agents, numbered 01 and 02."""
    a_board()
    app = main.Frolic()
    async with app.run_test(size=(170, 46)) as pilot:
        await settle(app, pilot)
        FakeGrange.answers.put(team(*THE_TEAM, groups=("default", "staging")))
        await until(pilot, lambda: app.reported)
        assert len(app.grange_reading.leads) == 6 and len(app.reported) == 4
        assert [a.serial for a in app.board.pic.agents[("o/app", 98)]] == ["01"]
        await to_setup(app, pilot)
        drawn = screen(app)
        assert "team      3 lead agents in 2 groups · yours stated by djp3-farm in default and staging" in drawn
        assert "4 reported · 2 on the pull requests shown here" in drawn
        assert [said for _, said, _ in app.lines].count("agent-grange answers: 3 lead agents, 4 agents") == 1


@drive
async def test_a_lead_agent_of_another_group_with_the_same_id_takes_nothing_off_the_board(isolated):
    """A group's ids are its super user's to give. One that another group gave to someone
    else, with another key, is another lead agent: its agents are added, as any lead agent's
    are, and the setup tells the two apart by where each speaks."""
    a_board()
    app = main.Frolic()
    async with app.run_test(size=(170, 46)) as pilot:
        await settle(app, pilot)
        true = Lead("default", "djp3-farm", SOON, (Reported("djp3", "o-app-pr-98 fix tests", "busy", "djp3-farm"),),
                    "the key of djp3-farm")
        false = Lead("staging", "djp3-farm", SOON + 72 * 3600 * 1000,
                     (Reported("djp3", "o-app-pr-99 not mine", "idle", "djp3-farm"),), "another key")
        FakeGrange.answers.put(Reading(1, "djp3", ("default", "staging"), (true, false)))
        await until(pilot, lambda: app.reported)
        assert [a.name for a in app.reported] == ["o-app-pr-98 fix tests", "o-app-pr-99 not mine"]
        agents = app.board.pic.agents
        assert [a.state for a in agents[("o/app", 98)]] == ["working"] and len(agents[("o/app", 99)]) == 1
        await to_setup(app, pilot)
        assert ("team      2 lead agents in 2 groups · yours stated by djp3-farm in default, djp3-farm in staging"
                in screen(app))


@drive
async def test_the_setup_counts_one_lead_agent_and_one_group_as_one(isolated):
    a_board()
    app = main.Frolic()
    async with app.run_test(size=(170, 46)) as pilot:
        await settle(app, pilot)
        FakeGrange.answers.put(team(("djp3", "o-app-pr-98 fix tests", "busy")))
        await until(pilot, lambda: app.reported)
        await to_setup(app, pilot)
        assert "team      1 lead agent in 1 group" in screen(app)
        assert "agent-grange answers: 1 lead agent, 1 agent" in [said for _, said, _ in app.lines]


@drive
async def test_the_setup_names_the_lead_agents_that_state_the_viewers_agents(isolated):
    """The grange checks no account: any lead agent may state an agent as the viewer's. The
    viewer knows their own lead agents, so the ones that state theirs are named."""
    a_board()
    app = main.Frolic()
    async with app.run_test(size=(170, 46)) as pilot:
        await settle(app, pilot)
        FakeGrange.answers.put(team(*THE_TEAM))
        await until(pilot, lambda: app.reported)
        await to_setup(app, pilot)
        assert "team      3 lead agents in 1 group · yours stated by djp3-farm" in screen(app)
        said = Reading(2, "djp3", ("default",), (
            Lead("default", "djp3-farm", SOON, (Reported("DJP3", "o-app-pr-98", "busy", "djp3-farm"),
                                                Reported("djp3", "scratch", "idle", "djp3-farm"))),
            Lead("default", "mira-farm", SOON, (Reported("mira", "o-app-pr-7", "busy", "mira-farm"),
                                                Reported("djp3", "o-app-pr-99 not mine", "busy", "mira-farm")))))
        FakeGrange.answers.put(said)
        await until(pilot, lambda: len(app.reported) == 4 and app.grange_reading.cursor == 2)
        await pilot.pause(0.2)
        assert "team      2 lead agents in 1 group · yours stated by djp3-farm, mira-farm" in screen(app)
        FakeGrange.answers.put(team(("mira", "o-app-pr-7", "busy"), cursor=3))      # none of the viewer's
        await until(pilot, lambda: len(app.reported) == 1)
        await pilot.pause(0.2)
        assert "team      2 lead agents in 1 group" in screen(app) and "yours stated by" not in screen(app)


@drive
async def test_the_lead_agents_that_state_the_viewers_agents_take_one_row_however_many(isolated):
    a_board()
    app = main.Frolic()
    async with app.run_test(size=(100, 30)) as pilot:
        await settle(app, pilot)
        await to_setup(app, pilot)
        names = [f"lead-agent-{i:02d}" for i in range(40)]
        FakeGrange.answers.put(Reading(1, "djp3", ("default",), tuple(
            Lead("default", name, SOON, (Reported("djp3", f"o-app-pr-{i}", "busy", name),))
            for i, name in enumerate(names))))
        await until(pilot, lambda: len(app.reported) == 40)
        await pilot.pause(0.2)
        row, = [row for row in screen(app).splitlines() if "team      " in row]
        assert "40 lead agents in 1 group · yours stated by lead-agent-00, lead-agent-01" in row
        assert row.rstrip().endswith("…") and len(row.rstrip()) <= 100


@drive
async def test_the_agents_not_shown_have_a_few_rows_of_the_setup_and_one_row_each(isolated):
    """Their names are typed on a teammate's Mac and may be long, and there may be many: the
    part keeps its height, so the pull requests and the log below keep theirs."""
    a_board()
    app = main.Frolic()
    async with app.run_test(size=(100, 40)) as pilot:
        await settle(app, pilot)
        await to_setup(app, pilot)
        long = "app-pr-5 " + "x" * 200
        FakeGrange.answers.put(team(("djp3", long, "busy"), *(("djp3", f"app-pr-{n}", "idle") for n in range(1, 6))))
        await until(pilot, lambda: app.grange_state == "ok")
        await pilot.pause(0.2)
        rows = screen(app).splitlines()
        top = next(i for i, row in enumerate(rows) if "4  Agents" in row)
        part = rows[top:next(i for i in range(top, len(rows)) if set(rows[i].strip()) == {"─"})]
        assert len(part) == 4 + app.ASTRAY_SHOWN, part           # the four it had, and no more than these
        assert "6 reported · 0 on the pull requests shown here" in part[3]
        assert "not shown djp3 › app-pr-5 xxxx" in part[4]                   # the name is cut, and why it is
        assert part[4].rstrip().endswith("…   say whose repository: o-app-pr-5")      # not shown is said whole
        assert part[5].strip() == "djp3 › app-pr-1   say whose repository: o-app-pr-1"
        assert part[-1].strip() == "and 3 more"                  # six of them: three, and a count of the rest


@drive
async def test_a_mac_with_no_grange_says_so_once_and_plainly(isolated):
    a_board()
    app = main.Frolic()
    down = "No agent-grange is running on this Mac (port 7788)."
    async with app.run_test(size=(150, 40)) as pilot:
        await settle(app, pilot)
        for _ in range(3):                                       # it keeps trying: it says so once
            FakeGrange.answers.put(GrangeError("down", down, retry=0.01))
        await until(pilot, lambda: len(FakeGrange.asked) == 4)
        assert (app.grange_state, app.grange_wrong.said) == ("down", down)
        assert [said for _, said, _ in app.lines].count(down) == 1
        assert app.notice_now() == ""                            # nothing is amiss: the board says nothing
        await to_setup(app, pilot)
        assert "none is running on this Mac (port 7788)" in screen(app) and "✗" not in screen(app)


@drive
async def test_something_else_on_the_granges_port_is_said_plainly_and_is_no_alarm(isolated):
    """A Mac with no grange, and another program on port 7788: as little trouble as none at all."""
    a_board()
    app = main.Frolic()
    refused = "The agent-grange on this Mac refused the question (HTTP 404)."
    async with app.run_test(size=(170, 46)) as pilot:
        await settle(app, pilot)
        for _ in range(2):
            FakeGrange.answers.put(GrangeError("trouble", refused, retry=0.01))
        await until(pilot, lambda: len(FakeGrange.asked) == 3)
        assert app.grange_state == "trouble" and not app.grange_ever and app.notice_now() == ""
        assert [(said, style) for _, said, style in app.lines if said == refused] == [(refused, main.INK2)]
        await to_setup(app, pilot)
        drawn = screen(app)
        assert "nothing on port 7788 of this Mac answers as an agent-grange" in drawn and "✗" not in drawn
        FakeGrange.answers.put(team(*THE_TEAM))                  # a grange after all
        await until(pilot, lambda: app.grange_state == "ok")
        FakeGrange.answers.put(GrangeError("trouble", refused, retry=30))
        await until(pilot, lambda: app.grange_state == "trouble")
        await pilot.pause(0.1)
        assert app.grange_ever and f"✗ {refused}" in screen(app)  # one that was answering is amiss


@drive
async def test_a_grange_out_of_date_is_said_on_the_board_and_the_setup_says_how_to_fix_it(isolated):
    a_board()
    app = main.Frolic()
    body = {"summary": "image is 3 commit(s) behind tag 'agent-grange-latest'",
            "fix": "make update   (git pull --ff-only, then make up)"}
    stale = out_of_date(body, retry=0.01).said
    async with app.run_test(size=(170, 46)) as pilot:
        await settle(app, pilot)
        FakeGrange.answers.put(out_of_date(body, retry=0.01))
        FakeGrange.answers.put(out_of_date(body, retry=0.01))
        await until(pilot, lambda: len(FakeGrange.asked) == 3)
        assert app.grange_state == "stale" and [said for _, said, _ in app.lines].count(stale) == 1
        assert app.agents_amiss() == "agent-grange is out of date: no agents shown · s to fix"
        assert ticker(app).endswith("✗ " + app.GRANGE_STALE)
        app.happened(time.time(), "app · #98 was approved by bob")   # something on GitHub: it keeps its place
        await pilot.pause(0.3)
        assert ticker(app).endswith("✗ " + app.GRANGE_STALE) and "#98 was approved by bob" in ticker(app)
        await to_setup(app, pilot)
        drawn = screen(app)
        assert "grange    ✗ out of date: image is 3 commit(s) behind tag 'agent-grange-latest'" in drawn
        assert "to fix    make update (git pull --ff-only, then make up)   in the grange's folder" in drawn
        FakeGrange.answers.put(team(*THE_TEAM))                  # updated: it answers
        await until(pilot, lambda: app.grange_state == "ok")
        assert app.agents_amiss() == "" and "to fix" not in screen(app)
        await pilot.press("s")
        await pilot.pause(0.3)
        assert "✗" not in ticker(app) and "#98 was approved by bob" in ticker(app)     # gone with its cause


@drive
async def test_a_grange_that_does_not_speak_tls_is_said_to_be_so_with_how_to_update_it(isolated):
    """One from before 1.5.0. It is sent nothing, so its agents are not shown, and the board and
    the setup say why."""
    a_board()
    Settings(grange_tls_keys={"127.0.0.1:7788": "sha256:" + "0" * 64}).save()      # one was confirmed there
    app = main.Frolic()
    async with app.run_test(size=(170, 46)) as pilot:
        await settle(app, pilot)
        for _ in range(2):
            FakeGrange.answers.put(grange.not_encrypted())
        await until(pilot, lambda: app.grange_state == "plain")
        assert app.reported == () and app.agents_amiss() == "agent-grange is not encrypted: no agents shown · s to fix"
        assert ticker(app).endswith("✗ " + app.GRANGE_PLAIN)
        await to_setup(app, pilot)
        drawn = screen(app)
        assert "grange    ✗ what answers there does not speak TLS: nothing is sent to it (port 7788)" in drawn
        assert ("to fix    make update in the grange's folder, if it is older than 1.5.0; else press g to name another"
                in drawn)
        assert [said for _, said, _ in app.lines].count(grange.not_encrypted().said) == 1


@drive
async def test_what_does_not_speak_tls_is_asked_about_quietly_where_no_grange_was_named(isolated):
    """It may be some other server. It may also be a grange from before 1.3.0, which needed no key:
    its agents were on the board until this version, so their going is not passed over."""
    a_board()
    app = main.Frolic()
    async with app.run_test(size=(170, 46)) as pilot:
        await settle(app, pilot)
        plain = grange.not_encrypted()
        plain.retry = 0.01
        FakeGrange.answers.put(plain)
        await until(pilot, lambda: app.grange_state == "plain")
        assert app.agents_amiss() == "" and "✗" not in ticker(app)
        assert ticker(app).endswith("no agents shown: is agent-grange older than 1.5.0? · s says more")
        assert [style for _, line, style in app.lines if line == grange.not_encrypted().said] == [main.INK2]
        await to_setup(app, pilot)
        drawn = screen(app)
        assert "grange    what answers there does not speak TLS: nothing is sent to it (port 7788)" in drawn
        assert "to fix    make update in the grange's folder, if it is older than 1.5.0" in drawn
        FakeGrange.answers.put(GrangeError("down", "No agent-grange is running on this Mac (port 7788)."))
        await until(pilot, lambda: app.grange_state == "down")
        await pilot.press("s")
        await pilot.pause(0.3)
        assert app.agents_doubtful() == "" and "agent-grange" not in ticker(app)     # gone with its cause


@drive
async def test_the_board_does_not_say_no_agents_are_shown_while_they_still_are(isolated, monkeypatch):
    """A grange that was answering and is found out of date: what it last reported stays its
    minute, and the board said "no agents shown" from the first second of it."""
    clock = watch_clock(monkeypatch)
    a_board()
    app = main.Frolic()
    async with app.run_test(size=(170, 46)) as pilot:
        await settle(app, pilot)
        FakeGrange.answers.put(team(*THE_TEAM))
        await until(pilot, lambda: app.reported)
        FakeGrange.failing = out_of_date({"error": "image out of date", "fix": "make update"}, retry=0.01)
        await until(pilot, lambda: app.grange_state == "stale")
        await pilot.pause(0.3)
        assert len(app.reported) == 4 and app.agents_amiss() == "agent-grange is out of date · s to fix"
        assert "no agents shown" not in ticker(app) and "agent 01" in screen(app)
        clock[0] += grange.GRACE + 1                             # its minute is over
        await until(pilot, lambda: app.reported == ())
        await pilot.pause(0.3)
        assert app.agents_amiss() == "agent-grange is out of date: no agents shown · s to fix"
        assert ticker(app).endswith("✗ " + app.GRANGE_STALE) and "agent 01" not in screen(app)


@drive
async def test_what_the_grange_says_of_itself_takes_one_row_a_line_however_long_it_is(isolated):
    """It is from outside, and may be 256 characters a field. Left to wrap, the part took a
    dozen rows of a small window and the log beneath it was left one."""
    a_board()
    app = main.Frolic()
    long = out_of_date({"error": "image out of date", "summary": "behind " * 36, "fix": "make update " * 21},
                       retry=30)
    async with app.run_test(size=(100, 30)) as pilot:
        await settle(app, pilot)
        await to_setup(app, pilot)
        FakeGrange.answers.put(long)
        await until(pilot, lambda: app.grange_state == "stale")
        await pilot.pause(0.2)
        rows = screen(app).splitlines()
        top = next(i for i, row in enumerate(rows) if "4  Agents" in row)
        part = rows[top:next(i for i in range(top, len(rows)) if set(rows[i].strip()) == {"─"})]
        assert len(part) == 3, part                                # its heading, why, and the fix
        assert part[1].rstrip().endswith("…") and part[2].rstrip().endswith("…")
        assert all(len(row.rstrip()) <= 100 for row in part)
        assert app.setup.query_one("#lower").size.height >= 4      # the log keeps its room
        assert long.said in [said for _, said, _ in app.lines]     # and has it whole


@drive
async def test_a_granges_own_name_takes_one_row_too_however_long_it_is(isolated):
    a_board()
    app = main.Frolic()
    async with app.run_test(size=(100, 30)) as pilot:
        await settle(app, pilot)
        await to_setup(app, pilot)
        named = team(*THE_TEAM)
        FakeGrange.answers.put(replace(named, grange="g" * 256))
        await until(pilot, lambda: app.grange_state == "ok")
        await pilot.pause(0.2)
        rows = screen(app).splitlines()
        top = next(i for i, row in enumerate(rows) if "4  Agents" in row)
        part = rows[top:next(i for i in range(top, len(rows)) if set(rows[i].strip()) == {"─"})]
        assert len(part) == 5, part                # its heading, the grange, the team, the agents, the one not shown
        assert "✓ answers on 127.0.0.1:7788 as ggg" in part[1] and part[1].rstrip().endswith("…")
        assert all(len(row.rstrip()) <= 100 for row in part)


@drive
async def test_what_was_last_reported_stays_for_a_minute_once_the_grange_stops_answering(isolated, monkeypatch):
    clock = watch_clock(monkeypatch)
    a_board()
    app = main.Frolic()
    async with app.run_test(size=(170, 46)) as pilot:
        await settle(app, pilot)
        FakeGrange.answers.put(team(*THE_TEAM))
        await until(pilot, lambda: app.reported)
        failing("trouble", "The agent-grange on this Mac did not answer.")
        await until(pilot, lambda: app.grange_state == "trouble")
        clock[0] += grange.GRACE - 1                             # nearly its minute, and still asked
        asked = len(FakeGrange.asked)
        await until(pilot, lambda: len(FakeGrange.asked) > asked + 2)
        assert len(app.reported) == 4                            # a grange being restarted is back by then
        await to_setup(app, pilot)
        drawn = screen(app)
        assert "✗ The agent-grange on this Mac did not answer." in drawn and "4 reported" in drawn
        assert "as of" in drawn
        clock[0] += 2                                            # the minute is over: the watch says so
        await until(pilot, lambda: app.reported == ())
        await pilot.pause(0.1)
        assert app.grange_reading is None and "4 reported" not in screen(app)
        assert "agent-grange has not answered for a minute: the 4 agents it reported are no longer shown" in [
            said for _, said, _ in app.lines]
        assert app.agents_amiss() == "agent-grange stopped answering: no agents shown"


@drive
async def test_the_minute_is_counted_from_the_first_failure_not_from_the_last_answer(isolated, monkeypatch):
    """After the Mac has slept, the last answer is hours old when the first failure comes."""
    clock = watch_clock(monkeypatch)
    a_board()
    app = main.Frolic()
    async with app.run_test(size=(150, 40)) as pilot:
        await settle(app, pilot)
        FakeGrange.answers.put(team(*THE_TEAM))
        await until(pilot, lambda: app.reported)
        app.grange_read_at -= 2 * 3600                           # two hours asleep
        clock[0] += 2 * 3600
        for kind in ("trouble", "down"):                         # the held question drops, then nothing listens
            failing(kind, f"The agent-grange on this Mac: {kind}.")
            await until(pilot, lambda: app.grange_state == kind)
            clock[0] += 20                                       # not moved on by the second kind of failure
            app.tick()
            assert len(app.reported) == 4 and app.agents_amiss() == ""
        clock[0] += 25                                           # 65 seconds since the first failure
        await until(pilot, lambda: app.reported == ())
        assert app.agents_amiss() == app.GRANGE_LOST


@drive
async def test_a_failure_just_before_the_mac_sleeps_does_not_cost_the_agents_on_waking(isolated, monkeypatch):
    """The wall clock moves on while the Mac sleeps, and the clock the watch counts on does
    not. Counted on the first, the minute was long over on waking, before the watch, still
    inside its own, had asked once more. Only the watch counts it now."""
    clock = watch_clock(monkeypatch)
    a_board()
    app = main.Frolic()
    async with app.run_test(size=(150, 40)) as pilot:
        await settle(app, pilot)
        FakeGrange.answers.put(team(*THE_TEAM))
        await until(pilot, lambda: app.reported)
        failing("trouble", "The agent-grange on this Mac did not answer.")
        await until(pilot, lambda: app.grange_state == "trouble")
        asleep = time.time() + 2 * 3600
        monkeypatch.setattr(main.time, "time", lambda: asleep)   # two hours on, by the wall clock alone
        app.tick()
        asked = len(FakeGrange.asked)
        await until(pilot, lambda: len(FakeGrange.asked) > asked + 2)
        assert len(app.reported) == 4 and app.agents_amiss() == ""
        clock[0] += grange.GRACE + 1                             # and a minute awake does cost them
        await until(pilot, lambda: app.reported == ())


@drive
async def test_a_grange_that_answers_again_within_the_minute_loses_nothing(isolated):
    a_board()
    app = main.Frolic()
    async with app.run_test(size=(150, 40)) as pilot:
        await settle(app, pilot)
        FakeGrange.answers.put(team(*THE_TEAM, cursor=812))
        await until(pilot, lambda: app.reported)
        FakeGrange.answers.put(GrangeError("down", "No agent-grange is running on this Mac (port 7788).", retry=0.01))
        await until(pilot, lambda: app.grange_state == "down")
        await to_setup(app, pilot)                               # one that was answering and is gone is amiss
        assert "✗ No agent-grange is running on this Mac (port 7788)." in screen(app) and "4 reported" in screen(app)
        FakeGrange.answers.put(team(*THE_TEAM, cursor=1))        # restarted: its cursor starts again
        await until(pilot, lambda: app.grange_state == "ok")
        app.grange_read_at -= 2 * 3600
        app.tick()                                               # however long ago: it is answering
        assert len(app.reported) == 4 and FakeGrange.asked[-2:] == [(7788, None), (7788, 1)]
        assert [said for _, said, _ in app.lines].count("agent-grange answers: 3 lead agents, 4 agents") == 2


@drive
async def test_leaving_the_app_gives_up_the_question_the_grange_is_holding(isolated):
    a_board()
    app = main.Frolic()
    async with app.run_test(size=(150, 40)) as pilot:
        await settle(app, pilot)
        await until(pilot, lambda: FakeGrange.asked)
        watch = app.watch
        assert watch.is_alive()
    watch.join(5)
    assert not watch.is_alive() and FakeGrange.made[0].closed.is_set()


def test_the_builds_self_check_asks_no_grange(isolated, capsys):
    """It starts the app to see that it starts, on the Mac that builds: whatever listens on
    the grange's port there is none of its business."""
    assert main.selfcheck() == 0 and "self-check passed" in capsys.readouterr().out
    assert FakeGrange.made == [] and FakeGrange.asked == []


@drive
async def test_an_app_told_not_to_ask_the_grange_starts_no_watch_and_says_so(isolated):
    a_board()
    app = main.Frolic(ask_grange=False)
    async with app.run_test(size=(150, 40)) as pilot:
        await settle(app, pilot)
        await pilot.pause(0.1)
        assert app.watch is None and FakeGrange.made == [] and app.grange_state == "off"
        await to_setup(app, pilot)
        assert "grange    not asked in this run" in screen(app)


def test_the_granges_port_is_7788_unless_the_settings_say_otherwise(tmp_path):
    import json
    assert Settings.load().grange_port == 7788
    for written, kept in [(7790, 7790), (0, 7788), (65536, 7788), (-1, 7788), ("7790", 7788), (True, 7788)]:
        (tmp_path / "settings.json").write_text(json.dumps({"grange_port": written}))
        assert Settings.load().grange_port == kept, written
