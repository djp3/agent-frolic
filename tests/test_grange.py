# Copyright (C) 2026 Don Patterson
# SPDX-License-Identifier: GPL-3.0-or-later
"""The agent-grange, asked for the team's agents: a small server stands in for it."""
import base64
import errno
import hashlib
import json
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

import desktop
import grange
import linux_desktop
import signkey
from grange import Grange, GrangeError, Lead, Reading, Reported, Watch
from signing import Signer, Signing
from test_signkey import PASSPHRASE, PEM, a_folder, an_entry, checks

SOON, LATER = 1798034700000, 1798034800000     # when a statement stops standing: 14:05:00 and 14:06:40 UTC
def agent(owner, name, state):
    return {"github_account": owner, "agent_name": name, "state": state}


def entry(public, its_id="djp3-farm", group="default"):
    """A key entry as the grange gives it: what its group's super user signed, and the signature."""
    return {"signed": {"format_version": 1, "group": group, "lead_agent": its_id, "key_serial": 1,
                       "public_key": public}, "sig": "c2lnbmVk"}


def lead(its_id, *agents, expires_at=SOON, public=None, **more):
    """A lead agent on the board. Its public key is its own, the same wherever it speaks,
    unless `public` says otherwise."""
    return {"lead_agent": its_id, "key_serial": 1, "statement_serial": 12, "expires_at": expires_at,
            "key": entry(public or f"ml-dsa-44:{its_id}", its_id), "agents": list(agents), **more}


def known(its_id, public=None):
    """What that lead agent's key is known by (Lead.key)."""
    return hashlib.sha256((public or f"ml-dsa-44:{its_id}").encode()).hexdigest()


def picture(*groups, cursor=1, **more):
    """An answer of agent-grange 1.2.0: `groups` are (name, lead agent, …)."""
    return {"cursor": cursor, "grange": "djp3", "incarnation": 1763323200123,
            "groups": [{"name": name, "lead_agents": list(leads)} for name, *leads in groups], **more}


def one_agent(owner="djp3", name="acme-web-pr-98", state="busy"):
    """An answer with that one agent in it, stated by djp3-farm."""
    return picture(("default", lead("djp3-farm", agent(owner, name, state))))


PICTURE = picture(("default",
                   lead("djp3-farm", agent("djp3", "acme-web-pr-98 fix tests", "busy")),
                   lead("mira-farm", agent("mira", "proj-12-pr-7 docs", "idle"),
                        agent("mira", "proj-12-pr-9 review", "waiting"))), cursor=9124)
BEFORE = {                        # as agent-grange answered before release 1.2.0
    "cursor": 9124, "grange": "djp3", "incarnation": 1763323200123,
    "granges": [
        {"grange": "djp3", "seen_age_s": 0.0, "farm_age_s": 7.2, "farm_stale": False,
         "agents": [{"owner": "djp3", "name": "acme-web-pr-98 fix tests", "state": "busy"}]},
    ],
}


class StandIn:
    """A server on this machine that answers as a test says: `answer(path)` gives
    (status, headers, body). It keeps the paths it was asked for, and the headers they came with."""

    def __init__(self, answer):
        self.asked: list[str] = []
        self.came_with: list = []
        self.hold = threading.Event()             # an answer that waits on this is a held question
        stand_in = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                stand_in.came_with.append(self.headers)
                stand_in.asked.append(self.path)
                status, headers, body = answer(self.path)
                raw = body if isinstance(body, bytes) else json.dumps(body).encode()
                try:
                    self.send_response(status)
                    for name, value in headers.items():
                        self.send_header(name, value)
                    self.send_header("Content-Length", str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)
                except OSError:
                    pass                           # the question was given up: nobody is listening

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True).start()

    def close(self):
        self.hold.set()
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def serve():
    made = []

    def start(answer):
        made.append(StandIn(answer))
        return made[-1]
    yield start
    for one in made:
        one.close()


def answering(body, status=200, **headers):
    return lambda path: (status, headers, body)


def failure(read) -> GrangeError:
    with pytest.raises(GrangeError) as caught:
        read()
    return caught.value


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# ---- the answer ------------------------------------------------------------------------

def test_the_whole_picture_is_read_each_lead_agent_with_its_agents(serve):
    got = Grange(serve(answering(PICTURE)).port).read()
    assert (got.cursor, got.grange, got.groups) == (9124, "djp3", ("default",))
    assert got.leads == (
        Lead("default", "djp3-farm", SOON, (Reported("djp3", "acme-web-pr-98 fix tests", "busy", "djp3-farm"),),
             known("djp3-farm")),
        Lead("default", "mira-farm", SOON, (Reported("mira", "proj-12-pr-7 docs", "idle", "mira-farm"),
                                            Reported("mira", "proj-12-pr-9 review", "waiting", "mira-farm")),
             known("mira-farm")))
    assert [(a.owner, a.state) for a in got.reported()] == [("djp3", "busy"), ("mira", "idle"), ("mira", "waiting")]


def test_each_agent_keeps_the_lead_agent_that_states_it(serve):
    """The grange checks no account: who says an agent is someone's is all that stands behind it."""
    got = Grange(serve(answering(PICTURE)).port).read()
    assert [a.lead for a in got.reported()] == ["djp3-farm", "mira-farm", "mira-farm"]
    said = picture(("default", lead("mira-farm", agent("djp3", "acme-web-pr-98", "busy"))))
    assert grange.parse(said).reported() == [Reported("djp3", "acme-web-pr-98", "busy", "mira-farm")]


def test_a_group_with_nobody_in_it_is_a_group_all_the_same():
    got = grange.parse(picture(("default",), ("staging",)))
    assert (got.groups, got.leads, got.reported()) == (("default", "staging"), (), [])


def test_a_picture_of_no_groups_is_a_picture():
    assert grange.parse({"cursor": 1, "groups": []}) == Reading(1, "", (), ())


# ---- a lead agent in several groups ------------------------------------------------------

def test_a_lead_agent_that_speaks_in_two_groups_is_read_once():
    mine = lead("djp3-farm", agent("djp3", "acme-web-pr-98", "busy"), agent("djp3", "acme-web-pr-99", "idle"))
    got = grange.parse(picture(("default", mine), ("staging", mine)))
    assert [(one.group, one.lead) for one in got.leads] == [("default", "djp3-farm"), ("staging", "djp3-farm")]
    assert [one.group for one in got.speaking()] == ["default"]
    assert [a.name for a in got.reported()] == ["acme-web-pr-98", "acme-web-pr-99"]


def test_of_a_lead_agents_statements_the_one_that_stands_longest_is_read():
    """It is the one signed last: a change that has reached one group shows, whichever group that is."""
    was, now = agent("djp3", "acme-web-pr-98", "busy"), agent("djp3", "acme-web-pr-98", "idle")
    newer_second = grange.parse(picture(("default", lead("djp3-farm", was)),
                                        ("staging", lead("djp3-farm", now, expires_at=LATER))))
    newer_first = grange.parse(picture(("default", lead("djp3-farm", now, expires_at=LATER)),
                                       ("staging", lead("djp3-farm", was))))
    assert [a.state for a in newer_second.reported()] == [a.state for a in newer_first.reported()] == ["idle"]
    alike = grange.parse(picture(("default", lead("djp3-farm", was)), ("staging", lead("djp3-farm", now))))
    assert [a.state for a in alike.reported()] == ["busy"]             # neither is later: the first listed


