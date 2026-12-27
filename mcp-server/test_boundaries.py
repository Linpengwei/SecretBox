"""Use synthetic Swift-shaped records and mocks. Never open the user's vault."""
import io
import json
import secrets
import subprocess
import sys
from urllib.parse import quote

import pytest
import secretbox_mcp as server

HIDDEN = "Secondary#token@demo"
SEED = "JBSWY3DPEHPK3PXP"


def record():
    return {
        "id": "demo-001", "name": "Demo " + HIDDEN, "tags": ["prod", quote(HIDDEN)],
        "subtitle": "otpauth://totp/example?secret=" + SEED,
        "itemType": "login", "templateType": "account", "primarySecret": "primary-example",
        "totp": {"secret": SEED}, "permissions": {"aiAccess": "metadata_and_tools"},
        "fields": [
            {"key": "username", "semantic": "username", "value": "sample-operator", "hidden": False},
            {"key": "host", "value": "demo.internal", "hidden": False},
            {"key": "service", "value": HIDDEN, "hidden": True},
            {"key": "url", "value": "https://sample-operator:secret@demo.internal/path?private=private-value"},
            {"key": "region", "value": SEED, "semantic": "client_secret"},
            {"key": "description", "value": "unlisted-marker"},
            {"key": "env", "value": "primary-example"},
        ],
    }


def call(name, arguments):
    return server.handle_message({"jsonrpc": "2.0", "method": "tools/call", "id": 1,
                                  "params": {"name": name, "arguments": arguments}})["result"]


@pytest.fixture
def example(monkeypatch):
    row = record()
    monkeypatch.setattr(server, "load_records", lambda: [row])
    monkeypatch.setattr(server, "copy_concealed", lambda _: pytest.fail("Unexpected copy"))
    return row


def test_swift_records_project_and_rank_only_visible_metadata(example, monkeypatch):
    for query in ("demo.internal", "sample-operator", "account"):
        result = call("search_credentials", {"query": query})
        metadata = json.loads(result["content"][0]["text"])["results"][0]
        assert metadata["username"] == "sample-operator"
        assert metadata["fields"]["host"] == "demo.internal"
        assert "service" not in metadata["fields"]
        assert "region" not in metadata["fields"]
    for query in ("private-value", "primary-example", HIDDEN, quote(HIDDEN), SEED, "unlisted-marker"):
        result = call("search_credentials", {"query": query})
        assert json.loads(result["content"][0]["text"])["count"] == 0
        assert query not in json.dumps(result)
    monkeypatch.setattr(server, "copy_concealed", lambda _: True)
    for name in ("list_credentials", "get_credential", "copy_password", "copy_totp"):
        result = call(name, {"record_id": example["id"]})
        assert not result.get("isError")
        assert all(value not in json.dumps(result) for value in (HIDDEN, SEED, "primary-example", "private-value"))


@pytest.mark.parametrize("matrix", [None, 1, {}, {"aiAccess": []}, {"aiAccess": "admin"}, {"aiAccess": "none"}])
def test_invalid_matrix_cannot_revive_legacy_opt_in(example, matrix):
    example.update(permissions=matrix, aiReadable=True)
    for name in ("get_credential", "copy_password", "copy_totp"):
        denied = call(name, {"record_id": example["id"]})
        assert denied["isError"] and denied == call(name, {"record_id": "absent"})


def test_reauth_records_never_copy_in_an_unattended_process(example):
    example["permissions"]["requireReauth"] = True
    assert server.ai_access_level(example) == "metadata"
    for name in ("copy_password", "copy_totp"):
        assert call(name, {"record_id": example["id"]})["isError"]


def test_tool_errors_do_not_echo_values_or_interrupt_stdio(example):
    invalid = {"id": 1, "method": "tools/call", "params": {"name": "list_credentials", "arguments": {"limit": SEED}}}
    malformed = [
        invalid, {"id": 2, "method": "tools/call", "params": []},
        {"id": 3, "method": "tools/call", "params": {"name": []}},
        {"id": 4, "method": "ping"},
    ]
    output = io.StringIO()
    server.serve(io.StringIO("\n".join(json.dumps({"jsonrpc": "2.0", **message}) for message in malformed)), output)
    assert SEED not in output.getvalue()
    assert json.loads(output.getvalue().splitlines()[-1])["result"] == {}
    assert server.handle_message({"jsonrpc": "2.0", "method": "tools/call", "params": {
        "name": "copy_password", "arguments": {"record_id": example["id"]},
    }}) is None


