# Copyright (C) 2026 Don Patterson
# SPDX-License-Identifier: GPL-3.0-or-later
"""
The agents the team has at work, read from an agent-grange.

A lead agent speaks for a set of agents: a program such as agent-farm, which watches the
agents on one computer. It signs the list of them, with what each is doing, and puts that
statement to a grange; the granges of a team pass what they hold to each other. So any one of
them can answer for the whole team. The one asked is the one on this computer, 127.0.0.1, unless
the settings or the environment name another (settings.py, address.py): one on another computer
that has opened its port, or the near end of a tunnel to it.

  • ONE QUESTION. GET /v1/agents?after=<cursor>&wait=<seconds>. The answer is always the
    whole picture: every lead agent the grange holds a statement of, group by group, with its
    agents (github_account, agent_name, state). There are no deltas: a new answer replaces
    the last. It has the one group the call is signed for. Only what the app shows is read from it: the
    numbers of each lead agent's key and statement are left be, and of its key only what
    tells it from another's.
  • ENCRYPTED, AND NEVER OTHERWISE. A grange's port speaks TLS 1.3 and nothing else (its
    requirements, 5.8, from release 1.5.0), on this computer as on another, and so does this:
    there is no plain HTTP to fall back to. What does not speak TLS is a grange from before
    that release, or no grange, and is sent nothing (`not_encrypted`).
  • TO THE GRANGE A PERSON CONFIRMED. No authority vouches for a grange: it shows a key of its
    own, and the hash of that key, its fingerprint, is what a person compares with the one the
    grange's user has (grange_tls.py). `held` is the one confirmed for the address. The key is
    looked at before anything is sent, at every connection. One that nobody has confirmed is
    "unconfirmed", and another than the confirmed one is "changed" (`not_held`). Either is
    looked at again now and then: the confirmed one may come back, and one to be confirmed
    has to be the one the grange shows now, not one it had before.
  • SIGNED, EVERY ONE. A grange answers no call that is not signed with a key it can check,
    wherever the call comes from. The app signs with a read-only agent's (signing.py), when the
    settings name one: a grange lets it read and never write. With no key open no call is
    made (`unsigned`). A grange that turns a call away says why in a code (its
    requirements, R5.42), and `turned_away` says it in words, with what puts it right.
  • A LEAD AGENT IN SEVERAL GROUPS IS READ ONCE, WHEN IT IS KNOWN TO BE ONE. It is listed
    in each group it speaks in, with the same agents: read in each, every one of its
    sessions would be drawn more than once. An id does not say it is one: each group's
    super user gives out that group's ids, and may give one that another group has. Its
    key does: nobody else can sign with it. See `Reading.speaking`.
  • NOTHING HERE SAYS A LEAD AGENT HAS GONE QUIET. What it stated stands until the time it
    signed into it, and then the grange drops it: its agents leave the picture with the
    next answer, and until then they are as it last said.
  • HELD UNTIL SOMETHING CHANGES. Each answer has a cursor. Asked again with that cursor
    as `after`, the grange holds the question until the picture changes, WAIT seconds at
    the most, and then answers either way. So one question after another, each with the
    cursor of the last answer, keeps the board current and costs nothing while nothing
    happens. Cursors are compared for equality only: after a grange restart they start
    again from 1, and passing back a larger one is answered at once.
  • WHAT IS READ IS FROM OUTSIDE. An agent's name was typed on a teammate's Mac. Control
    characters are taken out here, as they are from what GitHub sends, a newline or a tab
    becomes a space (each of these is drawn on one line of the board, and would break
    it), and an entry that is not shaped as an agent is left out rather than trusted:
    its owner must be shaped as a GitHub login, since that is what it is used as. A state this app has not
    seen is kept as it came: what to draw for it is the picture's to say. The grange
    checks no account either: a lead agent may write any, and all that stands behind one
    is that lead agent's signature. So each agent keeps the id of the lead agent that
    states it, for the board to show beside it.
  • WHAT CAN BE WRONG is said in one plain sentence, GrangeError.said, with what kind of
    wrong it is: "down" (nothing is listening: no grange is running, which is how things
    are on a Mac without one; or another computer cannot be reached), "stale" (the grange is
    out of date and refuses every question until it is updated; its answer says so, and how),
    "plain" (what answers does not speak TLS), "unconfirmed" and "changed" (it is not
    held to the key it shows), "unsigned" (there is no key here to sign with), "refused"
    (it answers, and turns this app's calls away), "trouble" (anything else,
    a 503 that does not say the grange is out of date among it), and
    "closed" (this app gave the question up itself, on its way out). For "plain", "unconfirmed",
    "changed" and "unsigned", nothing was sent.
  • ASKED FROM A THREAD OF ITS OWN. Watch asks, hands on each answer and each failure, and
    after a failure waits before it asks again. A question may be held for half a minute,
    so the app must be able to leave without waiting for it: `stop` gives it up.

Nothing here knows about pull requests or the screen, and no secret passes through: the key is
the signer's, and what it signs says nothing of it.
"""
from __future__ import annotations