def test_a_lead_agent_read_once_keeps_its_place_among_the_others():
    mine, theirs = agent("djp3", "acme-web-pr-98", "busy"), agent("mira", "acme-web-pr-7", "busy")
    got = grange.parse(picture(("default", lead("djp3-farm", mine), lead("mira-farm", theirs)),
                               ("staging", lead("djp3-farm", mine, expires_at=LATER), lead("zed-farm"))))
    assert [(one.lead, one.group) for one in got.speaking()] == [
        ("djp3-farm", "staging"), ("mira-farm", "default"), ("zed-farm", "staging")]
    assert [a.owner for a in got.reported()] == ["djp3", "mira"]


def test_two_lead_agents_are_two_whatever_they_state():
    """Two that state the same session are not known to mean the same one."""
    one = agent("djp3", "acme-web-pr-98", "busy")
    got = grange.parse(picture(("default", lead("djp3-farm", one), lead("djp3-desk", one))))
    assert [a.lead for a in got.reported()] == ["djp3-farm", "djp3-desk"]


def test_a_lead_agent_of_another_group_with_the_same_id_and_another_key_takes_nothing_off_the_board():
    """A group's ids are its super user's to give, and that person is trusted for that group
    alone. Read as one by the id, a key of theirs under another group's id would have its
    list shown in place of the true one, for as long as they chose to let it stand."""
    true = lead("mira-farm", agent("mira", "acme-web-pr-7", "busy"))
    false = lead("mira-farm", agent("djp3", "acme-web-pr-98 not mine", "idle"), public="ml-dsa-44:another",
                 expires_at=SOON + 72 * 3600 * 1000)
    for groups in ((("default", true), ("staging", false)), (("default", false), ("staging", true))):
        got = grange.parse(picture(*groups))
        assert len(got.speaking()) == 2
        assert sorted(a.name for a in got.reported()) == ["acme-web-pr-7", "acme-web-pr-98 not mine"]
        assert [got.where(one) for one in got.speaking()] == [("default",), ("staging",)]


def test_one_key_under_two_ids_is_two_lead_agents():
    """One key lent to two programs, or one program named twice: the answer does not say which."""
    mine = agent("djp3", "acme-web-pr-98", "busy")
    got = grange.parse(picture(("default", lead("djp3-farm", mine, public="ml-dsa-44:one")),
                               ("staging", lead("djp3-laptop", mine, public="ml-dsa-44:one"))))
    assert [a.lead for a in got.reported()] == ["djp3-farm", "djp3-laptop"]


def test_the_groups_a_lead_agent_speaks_in_are_those_that_list_its_id_with_its_key():
    mine = agent("djp3", "acme-web-pr-98", "busy")
    got = grange.parse(picture(("default", lead("djp3-farm", mine)),
                               ("other", lead("djp3-farm", mine, public="ml-dsa-44:another")),
                               ("staging", lead("djp3-farm", mine, expires_at=LATER))))
    one, other = got.speaking()
    assert (one.group, got.where(one)) == ("staging", ("default", "staging"))
    assert (other.group, got.where(other)) == ("other", ("other",))


@pytest.mark.parametrize("key", [None, "a key", [], {}, {"signed": None}, {"signed": {}}, {"signed": "a key"},
                                 {"signed": {"public_key": 7}}, {"signed": {"public_key": ""}},
                                 {"public_key": "ml-dsa-44:djp3-farm"}])
def test_a_lead_agent_with_no_key_to_know_it_by_is_nobody_but_itself(key):
    """Two such entries with one id are two: nothing says they are one."""
    mine = agent("djp3", "acme-web-pr-98", "busy")
    got = grange.parse(picture(("default", lead("djp3-farm", mine, key=key)),
                               ("staging", lead("djp3-farm", mine, key=key))))
    assert [one.key for one in got.leads] == ["", ""] and len(got.reported()) == 2
    assert [got.where(one) for one in got.speaking()] == [("default",), ("staging",)]


@pytest.mark.parametrize("expires_at", [None, "soon", True, -5, 0, 1.5, [SOON], 10 ** 400])
def test_a_time_that_is_not_one_loses_to_any_that_is_and_voids_nothing(expires_at):
    was, now = agent("djp3", "acme-web-pr-98", "busy"), agent("djp3", "acme-web-pr-98", "idle")
    odd = lead("djp3-farm", was, expires_at=expires_at)
    alone = grange.parse(picture(("default", odd)))
    assert alone.reported() == [Reported("djp3", "acme-web-pr-98", "busy", "djp3-farm")]
    got = grange.parse(picture(("default", odd), ("staging", lead("djp3-farm", now, expires_at=1))))
    assert [a.state for a in got.reported()] == ["idle"]


# ---- the question ------------------------------------------------------------------------

def test_the_first_question_has_no_cursor_and_the_next_carries_the_last(serve):
    stand_in = serve(answering(PICTURE))
    there = Grange(stand_in.port)
    first = there.read()
    there.read(after=first.cursor)
    there.read(after=first.cursor, wait=2.5)
    assert stand_in.asked == ["/v1/agents", "/v1/agents?after=9124&wait=30", "/v1/agents?after=9124&wait=2.5"]


def meeting(monkeypatch, wrong) -> list:
    """No connection is made: each try meets `wrong`. What was tried, as (address, port, seconds)."""
    tried = []

    class Meets:
        sock = None

        def __init__(self, host, port, timeout):
            tried.append((host, port, timeout))

        def connect(self):
            raise wrong

        def close(self):
            pass

    monkeypatch.setattr(grange.http.client, "HTTPConnection", Meets)
    return tried


def test_the_grange_on_this_machine_is_asked_unless_another_is_named(monkeypatch):
    tried = meeting(monkeypatch, ConnectionRefusedError())
    assert failure(Grange().read).kind == "down" and failure(Grange(7790).read).kind == "down"
    assert failure(Grange(17981, "192.168.1.20").read).kind == "down"
    assert failure(Grange(7788, "fd7a::5").read).kind == "down"
    assert [(host, port) for host, port, _ in tried] == [
        ("127.0.0.1", 7788), ("127.0.0.1", 7790), ("192.168.1.20", 17981), ("fd7a::5", 7788)]
    assert {seconds for _, _, seconds in tried} == {grange.REACH}         # not the half minute a question is held


# ---- signed ------------------------------------------------------------------------------

NOW = 1798362000.25                                   # when these calls are signed, by this computer's clock


def a_signer(tmp_path, *entries) -> Signer:
    signer = Signer(str(a_folder(tmp_path, *(entries or (an_entry(),)))), wall=lambda: NOW)
    assert signer.open(PASSPHRASE).state == "ready"
    return signer


