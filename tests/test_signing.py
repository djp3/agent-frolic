# Copyright (C) 2026 Don Patterson
# SPDX-License-Identifier: GPL-3.0-or-later
"""What signs the calls to a grange (signing.py): the key the settings name, opened with the
passphrase the system's store keeps, and with no key but a read-only agent's.

The store here is the stand-in every test has (conftest.py's MemoryKeychain)."""
import base64
import os
from pathlib import Path

import pytest

import keychain
import signing
import signkey
from test_signkey import OTHER, PASSPHRASE, PEM, a_folder, an_entry, checks, der, pem_of, private_key_info


class Refusing:
    """A store that is locked, or whose dialog the user turned away."""

    def __init__(self):
        self.asked = []

    def get_password(self, service, name):
        self.asked.append(("get", name))
        raise RuntimeError("locked")

    def set_password(self, service, name, value):
        self.asked.append(("set", name))
        raise RuntimeError(f"locked, and {value} was not kept")


def signer(path, wall=lambda: 1798362000.5, before=None) -> signing.Signer:
    return signing.Signer(str(path), wall=wall, before=before)


def kept(store) -> dict:
    return {name: value for (_, name), value in store.items.items()}


def test_with_no_key_file_named_nothing_is_signed_and_nothing_is_asked_of_the_store():
    store = Refusing()
    keychain.use(store)
    none = signer("")
    assert none.status.state == "none" and none.open().state == "none" and none.open("a passphrase").state == "none"
    assert none.headers("GET", "/v1/agents") == {} and store.asked == []
    assert signer("   ").status.state == "none"


def test_a_key_file_that_is_named_is_unopened_until_it_is_tried(tmp_path):
    path = a_folder(tmp_path, an_entry())
    waiting = signer(path)
    assert (waiting.status.state, waiting.status.key_file) == ("unopened", str(path))
    assert waiting.headers("GET", "/v1/agents") == {}


def test_a_passphrase_that_is_typed_opens_the_key_and_is_kept_for_the_next_start(tmp_path, isolated):
    path = a_folder(tmp_path, an_entry(group="staging", serial=4))
    first = signer(path)
    assert first.open().state == "locked" and first.status.words == "it needs its passphrase"
    said = first.open(PASSPHRASE)
    assert (said.state, said.words, said.agent, said.group, said.key_serial) == ("ready", "", "mira-reader", "staging", 4)
    assert said.kept and kept(isolated) == {signing.secret_name(path): PASSPHRASE}
    again = signer(path)                                           # the app, started again
    assert again.open().state == "ready" and again.status.kept and again.status.agent == "mira-reader"


def test_a_call_is_signed_by_this_computers_clock_in_milliseconds(tmp_path):
    key = signer(a_folder(tmp_path, an_entry()))
    key.open(PASSPHRASE)
    headers = key.headers("GET", "/v1/agents?after=9&wait=1")
    assert headers["Grange-Signed-At"] == "1798362000500" and headers["Grange-Signer-Kind"] == "read_only_agent"
    text = signkey.call_text(signkey.entry(an_entry()), 1798362000500, "GET", "/v1/agents?after=9&wait=1")
    assert checks(signkey.read(PEM, PASSPHRASE).public, base64.b64decode(headers["Grange-Signature"]), text)


def test_a_passphrase_that_is_not_the_keys_is_not_kept(tmp_path, isolated):
    wrong = signer(a_folder(tmp_path, an_entry()))
    assert (wrong.open("not it").state, wrong.status.words) == ("locked", "that is not its passphrase")
    assert not isolated.items and wrong.headers("GET", "/v1/agents") == {}


def test_a_kept_passphrase_that_is_another_files_is_said_and_the_right_one_takes_its_place(tmp_path, isolated):
    path = a_folder(tmp_path, an_entry())
    keychain.put(signing.secret_name(path), "the one before")
    stale = signer(path)
    assert stale.open().state == "locked" and stale.status.words == "the passphrase kept in your Keychain is not this file's"
    assert stale.open(PASSPHRASE).state == "ready" and kept(isolated) == {signing.secret_name(path): PASSPHRASE}


def test_a_key_with_no_passphrase_on_it_opens_without_the_store_being_asked(tmp_path):
    store = Refusing()
    keychain.use(store)
    plain = pem_of(private_key_info(der(0x80, bytes(range(32)))))
    open_key = signer(a_folder(tmp_path, an_entry(public=signkey.read(plain).public), key=plain))
    assert (open_key.open().state, open_key.status.kept) == ("ready", False) and store.asked == []


@pytest.mark.parametrize("entries, kind", [
    ((), "no entry"), ((an_entry(kind="lead_agent", agent="mira-web"),), "lead agent's"),
    ((an_entry(public=OTHER),), "no entry")])
def test_a_key_that_is_not_a_read_only_agents_signs_nothing_and_its_passphrase_is_not_kept(tmp_path, isolated,
                                                                                           entries, kind):
    """It opens, so the passphrase was right, and it is still not kept: the store holds the
    passphrase of no key the app will not sign with."""
    path = a_folder(tmp_path, *entries)
    turned = signer(path)
    said, misfit = turned.open(PASSPHRASE), signkey.misfit(signkey.load(path, PASSPHRASE))
    assert (said.state, said.words, misfit.kind) == ("problem", str(misfit), kind)
    assert turned.headers("GET", "/v1/agents") == {} and not isolated.items and (said.agent, said.group) == ("", "")