import errno
import hashlib
import http.client
import json
import logging
import math
import re
import socket
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

import address
import desktop
import grange_tls
from cleantext import clean
from signing import Signer, Signing

log = logging.getLogger("agent_frolic.grange")

HOST = "127.0.0.1"                # where a grange serves: its own computer, unless its port is opened further
PORT = 7788                       # the grange's port unless its .env says otherwise (GRANGE_PORT)
REACH = 5.0                       # seconds one address is given to take the call: another computer may never say no
SHAKE = 5.0                       # and to make the encrypted connection, once it has
WAIT = 30                         # seconds a question is held: the grange's own most
SLACK = 10                        # seconds past that before a question is given up as unanswered
MOST_BYTES = 16 * 1024 * 1024     # an answer larger than this is not a picture of a team
FIELD = 256                       # the grange's own limit on a field, in bytes; held to here in characters
RETRY = 15.0                      # seconds before asking again after something went wrong,
RETRY_DOWN = 60.0                 # after finding no grange, or one out of date that names no wait,
RETRY_MOST = 300.0                # and the longest wait a grange may ask for
GRACE = 60.0                      # a grange that was answering and stops is given this long to be back
RETRY_SOON = 5.0                  # (it may be restarting), and is asked this often meanwhile
SPACING = 1.0                     # the least from one question to the next, however fast the answers come
# A GitHub login: letters, digits and single hyphens, not at either end, 39 at the most; and
# a single underscore as a hyphen may be, which the logins an enterprise manages have
# ("mira_acme"). An agent's owner is used as a login (whose card it is on, whether a move is
# theirs), so nothing else is taken for an owner: not "team/o/platform", which is how a team
# is written here, nor anything with a space in it.
LOGIN = re.compile(r"[A-Za-z0-9](?:[-_]?[A-Za-z0-9]){0,38}")


def now() -> float:
    """The clock the watch counts on: one that stands still while the computer sleeps, so that a
    minute of silence is a minute awake."""
    return time.monotonic()


@dataclass(frozen=True)
class Reported:
    """One agent, as its lead agent states it."""
    owner: str                    # the GitHub login of the human who runs it (`github_account`)
    name: str                     # the session's name, as that human gave it (`agent_name`)
    state: str                    # the lead agent's own word for what it is doing
    lead: str = ""                # the id of the lead agent that says so


@dataclass(frozen=True)
class Lead:
    """One lead agent in one group, and the agents it states there. The answer says more of
    each (the numbers of its key and its statement, and who signed its key): nothing here
    shows those, so they are not read. What is read from outside is what can be wrong."""
    group: str
    lead: str                     # its id: its group's super user gave it, and another group's may
                                  # have given the same one to someone else
    expires_at: int               # when what it states stops standing, in milliseconds since 1970 as
                                  # it signed it; 0 for what is not such a time. Read only to choose
    agents: tuple[Reported, ...]  # between two statements of one lead agent (`Reading.speaking`)
    key: str = ""                 # what its public key is known by (`_key`): "" when the answer has none


