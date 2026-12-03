# Copyright (C) 2026 Don Patterson
# SPDX-License-Identifier: GPL-3.0-or-later
"""The picture as plain data: the tree, column 1, what needs effort, the humans, focus,
the counts, and what changed between two readings."""
import re
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import picture as pictures
from canvas import plain, seg_len
from picture import (CHECK_MARK, CHECK_SAID, SPIN, Agent, Focus, Moment, Picture, at_work, cells, changes, clock,
                     comments_said, counts, history,
                     fingerprint, fit, focuses, humans, in_focus,
                     AGE_BAR, AGE_FIGURE, QUIET, age_reach, age_said, key_of, labels, line_agents, mark,
                     move_words, needs_effort, progress, review_cell, review_marks, review_said, reviewers,
                     silence, tree, waits_words)
from pulls import HIDDEN, RepoPulls, parse_pull, reviews_at_once, stack
from test_pulls import event, node, review, thread, timeline
from theme import GOOD, MUTED, SERIOUS, WARN

NOW = datetime(2026, 11, 14, 16, 0, tzinfo=timezone.utc)
TIP, OLD = "a1" * 20, "c3" * 20
ASK = lambda *who: {"nodes": [{"requestedReviewer": {"__typename": "User", "login": w}} for w in who]}  # noqa: E731
APPROVED = lambda who: {"nodes": [review(who, "APPROVED", "2026-11-12T10:00:00Z")]}                      # noqa: E731


def app_nodes():
    return [
        node(12, "client", author={"login": "djp3"}, baseRefOid=TIP, title="GraphQL client",
             reviewRequests=ASK("bob"), updatedAt="2026-11-13T16:00:00Z"),                    # waits on bob, 1d
        node(13, "state", base="client", author={"login": "djp3"}, title="Review state",
             reviewDecision="APPROVED", latestOpinionatedReviews=APPROVED("bob")),            # queued behind 12
        node(15, "inference", base="state", author={"login": "djp3"}, isDraft=True,
             updatedAt="2026-11-14T15:00:00Z"),                                               # djp3: finish the draft, 1h
        node(9, "jira", author={"login": "mira"}, baseRefOid=OLD, title="Jira client",
             reviewRequests=ASK("djp3", "kenji"), updatedAt="2026-11-11T16:00:00Z"),          # waits on djp3 + kenji, 3d
        node(16, "reader", author={"login": "tobias"}, baseRefOid=TIP, mergeable="CONFLICTING",
             updatedAt="2026-11-10T16:00:00Z"),                                               # tobias: conflict, 4d
        node(24, "token-fix", base="release-0.2", author={"login": "tobias"}, baseRefOid=OLD,
             commits={"nodes": [{"commit": {"statusCheckRollup": {"state": "PENDING"}}}]}),   # nobody: checks running
        node(20, "keychain", author={"login": "djp3"}, baseRefOid=TIP, reviewDecision="APPROVED",
             latestOpinionatedReviews=APPROVED("kenji"), updatedAt="2026-11-14T14:00:00Z"),   # djp3: merge, 2h
    ]


def read(name, nodes, tip=TIP):
    return RepoPulls(name, "main", stack([parse_pull(name, n) for n in nodes], "main"), len(nodes), NOW, tip)


def picture(agents=None, nodes=None, viewer="djp3"):
    return Picture(["o/app", "o/web", "o/slow"],
                   {"o/app": read("o/app", nodes or app_nodes()), "o/web": read("o/web", [])},
                   viewer, agents or {}, {"o/slow": "reading…"})


def pull(pic, number, repo="o/app"):
    return pic.find((repo, number))


def text(rows):
    return [" | ".join(plain(cell).rstrip() for cell in row) for row in rows]


def test_the_tree_runs_repo_base_commit_then_the_pull_requests_in_stack_order():
    rows = tree(picture())
    seen = [(r.kind, r.lead + (f"#{r.pull.number}" if r.pull else r.sha + (" " + r.label if r.label and r.sha else r.label)))
            for r in rows]
    assert seen == [
        ("repo", "o/app"),
        ("base", "└ main"),
        ("commit", "  ┬ " + TIP[:7] + " tip"),          # the default branch's tip comes first
        ("pull", "  ├ #12"), ("pull", "  │ └ #13"), ("pull", "  │   └ #15"),
        ("pull", "  ├ #16"), ("pull", "  ├ #20"),
        ("commit", "  ┼ " + OLD[:7]),                    # an older commit: no distance is claimed
        ("pull", "  └ #9"),
        ("base", "└ release-0.2"),
        ("commit", "  ┬ " + OLD[:7]),
        ("pull", "  └ #24"),
        ("repo", "o/web"),                               # nothing open there: no line beneath it
        ("repo", "o/slow"), ("note", "reading…"),
    ]
    # each repository's row carries how many are open there and how many of them are listed:
    # for the one with none, that count is all the board has to say so
    assert [(r.repo, r.total, r.listed) for r in rows if r.kind == "repo"] == [
        ("o/app", 7, 7), ("o/web", 0, 0), ("o/slow", None, 0)]
    more = Picture(["o/app"], {"o/app": RepoPulls("o/app", "main", read("o/app", app_nodes()).pulls, 240, NOW, TIP)},
                   "djp3", {}, {})
    assert [(r.total, r.listed) for r in tree(more) if r.kind == "repo"] == [(240, 7)]     # more than were read


def test_column_one_for_each_way_a_pull_request_can_stand():
    pic = picture()
    assert text(cells(pic, pull(pic, 12))) == ["  you | waiting |   bob"]
    assert text(cells(pic, pull(pic, 13))) == ["  you | waiting |   #12 →", " |  |   bob"]
    assert text(cells(pic, pull(pic, 15))) == ["● you | to act | "]
    assert text(cells(pic, pull(pic, 9))) == ["  mira | waiting | ● you", " |  |   kenji"]
    assert text(cells(pic, pull(pic, 16))) == ["  tobias | to act | "]
    assert text(cells(pic, pull(pic, 24))) == ["  tobias | checks running | "]
    assert text(cells(pic, pull(pic, 20))) == ["● you | to act | "]


def test_yellow_is_only_on_a_move_that_is_the_viewers():
    pic = picture()

    def yellow(number):
        return ["#ffd75f" in style for row in cells(pic, pull(pic, number)) for cell in row for _, style in cell]

    assert any(yellow(15)) and any(yellow(9)) and any(yellow(20))
    assert not any(yellow(12)) and not any(yellow(16)) and not any(yellow(13)) and not any(yellow(24))
    nobody = picture(viewer="")                                   # no token yet: nobody is "you"
    assert text(cells(nobody, pull(nobody, 15))) == ["  djp3 | to act | "]


def test_the_move_in_words_and_where_it_waits():
    pic = picture()
    assert move_words(pic, pull(pic, 13)) == "merge once #12 lands"
    assert move_words(pic, pull(pic, 12)) == "review"
    assert waits_words(pic, pull(pic, 13)) == "waits on bob to review (behind #12)"
    assert waits_words(pic, pull(pic, 20)) == "waits on you to merge"
    assert waits_words(pic, pull(pic, 24)) == "checks running"


def test_what_needs_effort_is_ordered_by_how_long_it_has_been_quiet():
    found = needs_effort(picture(), NOW)
    assert [(e.pull.number, e.who, e.standing.what, e.mine, e.quiet) for e in found] == [
        (16, "tobias", "resolve the conflict", False, "4d 00h"),      # in days and hours, as the list's
        (9, "you, kenji", "review", True, "3d 00h"),                  # age column says it
        (12, "bob", "review", False, "1d 00h"),
        (20, "you", "merge", True, "2h"),
        (15, "you", "finish the draft", True, "1h"),
    ]                                                             # 13 is queued; 24 waits on nobody
    assert [p.number for p in found[2].behind] == [13] and found[2].urgency == "quiet 1d 00h"


def test_an_idle_agent_makes_its_pull_request_more_urgent_and_a_working_one_takes_it_off_the_list():
    idle = Agent("djp3", "01", "o/app", 15, "author", "at its prompt")
    busy = Agent("bob", "01", "o/app", 12, "review", "working", "reading client.py")
    pic = picture({("o/app", 15): [idle], ("o/app", 12): [busy]})
    found = needs_effort(pic, NOW)
    assert [e.pull.number for e in found] == [15, 16, 9, 20]      # 15 first: an agent sits idle on it
    assert found[0].urgency == "1 agent waiting · quiet 1h"
    assert text(cells(pic, pull(pic, 15))) == ["● you |  | ", "  └ ▷ agent 01 | at prompt | "]
    assert text(cells(pic, pull(pic, 12))) == ["  you | waiting |   bob", " |  |   └ ⣾ agent 01"]
    assert progress(pic, pull(pic, 12))[0] == "in progress"       # an agent is at work on it: bob's, reviewing


def test_line_agents_names_the_agents_cells_draws_on_each_line():
    """The board says what each agent is doing beside the line it is drawn on: line_agents
    has to name, line for line, the agents cells draws."""
    pic = picture({("o/app", 15): [Agent("djp3", "01", "o/app", 15, "author", "at its prompt"),
                                   Agent("djp3", "02", "o/app", 15, "author", "working")],
                   ("o/app", 12): [Agent("bob", "01", "o/app", 12, "review", "working"),
                                   Agent("bob", "02", "o/app", 12, "review", "waiting"),
                                   Agent("djp3", "03", "o/app", 12, "author", "waiting")]})
    for p in pic.all():                                           # 12: both sides; 13: queued behind 12
        drawn, named = text(cells(pic, p)), line_agents(pic, p)
        assert len(named) == len(drawn), p.number
        for line, agents in zip(drawn, named):
            assert [a.name for a in agents] == re.findall(r"agent \d\d", line), (p.number, line)
    assert [[a.name for a in agents] for agents in line_agents(pic, pull(pic, 13))] == [
        [], [], ["agent 01"], ["agent 02"]]