def test_each_question_is_signed_over_the_very_words_it_is_asked_in(serve, tmp_path):
    """As a grange checks one (its requirements, R5.45): the text is put together from what
    came, and the signature is over that."""
    stand_in = serve(answering(PICTURE))
    there = Grange(stand_in.port, signer=a_signer(tmp_path, an_entry(group="staging", serial=4)))
    there.read()
    there.read(after=9124, wait=2.5)
    assert stand_in.asked == ["/v1/agents", "/v1/agents?after=9124&wait=2.5"]
    for path, came in zip(stand_in.asked, stand_in.came_with):
        text = "".join(f"{line}\n" for line in (
            "agent-grange call v1", came["Grange-Group"], came["Grange-Signer-Kind"], came["Grange-Signer-Id"],
            came["Grange-Key-Serial"], came["Grange-Signed-At"], "GET", path, hashlib.sha256(b"").hexdigest()))
        assert text.splitlines()[1:6] == ["staging", "read_only_agent", "mira-reader", "4", "1798362000250"]
        assert checks(signkey.read(PEM, PASSPHRASE).public, base64.b64decode(came["Grange-Signature"]), text.encode())
    first, second = (came["Grange-Signature"] for came in stand_in.came_with)
    assert first != second


def test_with_no_key_a_question_goes_unsigned_as_a_grange_before_1_3_0_takes_it(serve, tmp_path):
    stand_in = serve(answering(PICTURE))
    assert Grange(stand_in.port).read().cursor == 9124
    Grange(stand_in.port, signer=Signer(str(a_folder(tmp_path, an_entry())))).read()       # not opened yet
    assert not [name for came in stand_in.came_with for name in came if name.lower().startswith("grange-")]


READY = Signing("ready", key_file="k.pem", agent="mira-frolic", group="staging", key_serial=4)
REFUSALS = {      # the code, what comes beside it and what the calls are signed with: why, what puts it right
    "no key": ("call_not_signed", {}, Signing("none"), "no key is named here", "press g to name the key file"),
    "a locked key": ("call_not_signed", {}, Signing("locked"), "the key here is not open", "press g to type its passphrase"),
    "an unfit key": ("call_not_signed", {}, Signing("problem"), "the key here cannot be used", "press g to name another"),
    "another group": ("group_not_carried", {}, READY, "does not carry the group staging", "a grange of that group"),
    "no super user": ("group_without_superuser_key", {}, READY, "no super user key for the group staging",
                      "GRANGE_GROUPS"),
    "not known yet": ("no_key_entry", {}, READY, "knows no key for mira-frolic in the group staging", "super user"),
    "removed": ("key_removed", {"key_serial_remembered": 5}, READY, "the key of mira-frolic was removed", "a new key"),
    "replaced": ("key_serial_mismatch", {"key_serial_remembered": 5}, READY, "a newer key was made for mira-frolic",
                 "the newer key's file"),
    "ahead of it": ("key_serial_mismatch", {"key_serial_remembered": 3}, READY, "has yet to hear of this key",
                    "in moments"),
    "another key": ("signature_invalid", {}, READY, "not by the key it knows for mira-frolic", "the entry file"),
    "a slow clock": ("signed_too_long_ago", {"signed_at": 1798362000000, "grange_clock": 1798362090000}, READY,
                     "this Mac's clock is 90 seconds behind the grange's", "set the clock"),
    "a fast clock": ("signed_too_far_ahead", {"signed_at": 1798362600000, "grange_clock": 1798362000000}, READY,
                     "this Mac's clock is 10 minutes ahead of the grange's", "set the clock"),
    "a clock with no times": ("signed_too_long_ago", {"signed_at": "now"}, READY, "over a minute behind", "set the clock"),
}


@pytest.mark.parametrize("which", REFUSALS)
def test_a_call_that_is_turned_away_says_why_and_what_puts_it_right(serve, which):
    reason, beside, key, why, fix = REFUSALS[which]
    stand_in = serve(answering({"error": "the grange's own words", "refusal_reason": reason, **beside}, 401))

    class Signs(Signer):
        status = key

    wrong = failure(Grange(stand_in.port, signer=Signs()).read)
    assert wrong.kind == "refused" and why in wrong.why and fix in wrong.fix
    assert wrong.said == f"The agent-grange on this Mac turns this app away: {wrong.why}. What puts it right: {wrong.fix}."
    assert wrong.retry == (grange.RETRY if reason in grange.PASSING else grange.RETRY_DOWN)


@pytest.mark.parametrize("status", [401, 403])
def test_a_refusal_that_is_not_known_here_is_said_in_the_granges_words(serve, status):
    """Its reasons may grow: an app that does not know one shows its words (R5.42). They are
    from outside."""
    said = {"error": "the bar\x1b[31mn is\nfull " + "x" * 999, "refusal_reason": "barn_full"}
    wrong = failure(Grange(serve(answering(said, status)).port, "localhost").read)
    assert wrong.kind == "refused" and wrong.why.startswith("the bar") and "is full xxx" in wrong.why and wrong.fix == ""
    assert "\x1b" not in wrong.said and "\n" not in wrong.said and len(wrong.why) <= grange.FIELD
    bare = failure(Grange(serve(answering({"refusal_reason": "barn_full"}, status)).port).read)
    assert (bare.kind, bare.why) == ("refused", "it says barn_full")


def test_a_reason_that_speaks_of_a_key_is_the_granges_to_word_when_nothing_was_signed(serve):
    """Or it would name an agent, and a group, that there are none of."""
    said = {"error": "no entry for this key", "refusal_reason": "no_key_entry"}
    wrong = failure(Grange(serve(answering(said, 401)).port).read)
    assert (wrong.why, wrong.fix) == ("no entry for this key", "")


@pytest.mark.parametrize("reason, why", [
    ("barn_full\n2026-12-27 20:00:00 INFO a line of its own", "it says barn_full 2026-12-27 20:00:00 INFO a line of its own"),
    ("x\r\n\t" * 999, "it says " + ("x " * 999)[:grange.FIELD]), (" \n ", "it says nothing of why"), ("", "it says nothing of why")])
def test_a_code_that_is_not_known_is_said_on_one_line(serve, reason, why):
    """It is written to the log file and drawn on one row, and it is from outside."""
    bare = failure(Grange(serve(answering({"refusal_reason": reason}, 401)).port).read)
    assert (bare.kind, bare.why) == ("refused", why) and why in bare.said and "\n" not in bare.said


@pytest.mark.parametrize("status", [401, 403])
@pytest.mark.parametrize("body", [b"<html>401</html>", {"error": "no"}, {"refusal_reason": 7}, ["refusal_reason"]])
def test_a_401_that_is_not_a_granges_is_trouble_as_any_refusal_is(serve, status, body):
    wrong = failure(Grange(serve(answering(body, status)).port).read)
    assert (wrong.kind, wrong.said) == ("trouble", f"The agent-grange on this Mac refused the question (HTTP {status}).")


# ---- a grange on another computer ----------------------------------------------------------

@pytest.mark.parametrize("wrong, why", [
    (ConnectionRefusedError(), "nothing listens there, or its port is not open to other computers"),
    (socket.gaierror(8, "nodename nor servname provided"), "no computer is known by that name"),
    (TimeoutError(), "nothing answered in 5 seconds"),
    (OSError(errno.EHOSTUNREACH, "No route to host"), "this Mac has no way there. macOS may be keeping agent-frolic off "
     "your network: System Settings ▸ Privacy & Security ▸ Local Network"),
    (PermissionError(errno.EPERM, "Operation not permitted"), "PermissionError")])
