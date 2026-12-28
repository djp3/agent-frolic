# Copyright (C) 2026 Don Patterson
# SPDX-License-Identifier: GPL-3.0-or-later
"""Secrets go to the store for them and come back; nothing about them leaks into errors."""
import pytest

import desktop
import keychain
import mac_desktop


def test_the_store_is_the_platforms_own_and_is_asked_for_once(monkeypatch):
    made = []

    class Platform(desktop.Desktop):
        secret_store = "strongbox"
        app_log_dir = app_data_dir = open_page = copy = None

        def secrets(self):
            made.append(object())
            return made[-1]

    monkeypatch.setattr(keychain, "_backend", None)
    monkeypatch.setattr(desktop, "current", Platform)
    assert keychain.backend() is made[0] and keychain.backend() is made[0] and len(made) == 1
    assert keychain.store_name() == "strongbox"


def test_a_store_that_cannot_be_had_is_said_by_its_name(monkeypatch):
    """And nothing else is tried in its place."""
    monkeypatch.setattr(keychain, "_backend", None)
    monkeypatch.setattr(mac_desktop.MacDesktop, "secrets", lambda self: 1 / 0)
    with pytest.raises(keychain.KeychainError, match="^the Keychain did not give up github-token: ZeroDivisionError$"):
        keychain.get(keychain.GITHUB_TOKEN)


def test_a_secret_is_stored_read_and_forgotten(isolated):
    assert keychain.get(keychain.GITHUB_TOKEN) is None and not keychain.has(keychain.GITHUB_TOKEN)
    keychain.put(keychain.GITHUB_TOKEN, "  ghp_abcdefghijklmnopqrstuvwxyz0123456789  ")
    assert keychain.get(keychain.GITHUB_TOKEN) == "ghp_abcdefghijklmnopqrstuvwxyz0123456789"   # trimmed
    assert isolated.items == {("agent-frolic", "github-token"): "ghp_abcdefghijklmnopqrstuvwxyz0123456789"}
    keychain.forget(keychain.GITHUB_TOKEN)
    assert keychain.get(keychain.GITHUB_TOKEN) is None
    keychain.forget(keychain.GITHUB_TOKEN)                      # forgetting twice is fine


def test_only_the_known_secrets_are_accepted():
    for name in ("something-else", "grange-key/", "grange-key/" + "0" * 31, "grange-key/" + "0" * 33,
                 "grange-key/" + "G" * 32, "grange-key/" + "0" * 32 + "\n", "x/grange-key/" + "0" * 32):
        with pytest.raises(keychain.KeychainError):
            keychain.put(name, "value")
        with pytest.raises(keychain.KeychainError):
            keychain.get(name)


def test_a_key_files_passphrase_is_kept_to_the_letter(isolated):
    """A space at its end is part of it: taken off, it would open nothing at the next start."""
    name = keychain.GRANGE_KEY + "0123456789abcdef" * 2
    keychain.put(name, "  hay and straw ")
    assert keychain.get(name) == "  hay and straw " and isolated.items == {("agent-frolic", name): "  hay and straw "}
    keychain.put(name, " ")
    assert keychain.get(name) == " "
    with pytest.raises(keychain.KeychainError):
        keychain.put(name, "")


def test_an_empty_secret_is_refused():
    with pytest.raises(keychain.KeychainError):
        keychain.put(keychain.NGROK_AUTHTOKEN, "   ")


def test_the_webhook_secret_is_made_once_and_kept():
    first = keychain.webhook_secret()
    assert len(first) == 64 and first == keychain.webhook_secret()


def test_a_failing_keychain_raises_without_the_secret_in_the_message():
    class Broken:
        def get_password(self, service, name):
            raise RuntimeError("ghp_secretsecretsecretsecret was in here")
        set_password = delete_password = get_password

    keychain.use(Broken())
    for call in (lambda: keychain.get(keychain.GITHUB_TOKEN),
                 lambda: keychain.put(keychain.GITHUB_TOKEN, "ghp_secretsecretsecretsecret")):
        with pytest.raises(keychain.KeychainError) as caught:
            call()
        assert "ghp_secret" not in str(caught.value)
    assert keychain.has(keychain.GITHUB_TOKEN) is False


@pytest.mark.parametrize("secret, shown", [
    ("ghp_abcdefghijklmnopqrstuvwxyz0123456789", "ghp_…6789"),
    ("github_pat_11ABCDEFG0abcdefghijkl_mnopqrstuvwxyz", "github_pat_…wxyz"),
    ("2abcDEFghiJKLmnoPQRstuVWXyz_3abcdefghij", "…ghij"),          # an ngrok authtoken has no prefix
    ("ghp_short", "ghp_…"),
    ("tiny", "…"),
    ("", ""),
    (None, ""),
])
def test_mask_shows_only_the_prefix_and_the_last_four(secret, shown):
    assert keychain.mask(secret) == shown