def test_a_pull_request_whose_author_has_no_rights_waits_on_the_maintainer():
    nodes = [node(30, "fix", author={"login": "djp3"}, authorAssociation="CONTRIBUTOR", baseRefOid=TIP),
             node(31, "feature", author={"login": "wen"}, authorAssociation="NONE", baseRefOid=TIP,
                  reviewDecision="APPROVED", latestOpinionatedReviews=APPROVED("o"))]
    pic = picture(nodes=nodes)                                    # seen by the author of 30
    assert text(cells(pic, pull(pic, 30))) == ["  you | waiting |   o"]
    assert waits_words(pic, pull(pic, 30)) == "waits on o to review"
    assert waits_words(pic, pull(pic, 31)) == "waits on o to merge"
    assert not pic.mine(pull(pic, 30)) and counts(pic, "o/app") == (0, 1)
    assert [(p.name, [x.number for x in p.to_act]) for p in humans(pic)] == [("you", []), ("o", [30, 31])]
    keeper = picture(nodes=nodes, viewer="o")                     # seen by the maintainer: both are theirs
    assert text(cells(keeper, pull(keeper, 30))) == ["  djp3 | waiting | ● you"]
    assert counts(keeper, "o/app") == (2, 0)


def org_picture(access, org=True, viewer="djp3"):
    """acme/app, owned by `acme`: a bot's pull request nobody has looked at (#40, the
    maintainer reviews) and an approved one from outside (#41, the maintainer merges)."""
    nodes = [node(40, "deps", author={"login": "dependabot"}, authorAssociation="NONE", baseRefOid=TIP,
                  updatedAt="2026-11-12T16:00:00Z"),
             node(41, "fix", author={"login": "wen"}, authorAssociation="CONTRIBUTOR", baseRefOid=TIP,
                  reviewDecision="APPROVED", latestOpinionatedReviews=APPROVED("kenji"),
                  updatedAt="2026-11-13T16:00:00Z")]
    got = RepoPulls("acme/app", "main", stack([parse_pull("acme/app", n) for n in nodes], "main"), 2, NOW, TIP,
                    access=access, org=org)
    return Picture(["acme/app"], {"acme/app": got}, viewer)


def test_an_organization_that_stands_as_maintainer_is_the_viewers_where_their_rights_allow_the_move():
    admin = org_picture("admin")
    assert text(cells(admin, pull(admin, 40, "acme/app"))) == ["  dependabot | waiting | ● you @ acme"]
    assert text(cells(admin, pull(admin, 41, "acme/app"))) == ["  wen | waiting | ● you @ acme"]
    assert waits_words(admin, pull(admin, 40, "acme/app")) == "waits on you @ acme to review"
    assert all(admin.mine(p) for p in admin.all()) and counts(admin, "acme/app") == (2, 0)
    assert [e.who for e in needs_effort(admin)] == ["you @ acme", "you @ acme"]
    people = humans(admin)
    assert [(p.name, p.kind, p.yours, p.dot, [x.number for x in p.to_act]) for p in people] == [
        ("you", "human", True, False, []), ("you @ acme", "org", True, True, [40, 41])]

    triage = org_picture("triage")                                # may ask for a review, may not merge
    assert [triage.mine(pull(triage, n, "acme/app")) for n in (40, 41)] == [True, False]
    assert waits_words(triage, pull(triage, 41, "acme/app")) == "waits on acme to merge"   # not a move of theirs
    assert counts(triage, "acme/app") == (1, 1)
    assert [(p.name, p.yours, p.dot) for p in humans(triage)] == [("you", True, False), ("you @ acme", True, True)]

    read = org_picture("read")                                    # may do neither: it is the others'
    assert text(cells(read, pull(read, 40, "acme/app"))) == ["  dependabot | waiting |   acme"]
    assert not any(read.mine(p) for p in read.all()) and counts(read, "acme/app") == (0, 1)
    assert [(p.name, p.yours, p.dot) for p in humans(read)] == [("you", True, False)]    # and nothing of theirs
    held = Picture(read.names, read.pulls, "djp3",                # waits on acme: with an agent on #40, it does
                   {("acme/app", 40): [Agent("djp3", "01", "acme/app", 40, "review", "waiting")]})
    assert [(p.name, p.yours, p.dot) for p in humans(held)] == [("you", True, False), ("acme", False, False)]


def test_a_person_who_owns_a_repository_is_never_the_viewer_by_rights_alone():
    pic = org_picture("admin", org=False)                         # acme is a person: the viewer is not them
    assert text(cells(pic, pull(pic, 40, "acme/app"))) == ["  dependabot | waiting |   acme"]
    assert counts(pic, "acme/app") == (0, 1)
    assert [(p.name, p.kind, p.yours) for p in humans(pic)] == [("you", "human", True)]
    held = Picture(pic.names, pic.pulls, "djp3",                  # among the cards once something of the viewer's
                   {("acme/app", 40): [Agent("djp3", "01", "acme/app", 40, "review", "waiting")]})    # waits on them
    assert [(p.name, p.kind, p.yours) for p in humans(held)] == [("you", "human", True), ("acme", "human", False)]
    owner = org_picture("admin", org=False, viewer="acme")        # unless they are the one looking
    assert counts(owner, "acme/app") == (2, 0)


def test_the_humans_are_the_viewer_and_whoever_holds_up_something_of_theirs():
    """Everyone something waited on had a card: on a repository with many contributors,
    every author whose own pull request waited on them, a name with nothing under it.
    They left no room for the agents on the viewer's own card."""
    people = humans(picture())
    assert [(p.name, [x.number for x in p.to_act]) for p in people] == [("you", [9, 20, 15]), ("bob", [12])]
    assert people[1].holds and people[1].bare                     # #12 is the viewer's, and waits on bob
    names = [p.name for p in people]
    assert "tobias" not in names                                  # #16 is his own, and waits on him
    assert "kenji" not in names                                   # #9 is mira's: his review of it is not the viewer's wait
    assert "mira" not in names                                    # nothing waits on mira
    assert counts(picture(), "o/app") == (3, 3)                   # they are counted as before, and in the list
    assert [e.who for e in needs_effort(picture())][:1] == ["tobias"]


def test_someone_holds_up_the_viewer_through_an_agent_of_theirs_or_from_further_up_a_stack():
    # The viewer has an agent on mira's #9: what it waits on is the viewer's business now.
    reviewing = picture({("o/app", 9): [Agent("djp3", "01", "o/app", 9, "review", "waiting")]})
    assert [(p.name, p.holds) for p in humans(reviewing)[1:]] == [("kenji", True), ("bob", True)]
    # Someone else's agent there changes nothing for the viewer. Its human has agents: a card of their own.
    theirs = picture({("o/app", 9): [Agent("mira", "01", "o/app", 9, "author", "waiting")]})
    assert [(p.name, p.bare, p.holds) for p in humans(theirs)[1:]] == [("mira", False, False), ("bob", True, True)]
    # The viewer's pull request is queued behind tobias's, which waits on kenji: kenji holds it up.
    nodes = [node(30, "base", author={"login": "tobias"}, baseRefOid=TIP, reviewRequests=ASK("kenji")),
             node(31, "next", base="base", author={"login": "djp3"}, reviewDecision="APPROVED",
                  latestOpinionatedReviews=APPROVED("bob")),
             node(32, "other", author={"login": "tobias"}, baseRefOid=TIP, reviewRequests=ASK("wen"))]
    stacked = picture(nodes=nodes)
    assert [(p.name, [x.number for x in p.to_act]) for p in humans(stacked)] == [
        ("you", []), ("kenji", [30])]                             # and wen, on #32, holds up nothing of theirs
    assert [p.name for p in humans(picture(nodes=nodes, viewer="tobias"))] == ["you", "kenji", "wen"]


def test_those_with_agents_come_before_the_bare_names_and_the_viewers_teams_lead_those():
    agents = {("o/app", 16): [Agent("tobias", "01", "o/app", 16, "author", "working")],
              ("o/app", 9): [Agent("mira", "01", "o/app", 9, "author", "waiting")]}
    people = humans(picture(agents))
    assert [(p.name, p.bare, len(p.agents)) for p in people] == [
        ("you", False, 0), ("tobias", False, 1), ("mira", False, 1), ("bob", True, 0)]
    assert [f.human for f in focuses(picture(agents)) if f.kind == "crew"] == ["djp3", "tobias", "mira", "bob"]


def test_focus_steps_through_the_humans_and_dims_what_is_not_theirs():
    pic = picture()
    steps = focuses(pic)
    assert steps == [Focus(), Focus("crew", "djp3"), Focus("crew", "bob")]    # who has a place among the cards

    def lit(focus):
        return [p.number for p in pic.all() if in_focus(pic, p, focus)]

    assert lit(Focus()) == [9, 12, 13, 15, 16, 20, 24]
    assert lit(Focus("crew", "bob")) == [12, 13]                  # what waits on bob, and what queues behind it
    assert lit(Focus("crew", "tobias")) == [16, 24]
    assert lit(Focus("crew", "djp3")) == [9, 12, 13, 15, 20]      # the viewer's own, and the review asked of them

    agent = Agent("djp3", "01", "o/app", 12, "author", "working")
    with_agent = picture({("o/app", 12): [agent]})
    assert Focus("agent", "djp3", agent.key) in focuses(with_agent) and Focus("human", "djp3") in focuses(with_agent)
    assert [p.number for p in with_agent.all() if in_focus(with_agent, p, Focus("agent", "djp3", agent.key))] == [12, 13]


def test_the_counts_for_the_top_line():
    pic = picture()
    assert counts(pic, "o/app") == (3, 3)                         # yours: 9, 20, 15; others: tobias, kenji, bob
    assert counts(pic, "o/web") == (0, 0)