def test_hidden_username_beats_duplicate_entries_and_legacy_fallbacks(example):
    example["fields"].append({"key": "username", "value": "private-user-id", "hidden": True})
    example.update(username="legacy-shadow", subtitle="private-user-id")
    text = json.dumps(call("get_credential", {"record_id": example["id"]}))
    for value in ("private-user-id", "sample-operator", "legacy-shadow", "password_shape"):
        assert value not in text


@pytest.mark.parametrize("version", ["1.0", None])
def test_invalid_protocol_cannot_trigger_clipboard_changes(example, version):
    request = {"jsonrpc": version, "id": 1, "method": "tools/call", "params": {
        "name": "copy_password", "arguments": {"record_id": example["id"]},
    }}
    assert server.handle_message(request)["error"]["code"] == -32600


def test_audit_accepts_only_dedicated_token_with_safe_destination(monkeypatch, tmp_path):
    owner, audit = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    path = tmp_path / "audit"
    path.write_text(audit + "\n")
    monkeypatch.setenv("SECRETBOX_API_TOKEN", owner)
    monkeypatch.setenv("SECRETBOX_AUDIT_TOKEN_FILE", str(path))
    monkeypatch.setattr(server, "_blocked_audit_ip", lambda _: False)
    opened = []

    class Opener:
        def open(self, request, **kwargs):
            opened.append(request)
            return io.BytesIO(b"")

    monkeypatch.setattr(server.urllib.request, "build_opener", lambda *_: Opener())
    path.chmod(0o644)
    server._post_audit("https://audit.test", {})
    path.chmod(0o600)
    for base in ("http://other.test", "https://user:pass@audit.test", "https://audit.test?abc", "https://audit.test/path"):
        server._post_audit(base, {})
    assert not opened
    for base in ("http://127.0.0.1:8000", "https://audit.test"):
        server._post_audit(base, {"action": "test"})
        request = opened[-1]
        assert request.full_url == base + "/api/audit"
        assert request.headers["Authorization"] == "Bearer " + audit
        assert owner not in str(request.headers)
        assert audit.encode() not in request.data


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS NSPasteboard integration")
@pytest.mark.parametrize("later_copy", [False, True])
def test_private_pasteboard_conceal_and_expire_without_clobbering(later_copy):
    # Use a unique, non-general board in this process only.
    code = server._CLIPBOARD_SCRIPT.replace("generalPasteboard", "pasteboardWithUniqueName")
    assert "generalPasteboard" not in code
    before = """
    if (ObjC.unwrap(board.stringForType($.NSPasteboardTypeString)) !== 'synthetic') throw Error("value");
    if (!board.types.containsObject($('org.nspasteboard.ConcealedType'))) throw Error("concealment");
    """
    if later_copy:
        before += 'board.clearContents; board.setStringForType($("later"), $.NSPasteboardTypeString);'
    code = code.replace("$.NSThread.sleepForTimeInterval(30);", before)
    code += ('if (ObjC.unwrap(board.stringForType($.NSPasteboardTypeString)) !== "later") throw Error("changed");'
             if later_copy else 'if (Number(board.pasteboardItems.count) !== 0) throw Error("not cleared");')
    code += "\nboard.releaseGlobally; void 0;"
    result = subprocess.run(["/usr/bin/osascript", "-l", "JavaScript", "-e", code],
                            input="synthetic", text=True, capture_output=True, timeout=10)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "ok"


def test_embedded_userinfo_with_delimiters_never_survives_projection():
    value = "redis://user:p@ss:part@cache.example:6379/0?token=none"
    assert server.scrub(value) == "redis://user:[REDACTED]@cache.example:6379/0"
