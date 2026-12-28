# Copyright (C) 2026 Don Patterson
# SPDX-License-Identifier: GPL-3.0-or-later
"""The encrypted connection to a grange and the key it is held to (agent-grange's requirements,
5.8, from release 1.5.0): that a grange is sent nothing unless it shows the key a person
confirmed for it, and what is said of one that does not. The granges are our own, on free ports
of this computer, with keys made for the run."""
import hashlib
import logging
import socket
import ssl
import threading
import time
import types

import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import Encoding
from OpenSSL import SSL

import grange
import grange_tls
from grange import Grange, Watch
from settings import Settings
from test_grange import PICTURE, Signs, a_grange, answering, failure, free_port, serve      # noqa: F401 (serve: a fixture)
from tls_impostor import Impostor
from tls_standins import HELD, TLS, TlsKey
from tls_standins import serve as encrypted

OTHER = "sha256:" + "0" * 64


@pytest.fixture
def server():
    """A server that does one thing with each connection it is given, and what it was sent."""
    made = []

    def make(serving):
        listening, got = socket.create_server(("127.0.0.1", 0)), []

        def run():
            while True:
                try:
                    sock, _ = listening.accept()
                except OSError:
                    return
                with sock:
                    try:
                        serving(sock, got)
                    except (OSError, SSL.Error):
                        pass

        threading.Thread(target=run, daemon=True).start()
        made.append(listening)
        return listening.getsockname()[1], got

    yield make
    for listening in made:
        listening.close()


def ended(stand_in) -> int:
    """How many connections the stand-in was made, once the first of them has ended there too."""
    end = time.monotonic() + 5
    while not stand_in.server.over and time.monotonic() < end:
        time.sleep(0.01)
    return stand_in.server.over


# ---- the key a grange is held to -----------------------------------------------------------

def test_the_hash_is_of_the_keys_1312_bytes_and_not_of_the_certificate():
    """As agent-grange's R5.51 has it: the bytes that follow this head in the certificate."""
    der = TLS.certificate.public_bytes(Encoding.DER)
    at = der.index(bytes.fromhex("30820532300b06096086480165030403110382052100")) + 22
    assert TLS.hash == "sha256:" + hashlib.sha256(der[at:at + 1312]).hexdigest()
    assert len(TLS.hash) == 71 and grange_tls.is_hash(TLS.hash)
    assert not any(map(grange_tls.is_hash, ("", TLS.hash[7:], TLS.hash.upper(), TLS.hash + "0", None, 7)))


def test_a_grange_that_shows_the_key_confirmed_for_it_is_asked(serve):                      # noqa: F811
    stand_in = serve(answering(PICTURE))
    assert a_grange(stand_in.port).read().cursor == 9124
    assert stand_in.asked == ["/v1/agents"] and stand_in.came_with[0]["Grange-Signer-Id"] == "mira-frolic"


class Counts(Signs):
    """A key that keeps count of what it was asked to sign."""
    asked = 0

    def headers(self, *args):
        self.asked += 1
        return super().headers(*args)


def test_a_grange_whose_key_nobody_has_confirmed_is_sent_nothing_and_its_key_is_said(serve):       # noqa: F811
    stand_in, key = serve(answering(PICTURE)), Counts()
    wrong = failure(a_grange(stand_in.port, signer=key, held="").read)
    assert (wrong.kind, wrong.shown) == ("unconfirmed", HELD)
    assert wrong.said == ("The agent-grange on this Mac shows a fingerprint that nobody has confirmed yet, and nothing "
                          f"is sent to it: {HELD}")
    assert ended(stand_in) == 1 and stand_in.asked == [], "it proved its key, and was sent nothing"
    assert key.asked == 0, "and nothing was signed for it"


def test_a_grange_that_shows_another_key_than_the_one_confirmed_is_sent_nothing(serve):            # noqa: F811
    stand_in, key = serve(answering(PICTURE)), Counts()
    wrong = failure(a_grange(stand_in.port, signer=key, held=OTHER).read)
    assert (wrong.kind, wrong.shown) == ("changed", HELD)
    assert wrong.said == ("The agent-grange on this Mac shows another fingerprint than the one confirmed for it, and "
                          f"nothing is sent to it. Confirmed: {OTHER}. Shown now: {HELD}")
    assert ended(stand_in) == 1 and stand_in.asked == [] and key.asked == 0


