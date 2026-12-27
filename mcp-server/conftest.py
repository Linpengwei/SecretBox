"""Unit tests never opt into the developer's network or Keychain settings."""

import pytest


@pytest.fixture(autouse=True)
def isolated_mcp(monkeypatch):
    for name in ("SECRETBOX_SERVER_URL", "SECRETBOX_AGENT_NAME", "SECRETBOX_AUDIT_TOKEN_FILE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("SECRETBOX_KEYCHAIN_SERVICE", "SecretBox.SyntheticTests")
    monkeypatch.setenv("SECRETBOX_KEYCHAIN_ACCOUNT", "synthetic")