@dataclass(frozen=True)
class Reading:
    cursor: int
    grange: str                   # this computer's grange
    groups: tuple[str, ...] = ()  # the groups it carries, by name: one with nobody in it too
    leads: tuple[Lead, ...] = ()  # every lead agent it holds a statement of, group by group

    def speaking(self) -> list[Lead]:
        """Each lead agent once, in the order first listed. One that speaks in several groups
        is listed in each. Of its statements the one that stands longest is read: the one it
        signed last, for a lead agent that gives each the same time to stand. So a change
        shows as soon as it has reached this grange in any one of those groups.

        Two entries are one lead agent when they have one id and one public key. The id
        alone does not say so. A group's ids are its super user's to give, and that person
        is trusted for that group and no further: were the id enough, they could sign a key
        of their own under an id of another group's, state what they liked with it, and
        have that shown in place of what the other lead agent states. As it is they can
        add to the board, as any lead agent can, and take nothing off it. With the key it
        is the lead agent's own doing: a statement is signed with the key its entry names
        (the grange has checked that), and only its holder can sign.

        So a program that has a different id or a different key in each group is listed
        as two, and each of its sessions is drawn twice: nothing in the answer says they
        are one. An entry with no key to know it by is nobody but itself."""
        chosen: dict[object, Lead] = {}
        for at, lead in enumerate(self.leads):
            who = (lead.lead, lead.key) if lead.key else at
            held = chosen.get(who)
            if held is None or lead.expires_at > held.expires_at:
                chosen[who] = lead                # in the place of the first: a dict keeps a key's place
        return list(chosen.values())

    def where(self, lead: Lead) -> tuple[str, ...]:
        """The groups a lead agent speaks in, as `speaking` knows it for one: every group
        that lists its id with its key."""
        if not lead.key:
            return (lead.group,)
        return tuple(one.group for one in self.leads if (one.lead, one.key) == (lead.lead, lead.key))

    def reported(self) -> list[Reported]:
        """Every agent of every lead agent, each lead agent's once, in the order they were stated."""
        return [agent for lead in self.speaking() for agent in lead.agents]


class GrangeError(Exception):
    def __init__(self, kind: str, said: str, retry: float = RETRY, why: str = "", fix: str = "",
                 shown: str = "") -> None:
        super().__init__(said)
        self.kind = kind          # "down" | "stale" | "plain" | "unconfirmed" | "changed" | "unsigned" |
                                  # "refused" | "trouble" | "closed"
        self.said = said          # all of it, in a sentence or two: what the log gets
        self.retry = retry        # seconds before it is worth asking again
        self.why = why            # for "stale": the grange's own words for how it is out of date,
        self.fix = fix            # and the command it names to update it ("" when it gave none). For
                                  # "refused" and "unsigned": why, and what puts that right
        self.shown = shown        # for "unconfirmed" and "changed": the fingerprint the grange showed


def called(host: str = HOST, port: int = PORT) -> str:
    """The grange at an address, as a sentence says it: "agent-grange on this Mac", or
    "agent-grange at 192.168.1.20:7788"."""
    return f"agent-grange on {desktop.here()}" if address.is_here(host) else \
        f"agent-grange at {address.written(host, port)}"


def _text(value: object) -> str | None:
    """A field as it is shown: on one line, whatever white space it came with (a newline
    in a name would break the row it is drawn on), and no longer than a field may be.
    None for what is not text."""
    return " ".join(value.split())[:FIELD] if isinstance(value, str) else None


def _seconds(value: object) -> float | None:
    """A count of seconds, or None for what is not one: not a number, not finite, below
    nought. (For how long a grange asks to be left alone.)"""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        seconds = float(value)
    except OverflowError:
        return None
    return seconds if math.isfinite(seconds) and seconds >= 0 else None


MOMENT_MOST = 2 ** 53 - 1         # the grange's own most for a number in a statement


def _moment(value: object) -> int:
    """A time as a statement gives it, in milliseconds since 1970; 0 for what is not one."""
    return value if isinstance(value, int) and not isinstance(value, bool) and 0 < value <= MOMENT_MOST else 0