def test_a_grange_elsewhere_that_cannot_be_reached_is_named_with_why(monkeypatch, wrong, why):
    meeting(monkeypatch, wrong)
    said = failure(Grange(17981, "192.168.1.20").read)
    assert (said.kind, said.retry, said.why) == ("down", grange.RETRY_DOWN, why)
    assert said.said == f"The agent-grange at 192.168.1.20:17981 cannot be reached: {why}."


def test_the_macs_own_permission_is_not_spoken_of_on_linux(monkeypatch):
    monkeypatch.setattr(desktop, "current", linux_desktop.LinuxDesktop)
    meeting(monkeypatch, OSError(errno.EHOSTUNREACH, "No route to host"))
    assert failure(Grange(7788, "192.168.1.20").read).why == "this computer has no way there"


def test_what_a_grange_elsewhere_says_is_told_with_its_address(serve, monkeypatch):
    """By a name that is no name of this computer's, though the stand-in behind it is here."""
    real = socket.getaddrinfo
    monkeypatch.setattr(socket, "getaddrinfo",
                        lambda host, *a, **k: real("127.0.0.1" if host == "barn.example" else host, *a, **k))
    body = {"error": "image out of date", "fix": "make update"}
    for answer, says in ((answering(body, 503), "is out of date and answers nothing until it is updated"),
                         (answering(BEFORE), "is out of date: it answers as releases before 1.2.0 did"),
                         (answering([1]), "answered with something that is not its picture"),
                         (answering(b"[" * 200_000), "answered with something that cannot be read"),
                         (answering({}, 404), "refused the question (HTTP 404)"),
                         (answering({"error": "no", "refusal_reason": "x"}, 401), "turns this app away: no")):
        port = serve(answer).port
        assert failure(Grange(port, "barn.example").read).said.startswith(f"The agent-grange at barn.example:{port} {says}")


def test_a_question_is_held_past_the_time_its_grange_is_given_to_take_the_call(serve, monkeypatch):
    monkeypatch.setattr(grange, "REACH", 0.2)
    stand_in = serve(lambda path: (stand_in.hold.wait(0.6), (200, {}, PICTURE))[1])
    assert Grange(stand_in.port).read(after=1, wait=5).cursor == 9124


# ---- what is in it is from outside -------------------------------------------------------

def test_a_state_never_seen_before_is_kept_as_it_came(serve):
    got = Grange(serve(answering(one_agent(name="proj-1-pr-2", state="pondering"))).port).read()
    assert got.reported() == [Reported("djp3", "proj-1-pr-2", "pondering", "djp3-farm")]


def test_two_agents_alike_are_two_agents(serve):
    one = agent("djp3", "proj-1-pr-2", "busy")
    body = picture(("default", lead("djp3-farm", one, one)))
    assert len(Grange(serve(answering(body)).port).read().reported()) == 2


def test_what_is_not_shaped_as_it_should_be_is_left_out():
    got = grange.parse({"cursor": 3, "grange": 7, "incarnation": "soon", "groups": [
        "a group", {"lead_agents": []}, {"name": 12, "lead_agents": []}, {"name": "", "lead_agents": []},
        {"name": "default", "lead_agents": [
            "a lead agent", {"agents": []}, {"lead_agent": 12, "agents": []}, {"lead_agent": " ", "agents": []},
            {"lead_agent": "djp3-farm", "key_serial": "one", "statement_serial": None, "expires_at": SOON, "agents": [
                "an agent", {"github_account": "djp3", "agent_name": "proj-1-pr-2"},
                {"github_account": "", "agent_name": "n", "state": "busy"},
                {"github_account": "djp3", "agent_name": 98, "state": "busy"},
                {"github_account": "djp3", "agent_name": "proj-1-pr-2", "state": None},
                {"owner": "djp3", "name": "proj-1-pr-2", "state": "busy"},       # as it was named before 1.2.0
                {"github_account": "djp3", "agent_name": "proj-1-pr-2", "state": "busy", "path": "/Users/djp3/secret"}]},
            {"lead_agent": "mira-farm", "expires_at": SOON, "agents": "none"}]},
        {"name": "staging", "lead_agents": "nobody"}]})
    assert (got.cursor, got.grange, got.groups) == (3, "", ("default", "staging"))
    assert got.leads == (Lead("default", "djp3-farm", SOON, (Reported("djp3", "proj-1-pr-2", "busy", "djp3-farm"),)),
                         Lead("default", "mira-farm", SOON, ()))


@pytest.mark.parametrize("body", [[], "a picture", None, {}, {"cursor": "9"}, {"cursor": True}, {"cursor": 1.5},
                                  {"cursor": 1}, {"cursor": 1, "groups": {"default": []}},
                                  {"cursor": 1, "groups": "default"}, {"cursor": 1, "granges": "djp3"}])
def test_an_answer_that_is_not_a_picture_is_trouble(body):
    with pytest.raises(GrangeError) as caught:
        grange.parse(body)
    assert caught.value.kind == "trouble"
    assert caught.value.said == "The agent-grange on this Mac answered with something that is not its picture."


def test_control_characters_are_taken_out_of_what_was_typed_elsewhere():
    got = grange.parse(picture(("de\x07fault", lead("mi\x07ra-farm", agent(
        "mi\u202era", "proj-1-pr-2 \x1b]52;c;aGk=\x07", "bu\x00sy"))), grange="dj\x1bp3"))
    assert (got.grange, got.groups, got.leads[0].lead) == ("djp3", ("default",), "mira-farm")
    assert got.reported() == [Reported("mira", "proj-1-pr-2 ]52;c;aGk=", "busy", "mira-farm")]


def test_a_newline_or_a_tab_in_a_field_becomes_a_space_so_each_stays_on_its_line():
    """Every one of these is drawn on one line of the board or the setup."""
    got = grange.parse(picture(("de\tfault\n", lead("mi\r\nra", agent(
        " mira\n", "acme-web-pr-98 fix\ntests\t\tnow \u2028 then", "bu\nsy"))), grange="dj\tp3\n"))
    assert (got.grange, got.groups, got.leads[0].lead) == ("dj p3", ("de fault",), "mi ra")
    assert got.reported() == [Reported("mira", "acme-web-pr-98 fix tests now then", "bu sy", "mi ra")]
    shown = [got.grange, *got.groups, *(part for a in got.reported() for part in (a.owner, a.name, a.state, a.lead))]
    assert not any(c in text for text in shown for c in "\n\r\t")
    wrong = grange.out_of_date({"summary": "image is\n3 behind", "fix": "make update\t(then make up)"})
    assert (wrong.why, wrong.fix) == ("image is 3 behind", "make update (then make up)") and "\n" not in wrong.said


def test_an_owner_of_nothing_but_white_space_is_no_owner():
    assert grange.parse(one_agent(owner=" \n\t")).reported() == []


@pytest.mark.parametrize("owner", ["team/o/platform", "a hidden reviewer", "o/app", "-djp3", "djp3-", "dj--p3",
                                   "d" * 40, "djp3!", "dj p3", "@djp3", "", "_djp3", "djp3_", "dj__p3", "dj-_p3"])