def test_a_grange_is_held_to_its_key_with_no_key_here_to_sign_with_too(serve):                     # noqa: F811
    """So that its fingerprint can be seen to while a key is still being made."""
    stand_in = serve(answering(PICTURE))
    assert failure(Grange(stand_in.port).read).kind == "unconfirmed"
    assert failure(Grange(stand_in.port, held=OTHER).read).kind == "changed"
    assert failure(Grange(stand_in.port, held=HELD).read).kind == "unsigned"


def addresses(monkeypatch, *ports) -> None:
    """The system's lookup, stood in for: a name whose addresses lead to these ports here."""
    monkeypatch.setattr(grange.socket, "getaddrinfo", lambda *args, **kwargs: [
        (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", ("127.0.0.1", port)) for port in ports])


@pytest.mark.parametrize("first", ["says nothing", "shows another key", "speaks plain HTTP", "hangs up", "is shut"])
def test_a_name_whose_first_address_is_not_the_confirmed_grange_is_reached_at_its_second(
        serve, server, monkeypatch, first):                                                        # noqa: F811
    stand_in, sent = serve(answering(PICTURE)), []
    if first == "shows another key":
        port = serve(answering(PICTURE), key=TlsKey()).port
    elif first == "is shut":
        port = free_port()
    else:
        def serving(sock, got):
            got.append(sock.recv(65536))
            if first == "says nothing":
                time.sleep(1.5)
            elif first == "speaks plain HTTP":
                sock.sendall(b"HTTP/1.0 400 Bad Request\r\n\r\n")
        port, sent = server(serving)
    monkeypatch.setattr(grange, "SHAKE", 0.5)
    addresses(monkeypatch, port, stand_in.port)
    assert a_grange(7788, "two.example").read().cursor == 9124
    assert all(b"GET" not in part and b"Grange-" not in part for part in sent), "the start of a handshake, and no more"


def test_a_name_none_of_whose_addresses_is_the_confirmed_grange_says_what_tells_the_most(
        serve, server, monkeypatch):                                                               # noqa: F811
    a, b = (serve(answering(PICTURE), key=TlsKey()) for _ in range(2))
    web, _ = server(lambda sock, got: sock.sendall(b"HTTP/1.0 400 Bad Request\r\n\r\n"))
    nothing = free_port()

    def said(*ports, held=HELD):
        addresses(monkeypatch, *ports)
        wrong = failure(a_grange(7788, "two.example", held=held).read)
        return wrong.kind, wrong.shown

    changed = ("changed", a.server.key.hash)
    assert said(web, a.port) == said(a.port, web) == said(a.port, nothing) == said(nothing, a.port) == changed
    assert said(web, nothing) == said(nothing, web) == ("plain", "")
    made = b.server.over
    assert said(a.port, b.port, held="") == ("unconfirmed", a.server.key.hash)
    assert b.server.over == made, "with none confirmed, the first one shown is the one to ask about"


def test_every_connection_is_held_to_the_key_and_not_the_first_alone(serve, monkeypatch):          # noqa: F811
    """The grange's key changes between two questions, and then the first one is back: nothing is
    asked meanwhile, and the watch goes on by itself."""
    monkeypatch.setattr(grange, "RETRY_SOON", 0.05)
    monkeypatch.setattr(grange, "SPACING", 0)
    seen = []

    def answer(path):
        if len(stand_in.asked) == 1:
            stand_in.server.key = TlsKey()
        elif len(stand_in.asked) > 2:
            stand_in.hold.wait(20)
        return 200, {}, PICTURE

    def wrong(e):
        seen.append((e.kind, e.shown == stand_in.server.key.hash, len(stand_in.asked)))
        if len(seen) == 3:
            stand_in.server.key = TLS

    stand_in = serve(answer)
    readings = []
    watch = Watch(a_grange(stand_in.port), readings.append, wrong)
    watch.start()
    end = time.monotonic() + 10
    while len(readings) < 2 and time.monotonic() < end:
        time.sleep(0.01)
    watch.stop()
    watch.join(5)
    assert len(readings) == 2 and seen == [("changed", True, 1)] * 3


class Soon(Grange):
    """A grange that is asked again at once, whatever went wrong."""

    def read(self, *args, **kwargs):
        try:
            return super().read(*args, **kwargs)
        except grange.GrangeError as e:
            e.retry = 0.02
            raise


def test_a_key_nobody_has_confirmed_is_looked_at_again_so_that_the_one_shown_is_the_one_there(serve):  # noqa: F811
    """The grange is given a new key before anybody has confirmed the first, and then it stops."""
    first, second, wrong = TlsKey(), TlsKey(), []
    stand_in = serve(answering(PICTURE), key=first)
    watch = Watch(Soon(stand_in.port, signer=Signs()), lambda reading: None, lambda e: wrong.append((e.kind, e.shown)))
    watch.start()

    def comes(what):
        end = time.monotonic() + 10
        while (not wrong or wrong[-1] != what) and time.monotonic() < end:
            time.sleep(0.01)
        return wrong[-1] == what

    assert comes(("unconfirmed", first.hash))
    stand_in.server.key = second
    assert comes(("unconfirmed", second.hash))
    stand_in.server.shutdown()
    stand_in.server.server_close()
    assert comes(("down", ""))
    watch.stop()
    watch.join(5)
    assert not watch.is_alive() and stand_in.asked == [], "and nothing was ever asked there"


def test_a_copy_of_a_granges_certificate_is_no_use_without_its_key():
    """The certificate is no secret: any caller is shown it. Whoever shows it has to sign the
    handshake with the key it carries, which is checked though the certificate is not."""
    impostor = Impostor(TLS.certificate, TlsKey().key)
    wrong = failure(a_grange(impostor.port).read)
    impostor.close()
    assert impostor.answer == 21, "it was told no, in the handshake"
    assert (wrong.kind, wrong.said) == ("trouble", "The agent-grange on this Mac made no encrypted connection (the "
                                                   "encrypted connection failed: bad signature).")


@pytest.mark.parametrize("held", [HELD, ""], ids=["confirmed", "not confirmed"])
def test_a_grange_with_the_right_key_over_a_classical_key_exchange_is_sent_nothing(held):
    """One built or set up wrong, since a grange takes the post-quantum one alone. Nobody is asked
    to confirm such a one either."""
    impostor = Impostor(TLS.certificate, TLS.key)                   # it knows X25519 and no other
    wrong = failure(a_grange(impostor.port, held=held).read)
    impostor.close()
    assert wrong.kind == "trouble" and "its key exchange is not the post-quantum one that a grange takes" in wrong.said
    assert impostor.answer == 20, "the handshake was good, and that was all it got"


def test_the_connection_is_tls_1_3_with_the_exchange_a_grange_takes(server):
    def serving(sock, got):
        over = encrypted(sock)
        got.append((over._tls.get_protocol_version_name(), over._tls.get_group_name(), over._tls.get_servername()))

    port, got = server(serving)
    failure(a_grange(port, "localhost").read)
    assert got == [("TLSv1.3", "X25519MLKEM768", None)], "and the name asked for is not sent in the clear"


# ---- what is no grange, or an older one ----------------------------------------------------

def test_a_grange_that_speaks_plain_http_is_told_nothing_and_there_is_no_going_back_to_it(server):
    """One from before 1.5.0: it takes the start of a handshake for a bad request."""
    port, got = server(lambda sock, got: (got.append(sock.recv(65536)),
                                          sock.sendall(b"HTTP/1.0 400 Bad Request\r\n\r\n")))
    wrong = failure(a_grange(port).read)
    assert (wrong.kind, wrong.retry, wrong.fix) == ("plain", grange.RETRY_DOWN, "make update")
    assert wrong.said == ("The agent-grange on this Mac does not speak TLS, and nothing is sent to it. It is older than "
                          "release 1.5.0, or that is not a grange's port. To update it, in its folder: make update")
    [hello] = got
    assert hello[0] == 0x16 and not any(word in hello for word in (b"HTTP", b"GET", b"Grange", b"mira"))


@pytest.mark.parametrize("says", [b"HTTP/1.0 400 Bad Request\r\n\r\n", b"<!DOCTYPE HTML>\n<html>", b"SSH-2.0-barn\r\n"])
@pytest.mark.parametrize("first", [True, False])
def test_what_does_not_speak_tls_is_told_apart_however_soon_it_answers(server, says, first):
    """Its answer can be there before the handshake first looks for one, or only after a wait."""
    def serving(sock, got):
        if not first:
            sock.recv(65536)
            time.sleep(0.1)
        sock.sendall(says)
        sock.recv(65536)

    port, _ = server(serving)
    sock = socket.create_connection(("127.0.0.1", port))
    if first:
        sock.recv(1, socket.MSG_PEEK)                    # it has come
    with sock, pytest.raises(grange_tls.NotEncrypted):
        grange_tls.connect(sock, HELD, time.monotonic() + 5)


def test_a_server_with_another_kind_of_key_is_not_a_grange(server):
    web = TlsKey(rsa.generate_private_key(public_exponent=65537, key_size=2048))
    assert web.hash == ""
    port, got = server(lambda sock, got: got.append(encrypted(sock, web).makefile().read(1)))
    for held in ("", HELD):
        wrong = failure(a_grange(port, held=held).read)
        assert wrong.kind == "trouble" and "an answer that is not a grange's" in wrong.said
    assert not any(got)


def test_a_certificate_that_cannot_be_read_is_not_a_granges(server):
    """Of a version there is none of: the library raises an error of its own over that."""
    odd = TlsKey()
    der = odd.certificate.public_bytes(Encoding.DER).replace(b"\xa0\x03\x02\x01\x02", b"\xa0\x03\x02\x01\x04", 1)
    odd.certificate = types.SimpleNamespace(public_bytes=lambda _: ssl.DER_cert_to_PEM_cert(der).encode())
    port, got = server(lambda sock, got: got.append(encrypted(sock, odd).makefile().read(1)))
    wrong = failure(a_grange(port).read)
    assert wrong.kind == "trouble" and "an answer that is not a grange's" in wrong.said and not any(got)


def test_a_server_of_an_older_tls_is_refused(server):
    def serving(sock, got):
        context = TlsKey(rsa.generate_private_key(public_exponent=65537, key_size=2048)).context()
        context.set_min_proto_version(SSL.TLS1_2_VERSION)
        context.set_max_proto_version(SSL.TLS1_2_VERSION)
        tls = SSL.Connection(context, sock)
        tls.set_accept_state()
        tls.do_handshake()
        got.append("connected")

    port, got = server(serving)
    wrong = failure(a_grange(port).read)
    assert wrong.kind == "trouble" and "the encrypted connection failed: " in wrong.said and got == []


def test_a_port_that_takes_the_connection_and_closes_it_made_none(server):
    """As Docker's does while the grange behind it is starting."""
    port, _ = server(lambda sock, got: sock.recv(65536))
    wrong = failure(a_grange(port).read)
    assert (wrong.kind, wrong.retry) == ("trouble", grange.RETRY)
    assert "made no encrypted connection (" in wrong.said


def test_an_answer_cut_short_is_no_answer(server):
    """Whoever is on the way can end a connection, and must not pass off half of an answer as
    the whole of it: with no length given, the end has to be said on the encrypted side."""
    def serving(whole):
        def go(sock, got):
            over = encrypted(sock)
            over.makefile().readline()
            over.sendall(b'HTTP/1.0 200 OK\r\n\r\n{"cursor": 7, "groups": []}')
            if whole:
                over._tls.shutdown()
        return go

    assert a_grange(server(serving(True))[0]).read().cursor == 7
    wrong = failure(a_grange(server(serving(False))[0]).read)
    assert (wrong.kind, wrong.said) == ("trouble", "The agent-grange on this Mac did not answer (ConnectionResetError).")


# ---- how long it may take, and giving it up --------------------------------------------------

def test_a_grange_that_never_ends_the_handshake_is_given_up_on(server, monkeypatch):
    monkeypatch.setattr(grange, "SHAKE", 0.3)
    port, _ = server(lambda sock, got: time.sleep(1.5))
    began = time.monotonic()
    wrong = failure(a_grange(port).read)
    assert (wrong.kind, wrong.said) == ("trouble", "The agent-grange on this Mac made no encrypted connection (nothing "
                                                   "came in 0.3 seconds).")
    assert time.monotonic() - began < 1.2


def test_a_grange_that_answers_a_byte_at_a_time_gets_no_longer_than_one_that_does_not_answer(server, monkeypatch):
    monkeypatch.setattr(grange, "SLACK", 0.3)

    def serving(sock, got):
        over = encrypted(sock)
        over.makefile().readline()
        over.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 500\r\n\r\n")
        for _ in range(60):
            over.sendall(b" ")
            time.sleep(0.05)

    began = time.monotonic()
    wrong = failure(lambda: a_grange(server(serving)[0]).read(after=1, wait=0.1))
    assert wrong.kind == "trouble" and "TimeoutError" in wrong.said and time.monotonic() - began < 1.5


def test_a_handshake_that_stalls_is_given_up_at_once_when_the_app_leaves(server, monkeypatch):
    """And no other address of the name is tried after it."""
    monkeypatch.setattr(grange, "SHAKE", 20)
    came, tried = threading.Event(), []
    first, _ = server(lambda sock, got: (sock.recv(65536), came.set(), sock.recv(65536)))
    second, _ = server(lambda sock, got: tried.append(sock.recv(65536)))
    addresses(monkeypatch, first, second)
    there, kinds = a_grange(7788, "two.example"), []
    thread = threading.Thread(target=lambda: kinds.append(failure(there.read).kind), daemon=True)
    thread.start()
    assert came.wait(5)
    began = time.monotonic()
    there.close()
    thread.join(5)
    assert kinds == ["closed"] and time.monotonic() - began < 2 and tried == []


# ---- what is kept ----------------------------------------------------------------------------

def test_the_fingerprints_confirmed_are_kept_by_address_and_port(isolated, tmp_path):
    kept = {"127.0.0.1:7788": HELD, "barn.example:17981": OTHER, "[fd7a::5]:7788": OTHER}
    assert Settings(grange_tls_keys=dict(kept)).save()
    assert Settings.load().grange_tls_keys == kept
    assert Settings().grange_tls_keys == {} and Settings().grange_tls_keys is not Settings().grange_tls_keys


def test_an_entry_that_is_no_fingerprint_of_a_grange_is_passed_over(isolated, tmp_path, caplog, monkeypatch):
    """The file can be written by hand. An address there is taken as it is looked up."""
    (tmp_path / "settings.json").write_text(
        '{"grange_tls_keys": {"Barn.Example.:7788": "%s", "barn.example": "%s", "a:1": "sha256:12", "b:1": 7, '
        '"c:x": "%s", "http://d:1": "%s"}}' % (HELD, HELD, HELD, HELD))
    monkeypatch.setattr(logging.getLogger("agent_frolic"), "propagate", True)
    with caplog.at_level(logging.WARNING):
        assert Settings.load().grange_tls_keys == {"barn.example:7788": HELD}
    (tmp_path / "settings.json").write_text('{"grange_tls_keys": ["%s"], "grange_port": 7790}' % HELD)
    loaded = Settings.load()
    assert (loaded.grange_tls_keys, loaded.grange_port) == ({}, 7790)


# ---- the copy of the app itself --------------------------------------------------------------

def test_this_copy_can_make_the_connection():
    assert grange_tls.cannot_connect() == ""


def test_a_copy_that_cannot_make_the_connection_says_why(monkeypatch):
    monkeypatch.setattr(grange_tls, "EXCHANGE", "one it does not have")
    assert grange_tls.cannot_connect() == ("this copy cannot reach a grange: its key exchange is not the post-quantum "
                                           "one that a grange takes")
    monkeypatch.setattr(grange_tls.mldsa.MLDSA44PrivateKey, "generate", lambda: 1 / 0)
    assert grange_tls.cannot_connect() == "this copy cannot reach a grange: division by zero"