def _key(entry: object) -> str:
    """What a lead agent's public key is known by, from its key entry: a digest of the key
    as the entry writes it, which is as its super user signed it. "" for an entry that has
    none. The key is some thousands of characters, and nothing here needs more of it than
    whether two are the same."""
    signed = entry.get("signed") if isinstance(entry, dict) else None
    public = signed.get("public_key") if isinstance(signed, dict) else None
    return hashlib.sha256(public.encode()).hexdigest() if isinstance(public, str) and public else ""


def parse(data: object, there: str = "") -> Reading:
    """The grange's answer as a Reading. An answer that is not one is "trouble". Inside
    one, a group, a lead agent or an agent that is not shaped as it should be is left out.
    `there` is which grange answered, in words (`called`): the one on this computer if not said."""
    there = there or called()
    data = clean(data)
    cursor = data.get("cursor") if isinstance(data, dict) else None
    listed = data.get("groups") if isinstance(data, dict) else None
    if isinstance(cursor, bool) or not isinstance(cursor, int) or not isinstance(listed, list):
        raise GrangeError("trouble", f"The {there} answered with something that is not its picture.")
    groups, leads = [], []
    for entry in listed:
        group = _text(entry.get("name")) if isinstance(entry, dict) else None
        if not group:
            continue
        groups.append(group)
        for said in entry.get("lead_agents") if isinstance(entry.get("lead_agents"), list) else []:
            lead = _text(said.get("lead_agent")) if isinstance(said, dict) else None
            if not lead:
                continue
            agents = []
            for one in said.get("agents") if isinstance(said.get("agents"), list) else []:
                if not isinstance(one, dict):
                    continue
                owner, name = _text(one.get("github_account")), _text(one.get("agent_name"))
                state = _text(one.get("state"))
                if owner and LOGIN.fullmatch(owner) and name is not None and state is not None:
                    agents.append(Reported(owner, name, state, lead))
            leads.append(Lead(group, lead, _moment(said.get("expires_at")), tuple(agents), _key(said.get("key"))))
    return Reading(cursor, _text(data.get("grange")) or "", tuple(groups), tuple(leads))


