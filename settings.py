# Copyright (C) 2026 Don Patterson
# SPDX-License-Identifier: GPL-3.0-or-later
"""
User settings for agent-frolic, persisted as settings.json next to the code, or, in the
packaged app, where the platform says (apppaths.py; AGENT_FROLIC_SETTINGS names another
path). Add a setting by adding a field with a default; unknown or malformed keys in the file
are ignored so an old file never breaks startup.

Which grange the team's agents are read from is set here: its address and its port, 127.0.0.1:7788
until another is given. One run can be given another without the file being touched, in the
environment, in the words agent-farm and agent-grange-viz take for theirs:

    AGENT_FROLIC_GRANGE=192.168.1.20          another address, the port as the file has it
    AGENT_FROLIC_GRANGE=192.168.1.20:17981    another address and another port
    AGENT_FROLIC_GRANGE=:17981                another port, the address as the file has it
    AGENT_FROLIC_GRANGE=[fd7a::5]:7788        an IPv6 address is in brackets before a port

The fingerprint a person confirmed for each grange is kept here too, by its address and port, so
that one is asked about once, whichever way the grange was named.

Nothing secret belongs here. Tokens are in the system's store for them (keychain.py), and so is
the passphrase of the key the calls to a grange are signed with: the name of that key's file is
all this one has of it. The repos are in their own file (repos.py).
"""
from __future__ import annotations

import json
import logging
import os
from dataclasses import asdict, dataclass, field, fields
from typing import ClassVar, Mapping
from pathlib import Path

import address
import grange_tls
from apppaths import data_dir, write_json

log = logging.getLogger("agent_frolic.settings")

DEFAULT_PATH = data_dir() / "settings.json"
GRANGE_ENV = "AGENT_FROLIC_GRANGE"  # names the grange to ask, for one run: an address, an address and a
                                    # port, or a colon and a port (address.parse)


@dataclass
class Settings:
    webhooks: bool = False          # receive GitHub webhooks through an ngrok tunnel while the app is open
    ngrok_domain: str = ""          # the ngrok domain the tunnel uses: "your-name.ngrok-free.dev"
    poll_minutes: int = 5           # minutes between two reads of a repository on its timer (1 to POLL_MOST).
                                    # One GitHub sends webhooks for, with nothing amiss, is read every
                                    # Frolic.SAFETY_POLLS times that (Frolic.period)

    grange_host: str = "127.0.0.1"  # where the agent-grange is: an IP address or a host's name. The
                                    # one on this computer until another is named
    grange_port: int = 7788         # and the port it listens on there: GRANGE_PORT in its .env
    grange_tls_keys: dict = field(default_factory=dict)     # the TLS key each grange is held to: its address
                                    # and port, as address.written() has them, and the hash of the key, its
                                    # fingerprint, that a person confirmed for it (grange_tls.py). A grange
                                    # that is not here is sent nothing. agent-farm keeps the same, by this name
    grange_key_file: str = ""       # the file of the read-only agent's private key the calls to it are
                                    # signed with (signkey.py); "": none, and no call is made

    POLL_MOST: ClassVar[int] = 24 * 60
    KEY_FILE_MOST: ClassVar[int] = 1024     # characters of a key file's name that are kept

    @classmethod
    def path(cls) -> Path:
        return Path(os.environ.get("AGENT_FROLIC_SETTINGS") or DEFAULT_PATH)

    @classmethod
    def load(cls) -> "Settings":
        s = cls()
        p = cls.path()
        try:
            data = json.loads(p.read_text())
        except FileNotFoundError:
            return s
        except Exception as e:
            log.warning("could not read %s: %r (using defaults)", p, e)
            return s
        if not isinstance(data, dict):
            return s
        for f in fields(cls):
            if f.name in data and type(data[f.name]) is type(getattr(s, f.name)):
                setattr(s, f.name, data[f.name])
        kept = max(1, min(s.poll_minutes, cls.POLL_MOST))   # 0 would poll every second: the hourly
        if kept != s.poll_minutes:                           # allowance gone in minutes
            log.warning("poll_minutes %d in %s is out of range; using %d", s.poll_minutes, p, kept)
            s.poll_minutes = kept
        usual = cls()
        if address.port_of(s.grange_port) is None:
            log.warning("grange_port %d in %s is not a port; using %d", s.grange_port, p, usual.grange_port)
            s.grange_port = usual.grange_port
        host = address.host_of(s.grange_host)                # as it is kept: a name in lower case
        if host is None:                                     # what it holds is not written out: it may be anything
            log.warning("grange_host in %s is not %s; using %s", p, address.ADDRESS_WORDS, usual.grange_host)
        s.grange_host = host or usual.grange_host
        s.grange_tls_keys = _tls_keys(s.grange_tls_keys, p)
        s.grange_key_file = key_file_of(s.grange_key_file) or ""
        return s

    def save(self) -> bool:
        """Write them to the file. False when it could not be written: the log says why, and the
        file is as it was."""
        return write_json(self.path(), asdict(self))


def _tls_keys(saved: dict, path: Path) -> dict[str, str]:
    """What the settings file holds of the granges' fingerprints, with each address as it is
    looked up. An entry that is not an address, a port and a key's hash is left out, and the
    log says that one was: the grange it was meant for is asked about again, and never sent to
    on half an entry."""
    out = {}
    for where, held in saved.items():
        try:
            host, port = address.parse(where)
        except ValueError:
            host = port = None
        if host is None or port is None or not grange_tls.is_hash(held):
            log.warning("grange_tls_keys in %s has an entry that is not an address, a port and a key's hash "
                        "(sha256: and 64 digits); it is passed over", path)
            continue
        out[address.written(host, port)] = held
    return out


def key_file_of(text: str) -> str | None:
    """The name of a key file as it is kept: what was typed, without the space around it. None
    for what is no name of a file: too long, or with a character in it that is not seen. ""
    names none."""
    name = text.strip()
    return None if len(name) > Settings.KEY_FILE_MOST or any(ord(c) < 32 or ord(c) == 127 for c in name) else name


def grange_named(environ: Mapping[str, str] | None = None) -> tuple[str | None, int | None]:
    """(address, port) as AGENT_FROLIC_GRANGE names them, each None where it names none. Both
    are None when it is not set, and when what it holds names no grange: the log says so, and
    nothing is taken from half of it."""
    text = (os.environ if environ is None else environ).get(GRANGE_ENV, "").strip()
    if not text:
        return None, None
    try:
        return address.parse(text)
    except ValueError as why:                                # what it holds is not written out either
        log.warning("%s does not name a grange (%s); using the settings", GRANGE_ENV, why)
        return None, None