def test_what_needs_effort_is_worked_out_once_per_picture(monkeypatch):
    """The counts, the cards and the focus all ask for it, on every draw."""
    asked = []
    quiet = pictures.quiet                                        # asked once for each pull request found
    monkeypatch.setattr(pictures, "quiet", lambda pull, now=None: asked.append(pull.number) or quiet(pull, now))
    pic = picture()
    found = needs_effort(pic)
    for name in pic.names:
        counts(pic, name)
    humans(pic)
    focuses(pic)
    assert needs_effort(pic) == found
    assert sorted(asked) == sorted(e.pull.number for e in found)  # each one, once
    asked.clear()
    needs_effort(picture())                                       # a new picture works it out again
    assert sorted(asked) == sorted(e.pull.number for e in found)
    assert [e.pull.number for e in needs_effort(pic, NOW)] == [e.pull.number for e in found]   # and a given moment


def test_marks_review_cells_and_progress():
    pic = picture(nodes=app_nodes() + [
        node(30, "x", author={"login": "djp3"}, baseRefOid=TIP, reviewDecision="CHANGES_REQUESTED",
             latestOpinionatedReviews={"nodes": [review("bob", "CHANGES_REQUESTED", "2026-11-12T10:00:00Z")]},
             reviewThreads={"totalCount": 3, "nodes": [{"isResolved": True}, {"isResolved": False},
                                                        {"isResolved": False}]})])
    assert [mark(pic, pull(pic, n))[2] for n in (15, 16, 30, 12, 20, 24)] == [
        "draft", "merge conflict", "changes requested", "in review", "ready to merge", "open, no review asked"]
    assert plain(review_cell(pic, pull(pic, 30), True, 40)) == "✗ bob  ◇2"
    assert plain(review_cell(pic, pull(pic, 9), True, 40)) == "◔ you  ◔ kenji  "
    assert plain(review_cell(pic, pull(pic, 9), False, 40)) == "◔◔"
    assert plain(review_cell(pic, pull(pic, 15), True, 40)) == "·"
    assert progress(pic, pull(pic, 30)) == ("stalled", 1, 3)
    assert progress(pic, pull(pic, 12)) == ("not started", 0, 0)     # waits on a first review
    assert progress(pic, pull(pic, 20)) == ("ready to merge", 0, 0)  # approved: merging is the next move
    assert progress(pic, pull(pic, 13)) == ("queued", 0, 0)          # the same, behind the one it stands on
    done = picture(nodes=[node(31, "y", author={"login": "djp3"}, reviewDecision="CHANGES_REQUESTED",
                               latestOpinionatedReviews={"nodes": [review("bob", "CHANGES_REQUESTED",
                                                                          "2026-11-12T10:00:00Z")]},
                               reviewThreads={"totalCount": 2, "nodes": [{"isResolved": True}] * 2})])
    assert progress(done, pull(done, 31)) == ("resolved", 2, 2)      # all resolved; the request still stands