class Grange:
    """One grange, asked one question at a time: the one on this computer, unless `host` is another
    address. `signer` is what signs the questions: without one, or while its key is not open, none
    is asked. `held` is the fingerprint a person confirmed for the address, "" for none. `close`
    gives up a question that is being held, from another thread, so that the app need not wait for
    it to leave."""

    def __init__(self, port: int = PORT, host: str = HOST, signer: Signer | None = None, held: str = "") -> None:
        self.port, self.host = port, host
        self.signer = signer or Signer()
        self.held = held
        self.called = called(host, port)
        self._lock = threading.Lock()
        self._sock: socket.socket | None = None   # the socket a question is out on, for `close` to
        self._closed = False                      # wake. Read and set under the lock alone

    def _connect(self) -> grange_tls.Encrypted:
        """An encrypted connection to the grange, which has proved the key it is held to. Nothing
        has been sent on it. Its socket is `self._sock`, the caller's to close.

        A name can have several addresses, and each is tried in turn: one has failed too when what
        answers there does not show the key held to, since nothing was sent to it. When none is
        left the question fails for what tells the most: another key, then no encryption, then
        whatever went wrong last. With no key held to, the first shown is the one to ask about."""
        failed: GrangeError | None = None
        try:
            found = socket.getaddrinfo(self.host, self.port, type=socket.SOCK_STREAM)
        except OSError as e:
            raise self._gone() or self._not_reached(e) from None
        for family, kind, proto, _, where in found:
            gone = self._gone()                   # given up: no other address is tried
            if gone is not None:
                raise gone
            try:
                sock = socket.socket(family, kind, proto)
            except OSError as e:                  # with IPv6 turned off there is no making one for it
                failed = failed or self._not_reached(e)
                continue
            with self._lock:
                self._sock = sock
            try:
                sock.settimeout(REACH)
                sock.connect(where)
                try:
                    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)     # as http.client sets it
                except OSError:
                    pass
            except OSError as e:
                wrong = self._not_reached(e)
            else:
                gone = self._gone()               # `close` came while there was no connection to wake
                if gone is not None:
                    raise gone
                try:
                    return grange_tls.connect(sock, self.held, time.monotonic() + SHAKE)
                except grange_tls.NotHeld as e:
                    wrong = not_held(e.shown, e.held, self.called)
                except grange_tls.NotEncrypted:
                    wrong = not_encrypted(self.called)
                except OSError as e:
                    words = f"nothing came in {SHAKE:g} seconds" if isinstance(e, TimeoutError) else \
                        e.strerror or type(e).__name__
                    wrong = GrangeError("trouble", f"The {self.called} made no encrypted connection ({words}).")
            self._let_go()
            if wrong.kind == "unconfirmed":
                raise self._gone() or wrong
            if failed is None or TELLS.get(wrong.kind, 0) >= TELLS.get(failed.kind, 0):
                failed = wrong
        raise self._gone() or failed or self._not_reached(OSError("no address to connect to"))

    def _let_go(self) -> None:
        """Close the socket the question was out on."""
        with self._lock:                          # `close` never shuts one that has been closed here
            sock, self._sock = self._sock, None
            if sock is not None:
                sock.close()

    def read(self, after: int | None = None, wait: float = WAIT) -> Reading:
        """The team's picture. With `after`, the cursor of the last answer, the grange holds
        the question until the picture differs from that one, `wait` seconds at the most."""
        path = "/v1/agents" if after is None else f"/v1/agents?after={after}&wait={wait:g}"
        answer = None
        try:
            over = self._connect()
            # The path goes out exactly as it was signed, and is signed as it goes out: a call
            # is good for a minute from then.
            signed = self.signer.headers("GET", path)
            if not signed:
                raise unsigned(self.signer.status, self.called)
            over.until = time.monotonic() + wait + SLACK      # it is there: from here on it may hold the question
            conn = http.client.HTTPConnection(self.host, self.port)
            conn.default_port = http.client.HTTPS_PORT        # which its Host header goes by
            conn.sock = over                      # connected already: http.client makes no connection itself
            conn.request("GET", path, headers={"Accept": "application/json", "User-Agent": "agent-frolic",
                                               "Connection": "close", **signed})
            answer = conn.getresponse()
            body = answer.read(MOST_BYTES + 1)
            status, again = answer.status, answer.getheader("Retry-After")
        except GrangeError:
            raise
        except (OSError, http.client.HTTPException, grange_tls.Stopped) as e:
            raise self._gone() or GrangeError(
                "trouble", f"The {self.called} did not answer ({type(e).__name__}).") from None
        finally:
            if answer is not None:
                answer.close()
            self._let_go()
        given_up = self._gone()           # given up as the answer came: nothing is handed on once
        if given_up is not None:          # `close` has been called
            raise given_up
        if len(body) > MOST_BYTES:
            raise GrangeError("trouble", f"The {self.called} answered with more than a picture holds.")
        try:
            try:
                data = json.loads(body)
            except ValueError:
                data = None
            if status == 503 and says_out_of_date(data):
                asked = _seconds(_number(again))
                raise out_of_date(data, RETRY_DOWN if asked is None else min(max(asked, 1.0), RETRY_MOST),
                                  self.called)
            if status in (401, 403) and isinstance(data, dict) and isinstance(data.get("refusal_reason"), str):
                raise turned_away(data, self.signer.status, self.called)
            if status != 200:
                raise GrangeError("trouble", f"The {self.called} refused the question (HTTP {status}).")
            return parse(data, self.called)
        except GrangeError:
            raise
        except Exception as e:            # an answer nested deeper than can be read, say: it is
            raise GrangeError(            # trouble like any other, not a failure of this app's
                "trouble", f"The {self.called} answered with something that cannot be read "
                           f"({type(e).__name__}).") from None

    def close(self) -> None:
        """Give up the question being held, if one is, and ask no more."""
        with self._lock:
            self._closed = True
            sock = self._sock
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)   # wakes the thread that waits on it
            except OSError:               # the question ended as this was called: the socket is
                pass                      # shut already, and there is nothing left to wake

    def _not_reached(self, wrong: OSError) -> GrangeError:
        """The error for a grange there was no reaching. On this computer a refusal says that none
        is running. Another computer is named by its address, with what the network said of it."""
        if address.is_here(self.host):
            if isinstance(wrong, ConnectionRefusedError):
                return GrangeError("down", f"No agent-grange is running on {desktop.here()} (port {self.port}).",
                                   RETRY_DOWN)
            return GrangeError("trouble", f"The {self.called} did not answer ({type(wrong).__name__}).")
        if isinstance(wrong, ConnectionRefusedError):
            why = "nothing listens there, or its port is not open to other computers"
        elif isinstance(wrong, socket.gaierror):
            why = "no computer is known by that name"
        elif isinstance(wrong, TimeoutError):
            why = f"nothing answered in {REACH:g} seconds"
        elif wrong.errno in (errno.EHOSTUNREACH, errno.ENETUNREACH, errno.EHOSTDOWN):
            why = f"{desktop.here()} has no way there"
            if desktop.current().network_note:    # the system itself may be what is in the way
                why += f". {desktop.current().network_note}"
        else:
            why = type(wrong).__name__
        return GrangeError("down", f"The {self.called} cannot be reached: {why}.", RETRY_DOWN, why)

    def _gone(self) -> GrangeError | None:
        """The error for a question this app gave up itself, when it did."""
        with self._lock:
            return GrangeError("closed", "The question was given up.") if self._closed else None