def test_an_owner_that_is_not_shaped_as_a_github_login_is_no_owner(owner):
    """The picture uses an owner as a login: whose card the agent is on, whether a move is
    theirs. Taken as it came, "team/o/platform" would put an agent on that team's card."""
    got = grange.parse(picture(("default", lead("djp3-farm", agent(owner, "acme-web-pr-98", "busy"),
                                                agent("djp3", "acme-web-pr-98", "busy")))))
    assert got.reported() == [Reported("djp3", "acme-web-pr-98", "busy", "djp3-farm")]


@pytest.mark.parametrize("owner", ["djp3", "DJP3", "d", "mira-k", "a1-b2-c3", "d" * 39,
                                   "mira_acme", "mira-k_acme", "m_a"])             # as an enterprise names its people
def test_a_github_login_is_an_owner(owner):
    assert [a.owner for a in grange.parse(one_agent(owner=owner)).reported()] == [owner]


def test_a_field_is_held_to_the_granges_own_limit():
    got = grange.parse(picture(("g" * 999, lead("l" * 999, agent("djp3", "n" * 999, "s" * 999)))))
    one = got.reported()[0]
    held = [got.groups[0], got.leads[0].lead, one.name, one.state, one.lead]
    assert [len(text) for text in held] == [grange.FIELD] * 5


# ---- what can be wrong -----------------------------------------------------------------

def test_nothing_listening_means_no_grange_is_running():
    port = free_port()
    wrong = failure(Grange(port).read)
    assert (wrong.kind, wrong.retry) == ("down", grange.RETRY_DOWN)
    assert wrong.said == f"No agent-grange is running on this Mac (port {port})."


def test_a_grange_out_of_date_says_why_and_how_to_fix_it(serve):
    body = {"error": "stale", "summary": "the release moved on", "details": "…", "built_commit": "4fc66bd",
            "tag": "release", "tag_commit": "0a1b2c3", "fix": "make update\n  (in the grange's checkout)",
            "checked": "2026-11-19T18:00:00Z"}
    wrong = failure(Grange(serve(answering(body, 503, **{"Retry-After": "45", "Connection": "close"})).port).read)
    assert (wrong.kind, wrong.retry) == ("stale", 45.0)
    assert (wrong.why, wrong.fix) == ("the release moved on", "make update (in the grange's checkout)")
    assert wrong.said == ("The agent-grange on this Mac is out of date and answers nothing until it is updated: "
                          "the release moved on. To update it, in its folder: make update (in the grange's checkout)")


@pytest.mark.parametrize("header, waits", [({}, grange.RETRY_DOWN), ({"Retry-After": "soon"}, grange.RETRY_DOWN),
                                           ({"Retry-After": "86400"}, grange.RETRY_MOST),
                                           ({"Retry-After": "0"}, 1.0), ({"Retry-After": "-5"}, grange.RETRY_DOWN)])
def test_how_long_an_out_of_date_grange_is_left_alone(serve, header, waits):
    body = {"error": "image out of date", "tag": "agent-grange-latest"}
    wrong = failure(Grange(serve(answering(body, 503, **header)).port).read)
    assert (wrong.kind, wrong.retry, wrong.why, wrong.fix) == ("stale", waits, "", "")
    assert wrong.said == "The agent-grange on this Mac is out of date and answers nothing until it is updated."


@pytest.mark.parametrize("body", [b"<html>503 Service Unavailable</html>", b"", {"error": "upstream is restarting"},
                                  {"message": "try later"}, ["error", "fix"], "out of date"])
def test_a_503_that_does_not_say_the_grange_is_out_of_date_is_passing_trouble(serve, body):
    """A container that is restarting, a proxy, something that is no grange: told to update,
    the user would update a grange that is not out of date, and it would be asked again
    only once a minute."""
    wrong = failure(Grange(serve(answering(body, 503, **{"Retry-After": "60"})).port).read)
    assert (wrong.kind, wrong.retry) == ("trouble", grange.RETRY)
    assert wrong.said == "The agent-grange on this Mac refused the question (HTTP 503)." and wrong.fix == ""


def test_what_an_out_of_date_grange_says_is_cleaned_and_held_short():
    wrong = grange.out_of_date({"summary": "mo\x1bved", "fix": "make\x07 update " + "x" * 999})
    assert (wrong.why, wrong.fix[:12], len(wrong.fix)) == ("moved", "make update ", grange.FIELD)
    assert "\x1b" not in wrong.said and "\x07" not in wrong.said and len(wrong.said) < 2 * grange.FIELD + 150
    assert grange.out_of_date(["not", "a", "body"]).said == grange.out_of_date(None).said
    assert grange.out_of_date({"summary": 7, "fix": None}).said == grange.out_of_date(None).said


@pytest.mark.parametrize("status", [400, 404, 500])
def test_any_other_refusal_is_trouble(serve, status):
    wrong = failure(Grange(serve(answering({"error": "no"}, status)).port).read)
    assert (wrong.kind, wrong.said) == ("trouble", f"The agent-grange on this Mac refused the question (HTTP {status}).")


def test_an_answer_nested_too_deep_to_read_is_trouble_and_not_a_failure_of_the_apps_own(serve):
    deep = b'{"cursor": 1, "groups": ' + b"[" * 200_000 + b"]" * 200_000 + b"}"
    wrong = failure(Grange(serve(answering(deep)).port).read)
    assert wrong.kind == "trouble"
    assert wrong.said == "The agent-grange on this Mac answered with something that cannot be read (RecursionError)."


def test_what_the_app_does_not_show_is_not_read_so_nothing_in_it_can_void_the_answer(serve):
    """The numbers of a lead agent's key and its statement, the rest of its key entry, and the
    grange's restart count: whatever they hold."""
    odd = {"signed": {"format_version": [1], "group": 7, "lead_agent": None, "key_serial": 10 ** 400,
                      "public_key": "ml-dsa-44:djp3-farm"}, "sig": {"not": "a signature"}}
    said = lead("djp3-farm", agent("djp3", "acme-web-pr-98", "busy"), key=odd,
                key_serial=10 ** 400, statement_serial={"not": "a number"})
    got = Grange(serve(answering(picture(("default", said), incarnation=[10 ** 400]))).port).read()
    assert got == Reading(1, "djp3", ("default",), (
        Lead("default", "djp3-farm", SOON, (Reported("djp3", "acme-web-pr-98", "busy", "djp3-farm"),),
             known("djp3-farm")),))
    kept = {name for cls in (Reported, Lead, Reading) for name in cls.__dataclass_fields__}
    assert not {"key_serial", "statement_serial", "sig", "incarnation"} & kept


def test_a_key_as_long_as_they_are_is_no_trouble(serve):
    """Each lead agent's key entry is some thousands of characters, and the answer has one for each."""
    def long(i):
        return dict(entry(f"ml-dsa-44:{i:04d}" + "A" * 1750, f"lead-{i}"), sig="B" * 3228)

    body = picture(("default", *(lead(f"lead-{i}", agent("djp3", f"acme-web-pr-{i}", "busy"), key=long(i))
                                 for i in range(100))))
    assert len(json.dumps(body)) > 500_000
    got = Grange(serve(answering(body)).port).read()
    assert len(got.reported()) == 100 and len({one.key for one in got.leads}) == 100
    assert all(len(one.key) == 64 for one in got.leads)             # known by a digest: the key is not kept


