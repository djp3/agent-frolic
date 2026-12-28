# Copyright (C) 2026 Don Patterson
# SPDX-License-Identifier: GPL-3.0-or-later
"""
What signs the calls to a grange: the key the settings name, opened once, and held while the app
runs.

A grange of agent-grange 1.3.0 or later answers no call that is not signed. agent-frolic signs as
a read-only agent, with the key in the file the settings name (Settings.grange_key_file) and with
no other kind of key: signkey.py opens the file, finds the entry file beside it that says whose
key it is, and turns away a key that is not a read-only agent's. A Signer is that key and what
became of opening it. Its `status` is what the setup says of it, and `headers` signs one call.

The key's file is under a passphrase. It is typed once, in the setup, and kept from then on in the
system's own store for secrets (keychain.py), under a name made from where the file is. It is in
no file of the app's, and it is never logged.

`open` reads files, and may wait on that store, which may be asking the user: it is never called
on the thread that draws. `headers` only signs, and may be called from any thread.

agent-grange-viz has the same (its signing.py); what differs is the store, and what is done when
the store does not give up a passphrase again.
"""
from __future__ import annotations

import hashlib
import os
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import keychain
import signkey

ASKING = ("locked", "wrong passphrase")  # the two ways a key file says it wants a passphrase it was not given


@dataclass(frozen=True)
class Signing:
    """What became of the key. `state` is "none" (no key file is named, and the calls go
    unsigned), "unopened" (it has not been tried yet), "ready", "locked" (it wants a passphrase
    it was not given) or "problem" (it cannot be used); `words` says why, in a few words."""
    state: str
    words: str = ""
    key_file: str = ""            # as the settings name it
    agent: str = ""               # whose key it is, by the entry file beside it: the read-only agent's id,
    group: str = ""               # its group,
    key_serial: int = 0           # and the key's serial
    kept: bool = False            # its passphrase is in the system's store, and opens it at the next start


def key_path(named: str) -> Path:
    """The file a setting names, with ~ as the user's home. Never raises."""
    try:
        return Path(named).expanduser()
    except RuntimeError:                # ~name, for a user this computer does not have: as it is written
        return Path(named)


def key_whole(named: str) -> str:
    """The same name, good wherever the app is started: one that says no folder to start from
    (k.pem, keys/k.pem) is in the folder the app runs in now, and gets that folder. One with ~
    stays as it is. Never raises."""
    try:
        return named if not named or key_path(named).is_absolute() else os.path.abspath(named)
    except OSError:                     # the folder the app runs in is gone
        return named


def secret_name(path: Path) -> str:
    """The name a key file's passphrase is kept under: made from where the file is, so that an
    app given another key file keeps both, and says nothing of either."""
    where = os.path.abspath(path).encode("utf-8", "surrogatepass")
    return keychain.GRANGE_KEY + hashlib.sha256(where).hexdigest()[:32]


class Signer:
    """The key in one file, or in none (""). Another file is another Signer's. `before` is the
    Signer this one takes over from: where it has the same file open, its key is not given up
    because the store does not say the passphrase a second time."""

    def __init__(self, key_file: str = "", wall: Callable[[], float] = time.time,
                 before: Signer | None = None) -> None:
        self.key_file = key_file.strip()
        self._wall = wall
        self._before = before if before is not None and before.key_file == self.key_file != "" else None
        self._lock = threading.Lock()
        self._key: signkey.Key | None = None
        self._status = Signing("unopened" if self.key_file else "none", key_file=self.key_file)

    @property
    def status(self) -> Signing:
        with self._lock:
            return self._status

    def _is(self, state: str, words: str = "", key: signkey.Key | None = None, kept: bool = False) -> Signing:
        entry = key.entry if key is not None else None
        whose = (entry.agent, entry.group, entry.key_serial) if entry is not None else ("", "", 0)
        with self._lock:
            self._key, self._before = key if state == "ready" else None, None
            self._status = Signing(state, words, self.key_file, *whose, kept)
            return self._status

    def _opened(self) -> tuple[signkey.Key, bool] | None:
        """The key where the file is open already, here or in the Signer before this one, and
        whether its passphrase is in the store."""
        with self._lock:
            key, kept, before = self._key, self._status.kept, self._before
        return (key, kept) if key is not None else before._opened() if before is not None else None

    def open(self, passphrase: str = "") -> Signing:
        """Open the key file, and say what came of it. With a passphrase, it is the one just
        typed: when it opens a key that can be used, it is kept in the system's store. With
        none, the file is tried as it is, and if it wants one the store is asked for the one
        it keeps; where the store gives none, a key that is open already stays in use. A key
        that opens is still turned away when it is not a read-only agent's (signkey.misfit),
        and its passphrase is then not kept. Never raises."""
        if not self.key_file:
            return self._is("none")
        path, store = key_path(self.key_file), keychain.store_name()
        try:
            key = signkey.load(path, passphrase)
            kept = False
        except signkey.KeyProblem as problem:
            if passphrase or problem.kind != "locked":
                return self._is("locked" if problem.kind in ASKING else "problem", str(problem))
            held, words = None, "it needs its passphrase"
            try:
                held = keychain.get(secret_name(path))
            except keychain.KeychainError:              # locked, or the user turned its dialog away
                words = f"the {store} did not give up its passphrase"
            if held is None:
                opened = self._opened()
                if opened is None:
                    return self._is("locked", words)
                return self._is("ready", f"it was open already, and the {store} did not give up its passphrase again",
                                *opened)
            try:
                key = signkey.load(path, held)
            except signkey.KeyProblem as again:
                if again.kind not in ASKING:
                    return self._is("problem", str(again))
                return self._is("locked", f"the passphrase kept in your {store} is not this file's")
            kept = True
        misfit = signkey.misfit(key)
        if misfit is not None:
            return self._is("problem", str(misfit))
        if passphrase:
            try:
                keychain.put(secret_name(path), passphrase)
                kept = True
            except keychain.KeychainError:              # the key is open all the same
                return self._is("ready", f"the {store} did not take its passphrase, which is asked for at the "
                                         "next start", key)
        return self._is("ready", "", key, kept)

    def headers(self, method: str, target: str, body: bytes | None = None) -> dict[str, str]:
        """The headers that sign one call (signkey.call_headers), by this computer's clock; none
        while there is no key to sign with."""
        with self._lock:
            key = self._key
        return {} if key is None else signkey.call_headers(key, int(self._wall() * 1000), method, target, body)