def _number(text: str | None) -> object:
    try:
        return float(text) if text is not None else None
    except ValueError:
        return None


def says_out_of_date(data: object) -> bool:
    """Whether a 503's body is the grange's own way of saying it is out of date: an object
    with its `error` and at least one of the things it then gives (why, the fix, what it
    was built from). Anything else that answers 503 on the port is not saying that: a
    container that is restarting, or something that is no grange. That is trouble of the
    passing kind, and is asked again soon, not told to update."""
    return (isinstance(data, dict) and isinstance(data.get("error"), str)
            and any(key in data for key in ("fix", "summary", "built_commit", "tag")))


def out_of_date(data: object, retry: float = RETRY_DOWN, there: str = "") -> GrangeError:
    """The error for a grange that refuses every question until it is updated: with why,
    in its own words, and the command it names as the fix, when its answer has them. Its
    words are from outside, as an agent's name is: cleaned, and held to a field's length."""
    data = clean(data) if isinstance(data, dict) else {}
    why, fix = _text(data.get("summary")) or "", _text(data.get("fix")) or ""
    said = f"The {there or called()} is out of date and answers nothing until it is updated"
    said += f": {why}." if why else "."
    if fix:
        said += f" To update it, in its folder: {fix}"
    return GrangeError("stale", said, retry, why, fix)


def not_encrypted(there: str = "") -> GrangeError:
    """The error for what does not speak TLS, and so was sent nothing. It is a grange from before
    release 1.5.0, which spoke plain HTTP, or some other server on that port: they cannot be told
    apart without asking, and nothing is asked in the clear."""
    return GrangeError("plain", f"The {there or called()} does not speak TLS, and nothing is sent to it. It is older "
                                "than release 1.5.0, or that is not a grange's port. To update it, in its folder: "
                                "make update",
                       RETRY_DOWN, "it does not speak TLS: it is older than release 1.5.0, or is no agent-grange",
                       "make update")


def not_held(shown: str, held: str = "", there: str = "") -> GrangeError:
    """The error for a grange that is not held to the key it shows, and so was sent nothing: a
    person has yet to confirm its fingerprint, `shown`, or confirmed another, `held`."""
    if held:
        return GrangeError("changed", f"The {there or called()} shows another fingerprint than the one confirmed "
                                      f"for it, and nothing is sent to it. Confirmed: {held}. Shown now: {shown}",
                           shown=shown)
    return GrangeError("unconfirmed", f"The {there or called()} shows a fingerprint that nobody has confirmed yet, and "
                                      f"nothing is sent to it: {shown}", shown=shown)


SUPER_USER = "your group's super user"