def test_a_file_that_is_no_key_file_is_a_problem_with_the_key_readers_words(tmp_path):
    store = Refusing()
    keychain.use(store)
    missing = signer(tmp_path / "nowhere-private.pem")
    assert (missing.open().state, missing.status.words) == ("problem", "there is no such file")
    (tmp_path / "notes-private.pem").write_text("not a key")
    notes = signer(tmp_path / "notes-private.pem")
    assert notes.open(PASSPHRASE).state == "problem" and "PEM" in notes.status.words and store.asked == []


def test_a_store_that_gives_nothing_and_takes_nothing_is_said_and_the_key_opens_all_the_same(tmp_path, caplog):
    keychain.use(Refusing())
    key = signer(a_folder(tmp_path, an_entry()))
    assert (key.open().state, key.status.words) == ("locked", "the Keychain did not give up its passphrase")
    said = key.open(PASSPHRASE)
    assert (said.state, said.kept) == ("ready", False)
    assert said.words == "the Keychain did not take its passphrase, which is asked for at the next start"
    assert key.headers("GET", "/v1/agents") and PASSPHRASE not in caplog.text


@pytest.mark.parametrize("gives", ["an error", "nothing"])
def test_a_key_that_is_open_stays_so_when_the_store_does_not_give_its_passphrase_again(tmp_path, isolated, gives):
    path = a_folder(tmp_path, an_entry())
    first = signer(path)
    assert first.open(PASSPHRASE).kept
    held = dict(isolated.items)
    isolated.items.clear()                                        # as when its dialog is turned away
    if gives == "an error":
        keychain.use(Refusing())
    waiting = signer(path, before=first)                          # named again, and again before that one was opened
    again = signer(path, before=waiting)
    said = again.open()
    assert (said.state, said.agent, said.kept) == ("ready", "mira-reader", True) and again.headers("GET", "/v1/agents")
    assert said.words == "it was open already, and the Keychain did not give up its passphrase again"
    keychain.use(isolated)
    isolated.items.update(held)
    last = signer(path, before=again)
    assert (last.open().state, last.status.words) == ("ready", "")  # it gives it: nothing is amiss any more


def test_a_key_that_is_open_is_not_kept_in_use_for_another_file_or_against_what_the_file_says(tmp_path, isolated):
    path = a_folder(tmp_path, an_entry())
    first = signer(path)
    first.open(PASSPHRASE)
    copy = tmp_path / "copy-private.pem"
    copy.write_bytes(path.read_bytes())
    assert signer(copy, before=first).open().words == "it needs its passphrase"
    assert signer(path, before=first).open("not it").words == "that is not its passphrase"
    keychain.put(signing.secret_name(path), "the one before")     # the file was made anew, under another passphrase
    assert signer(path, before=first).open().words == "the passphrase kept in your Keychain is not this file's"
    path.unlink()
    assert signer(path, before=first).open().words == "there is no such file"


def test_a_key_that_stops_being_usable_stops_signing(tmp_path):
    key = signer(a_folder(tmp_path, an_entry()))
    assert key.open(PASSPHRASE).state == "ready" and key.headers("GET", "/v1/agents")
    (tmp_path / "mira-reader-entry-1.json").unlink()
    assert key.open().state == "problem" and key.headers("GET", "/v1/agents") == {}


def test_the_name_a_passphrase_is_kept_under_says_nothing_of_the_file(tmp_path):
    one, other = signing.secret_name(tmp_path / "mira-reader-private.pem"), signing.secret_name(tmp_path / "b.pem")
    assert one != other and one == signing.secret_name(tmp_path / "x" / ".." / "mira-reader-private.pem")
    assert one.startswith("grange-key/") and "mira" not in one and len(one) == len("grange-key/") + 32
    keychain.put(signing.secret_name(Path("barn\ud800.pem")), "x")  # a name no file has still makes one the store takes


def test_a_key_file_named_from_the_home_folder_is_found_there(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    a_folder(tmp_path, an_entry())
    assert signing.key_path("~/mira-reader-private.pem") == tmp_path / "mira-reader-private.pem"
    assert signer("~/mira-reader-private.pem").open(PASSPHRASE).state == "ready"
    assert signing.key_path("~nobody-of-that-name/k.pem") == Path("~nobody-of-that-name/k.pem")


def test_a_key_file_named_without_its_folder_gets_it(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    keys = tmp_path / "keys"
    keys.mkdir()
    monkeypatch.chdir(keys)
    here = os.getcwd()
    assert signing.key_whole("k.pem") == signing.key_whole("./k.pem") == os.path.join(here, "k.pem")
    assert signing.key_whole("../k.pem") == os.path.join(os.path.dirname(here), "k.pem")
    for whole in ("", "/somewhere/k.pem", "~/k.pem"):            # these mean the same from anywhere
        assert signing.key_whole(whole) == whole
    keys.rmdir()
    assert signing.key_whole("k.pem") == "k.pem"                 # there is no folder to give it