# ---- a grange from before release 1.2.0 --------------------------------------------------

def test_an_answer_in_the_form_from_before_1_2_0_says_the_grange_is_out_of_date(serve):
    """It listed granges, each with what its agent-farm reported. Nothing of it is read."""
    wrong = failure(Grange(serve(answering(BEFORE)).port).read)
    assert (wrong.kind, wrong.retry) == ("stale", grange.RETRY_DOWN)
    assert (wrong.why, wrong.fix) == ("it answers as releases before 1.2.0 did", "make update")
    assert wrong.said == ("The agent-grange on this Mac is out of date: it answers as releases before 1.2.0 did, "
                          "and this agent-frolic reads 1.2.0 and later. To update it, in its folder: make update")


def test_an_answer_with_both_forms_in_it_is_read_by_its_groups():
    got = grange.parse(dict(BEFORE, groups=PICTURE["groups"]))
    assert [a.lead for a in got.reported()] == ["djp3-farm", "mira-farm", "mira-farm"]


def test_an_answer_that_is_not_json_is_trouble(serve):
    assert failure(Grange(serve(answering(b"<html>hello</html>")).port).read).kind == "trouble"


def test_an_answer_too_large_to_be_a_picture_is_not_read_to_its_end(serve, monkeypatch):
    monkeypatch.setattr(grange, "MOST_BYTES", 200)
    wrong = failure(Grange(serve(answering({"cursor": 1, "grange": "g" * 500})).port).read)
    assert wrong.kind == "trouble"
    assert wrong.said == "The agent-grange on this Mac answered with more than a picture holds."


def test_a_grange_that_never_answers_is_given_up_on(serve, monkeypatch):
    monkeypatch.setattr(grange, "SLACK", 0.2)
    stand_in = serve(lambda path: (stand_in.hold.wait(5), (200, {}, PICTURE))[1])
    began = time.monotonic()
    wrong = failure(lambda: Grange(stand_in.port).read(after=9124, wait=0.1))
    assert wrong.kind == "trouble" and "TimeoutError" in wrong.said and time.monotonic() - began < 3


# ---- giving a held question up ---------------------------------------------------------

def test_a_held_question_is_given_up_at_once_when_the_app_leaves(serve):
    stand_in = serve(lambda path: (stand_in.hold.wait(20), (200, {}, PICTURE))[1])
    there = Grange(stand_in.port)
    ended = []

    def ask():
        try:
            there.read(after=9124)
        except GrangeError as e:
            ended.append(e.kind)

    thread = threading.Thread(target=ask, daemon=True)
    thread.start()
    end = time.monotonic() + 5
    while not stand_in.asked and time.monotonic() < end:
        time.sleep(0.01)
    assert stand_in.asked, "the question never arrived"
    began = time.monotonic()
    there.close()
    thread.join(5)
    assert ended == ["closed"] and time.monotonic() - began < 2


def held_mid_answer(head: bytes):
    """A server that sends `head`, the start of an answer, and then stalls. Returns its port,
    the event that lets it go, and the one that says the head has been sent."""
    listening = socket.socket()
    listening.bind(("127.0.0.1", 0))
    listening.listen(1)
    let_go, sent = threading.Event(), threading.Event()

    def serve_one():
        conn, _ = listening.accept()
        conn.recv(4096)
        conn.sendall(head)
        sent.set()
        let_go.wait(20)
        conn.close()
        listening.close()

    threading.Thread(target=serve_one, daemon=True).start()
    return listening.getsockname()[1], let_go, sent


@pytest.mark.parametrize("head", [
    b'HTTP/1.1 200 OK\r\nConnection: close\r\nContent-Length: 50\r\n\r\n{"cursor":',      # as its 503 is sent
    b'HTTP/1.0 200 OK\r\n\r\n{"cursor":',
    b'HTTP/1.1 200 OK\r\nContent-Length: 50\r\n\r\n{"cursor":',
    b"HTTP/1.1 200 OK\r\nContent-Le"])
def test_a_question_stalled_in_the_middle_of_its_answer_is_given_up_at_once_too(head):
    """For an answer that says the connection will close, http.client has let go of its
    socket by the time the body is read: this one keeps its own."""
    port, let_go, sent = held_mid_answer(head)
    there, ended = Grange(port), []

    def ask():
        try:
            there.read(after=9124)
        except GrangeError as e:
            ended.append(e.kind)

    thread = threading.Thread(target=ask, daemon=True)
    thread.start()
    assert sent.wait(5), "the question never arrived"                    # asked, and the head is on its way back
    there.close()
    thread.join(5)                                                       # at once: the server holds on for 20s
    let_go.set()
    assert ended == ["closed"] and not thread.is_alive()


def test_closing_as_a_question_ends_is_harmless():
    """The socket it would wake may be shut, or gone, by the time it gets to it."""
    there, shut = Grange(free_port()), socket.socket()
    shut.close()
    there._sock = shut
    there.close()
    assert failure(there.read).kind == "closed"


def test_an_answer_that_arrives_as_the_app_leaves_is_not_handed_on(serve):
    there = Grange(0)
    stand_in = serve(lambda path: (there.close(), (200, {}, PICTURE))[1])
    there.port = stand_in.port
    assert failure(there.read).kind == "closed"


def test_nothing_is_asked_once_it_is_closed(serve):
    stand_in = serve(answering(PICTURE))
    there = Grange(stand_in.port)
    there.close()
    assert failure(there.read).kind == "closed" and stand_in.asked == []
    assert failure(Grange(free_port()).read).kind == "down"         # each grange is closed on its own


def test_closing_twice_or_with_nothing_asked_is_harmless():
    there = Grange(free_port())
    there.close()
    there.close()


# ---- the watch -------------------------------------------------------------------------

class _Raises:
    """In a script: raise this, though it is no GrangeError."""

    def __init__(self, wrong):
        self.wrong = wrong


class Scripted:
    """A grange that answers from a list, then holds the question until it is closed."""
    called = "agent-grange on this Mac"

    def __init__(self, *answers):
        self.answers, self.asked, self.closed = list(answers), [], threading.Event()
        self.holding = threading.Event()              # the script is done, and a question is being held

    def read(self, after=None, wait=grange.WAIT):
        self.asked.append(after)
        if not self.answers:
            self.holding.set()
            self.closed.wait(10)
            raise GrangeError("closed", "given up")
        answer = self.answers.pop(0)
        if isinstance(answer, _Raises):
            raise answer.wrong
        if isinstance(answer, Exception):
            raise answer
        return answer

    def close(self):
        self.closed.set()


class Noted(threading.Event):
    """Stands in for the watch's `stopped`: it waits as an Event does, notes each wait it was
    asked for, and says when the watch has settled down to a long one (`parked`)."""

    def __init__(self):
        super().__init__()
        self.waits, self.parked = [], threading.Event()

    def wait(self, timeout=None):
        self.waits.append(timeout)
        if timeout is None or timeout >= 1:
            self.parked.set()
        return super().wait(timeout)