def unsigned(key: Signing, there: str = "") -> GrangeError:
    """The error for a question that was not asked, because there is no key here to sign it with:
    `key` says how that is, and the error what puts it right."""
    why, fix = {
        "none": ("no key is named here", f"press g to name the key file {SUPER_USER} makes for you "
                                         "(make new-key READ_ONLY=1)"),
        "problem": ("the key here cannot be used", "press g to name another key file"),
    }.get(key.state, ("the key here is not open", "press g to type its passphrase"))
    return GrangeError("unsigned", f"The {there or called()} answers signed calls only, and {why}, so nothing is sent "
                                   f"to it. What puts it right: {fix}.", RETRY_DOWN, why, fix)


TELLS = {"changed": 2, "plain": 1}        # of what went wrong at each address of a name, what tells the most
PASSING = ("no_key_entry", "key_serial_mismatch", "signed_too_long_ago", "signed_too_far_ahead")
# The refusals that may end with nothing done here: a key's entry reaches a grange from the others,
# and a clock is set right. Asked about sooner than the ones that wait for the user.


def turned_away(data: dict, key: Signing, there: str = "") -> GrangeError:
    """The error for a grange that answers and turns this app's calls away: why, and what puts it
    right, by the code it gives (agent-grange R5.42) and the numbers beside it. `key` is what the
    calls are signed with. A code that is not known here is said in the grange's own words, as
    that rule asks: they are from outside, so cleaned, and held to a field's length."""
    data = clean(data)
    reason = data["refusal_reason"]
    words = _text(data.get("error")) or f"it says {_text(reason) or 'nothing of why'}"
    theirs = data.get("key_serial_remembered")
    newer = isinstance(theirs, int) and theirs > key.key_serial
    why, fix = words, ""
    if reason == "group_not_carried":
        why, fix = (f"it does not carry the group {key.group}, which the key is for",
                    "press g to name a grange of that group")
    elif reason == "group_without_superuser_key":
        why, fix = (f"it has no super user key for the group {key.group}, so it can check no call",
                    "GRANGE_GROUPS in the grange's .env gives it one")
    elif reason == "no_key_entry":
        why, fix = (f"it knows no key for {key.agent} in the group {key.group}",
                    f"nothing, if it has just started: it hears of the key in moments. Else ask {SUPER_USER}")
    elif reason == "key_removed":
        why, fix = f"the key of {key.agent} was removed", f"a new key from {SUPER_USER}: press g to name its file"
    elif reason == "key_serial_mismatch":
        why, fix = ((f"a newer key was made for {key.agent}", "press g to name the newer key's file") if newer else
                    (f"it has yet to hear of this key of {key.agent}'s",
                     f"nothing: it hears of it in moments. If it lasts, ask {SUPER_USER}"))
    elif reason == "signature_invalid":
        why, fix = (f"the signature is not by the key it knows for {key.agent}",
                    "press g to name the key file that came with the entry file beside it")
    elif reason in ("signed_too_long_ago", "signed_too_far_ahead"):
        side = "behind" if reason == "signed_too_long_ago" else "ahead of"
        why = f"{desktop.here()}'s clock is {_apart(data)} {side} the grange's"
        fix = "set the clock that is wrong: a call is good for a minute from when it is signed"
    said = f"The {there or called()} turns this app away: {why}." + (f" What puts it right: {fix}." if fix else "")
    return GrangeError("refused", said, RETRY if reason in PASSING else RETRY_DOWN, why, fix)


def _apart(data: dict) -> str:
    """How far apart the two clocks are, from a refusal that gives both times."""
    signed, theirs = _moment(data.get("signed_at")), _moment(data.get("grange_clock"))
    seconds = abs(theirs - signed) // 1000 if signed and theirs else 0
    return f"{seconds // 60} minutes" if seconds >= 120 else f"{seconds} seconds" if seconds else "over a minute"


