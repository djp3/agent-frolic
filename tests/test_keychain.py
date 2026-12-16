# Copyright (C) 2026 Don Patterson
# SPDX-License-Identifier: GPL-3.0-or-later
"""Secrets go to the Keychain and come back; nothing about them leaks into errors."""
import pytest

import keychain


def test_macos_explicitly_selects_keychain(monkeypatch):
    from keyring.backends import macOS

    chosen = object()
    monkeypatch.setattr(keychain, "_backend", None)
    monkeypatch.setattr(keychain.sys, "platform", "darwin")
    monkeypatch.setattr(macOS, "Keyring", lambda: chosen)

    assert keychain.backend() is chosen


def test_linux_explicitly_selects_secret_service(monkeypatch):
    import keyring
    from keyring.backends import SecretService

    chosen = object()
    monkeypatch.setattr(keychain, "_backend", None)
    monkeypatch.setattr(keychain.sys, "platform", "linux")
    monkeypatch.setattr(SecretService, "Keyring", lambda: chosen)
    monkeypatch.setattr(keyring, "get_keyring", lambda: pytest.fail("must not use keyring discovery"))

    assert keychain.backend() is chosen


def test_unavailable_linux_secret_service_raises_without_fallback(monkeypatch):
    import keyring
    from keyring.backends import SecretService

    def unavailable():
        raise RuntimeError("no Secret Service on this desktop")

    monkeypatch.setattr(keychain, "_backend", None)
    monkeypatch.setattr(keychain.sys, "platform", "linux")
    monkeypatch.setattr(SecretService, "Keyring", unavailable)
    monkeypatch.setattr(keyring, "get_keyring", lambda: pytest.fail("must not discover a plaintext backend"))

    with pytest.raises(keychain.KeychainError, match="Secret Service did not give up"):
        keychain.get(keychain.GITHUB_TOKEN)


def test_a_secret_is_stored_read_and_forgotten(isolated):
    assert keychain.get(keychain.GITHUB_TOKEN) is None and not keychain.has(keychain.GITHUB_TOKEN)
    keychain.put(keychain.GITHUB_TOKEN, "  ghp_abcdefghijklmnopqrstuvwxyz0123456789  ")
    assert keychain.get(keychain.GITHUB_TOKEN) == "ghp_abcdefghijklmnopqrstuvwxyz0123456789"   # trimmed
    assert isolated.items == {("agent-frolic", "github-token"): "ghp_abcdefghijklmnopqrstuvwxyz0123456789"}
    keychain.forget(keychain.GITHUB_TOKEN)
    assert keychain.get(keychain.GITHUB_TOKEN) is None
    keychain.forget(keychain.GITHUB_TOKEN)                      # forgetting twice is fine


def test_only_the_three_known_secrets_are_accepted():
    with pytest.raises(keychain.KeychainError):
        keychain.put("something-else", "value")
    with pytest.raises(keychain.KeychainError):
        keychain.get("something-else")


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