def watched(there, on_reading=None, on_error=None, noted=None):
    """Run a watch until it has come to rest: the script is done and a question is being
    held, or it has settled to a long wait before it asks again. What it handed on. No
    sleep stands in for "it must have got there by now": the watch says when it has."""
    readings, errors = [], []
    watch = Watch(there, on_reading or readings.append, on_error or errors.append)
    watch.stopped = noted = noted or Noted()
    watch.start()
    end = time.monotonic() + 10
    while not (there.holding.is_set() or noted.parked.is_set()):
        assert time.monotonic() < end, f"the watch never came to rest: asked {there.asked}"
        time.sleep(0.005)
    watch.stop()
    watch.join(5)
    assert not watch.is_alive()
    return readings, errors


def test_the_watch_asks_again_with_the_cursor_of_the_last_answer():
    one, two = Reading(4, "djp3", ()), Reading(9, "djp3", ())
    there = Scripted(one, two)
    readings, errors = watched(there)
    assert (readings, errors, there.asked) == ([one, two], [], [None, 4, 9])


def test_after_a_failure_the_watch_waits_and_then_asks_without_a_cursor():
    one, down = Reading(4, "djp3", ()), GrangeError("down", "nothing there", retry=0.05)
    there = Scripted(one, down, one)
    began = time.monotonic()
    readings, errors = watched(there)
    assert (readings, errors, there.asked) == ([one, one], [down], [None, 4, None, 4])
    assert time.monotonic() - began >= 0.05


def test_a_grange_that_was_answering_and_stops_is_asked_again_soon(monkeypatch):
    """It may be restarting. Waiting a minute, as for a Mac with no grange, would be longer
    than the app keeps what it last said."""
    monkeypatch.setattr(grange, "RETRY_SOON", 0.01)
    one = Reading(4, "djp3", ())
    there = Scripted(one, GrangeError("trouble", "it dropped the question", retry=600),
                     GrangeError("down", "nothing there", retry=600), one)
    began = time.monotonic()
    readings, errors = watched(there)
    assert (readings, [e.kind for e in errors]) == ([one, one], ["trouble", "down"])
    assert there.asked == [None, 4, None, None, 4] and time.monotonic() - began < 3


def test_one_that_stays_silent_past_its_grace_is_asked_at_the_slow_pace_again(monkeypatch):
    monkeypatch.setattr(grange, "RETRY_SOON", 0.01)
    monkeypatch.setattr(grange, "GRACE", 0.0)
    there = Scripted(Reading(4, "djp3", ()), GrangeError("down", "nothing there", retry=600))
    assert [e.kind for e in watched(there)[1]] == ["down"] and there.asked == [None, 4]      # and then it waits


def test_a_grange_out_of_date_is_not_asked_sooner_than_it_says(monkeypatch):
    monkeypatch.setattr(grange, "RETRY_SOON", 0.01)
    there = Scripted(Reading(4, "djp3", ()), GrangeError("stale", "out of date", retry=600))
    assert [e.kind for e in watched(there)[1]] == ["stale"] and there.asked == [None, 4]


def test_a_mac_that_never_had_a_grange_is_not_asked_often(monkeypatch):
    monkeypatch.setattr(grange, "RETRY_SOON", 0.01)
    there = Scripted(GrangeError("down", "nothing there", retry=600))
    assert [e.kind for e in watched(there)[1]] == ["down"] and there.asked == [None]


def test_questions_are_kept_apart_however_fast_the_answers_come(monkeypatch):
    """Something on the port that answers at once, every time, would otherwise be asked
    flat out, with the screen drawn again at each answer."""
    monkeypatch.setattr(grange, "SPACING", 0.15)
    asked_at = []

    class Timed(Scripted):
        def read(self, after=None, wait=grange.WAIT):
            asked_at.append(time.monotonic())
            return super().read(after, wait)

    there = Timed(*(Reading(0, "djp3", ()) for _ in range(3)))            # a cursor nothing is held for
    readings, errors = watched(there)
    assert len(readings) == 3 and errors == [] and there.asked == [None, 0, 0, 0]
    assert all(later - sooner >= 0.14 for sooner, later in zip(asked_at, asked_at[1:]))   # never sooner


def test_a_question_that_was_held_is_followed_at_once(monkeypatch):
    """Told by what the watch asked to wait, not by a stopwatch: nothing at all."""
    monkeypatch.setattr(grange, "SPACING", 0.05)

    class Held(Scripted):
        def read(self, after=None, wait=grange.WAIT):
            if self.answers:
                time.sleep(0.2)                                          # held longer than the gap
            return super().read(after, wait)

    noted = Noted()
    readings, _ = watched(Held(Reading(4, "djp3", ()), Reading(9, "djp3", ())), noted=noted)
    assert len(readings) == 2 and noted.waits == []                      # the hold was gap enough


class Recorded(threading.Event):
    """Stands in for the watch's `stopped`: a wait is noted and over at once, so that waits
    of minutes can be read off without being sat through."""

    def __init__(self):
        super().__init__()
        self.waits = []

    def wait(self, timeout=None):
        self.waits.append(timeout)
        return self.is_set()


def waits_of(there) -> list:
    """How long the watch waited after each of the scripted answers, in turn."""
    watch = Watch(there, lambda reading: None, lambda wrong: None)
    watch.stopped = waited = Recorded()
    watch.start()
    end = time.monotonic() + 5
    while there.answers and time.monotonic() < end:
        time.sleep(0.005)
    watch.stop()
    watch.join(5)
    assert not watch.is_alive()
    return waited.waits


def test_trouble_that_goes_on_is_asked_about_less_and_less_often():
    """Something else may listen on the grange's port: it is not to be asked every quarter
    of a minute for as long as the app runs."""
    refused = lambda: GrangeError("trouble", "refused the question (HTTP 404)")          # noqa: E731
    waits = waits_of(Scripted(*(refused() for _ in range(8))))
    assert waits[:8] == [15, 30, 60, 120, 240, 300, 300, 300] and max(waits) == grange.RETRY_MOST


def test_no_grange_at_all_is_asked_for_at_the_same_slow_pace_throughout():
    waits = waits_of(Scripted(*(GrangeError("down", "nothing there", retry=grange.RETRY_DOWN) for _ in range(4))))
    assert waits[:4] == [60, 60, 60, 60]


def test_a_grange_that_answers_puts_an_end_to_the_longer_waits(monkeypatch):
    monkeypatch.setattr(grange, "GRACE", 0.0)                             # so the minute of asking often is over
    refused = lambda: GrangeError("trouble", "refused the question (HTTP 500)")          # noqa: E731
    waits = waits_of(Scripted(refused(), refused(), refused(), Reading(4, "djp3", ()), refused(), refused()))
    assert [w for w in waits if w] == [15, 30, 60, 15, 30]