class Watch(threading.Thread):
    """Keeps asking the grange, from a thread of its own, and hands on what it learns:
    `on_reading` gets each answer, `on_error` each failure, and `on_lost` is told, once,
    when a grange that was answering has been silent for GRACE: what it last said is not
    to be believed any longer. All three are called on this thread.

    That minute is kept here and nowhere else. It runs from the first failure after an
    answer, on the clock that stands still while the computer sleeps, and when it ends the
    grange is asked once more before anything is said: so a question is always due at
    its end, whatever the failures before it asked to wait.

    An answer's cursor goes with the next question, so that one is held until the picture
    changes. After a failure the next question comes when the error says it is worth it,
    and carries no cursor: whatever is there then is news. A grange that was answering and
    has stopped is asked sooner than that, every RETRY_SOON seconds for GRACE: it may be
    restarting. Trouble that goes on
    past that, or on a port where no grange ever answered, is asked about less and less
    often: each try that fails waits twice as long as the one before, RETRY_MOST at the
    most. It may be something else that listens there, and that is not to be asked every
    quarter of a minute for as long as the app runs. `stop` ends it at once, a held
    question included.

    A grange that shows a key nobody has confirmed is looked at again too, though nothing is
    asked there until a person has seen to it, and then there is another watch. Until then it
    may be given a new key, or stop, or turn out to have been something else on its port; and
    what the person is shown to compare has to be what is there.

    It is the grange that sets the pace, by holding a question until it has news. Should
    whatever answers on its port not hold them (it need not be a grange at all), the
    questions are still SPACING apart, not one on the heels of the last."""

    def __init__(self, grange: Grange, on_reading: Callable[[Reading], None],
                 on_error: Callable[[GrangeError], None], on_lost: Callable[[], None] = lambda: None) -> None:
        super().__init__(name="grange-watch", daemon=True)
        self.grange = grange
        self.on_reading = on_reading
        self.on_error = on_error
        self.on_lost = on_lost
        self.stopped = threading.Event()

    def run(self) -> None:
        cursor: int | None = None
        answering = False                 # its last try was answered
        lost_at: float | None = None      # when a grange that was answering first failed to
        told = False                      # that it is lost has been said, for this time it was
        troubled = 0                      # tries in a row that ended in trouble
        while not self.stopped.is_set():
            wait, asked_at = 0.0, now()
            try:
                try:
                    reading = self.ask(cursor)
                except GrangeError as e:
                    if e.kind == "closed":
                        return
                    at = now()
                    if answering:
                        answering, lost_at, told = False, at, False
                    cursor, wait = None, e.retry
                    left = GRACE - (at - lost_at) if lost_at is not None else 0.0
                    if left > 0:
                        # Its minute: asked often (unless it has said it is out of date, and
                        # for how long to leave it), and asked when the minute ends, whatever
                        # it asked to wait. None of these tries counts toward the longer
                        # waits: those begin at their beginning once the minute is over.
                        if e.kind in ("down", "plain", "changed", "refused", "trouble"):
                            wait = min(wait, RETRY_SOON)
                        wait, troubled = min(wait, left), 0
                    else:
                        troubled = troubled + 1 if e.kind == "trouble" else 0
                        if troubled > 1:
                            wait = min(wait * 2 ** min(troubled - 1, 16), RETRY_MOST)
                    self.on_error(e)
                    if lost_at is not None and left <= 0 and not told:
                        told = True
                        self.on_lost()
                else:
                    answering, lost_at, troubled = True, None, 0
                    cursor = reading.cursor
                    self.on_reading(reading)
                    wait = max(0.0, SPACING - (now() - asked_at))
            except Exception:                       # a mistake in what was handed the news: it is
                log.exception("watching the agent-grange failed")    # logged, and the watch goes on
                cursor, wait = None, RETRY_DOWN
            if wait and self.stopped.wait(wait):
                return

    def ask(self, cursor: int | None) -> Reading:
        """One question. Whatever goes wrong is a GrangeError: a failure nobody foresaw is
        logged and handed on as trouble, so that the app knows the grange is not answering
        and does not go on showing what it last said as if it were."""
        try:
            return self.grange.read(after=cursor)
        except GrangeError:
            raise
        except Exception as e:
            log.exception("asking the agent-grange failed")
            raise GrangeError("trouble", f"Asking the {self.grange.called} failed ({type(e).__name__}).",
                              RETRY_DOWN) from None

    def stop(self) -> None:
        self.stopped.set()
        self.grange.close()