def test_an_age_is_said_in_days_and_hours_and_its_bar_has_a_quarter_for_each_unit_of_time():
    minute, hour, day = 60, 3600, 86400
    ages = (20, 59 * minute, hour, 21 * hour + 59 * minute, day, 4 * day + 7 * hour, 128 * day + 11 * hour)
    assert [age_said(s) for s in ages] == ["0h", "0h", "1h", "21h", "1d 00h", "4d 07h", "128d 11h"]   # nothing finer
    assert [age_said(999 * day + 23 * hour), age_said(1000 * day + 5 * hour)] == ["999d 23h", "1000d"]   # no room
    assert all(len(age_said(s)) <= AGE_FIGURE for s in (0, 999 * day + 23 * hour, 1000 * day, 99999 * day))
    assert QUIET == AGE_BAR + 1 + AGE_FIGURE + 1                      # the bar, the figure, a cell before the edge
    # the bar: a quarter each for minutes, hours, days and weeks, full at three months
    assert [age_reach(s) for s in (5, minute, hour, day, 7 * day, 90 * day, 400 * day)] == [0, 0, 0.25, 0.5, 0.75, 1, 1]
    assert 0 < age_reach(10 * minute) < 0.25 < age_reach(3 * hour) < 0.5 < age_reach(2 * day) < 0.75
    assert 0.75 < age_reach(30 * day) < 1
    assert age_reach(12 * minute) < age_reach(47 * minute)            # both are "0h": the bar tells them apart

    def quiet_for(seconds):
        at = datetime.fromtimestamp(NOW.timestamp() - seconds, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        return parse_pull("o/app", node(40, "x", updatedAt=at))

    assert silence(quiet_for(3 * hour), NOW) == 3 * hour
    assert silence(parse_pull("o/app", node(41, "y", updatedAt=None)), NOW) is None


def test_the_mark_is_about_the_review_whatever_the_checks_and_the_next_move_are():
    """Approved by rafael after a bot's comments, all resolved, and the checks fail: the move
    is to fix the checks, and the mark still says it is approved."""
    resolved = {"totalCount": 8, "nodes": [{"isResolved": True}] * 8}
    bot = review("copilot-pull-request-reviewer", "COMMENTED", "2026-11-11T10:00:00Z")
    rafael = review("rafael-moreno", "APPROVED", "2026-11-12T10:00:00Z")
    failing = {"nodes": [{"commit": {"statusCheckRollup": {"state": "FAILURE"}}}]}
    running = {"nodes": [{"commit": {"statusCheckRollup": {"state": "PENDING"}}}]}
    one_open = {"totalCount": 2, "nodes": [{"isResolved": True}, {"isResolved": False}]}
    pic = picture(nodes=[
        node(94, "a", author={"login": "wen"}, baseRefOid=OLD, reviewDecision="APPROVED", commits=failing,
             latestReviews={"nodes": [bot]}, latestOpinionatedReviews={"nodes": [rafael]}, reviewThreads=resolved),
        node(95, "b", author={"login": "wen"}, reviewDecision="APPROVED", commits=running,
             latestOpinionatedReviews={"nodes": [rafael]}),
        node(96, "c", author={"login": "wen"}, reviewDecision="APPROVED", reviewThreads=one_open,
             latestOpinionatedReviews={"nodes": [rafael]}),
        node(97, "d", author={"login": "wen"}, latestReviews={"nodes": [bot]}, reviewThreads=one_open),
        node(98, "e", author={"login": "wen"}, reviewDecision="REVIEW_REQUIRED",
             latestOpinionatedReviews={"nodes": [rafael]}),
        node(99, "f", author={"login": "wen"}, latestReviews={"nodes": [bot]})])
    assert [mark(pic, pull(pic, n))[::2] for n in (94, 95, 96, 97, 98, 99)] == [
        ("✓", "approved"), ("✓", "approved"), ("✓", "approved"),      # the checks, or a comment, hold it up
        ("◔", "in review"), ("◔", "in review"),                       # looked at, not settled
        ("▲", "ready to merge")]                                      # looked at, nothing asked, nothing open
    assert waits_words(pic, pull(pic, 94)) == "waits on wen to fix the checks"
    assert plain(review_cell(pic, pull(pic, 94), True, 23)) == "◆ copilot  ✓ rafael-mo…  "    # as the board gives it
    assert plain(review_cell(pic, pull(pic, 94), True, 40)) == "◆ copilot  ✓ rafael-moreno  "
    assert plain(review_cell(pic, pull(pic, 94), True, 10)) == "◆✓"           # no room for three letters each
    assert plain(review_cell(pic, pull(pic, 96), True, 14)) == "✓ rafael-…  ◇1"   # the count keeps its place


def test_a_comment_only_review_shows_whether_its_comments_are_still_to_resolve():
    bot = "copilot-pull-request-reviewer"
    said = {"nodes": [review(bot, "COMMENTED", "2026-11-11T10:00:00Z"),
                      review("carol", "COMMENTED", "2026-11-12T10:00:00Z"),
                      review("dave", "COMMENTED", "2026-11-13T10:00:00Z")]}
    threads = {"totalCount": 4, "nodes": [thread(True, by="Copilot", under=bot), thread(True, by="Copilot", under=bot),
                                          thread(False, by="carol", under="carol"),
                                          thread(True, by="carol", under="carol")]}
    pic = picture(nodes=[node(40, "a", author={"login": "wen"}, latestReviews=said, reviewThreads=threads)])
    here = pull(pic, 40)
    assert plain(review_cell(pic, here, True, 40)) == "◆ copilot  ◇ carol  ◆ dave  ◇1"
    assert plain(review_cell(pic, here, False, 40)) == "◆◇◆ ◇1"
    assert [review_marks(r) for r in here.reviews] == [
        [("◆", "#0ca30c")], [("◇", "#ec835a")], [("◆", "#0ca30c")]]    # filled green: resolved; open orange: not yet
    assert [review_said(r) for r in here.reviews] == [
        "commented, all resolved", "commented, 1 to resolve", "commented"]    # dave began no thread
    after = picture(nodes=[node(40, "a", author={"login": "wen"}, latestReviews=said, reviewThreads={
        "totalCount": 4, "nodes": [thread(True, under=bot), thread(False, under=bot),      # one reopened,
                                   thread(True, under="carol"), thread(True, under="carol")]})])   # one resolved
    assert fingerprint(pic, here) != fingerprint(after, pull(after, 40))      # the same count, and it still shows


def test_a_review_asked_again_after_changes_reads_re_review_in_the_mark_and_in_column_one():
    """GitHub keeps "changes requested" until bob reviews again; once the author has asked
    him to, the icon says so, as column 1 does."""
    changes = {"nodes": [review("bob", "CHANGES_REQUESTED", "2026-11-12T10:00:00Z")]}
    pic = picture(nodes=[
        node(41, "a", author={"login": "wen"}, reviewDecision="CHANGES_REQUESTED",
             latestOpinionatedReviews=changes, reviewRequests=ASK("bob")),
        node(42, "b", author={"login": "wen"}, reviewDecision="CHANGES_REQUESTED",
             latestOpinionatedReviews=changes, reviewRequests=ASK("bob", "carol"))])     # and someone new
    assert mark(pic, pull(pic, 41))[::2] == ("↻", "re-review asked")
    assert waits_words(pic, pull(pic, 41)) == "waits on bob to re-review"
    assert mark(pic, pull(pic, 42))[::2] == ("◔", "in review")
    assert waits_words(pic, pull(pic, 42)).endswith("to review")


def test_a_review_that_asked_for_changes_turns_to_a_green_circle_once_all_it_raised_is_resolved():
    def asked_for_changes(*threads):
        nodes = [node(41, "a", author={"login": "wen"}, reviewDecision="CHANGES_REQUESTED",
                      latestOpinionatedReviews={"nodes": [review("bob", "CHANGES_REQUESTED", "2026-11-12T10:00:00Z")]},
                      reviewThreads={"totalCount": len(threads), "nodes": list(threads)})]
        pic = picture(nodes=nodes)
        here = pull(pic, 41)
        return review_marks(here.reviews[0])[0], review_said(here.reviews[0]), plain(review_cell(pic, here, True, 40))

    assert asked_for_changes(thread(True, under="bob"), thread(True, under="bob")) == (
        ("●", "#0ca30c"), "asked for changes, all resolved", "● bob  ")
    assert asked_for_changes(thread(True, under="bob"), thread(False, under="bob")) == (
        ("✗", "#ec835a"), "asked for changes, 1 to resolve", "✗ bob  ◇1")
    assert asked_for_changes() == (("✗", "#ec835a"), "asked for changes", "✗ bob  ")   # nothing to go by: it stands
    pic = picture(nodes=[node(41, "a", author={"login": "wen"}, reviewDecision="CHANGES_REQUESTED",
                              latestOpinionatedReviews={"nodes": [review("bob", "CHANGES_REQUESTED",
                                                                         "2026-11-12T10:00:00Z")]},
                              reviewThreads={"totalCount": 1, "nodes": [thread(True, under="bob")]})])
    assert mark(pic, pull(pic, 41))[::2] == ("✗", "changes requested")        # the pull request as a whole still is
    assert waits_words(pic, pull(pic, 41)) == "waits on wen to address the requested changes"


def test_unpaid_checks_are_a_red_dollar_and_do_not_hold_an_approved_pull_request_up():
    failing = {"nodes": [{"commit": {"statusCheckRollup": {"state": "FAILURE"}}}]}
    pic = picture(nodes=[node(94, "a", author={"login": "wen"}, reviewDecision="APPROVED", commits=failing,
                              latestOpinionatedReviews=APPROVED("rafael"))])
    assert (mark(pic, pull(pic, 94))[2], waits_words(pic, pull(pic, 94))) == ("approved", "waits on wen to fix the checks")
    pull(pic, 94).checks = "unpaid"
    paid = Picture(pic.names, pic.pulls, pic.viewer)             # the rule, worked out again
    assert (mark(paid, pull(paid, 94))[::2], waits_words(paid, pull(paid, 94))) == (
        ("▲", "ready to merge"), "waits on wen to merge")
    assert CHECK_MARK["unpaid"] == ("$", "#d03b3b") and "not paid" in CHECK_SAID["unpaid"]


def test_the_review_column_shows_each_reviewers_trail_before_their_name():
    """Copilot commented (seven threads, all resolved); rafael asked for changes (one thread,
    resolved) and then approved; bob asked for changes and has been asked to look again."""
    bot = "copilot-pull-request-reviewer"
    said = [review(bot, "COMMENTED", "2026-11-10T10:00:00Z", "R1"),
            review("rafael-moreno", "CHANGES_REQUESTED", "2026-11-11T10:00:00Z", "R2"),
            review("rafael-moreno", "APPROVED", "2026-11-12T10:00:00Z", "R3")]
    threads = [thread(True, by="Copilot", review="R1")] * 7 + [thread(True, by="rafael-moreno", review="R2")]
    facts = dict(author={"login": "wen"}, reviewDecision="APPROVED", reviews={"nodes": said},
                 latestReviews={"nodes": [said[0], said[2]]}, latestOpinionatedReviews={"nodes": [said[2]]},
                 reviewThreads={"totalCount": 8, "nodes": threads})
    again = review("bob", "CHANGES_REQUESTED", "2026-11-11T10:00:00Z", "B1")
    pic = picture(nodes=[
        node(94, "a", **facts),
        node(95, "b", author={"login": "wen"}, reviews={"nodes": [again]}, latestOpinionatedReviews={"nodes": [again]},
             reviewThreads={"totalCount": 1, "nodes": [thread(True, review="B1")]}, reviewDecision="CHANGES_REQUESTED",
             reviewRequests=ASK("bob", "carol"))])
    here = pull(pic, 94)
    assert plain(review_cell(pic, here, True, 40)) == "◆ copilot  ●✓ rafael-moreno  "
    assert plain(review_cell(pic, here, True, 23)) == "◆ copilot  ●✓ rafael-m…  "       # as wide as the board gives it
    assert plain(review_cell(pic, here, True, 10)) == "◆ ●✓"                # no names: a gap keeps the trails apart
    assert plain(review_cell(pic, here, False, 40)) == "◆ ●✓"
    assert [(plain(marks), who, words) for marks, who, words in reviewers(pic, here)] == [
        ("◆", "copilot", "commented, all resolved"), ("●✓", "rafael-moreno", "approved")]
    assert review_marks(here.reviews[1]) == [("●", "#0ca30c"), ("✓", "#0ca30c")]
    assert [(plain(marks), who, words) for marks, who, words in reviewers(pic, pull(pic, 95))] == [
        ("●◔", "bob", "asked again, no answer yet"), ("◔", "carol", "asked, no answer yet")]
    assert plain(review_cell(pic, pull(pic, 95), True, 40)) == "●◔ bob  ◔ carol  "


def test_a_long_trail_keeps_its_latest_marks():
    rounds = [review("bob", "CHANGES_REQUESTED", f"2026-11-0{day}T10:00:00Z", f"R{day}") for day in range(1, 6)]
    done = review("bob", "APPROVED", "2026-11-09T10:00:00Z", "R9")
    pic = picture(nodes=[node(40, "a", author={"login": "wen"}, reviews={"nodes": rounds + [done]},
                              latestOpinionatedReviews={"nodes": [done]}, reviewDecision="APPROVED",
                              reviewThreads={"totalCount": 5, "nodes": [thread(True, review=f"R{d}") for d in range(1, 6)]})])
    assert plain(review_cell(pic, pull(pic, 40), True, 40)) == "…●●✓ bob  "       # six steps: the last three, after …


def test_names_that_do_not_fit_are_cut_the_longest_first():
    assert fit(["bob", "carol"], 8) == ["bob", "carol"]
    assert fit(["copilot-pull-request-reviewer", "bob"], 12) == ["copilot-…", "bob"]
    assert fit(["alexandria", "bartholomew"], 10) == ["alex…", "bart…"]
    assert fit(["alexandria", "bartholomew"], 5) is None and fit([], 0) == []
    pic = picture()
    assert pic.shown("copilot-pull-request-reviewer") == "copilot" and pic.shown("dependabot[bot]") == "dependabot"
    assert pic.shown("DJP3") == "you" and pic.shown("bob") == "bob"


def test_two_repositories_with_the_same_name_keep_their_owners():
    assert labels(["djp3/app", "upstream/app", "o/web"]) == {
        "djp3/app": "djp3/app", "upstream/app": "upstream/app", "o/web": "web"}


def test_what_changed_between_two_readings():
    before = picture()
    nodes = [n for n in app_nodes() if n["number"] != 16]                        # 16 merged or closed
    nodes[0] = dict(nodes[0], reviewRequests={"nodes": []}, reviewDecision="APPROVED",
                    latestOpinionatedReviews=APPROVED("bob"))                     # bob approved 12
    nodes.append(node(31, "new", author={"login": "mira"}, baseRefOid=TIP, reviewRequests=ASK("djp3")))
    after = picture(nodes=nodes)
    assert fingerprint(before, pull(before, 15)) == fingerprint(after, pull(after, 15))
    said = {c.key[1]: c.said for c in changes(before, after, "o/app")}
    assert said == {
        12: "#12 bob approved · waits on you to merge",
        13: "#13 now waits on you to merge (behind #12)",                          # it queues behind 12, which moved
        31: "#31 opened by mira · waits on you to review",
        16: "#16 is no longer open (merged or closed)",
    }
    assert [c.pull for c in changes(before, after, "o/app") if c.key[1] == 16] == [None]
    assert changes(None, after, "o/app") == []                                     # a first reading changes nothing
    first = Picture(["o/app"], {}, "djp3")
    assert changes(first, after, "o/app") == []
    assert key_of(pull(after, 31)) == ("o/app", 31)


# ---- a review asked of a team ----------------------------------------------------------

PLATFORM, ENGINEERING = "team/acme/platform", "team/acme/engineering"
ON_PLATFORM = {PLATFORM: "Platform"}


def ask_teams(*slugs, people=()):
    return {"nodes": [{"requestedReviewer": {"__typename": "Team", "slug": slug}} for slug in slugs]
            + [{"requestedReviewer": {"__typename": "User", "login": who}} for who in people]}


def team_nodes():
    return [
        node(40, "bump-a", author={"login": "dependabot"}, baseRefOid=TIP, title="Bump a",
             reviewRequests=ask_teams("platform"), updatedAt="2026-11-12T16:00:00Z"),      # the viewer's team, 2d
        node(41, "bump-b", author={"login": "dependabot"}, baseRefOid=TIP, title="Bump b",
             reviewRequests=ask_teams("docs"), updatedAt="2026-11-13T16:00:00Z"),          # a team they are not on
        node(42, "own", author={"login": "djp3"}, baseRefOid=TIP, title="My own",
             reviewRequests=ask_teams("platform"), updatedAt="2026-11-14T10:00:00Z"),      # their own, asking it
        node(43, "both", author={"login": "mira"}, baseRefOid=TIP, title="Both",
             reviewRequests=ask_teams("platform", people=("djp3",)), updatedAt="2026-11-14T12:00:00Z"),
    ]


def team_picture(nodes=None, teams=ON_PLATFORM, held=False, agents=None, viewer="djp3"):
    """One repository of the organization Acme, seen by someone on its team Platform."""
    return Picture(["Acme/app"], {"acme/app": read("Acme/app", nodes or team_nodes())}, viewer, agents or {}, {},
                   teams=dict(teams), held=held)


def at(pic, number):
    return pull(pic, number, "acme/app")


def yellow(pic, number):
    return any("#ffd75f" in style for row in cells(pic, at(pic, number)) for cell in row for _, style in cell)


def test_a_review_asked_of_a_team_the_viewer_is_on_is_theirs_under_the_teams_name():
    pic = team_picture()
    assert at(pic, 40).asked == ["team/Acme/platform"]                     # the team in full, as GitHub spells Acme
    assert pic.mine(at(pic, 40)) and yellow(pic, 40)
    assert text(cells(pic, at(pic, 40))) == ["  dependabot | waiting | ● Platform"]      # as "● you" is drawn
    assert waits_words(pic, at(pic, 40)) == "waits on Platform to review"
    assert plain(review_cell(pic, at(pic, 40), True, 40)).strip() == "◔ Platform"
    found = {e.pull.number: e for e in needs_effort(pic, NOW)}
    assert (found[40].mine, found[40].who, found[40].undecided) == (True, "Platform", False)
    assert (found[43].mine, found[43].who) == (True, "Platform, you")
    # 40 and 43 are the viewer's to get moving. The others it waits on: the team they are not
    # on, and their own team's other people for the pull request they wrote themselves.
    assert counts(pic, "Acme/app") == (2, 2)


def test_a_team_the_viewer_is_not_on_reads_as_it_did_and_a_slug_in_another_organization_is_another_team():
    pic = team_picture()
    assert not pic.mine(at(pic, 41)) and not yellow(pic, 41)
    assert text(cells(pic, at(pic, 41))) == ["  dependabot | waiting |   team/docs"]
    assert waits_words(pic, at(pic, 41)) == "waits on team/docs to review"
    elsewhere = team_picture(teams={"team/other/platform": "Platform"})    # on Other's Platform, not Acme's
    assert not elsewhere.mine(at(elsewhere, 40)) and not yellow(elsewhere, 40)
    assert text(cells(elsewhere, at(elsewhere, 40))) == ["  dependabot | waiting |   team/platform"]
    nobody = team_picture(viewer="")                                       # no token: nothing is anyone's
    assert not nobody.mine(at(nobody, 40))


def test_a_teams_request_stays_the_viewers_whoever_has_reviewed():
    """For as long as GitHub lists the team as asked: there is no rule about reviews."""
    nodes = [node(40, "bump-a", author={"login": "dependabot"}, baseRefOid=TIP, reviewRequests=ask_teams("platform"),
                  latestReviews={"nodes": [review("bob", "COMMENTED", "2026-11-13T10:00:00Z")]}),
             node(41, "bump-b", author={"login": "dependabot"}, baseRefOid=TIP, reviewRequests=ask_teams("platform"),
                  reviewDecision="APPROVED", latestOpinionatedReviews=APPROVED("djp3"))]
    pic = team_picture(nodes)
    assert pic.mine(at(pic, 40)) and pic.mine(at(pic, 41))                 # a teammate reviewed; the viewer did
    assert waits_words(pic, at(pic, 41)) == "waits on Platform to review"


def test_the_viewers_own_pull_request_asking_their_team_is_not_theirs():
    """GitHub lets no author review their own: the request is for the others on the team."""
    pic = team_picture()
    assert not pic.mine(at(pic, 42)) and not yellow(pic, 42)
    assert text(cells(pic, at(pic, 42))) == ["  you | waiting |   Platform"]      # still by its name
    assert not {e.pull.number: e for e in needs_effort(pic, NOW)}[42].mine


def test_a_review_asked_of_the_team_the_viewers_team_is_nested_in_is_theirs_too():
    nodes = [node(40, "bump-a", author={"login": "dependabot"}, baseRefOid=TIP,
                  reviewRequests=ask_teams("engineering"))]
    pic = team_picture(nodes, teams={PLATFORM: "Platform", ENGINEERING: "Engineering"})
    assert pic.mine(at(pic, 40))
    assert text(cells(pic, at(pic, 40))) == ["  dependabot | waiting | ● Engineering"]    # by its own name


def test_until_the_viewers_teams_are_known_a_teams_request_is_nobodys():
    pic = team_picture(teams={}, held=True)
    assert not pic.mine(at(pic, 40)) and not yellow(pic, 40)
    assert text(cells(pic, at(pic, 40))) == ["  dependabot | waiting |   team/platform"]   # no dot, no name yet
    found = {e.pull.number: e for e in needs_effort(pic, NOW)}
    assert found[40].undecided and found[41].undecided
    # One that also waits on the viewer by name is theirs already: nothing about it is undecided.
    assert (found[43].mine, found[43].undecided) == (True, False) and yellow(pic, 43)
    assert text(cells(pic, at(pic, 43))) == ["  mira | waiting |   team/platform", " |  | ● you"]
    # Nor is the viewer's own: whichever team it asks, it is the others' on it to review.
    assert (found[42].mine, found[42].undecided) == (False, False)
    assert counts(pic, "Acme/app") == (1, 1)                               # 40 and 41 are in neither count
    assert [(p.name, [x.number for x in p.to_act]) for p in humans(pic)] == [("you", [43])]     # and no card
    assert focuses(pic) == [Focus(), Focus("crew", "djp3")]
    let_go = team_picture(teams={})                                        # the read failed: anyone else's
    assert counts(let_go, "Acme/app") == (1, 2)
    assert [p.name for p in humans(let_go)] == ["you", "team/platform"]    # it holds up their own #42; docs nothing


def test_a_teams_name_in_a_wide_script_is_fitted_by_the_cells_it_takes():
    """A login is ASCII; a team's name is whatever was typed. The comments to resolve, at
    the end of the review column, must not be pushed out of it."""
    wide = "プラットフォーム基盤"                                          # ten characters, twenty cells
    assert fit([wide], 8) == ["プラッ…"] and fit([wide, "bob"], 9) == ["プラ…", "bob"]
    assert fit([wide], 20) == [wide] and fit([wide], 2) is None
    open_threads = {"totalCount": 2, "nodes": [thread(False, by="bob", under="bob"),
                                               thread(False, by="bob", under="bob")]}
    nodes = [node(40, "bump-a", author={"login": "dependabot"}, baseRefOid=TIP, reviewRequests=ask_teams("platform"),
                  reviewThreads=open_threads)]
    pic = team_picture(nodes, teams={PLATFORM: wide})
    for room in (14, 18, 30):
        cell = review_cell(pic, at(pic, 40), True, room)
        assert seg_len(cell) <= room and plain(cell).endswith("◇2"), (room, plain(cell))
    assert plain(review_cell(pic, at(pic, 40), True, 14)) == "◔ プラッ…  ◇2"
    assert plain(review_cell(team_picture(nodes), at(pic, 40), True, 14)) == "◔ Platform  ◇2"    # as before


def test_a_request_to_a_team_and_a_person_is_held_whole_until_the_teams_are_known():
    """It must not read as someone else's and then turn into the viewer's."""
    nodes = [node(46, "mixed", author={"login": "mira"}, baseRefOid=TIP,
                  reviewRequests=ask_teams("platform", people=("bob",)))]
    held = team_picture(nodes, teams={}, held=True)
    effort, = needs_effort(held, NOW)
    assert (effort.mine, effort.undecided) == (False, True)                # no mark yet, either way
    assert counts(held, "Acme/app") == (0, 1)                              # bob is one of the others, whatever comes
    assert [p.name for p in humans(held)] == ["you"]                       # mira's: no wait of the viewer's
    known = team_picture(nodes)                                            # the viewer is on Platform
    effort, = needs_effort(known, NOW)
    assert (effort.mine, effort.undecided) == (True, False) and counts(known, "Acme/app") == (1, 1)
    not_on_it = team_picture(nodes, teams={})                              # or is on no such team
    effort, = needs_effort(not_on_it, NOW)
    assert (effort.mine, effort.undecided) == (False, False) and counts(not_on_it, "Acme/app") == (0, 2)


def test_a_working_agent_on_a_teams_request_takes_it_off_the_viewers_hands():
    busy = Agent("bob", "01", "Acme/app", 40, "review", "working", "reading the diff")
    pic = team_picture(agents={("acme/app", 40): [busy]})
    assert not pic.mine(at(pic, 40)) and 40 not in [e.pull.number for e in needs_effort(pic, NOW)]
    assert text(cells(pic, at(pic, 40))) == ["  dependabot | waiting |   Platform", " |  |   └ ⣾ agent 01"]
    assert counts(pic, "Acme/app") == (1, 2)


def test_a_reviewing_agent_nobody_asked_by_name_is_beneath_every_team_asked():
    """Which team its operator is on is not known, so it is not guessed."""
    nodes = [node(44, "wide", author={"login": "mira"}, baseRefOid=TIP,
                  reviewRequests=ask_teams("platform", "engineering", people=("kenji",)))]
    unnamed = Agent("bob", "01", "Acme/app", 44, "review", "at its prompt")
    named = Agent("kenji", "02", "Acme/app", 44, "review", "waiting")
    pic = team_picture(nodes, teams={PLATFORM: "Platform", ENGINEERING: "Engineering"},
                       agents={("acme/app", 44): [unnamed, named]})
    assert text(cells(pic, at(pic, 44))) == [
        "  mira | waiting | ● Platform", " |  |   └ ▷ agent 01",
        " |  | ● Engineering", " |  |   └ ▷ agent 01",
        " |  |   kenji", " |  |   └ · agent 02"]                           # kenji's is beneath kenji alone
    assert [[a.name for a in agents] for agents in line_agents(pic, at(pic, 44))] == [
        [], ["agent 01"], [], ["agent 01"], [], ["agent 02"]]              # in step with the lines drawn


def test_a_stacked_pull_request_that_waits_through_the_one_below_on_the_viewers_team():
    nodes = [node(50, "base", author={"login": "mira"}, baseRefOid=TIP, reviewRequests=ask_teams("platform")),
             node(51, "next", base="base", author={"login": "djp3"}, reviewDecision="APPROVED",
                  latestOpinionatedReviews=APPROVED("bob"))]
    pic = team_picture(nodes)
    assert pic.stand(at(pic, 51)).queued and pic.mine(at(pic, 51))         # the viewer can review 50, mira's
    assert text(cells(pic, at(pic, 51))) == ["  you | waiting |   #50 →", " |  | ● Platform"]
    assert waits_words(pic, at(pic, 51)) == "waits on Platform to review (behind #50)"
    swapped = [dict(nodes[0], author={"login": "djp3"}), dict(nodes[1], author={"login": "mira"})]
    other = team_picture(swapped)                                          # 50 is the viewer's own: not theirs
    assert not other.mine(at(other, 51)) and not other.mine(at(other, 50))


def test_a_team_the_viewer_is_on_has_a_place_of_its_own_first_among_the_bare_names():
    people = humans(team_picture())
    assert [(p.name, p.kind, p.viewer, p.yours, p.dot, [x.number for x in p.to_act]) for p in people] == [
        ("you", "human", True, True, True, [43]),
        ("Platform", "team", False, True, True, [40, 42, 43])]             # once, here: not on the viewer's card
    assert "team/docs" not in [p.name for p in people]                     # a bot's #41 waits on it: not theirs
    own = humans(team_picture([team_nodes()[2]]))                          # only the viewer's own pull request
    assert [(p.name, p.yours, p.dot) for p in own] == [("you", True, False), ("Platform", True, False)]
    # The viewer's team comes before the others, however long those have been waited on; among
    # the others, the one waited on longest. And before them all, whoever has agents.
    late = [node(60, "old", author={"login": "djp3"}, baseRefOid=TIP, reviewRequests=ASK("kenji"),
                 updatedAt="2026-11-01T16:00:00Z"),
            node(61, "older", author={"login": "djp3"}, baseRefOid=TIP, reviewRequests=ASK("bob"),
                 updatedAt="2026-10-01T16:00:00Z")] + team_nodes()
    assert [p.name for p in humans(team_picture(late))] == ["you", "Platform", "bob", "kenji"]
    crew = {("acme/app", 43): [Agent("mira", "01", "Acme/app", 43, "author", "waiting")]}
    assert [p.name for p in humans(team_picture(late, agents=crew))] == ["you", "mira", "Platform", "bob", "kenji"]
    named_you = humans(team_picture(teams={PLATFORM: "you"}))              # a team may be called anything
    assert [(p.name, p.viewer, p.kind) for p in named_you[:2]] == [("you", True, "human"), ("you", False, "team")]


def test_a_teams_card_is_one_step_of_the_focus_and_lights_what_waits_on_the_team():
    pic = team_picture()
    assert focuses(pic) == [Focus(), Focus("crew", "djp3"), Focus("crew", PLATFORM)]

    def lit(focus):
        return [p.number for p in pic.all() if in_focus(pic, p, focus)]

    assert lit(Focus("crew", PLATFORM)) == [40, 42, 43]
    assert lit(Focus("crew", "djp3")) == [42, 43]                          # theirs by name; 40 is the team's


def test_a_review_asked_of_someone_github_does_not_name_is_someone_elses_to_give():
    nodes = [node(47, "secret", author={"login": "djp3"}, baseRefOid=TIP,
                  reviewRequests={"nodes": [{"requestedReviewer": None}]})]
    pic = team_picture(nodes)
    assert text(cells(pic, at(pic, 47))) == ["  you | waiting |   a hidden reviewer"]      # not "to act"
    assert waits_words(pic, at(pic, 47)) == "waits on a hidden reviewer to review"
    assert not pic.mine(at(pic, 47)) and counts(pic, "Acme/app") == (0, 1)
    assert [(p.name, p.kind, p.yours) for p in humans(pic)] == [("you", "human", True),
                                                                ("a hidden reviewer", "human", False)]
    held = team_picture(nodes, teams={}, held=True)                        # not a team to wait for: settled
    assert not needs_effort(held, NOW)[0].undecided


def test_two_teams_that_would_read_alike_each_say_which_organization_they_are_of():
    def two(teams):
        asks = lambda number: [node(number, "bump", author={"login": "dependabot"}, baseRefOid=TIP,     # noqa: E731
                                    reviewRequests=ask_teams("platform"))]
        return Picture(["Acme/app", "Other/web"], {"acme/app": read("Acme/app", asks(40)),
                                                   "other/web": read("Other/web", asks(70))},
                       "djp3", {}, {}, teams=teams)

    def waits(pic):
        return [text(cells(pic, pull(pic, 40, "acme/app")))[0].split(" | ")[2].strip(),
                text(cells(pic, pull(pic, 70, "other/web")))[0].split(" | ")[2].strip()]

    on_neither = two({})
    assert waits(on_neither) == ["team/Acme/platform", "team/Other/platform"]
    assert [p.name for p in humans(on_neither)] == ["you"]                 # a bot's, on teams not theirs
    on_both = two({PLATFORM: "Platform", "team/other/platform": "Platform"})
    assert waits(on_both) == ["● Acme/Platform", "● Other/Platform"]
    assert [p.name for p in humans(on_both)] == ["you", "Acme/Platform", "Other/Platform"]
    assert [e.who for e in needs_effort(on_both, NOW)] == ["Acme/Platform", "Other/Platform"]
    on_one = two(ON_PLATFORM)                                              # they read apart already
    assert waits(on_one) == ["● Platform", "team/platform"]
    assert waits(two({PLATFORM: "Platform", "team/other/platform": "Web Platform"})) == [
        "● Platform", "● Web Platform"]
    alone = team_picture()                                                 # one organization: as it was
    assert alone.shown("team/Acme/platform") == "Platform" and alone.shown("team/Acme/docs") == "team/docs"


def test_a_change_names_the_team_as_it_names_people():
    before = team_picture()
    nodes = team_nodes() + [node(45, "bump-c", author={"login": "dependabot"}, baseRefOid=TIP,
                                 reviewRequests=ask_teams("platform"))]
    nodes[1] = dict(nodes[1], reviewRequests=ask_teams("docs", "platform"))
    said = {c.key[1]: c.said for c in changes(before, team_picture(nodes), "Acme/app")}
    assert said == {45: "#45 opened by dependabot · waits on Platform to review",
                    41: "#41 Platform asked to review · waits on team/docs, Platform to review"}
    # Seen while the teams are being read, the same two readings differ in the same places:
    held = {c.key[1] for c in changes(team_picture(teams={}, held=True), team_picture(nodes, teams={}, held=True),
                                      "Acme/app")}
    assert held == {45, 41}
    assert changes(team_picture(teams={}, held=True), team_picture(teams={}, held=True), "Acme/app") == []


# ---- a program that reviews: at work from the moment it is asked --------------------------

BOT = "copilot-pull-request-reviewer"
BOT_ASKED = {"nodes": [{"requestedReviewer": {"__typename": "Bot", "login": BOT}}]}


def test_copilot_sets_to_work_the_moment_it_is_asked_and_nobody_else_is_taken_to():
    assert reviews_at_once(BOT) and reviews_at_once("Copilot-Pull-Request-Reviewer[bot]")     # as REST signs it
    for other in ("bob", "copilot", "dependabot[bot]", "team/acme/platform", HIDDEN, ""):
        assert not reviews_at_once(other)


def test_copilot_asked_and_not_yet_answered_is_reviewing_and_its_mark_turns():
    pic = picture(nodes=[node(40, "a", author={"login": "djp3"}, reviewRequests=BOT_ASKED)])
    here = pull(pic, 40)
    assert at_work(here, BOT) and not at_work(here, "bob")
    for spin in (SPIN[0], SPIN[4]):                              # wherever the wheel stands
        assert reviewers(pic, here, spin) == [([(spin, WARN)], "copilot", "reviewing")]
        assert plain(review_cell(pic, here, True, 40, spin)) == f"{spin} copilot  "
        assert plain(review_cell(pic, here, False, 40, spin)) == spin
        assert text(cells(pic, here, spin)) == [f"  you | waiting | {spin} copilot"]
    assert reviewers(pic, here) == [([(SPIN[0], WARN)], "copilot", "reviewing")]     # at rest, when not said
    assert mark(pic, here)[2] == "in review" and pic.stand(here).who == [BOT]        # as for anyone asked


def test_copilot_asked_again_is_reviewing_again_after_what_it_said_before():
    said = {"nodes": [review(BOT, "COMMENTED", "2026-11-11T10:00:00Z")]}
    pic = picture(nodes=[node(40, "a", author={"login": "djp3"}, reviewRequests=BOT_ASKED, latestReviews=said)])
    here = pull(pic, 40)
    (marks, name, words), = reviewers(pic, here, SPIN[4])
    assert marks == review_marks(here.reviews[0]) + [(SPIN[4], WARN)] and len(marks) == 2
    assert (name, words) == ("copilot", "reviewing again")
    assert plain(review_cell(pic, here, True, 40, SPIN[4])).endswith(f"{SPIN[4]} copilot  ")
    assert mark(pic, here)[2] == "re-review asked"


def test_a_person_asked_is_not_at_work_and_copilot_is_not_once_it_has_answered():
    said = {"nodes": [review(BOT, "COMMENTED", "2026-11-11T10:00:00Z")]}
    pic = picture(nodes=[node(40, "a", author={"login": "djp3"}, reviewRequests=ASK("bob")),
                         node(41, "b", author={"login": "djp3"}, latestReviews=said)])
    asked, answered = pull(pic, 40), pull(pic, 41)
    assert reviewers(pic, asked, SPIN[4]) == [([("◔", WARN)], "bob", "asked, no answer yet")]
    assert text(cells(pic, asked, SPIN[4])) == ["  you | waiting |   bob"]
    assert not at_work(answered, BOT)
    drawn = plain(review_cell(pic, answered, True, 40, SPIN[4])) + "".join(text(cells(pic, answered, SPIN[4])))
    assert "copilot" in drawn and not set(drawn) & set(SPIN)


def test_copilot_reviews_whoever_the_pull_request_waits_on():
    """It was asked, so it is at it, though the next move is the author's."""
    failing = {"nodes": [{"commit": {"statusCheckRollup": {"state": "FAILURE"}}}]}
    pic = picture(nodes=[node(40, "a", author={"login": "djp3"}, reviewRequests=BOT_ASKED, commits=failing),
                         node(41, "b", author={"login": "djp3"}, reviewRequests=BOT_ASKED, isDraft=True),
                         node(42, "c", author={"login": "mira"}, reviewRequests={"nodes": (
                             ASK("djp3")["nodes"] + BOT_ASKED["nodes"])})])
    for number in (40, 41):
        here = pull(pic, number)
        assert plain(review_cell(pic, here, True, 40, SPIN[4])) == f"{SPIN[4]} copilot  "
        assert text(cells(pic, here, SPIN[4])) == ["● you | to act | "]              # it waits on its author
    both = pull(pic, 42)                                                             # a person and Copilot
    assert plain(review_cell(pic, both, True, 40, SPIN[4])) == f"◔ you  {SPIN[4]} copilot  "
    assert text(cells(pic, both, SPIN[4])) == ["  mira | waiting | ● you", f" |  | {SPIN[4]} copilot"]


def test_a_review_that_was_asked_for_is_waited_on_while_the_checks_run():
    """Copilot commented, the author resolved it all, pushed, and asked it again while the
    new commit's checks ran. The review column had Copilot at work and nothing waited on
    it: the row said "checks running" until they ended. Whoever was asked is waited on."""
    running = {"nodes": [{"commit": {"statusCheckRollup": {"state": "PENDING"}}}]}
    said = {"nodes": [review(BOT, "COMMENTED", "2026-11-11T10:00:00Z")]}
    pic = picture(nodes=[
        node(40, "a", author={"login": "djp3"}, reviewRequests=BOT_ASKED, latestReviews=said, commits=running),
        node(41, "b", author={"login": "djp3"}, reviewRequests=ASK("bob"), commits=running),
        node(42, "c", author={"login": "djp3"}, latestReviews=said, commits=running)])
    again, person, nobody = (pull(pic, number) for number in (40, 41, 42))
    assert plain(review_cell(pic, again, True, 40, SPIN[4])) == f"◆{SPIN[4]} copilot  "
    assert text(cells(pic, again, SPIN[4])) == [f"  you | waiting | {SPIN[4]} copilot"]
    assert waits_words(pic, again) == "waits on copilot to re-review"
    assert text(cells(pic, person)) == ["  you | waiting |   bob"]                   # a person as well
    assert waits_words(pic, person) == "waits on bob to review"
    cards = {person.name: person for person in humans(pic)}                          # and each has it on
    assert [[p.number for p in cards[name].to_act] for name in ("copilot", "bob")] == [[40], [41]]   # their card
    assert again.checks == person.checks == "running"                                # the checks' own mark
    assert text(cells(pic, nobody)) == ["  you | checks running | "]                 # still says so. With nobody
    assert waits_words(pic, nobody) == "checks running"                              # asked they are all there is


def test_copilots_card_says_it_is_at_work_and_a_persons_does_not():
    pic = picture(nodes=[node(40, "a", author={"login": "djp3"}, reviewRequests=BOT_ASKED),
                         node(41, "b", author={"login": "djp3"}, reviewRequests=ASK("bob"))])
    cards = {person.name: person for person in humans(pic)}
    assert cards["copilot"].at_work and not cards["bob"].at_work and not cards["you"].at_work
    assert [p.number for p in cards["copilot"].to_act] == [40]


# ---- a pull request's history --------------------------------------------------------------

def told(pic, number):
    """A pull request's history, a line as (when, its mark and what happened, what came of it):
    the time as the hour of the day it happened, "now" for how it stands, "" for no time."""
    return [("now" if m.now else f"{m.at:%d %H:%M}" if m.at else "", f"{m.mark[0]} {m.said}", m.status)
            for m in history(pic, pull(pic, number))]


def test_a_history_is_what_happened_oldest_first_each_under_its_mark_and_then_how_it_stands():
    pic = picture(nodes=[node(
        40, "a", author={"login": "mira"}, reviewRequests=ASK("ruben"),
        latestReviews={"nodes": [review("ruben", "COMMENTED", "2026-11-12T10:05:00Z")]},
        reviews={"nodes": [review("ruben", "COMMENTED", "2026-11-12T10:05:00Z", id="R1")]},
        reviewThreads={"totalCount": 5, "nodes": [thread(False, review="R1", under="ruben")] * 3
                       + [thread(True, review="R1", under="ruben")] * 2},
        timelineItems=timeline(event("asked", "2026-11-12T10:00:00Z", "mira", "ruben"),
                               event("asked", "2026-11-14T15:00:00Z", "mira", "ruben")))])
    assert told(pic, 40) == [
        ("10 09:00", "○ mira opened it", ""),
        ("12 10:00", "◔ mira asked ruben to review", ""),                # answered since: nothing to say of it
        ("12 10:05", "◇ ruben commented", "5 comments, 3 to resolve"),
        ("14 14:00", "✓ latest commit bbbbbbb", "checks pass"),
        ("14 15:00", "◔ mira asked ruben to review again", "no answer yet"),
        ("now", "↻ re-review asked", "waits on ruben to re-review")]
    # each line's mark is the one on the pull request's row: the reviewer's trail, the checks, its own
    marks = [(m.mark, m.now) for m in history(pic, pull(pic, 40))]
    assert marks == [(("○", MUTED), False), (("◔", WARN), False), (("◇", SERIOUS), False),
                     (CHECK_MARK["pass"], False), (("◔", WARN), False), (mark(pic, pull(pic, 40))[:2], True)]
    assert plain(review_cell(pic, pull(pic, 40), True, 40)) == "◇◔ ruben  ◇3"


def test_a_history_has_a_line_for_each_step_of_each_reviewers_trail():
    rounds = [review("bob", "CHANGES_REQUESTED", "2026-11-11T10:00:00Z", id="R1"),
              review("bob", "APPROVED", "2026-11-13T10:00:00Z", id="R2"),
              review("carol", "COMMENTED", "2026-11-12T10:00:00Z", id="R3")]
    pic = picture(nodes=[node(
        40, "a", author={"login": "djp3"}, reviewDecision="APPROVED",
        latestOpinionatedReviews={"nodes": rounds[1:2]}, latestReviews={"nodes": rounds[1:]},
        reviews={"nodes": rounds},
        reviewThreads={"totalCount": 3, "nodes": [thread(True, review="R1", under="bob")] * 2
                       + [thread(True, review="R3", under="carol")]},
        commits={"nodes": [{"commit": {"committedDate": "2026-11-12T16:00:00Z",
                                       "statusCheckRollup": {"state": "FAILURE"}}}]})])
    assert told(pic, 40) == [
        ("10 09:00", "○ you opened it", ""),
        ("11 10:00", "● bob asked for changes", "2 comments, all resolved"),
        ("12 10:00", "◆ carol commented", "1 comment, resolved"),
        ("12 16:00", "✗ latest commit bbbbbbb", "checks fail"),
        ("13 10:00", "✓ bob approved", ""),
        ("now", "✓ approved", "waits on you to fix the checks")]
    assert [m.mark for m in history(pic, pull(pic, 40))][1:3] == [("●", GOOD), ("◆", GOOD)]


def test_a_history_says_whether_it_was_opened_as_a_draft_by_what_happened_first():
    def opened(**over):
        return told(picture(nodes=[node(40, "a", author={"login": "mira"}, **over)]), 40)[0]

    assert opened(isDraft=True) == ("10 09:00", "◌ mira opened it", "as a draft")      # nothing happened since
    assert opened() == ("10 09:00", "○ mira opened it", "")
    ready = timeline(event("ready", "2026-11-10T12:00:00Z", "mira"))                   # marked ready: it was one
    assert opened(timelineItems=ready)[1:] == ("◌ mira opened it", "as a draft")
    back = timeline(event("draft", "2026-11-10T12:00:00Z", "mira"))                    # made one later: it was not
    assert opened(isDraft=True, timelineItems=back)[1:] == ("○ mira opened it", "")
    pic = picture(nodes=[node(40, "a", author={"login": "mira"}, isDraft=True, timelineItems=timeline(
        event("ready", "2026-11-10T12:00:00Z", "mira"), event("draft", "2026-11-11T12:00:00Z", "djp3")))])
    assert told(pic, 40)[1:3] == [("10 12:00", "○ mira marked it ready for review", ""),
                                  ("11 12:00", "◌ you made it a draft", "")]
    assert told(pic, 40)[-1] == ("now", "◌ draft", "waits on mira to finish the draft")


def test_a_history_whose_beginning_was_not_read_says_so_and_guesses_nothing():
    cut = timeline(event("ready", "2026-11-10T12:00:00Z", "mira"), more=1)
    pic = picture(nodes=[node(40, "a", author={"login": "mira"}, timelineItems=cut)])
    assert told(pic, 40)[:3] == [("10 09:00", "○ mira opened it", ""),                 # as a draft or not: not known
                                 ("10 09:00", "… what happened first is not read", ""),
                                 ("10 12:00", "○ mira marked it ready for review", "")]


def test_someone_asked_whose_asking_was_not_read_has_a_line_with_no_time():
    """GitHub lists them as asked, so they are waited on. The line comes after the ones
    with a time: when they were asked is not known."""
    pic = picture(nodes=[node(40, "a", author={"login": "mira"}, reviewRequests={"nodes": (
        ASK("djp3", "bob")["nodes"] + BOT_ASKED["nodes"] + [{"requestedReviewer": None}])},
        timelineItems=timeline(event("asked", "2026-11-11T10:00:00Z", "mira", "bob")))])
    assert told(pic, 40)[1:] == [
        ("11 10:00", "◔ mira asked bob to review", "no answer yet"),
        ("14 14:00", "✓ latest commit bbbbbbb", "checks pass"),
        ("", "◔ you were asked to review", "no answer yet"),
        ("", "◔ copilot was asked to review", "reviewing"),              # a program is at it once asked
        ("", "◔ a hidden reviewer was asked to review", "no answer yet"),
        ("now", "◔ in review", "waits on you, bob, copilot, a hidden reviewer to review")]


def test_copilot_asked_is_reviewing_and_goes_by_one_name_asked_and_answering():
    again = timeline(event("asked", "2026-11-11T10:00:00Z", "djp3", BOT_ASKED["nodes"][0]["requestedReviewer"]),
                     event("asked", "2026-11-13T10:00:00Z", "djp3", BOT_ASKED["nodes"][0]["requestedReviewer"]))
    said = review("copilot-pull-request-reviewer[bot]", "COMMENTED", "2026-11-11T10:04:00Z", id="R1")
    pic = picture(nodes=[node(40, "a", author={"login": "djp3"}, reviewRequests=BOT_ASKED, timelineItems=again,
                              latestReviews={"nodes": [said]}, reviews={"nodes": [said]},
                              reviewThreads={"totalCount": 1, "nodes": [thread(False, review="R1", under="Copilot")]})])
    assert told(pic, 40)[1:4] == [("11 10:00", "◔ you asked copilot to review", ""),
                                  ("11 10:04", "◇ copilot commented", "1 comment to resolve"),
                                  ("13 10:00", "◔ you asked copilot to review again", "reviewing")]


def test_asked_again_is_told_by_when_they_first_reviewed_not_by_when_their_trails_step_ends():
    """A run of reviews of one kind is one mark, timed by the last of them: bob approved on
    the 11th and again on the 13th, and was asked again between."""
    def asked(*reviews, asks=("2026-11-10T10:00:00Z", "2026-11-12T10:00:00Z"), **over):
        latest = {"nodes": list(reviews[-1:])}
        made = node(40, "a", author={"login": "mira"}, latestReviews=latest, reviews={"nodes": list(reviews)},
                    latestOpinionatedReviews=latest if reviews[-1]["state"] != "COMMENTED" else {"nodes": []},
                    timelineItems=timeline(*(event("asked", when, "mira", "bob") for when in asks)), **over)
        return [row[:2] for row in told(picture(nodes=[made]), 40) if "bob" in row[1]]

    assert asked(review("bob", "APPROVED", "2026-11-11T10:00:00Z", id="R1"),
                 review("bob", "APPROVED", "2026-11-13T10:00:00Z", id="R2")) == [
        ("10 10:00", "◔ mira asked bob to review"),
        ("12 10:00", "◔ mira asked bob to review again"),              # he had approved on the 11th
        ("13 10:00", "✓ bob approved")]                                  # one mark, for both approvals
    # comments that each began a thread are one mark too
    threads = {"totalCount": 2, "nodes": [thread(True, review="R1", under="bob"),
                                          thread(False, review="R2", under="bob")]}
    assert asked(review("bob", "COMMENTED", "2026-11-11T10:00:00Z", id="R1"),
                 review("bob", "COMMENTED", "2026-11-13T10:00:00Z", id="R2"), reviewThreads=threads)[1:] == [
        ("12 10:00", "◔ mira asked bob to review again"), ("13 10:00", "◇ bob commented")]
    # a review that has no mark of its own was a review all the same: a reply in a thread, then asked
    assert asked(review("bob", "COMMENTED", "2026-11-11T10:00:00Z", id="R1"),
                 review("bob", "APPROVED", "2026-11-13T10:00:00Z", id="R2"))[1] == (
        "12 10:00", "◔ mira asked bob to review again")
    # and one asked twice before reviewing at all was not asked "again" in that sense
    assert asked(review("bob", "APPROVED", "2026-11-13T10:00:00Z", id="R2")) == [
        ("10 10:00", "◔ mira asked bob to review"), ("12 10:00", "◔ mira asked bob to review"),
        ("13 10:00", "✓ bob approved")]


def test_a_team_asked_reads_as_it_does_everywhere_and_a_time_github_did_not_give_comes_last():
    backend = {"__typename": "Team", "slug": "backend"}
    pic = picture(nodes=[node(40, "a", author={"login": "mira"}, createdAt=None, commits={"nodes": []},
                              reviewRequests={"nodes": [{"requestedReviewer": backend}]},
                              timelineItems=timeline(event("asked", "2026-11-11T10:00:00Z", "mira", backend)))])
    assert told(pic, 40) == [("11 10:00", "◔ mira asked team/backend to review", "no answer yet"),
                             ("", "○ mira opened it", ""),
                             ("now", "◔ in review", "waits on team/backend to review")]


def test_the_comments_of_a_review_are_said_with_what_has_become_of_them():
    assert [comments_said(*count) for count in ((0, 0), (1, 1), (5, 5), (5, 2), (5, 0), (1, 0))] == [
        "", "1 comment to resolve", "5 comments to resolve", "5 comments, 2 to resolve", "5 comments, all resolved",
        "1 comment, resolved"]


def instant(*when):
    return datetime(*when, tzinfo=timezone.utc)


def test_a_time_is_the_hour_today_with_its_day_before_that_and_with_its_year_long_ago():
    utc = timezone.utc
    assert clock(instant(2026, 11, 14, 10, 5), NOW, utc) == "10:05"
    assert clock(instant(2026, 11, 13, 23, 59), NOW, utc) == "Nov 13 23:59"
    assert clock(instant(2026, 11, 2, 9, 0), NOW, utc) == "Nov  2 09:00"         # as wide as any other day
    assert clock(instant(2026, 1, 20, 9, 0), NOW, utc) == "Jan 20 09:00"
    new_year = instant(2025, 12, 31, 9, 0)
    assert clock(new_year, instant(2026, 2, 10, 9, 0), utc) == "Dec 31 09:00"    # last year, and not long ago
    assert clock(new_year, NOW, utc) == "Dec 31 2025"                            # most of a year ago
    assert clock(instant(2025, 11, 30, 9, 0), NOW, utc) == "Nov 30 2025"         # the same month a year ago
    # by the zone's clock: the same moment, in a zone five hours behind, is another day's. Whatever
    # zone `now` came in says nothing: it is a moment, put on that clock like any other
    behind = timezone(timedelta(hours=-5))
    assert clock(instant(2026, 11, 14, 2, 30), NOW, behind) == "Nov 13 21:30"
    assert clock(instant(2026, 11, 14, 6, 0), NOW, behind) == "01:00"
    assert clock(instant(2026, 11, 14, 6, 0), NOW.astimezone(timezone(timedelta(hours=9))), behind) == "01:00"
    assert Moment(None, ("○", MUTED), "x").status == "" and not Moment(None, ("○", MUTED), "x").now


def test_a_time_is_told_by_the_clock_as_it_stood_then_where_the_clocks_have_changed_since():
    """In New York the clocks went back an hour at 06:00 GitHub's time on November 1, 2026:
    four hours behind it before, five after. Now is the 14th: five."""
    there = ZoneInfo("America/New_York")
    assert clock(instant(2026, 11, 1, 4, 30), NOW, there) == "Nov  1 00:30"      # not Oct 31 23:30, by today's five
    assert clock(instant(2026, 10, 31, 16, 0), NOW, there) == "Oct 31 12:00"
    assert clock(instant(2026, 11, 1, 7, 30), NOW, there) == "Nov  1 02:30"      # after they changed
    assert clock(instant(2026, 11, 14, 15, 0), NOW, there) == "10:00"            # today, there
    # and the other way, from summer back to a winter's day: five then, though four now
    assert clock(instant(2026, 3, 1, 12, 0), instant(2026, 7, 4, 16, 0), there) == "Mar  1 07:00"


def test_with_no_zone_named_a_time_is_told_by_this_macs_clock_and_by_its_rules(monkeypatch):
    """This Mac's zone, as Python hands it over with the time now, is today's distance from
    GitHub's time and no more. For the length of this test the Mac is in New York."""
    summer = instant(2026, 7, 4, 20, 0)
    monkeypatch.setenv("TZ", "America/New_York")
    time.tzset()
    try:
        assert clock(instant(2026, 11, 1, 4, 30), NOW) == "Nov  1 00:30"         # before the clocks changed,
        assert clock(instant(2026, 11, 1, 7, 30), NOW) == "Nov  1 02:30"         # after,
        assert clock(instant(2026, 11, 14, 15, 0), NOW) == "10:00"               # and today
        assert clock(instant(2026, 7, 4, 16, 0), summer) == "12:00"              # a summer's day, in summer,
        assert clock(instant(2026, 3, 1, 12, 0), summer) == "Mar  1 07:00"       # and a winter's, from it
    finally:
        monkeypatch.undo()
        time.tzset()