def test_the_longer_waits_begin_at_their_beginning_once_the_minute_of_asking_often_is_over(monkeypatch):
    """The dozen tries of that minute were counted toward the doubling: the first wait after
    it was already the longest there is, five minutes, for a grange that may be back at once."""
    clock = [1000.0]
    monkeypatch.setattr(grange, "now", lambda: clock[0])
    refused = lambda: GrangeError("trouble", "refused the question (HTTP 500)")          # noqa: E731

    class Ticking(Scripted):
        def read(self, after=None, wait=grange.WAIT):
            clock[0] += 5.0                                              # each try comes five seconds on
            return super().read(after, wait)

    waits = waits_of(Ticking(Reading(4, "djp3", ()), *(refused() for _ in range(16))))
    often = [w for w in waits if w == grange.RETRY_SOON]
    assert len(often) == 12                                              # the minute, asked every five seconds
    assert [w for w in waits if w][12:16] == [15, 30, 60, 120]           # and then from the beginning


class Stepping(Scripted):
    """A scripted grange on a clock of the test's own: each try comes `step` seconds on."""

    def __init__(self, clock, step, *answers):
        super().__init__(*answers)
        self.clock, self.step = clock, step

    def read(self, after=None, wait=grange.WAIT):
        self.clock[0] += self.step
        return super().read(after, wait)


def lost_after(monkeypatch, step, *answers) -> tuple[list, list]:
    """Run a watch over these answers, each try `step` seconds after the last by its clock.
    What happened, in order ("answer", an error's kind, or "lost"), and the waits it asked for."""
    clock, happened = [1000.0], []
    monkeypatch.setattr(grange, "now", lambda: clock[0])
    there = Stepping(clock, step, *answers)
    watch = Watch(there, lambda reading: happened.append("answer"), lambda wrong: happened.append(wrong.kind),
                  lambda: happened.append("lost"))
    watch.stopped = waited = Recorded()
    watch.start()
    end = time.monotonic() + 5
    while there.answers and time.monotonic() < end:
        time.sleep(0.005)
    watch.stop()
    watch.join(5)
    assert not watch.is_alive()
    return happened, waited.waits


def test_a_grange_silent_for_its_minute_is_said_to_be_lost_once(monkeypatch):
    """The minute is the watch's to keep, and nobody else's: it says when it is over."""
    down = lambda: GrangeError("down", "nothing there", retry=grange.RETRY_DOWN)         # noqa: E731
    happened, _ = lost_after(monkeypatch, 5.0, Reading(4, "djp3", ()), *(down() for _ in range(16)))
    assert happened[0] == "answer" and happened.count("lost") == 1
    assert happened[1:14] == ["down"] * 13                               # every five seconds, to the minute's end
    assert happened[14:] == ["lost"] + ["down"] * 3                      # said then, and never again


def test_the_minute_runs_from_the_first_failure_whatever_kind_the_later_ones_are(monkeypatch):
    kinds = ["trouble", "down", "trouble", "stale", "down", "down", "down"]
    happened, _ = lost_after(monkeypatch, 10.0, Reading(4, "djp3", ()),
                             *(GrangeError(kind, kind, retry=1) for kind in kinds))
    assert happened == ["answer", "trouble", "down", "trouble", "stale", "down", "down", "down", "lost"]


def test_a_grange_that_never_answered_is_never_lost(monkeypatch):
    down = lambda: GrangeError("down", "nothing there", retry=grange.RETRY_DOWN)         # noqa: E731
    happened, _ = lost_after(monkeypatch, 30.0, *(down() for _ in range(6)))
    assert happened == ["down"] * 6


def test_a_grange_back_within_its_minute_is_not_lost_and_one_lost_twice_is_said_twice(monkeypatch):
    down = lambda: GrangeError("down", "nothing there", retry=grange.RETRY_DOWN)         # noqa: E731
    one = Reading(4, "djp3", ())
    happened, _ = lost_after(monkeypatch, 25.0, one, down(), down(), one, *(down() for _ in range(4)), one,
                             *(down() for _ in range(4)))
    assert happened == ["answer", "down", "down", "answer", "down", "down", "down", "down", "lost", "answer",
                        "down", "down", "down", "down", "lost"]


def test_when_its_minute_ends_it_is_asked_once_more_whatever_it_asked_to_wait(monkeypatch):
    """One that says it is out of date asks to be left a minute, or five. It is asked at the
    end of its minute all the same, so that it is not called lost a moment before it is back."""
    stale = lambda: GrangeError("stale", "out of date", retry=300)                        # noqa: E731
    happened, waits = lost_after(monkeypatch, 20.0, Reading(4, "djp3", ()), stale(), stale(), stale(), stale())
    assert happened == ["answer", "stale", "stale", "stale", "stale", "lost"]
    assert waits[:4] == [60, 40, 20, 300]                               # to the end of its minute, then as it asked


def test_a_grange_restarted_is_asked_with_whatever_cursor_it_gave_last():
    """Its cursor starts again from 1: the watch compares nothing, it only hands it back."""
    there = Scripted(Reading(812, "djp3", ()), Reading(1, "djp3", ()))
    assert watched(there)[1] == [] and there.asked == [None, 812, 1]


def test_stopping_the_watch_ends_a_wait_between_two_tries():
    there = Scripted(GrangeError("down", "nothing there", retry=600))
    began = time.monotonic()
    readings, errors = watched(there)
    assert [e.kind for e in errors] == ["down"] and there.asked == [None] and time.monotonic() - began < 3


def test_the_watch_goes_on_when_what_it_hands_the_news_to_fails(monkeypatch):
    monkeypatch.setattr(grange, "RETRY_DOWN", 0.01)
    one, two = Reading(4, "djp3", ()), Reading(9, "djp3", ())
    there, seen = Scripted(one, two), []

    def breaks(reading):
        seen.append(reading)
        if reading is one:
            raise RuntimeError("the screen has gone")

    watched(there, on_reading=breaks)
    assert seen == [one, two] and there.asked == [None, None, 9]


def test_a_failure_nobody_foresaw_is_handed_on_as_trouble_and_the_watch_goes_on(monkeypatch):
    """Or the app would go on saying the grange answers, and showing what it last said."""
    monkeypatch.setattr(grange, "RETRY_DOWN", 0.01)
    one = Reading(4, "djp3", ())
    there = Scripted(one, _Raises(RuntimeError("nobody foresaw this")), one)
    readings, errors = watched(there)
    assert readings == [one, one] and [(e.kind, e.said) for e in errors] == [
        ("trouble", "Asking the agent-grange on this Mac failed (RuntimeError).")]
    assert there.asked == [None, 4, None, 4]


def test_the_watch_against_a_real_server_follows_a_change(serve):
    answers = [dict(PICTURE, cursor=1), dict(PICTURE, cursor=2)]
    held = lambda: (stand_in.hold.wait(20), (200, {}, PICTURE))[1]                                    # noqa: E731
    stand_in = serve(lambda path: (200, {}, answers.pop(0)) if answers else held())
    readings = []
    watch = Watch(Grange(stand_in.port), readings.append, lambda e: None)
    watch.start()
    end = time.monotonic() + 5
    while len(stand_in.asked) < 3 and time.monotonic() < end:
        time.sleep(0.01)
    watch.stop()
    watch.join(5)
    assert not watch.is_alive() and [r.cursor for r in readings] == [1, 2]
    assert stand_in.asked == ["/v1/agents", "/v1/agents?after=1&wait=30", "/v1/agents?after=2&wait=30"]
