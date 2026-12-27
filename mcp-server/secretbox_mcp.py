#!/usr/bin/env python3
"""SecretBox MCP server (stdio transport, stdlib only).

Exposes SecretBox vault queries to MCP clients (Claude Code / Claude Desktop,
OpenAI Codex CLI, OpenCode) with a hard security boundary: plaintext secrets
NEVER appear in any tool response. Agents can search and inspect redacted
metadata, and can place a secret on the macOS clipboard via `copy_password`;
the human then pastes it where needed. The plaintext only transits this
process's memory and the system clipboard.

Data source: the vault blob the SecretBox macOS app stores in the user's
login Keychain (service/account configurable via env). Reading it may prompt
for Keychain access. Grant access only to a client you trust.

Env overrides (strictly allowlisted):
  SECRETBOX_KEYCHAIN_SERVICE  (default: Hendrix.SecretBox)
  SECRETBOX_KEYCHAIN_ACCOUNT  (default: localVault)
  SECRETBOX_SERVER_URL        (optional; e.g. http://127.0.0.1:8000 — when
                               set, every tool call is reported to the
                               server's audit trail POST /api/audit, best
                               effort; no secrets are ever included)
  SECRETBOX_AUDIT_TOKEN_FILE  (private file containing the append-only token)
  SECRETBOX_AGENT_NAME        (default: mcp-agent; label shown in the
                               server dashboard's Agent Audit tab)
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import select
import subprocess
import sys
import threading
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import quote, quote_plus, unquote, urlsplit

SERVER_NAME = "secretbox"
SERVER_VERSION = "1.1.0"
SUPPORTED_PROTOCOL_VERSIONS = {
    "2024-11-05",
    "2025-03-26",
    "2025-06-18",
}

# Keychain identifiers end up as argv to the `security` CLI; keep them on a
# strict allowlist so environment overrides can never smuggle flag/command
# content into the subprocess.
KEYCHAIN_ID_PATTERN = re.compile(r"^[A-Za-z0-9._\-]{1,128}$")

# Same allowlist discipline for the optional server-audit endpoint: only a
# base URL + agent label, and the URL must be http(s) to a host the user set
# explicitly via env (default: off — no network activity unless configured).
AUDIT_URL_PATTERN = re.compile(r"^https?://(?:[A-Za-z0-9._\-]+|\[::1\])(:\d+)?$")
AUDIT_TIMEOUT_SECONDS = 2.0

SECRET_FIELD_KEYS = {
    "password", "passwd", "pwd", "secret", "secret_key", "secretkey",
    "secret-key", "token", "sk", "sasl_password", "api_key", "apikey",
    "aws_secret_access_key", "rabbitmq_password", "rediscli_auth",
    "primarysecret", "passwordhash", "passwordfingerprint", "source_excerpt",
    "access_key_secret", "client_secret", "private_key", "secret_access_key",
}

# Field keys safe to echo back to an agent.
METADATA_FIELD_KEYS = {
    "host", "hostname", "port", "url", "endpoint", "s3_endpoint", "brokers",
    "database", "dbname", "db", "bucket", "topic", "queue", "vhost",
    "scope", "project", "tenant", "env", "environment", "namespace", "stage",
    "region", "aws_default_region", "provider", "cloud", "engine", "driver",
    "mechanism", "sasl_mechanism", "service", "label", "site", "app",
    "cluster", "username", "user", "login", "account", "email",
    "sasl_username", "access_key", "ak", "aws_access_key_id",
}

URI_RE = re.compile(r"\b([a-z][a-z0-9+.\-]*://)([^/\s\"']+)@", re.IGNORECASE)


class VaultUnavailable(RuntimeError):
    pass


def _validated(name: str, default: str) -> str:
    value = os.environ.get(name, default)
    if not KEYCHAIN_ID_PATTERN.match(value):
        raise VaultUnavailable(f"Invalid {name}: rejected by allowlist.")
    return value


def keychain_service() -> str:
    return _validated("SECRETBOX_KEYCHAIN_SERVICE", "Hendrix.SecretBox")


def keychain_account() -> str:
    return _validated("SECRETBOX_KEYCHAIN_ACCOUNT", "localVault")


# --------------------------------------------------------------------------
# Optional server-side audit reporting. Disabled unless SECRETBOX_SERVER_URL
# is set. The URL is operator-supplied env config (not agent-controllable
# input) and is still hardened before use: scheme restricted to http/https,
# hostname strict-pattern-checked, resolved IP blocked for link-local /
# cloud-metadata / unspecified ranges, and redirects refused. Fire-and-forget
# from a daemon thread so tool latency never depends on the server being
# reachable; payloads never contain secrets — only the action, record id, and
# an outcome flag (the redaction mirror lives server-side in app/audit.py).
# --------------------------------------------------------------------------

def agent_name() -> str:
    raw = os.environ.get("SECRETBOX_AGENT_NAME", "mcp-agent")
    return raw if KEYCHAIN_ID_PATTERN.match(raw.replace("@", "-at-")) else "mcp-agent"


def audit_payload(action: str, record_id: str | None, allowed: bool, detail: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "actor": agent_name(),
        "actor_type": "agent",
        "action": action,
        "record_id": record_id,
        "allowed": allowed,
        "detail": detail or {},
    }


def _blocked_audit_ip(host: str) -> bool:
    import ipaddress
    import socket

    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        return True
    for info in infos:
        try:
            address = ipaddress.ip_address(info[4][0])
        except ValueError:
            continue
        # Link-local (cloud metadata 169.254.169.254 lives here) and
        # unspecified addresses are refused. Loopback and private ranges are
        # allowed on purpose: the SecretBox server is typically self-hosted
        # locally or on the team LAN.
        if address.is_link_local or address.is_unspecified:
            return True
    return False


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D102
        return None


def _post_audit(base_url: str, payload: dict[str, Any]) -> None:
    try:
        if not AUDIT_URL_PATTERN.fullmatch(base_url):
            return
        parsed = urlsplit(base_url)
        if parsed.scheme == "http" and parsed.hostname not in {"127.0.0.1", "::1", "localhost"}:
            return
        if not parsed.hostname or _blocked_audit_ip(parsed.hostname):
            return

        headers = {"Content-Type": "application/json"}
        token_path = os.environ.get("SECRETBOX_AUDIT_TOKEN_FILE")
        if token_path is not None:
            path = Path(token_path).expanduser()
            if not path.is_absolute() or not path.is_file() or path.stat().st_mode & 0o077:
                return
            token = path.read_text(encoding="ascii").rstrip("\r\n")
            if len(token) < 32 or not token.isprintable() or " " in token:
                return
            headers["Authorization"] = "Bearer " + token
        request = urllib.request.Request(
            base_url + "/api/audit",
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect)
        with opener.open(request, timeout=AUDIT_TIMEOUT_SECONDS):
            pass
    except Exception:
        pass  # audit reporting is best-effort by design


def report_audit(action: str, record_id: str | None = None, allowed: bool = True, detail: dict[str, Any] | None = None) -> None:
    base = os.environ.get("SECRETBOX_SERVER_URL", "").rstrip("/")
    if not base or not AUDIT_URL_PATTERN.fullmatch(base):
        return
    payload = audit_payload(action, record_id, allowed, detail)
    threading.Thread(target=_post_audit, args=(base, payload), daemon=True).start()


def _scrub_uri(value: str) -> str:
    """Replace credentials embedded in URI userinfo with [REDACTED]."""

    def _sub(match: re.Match[str]) -> str:
        userinfo = match.group(2)
        if ":" in userinfo:
            user, _, _ = userinfo.partition(":")
            return f"{match.group(1)}{user}:[REDACTED]@"
        return f"{match.group(1)}[REDACTED]@"

    value = re.sub(r"otpauth://\S+", "[REDACTED]", value, flags=re.I)
    value = URI_RE.sub(_sub, value)
    # URLs can carry opaque tokens under arbitrary parameter names.
    value = re.sub(r"(\b[a-z][a-z0-9+.\-]*://[^\s?#]+)[?#]\S+", r"\1", value, flags=re.I)
    return re.sub(
        r"(?i)\b(password|passwd|pwd|api[_-]?key|secret|token|authorization)\s*[:=]\s*(?:Bearer\s+)?\S+",
        r"\1=[REDACTED]", value,
    )


def scrub(value: Any) -> Any:
    """Recursively scrub credentials from any string in a JSON structure."""
    if isinstance(value, str):
        return _scrub_uri(value)
    if isinstance(value, list):
        return [scrub(item) for item in value]
    if isinstance(value, dict):
        return {key: scrub(item) for key, item in value.items()}
    return value


def load_records() -> list[dict[str, Any]]:
    """Read the vault blob from the login Keychain via the security CLI."""
    result = subprocess.run(
        [
            "/usr/bin/security", "find-generic-password",
            "-s", keychain_service(),
            "-a", keychain_account(),
            "-w",
        ],
        capture_output=True,
        text=True,
        shell=False,
    )
    if result.returncode != 0:
        raise VaultUnavailable(
            "SecretBox vault unavailable. Check Keychain access and save a local record in the app."
        )
    try:
        blob = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise VaultUnavailable("SecretBox could not decode the vault.") from exc
    records = blob.get("records") if isinstance(blob, dict) else blob
    if not isinstance(records, list) or any(not isinstance(r, dict) for r in records):
        raise VaultUnavailable("Vault blob has an unexpected format.")
    return records


_ACCESS_ORDER = {"none": 0, "metadata": 1, "metadata_and_tools": 2}


def ai_access_level(record: dict[str, Any]) -> str:
    """Effective AI access level for a record (three-level matrix).

    New records carry ``permissions.aiAccess``; legacy blobs only had the
    boolean ``aiReadable`` (true meant metadata + clipboard tools). Anything
    unrecognized resolves to "none" — deny by default.
    """
    permissions = record.get("permissions")
    if "permissions" in record:
        if not isinstance(permissions, dict):
            return "none"
        level = permissions.get("aiAccess")
        if not isinstance(level, str) or level not in _ACCESS_ORDER:
            return "none"
        # This stdio adapter cannot perform device-owner authentication.
        if level == "metadata_and_tools" and permissions.get("requireReauth", False) is not False:
            return "metadata"
        return level
    if record.get("aiReadable") is True:
        return "metadata_and_tools"
    return "none"


def agent_visible_records(min_level: str = "metadata") -> list[dict[str, Any]]:
    """Records visible to AI agents at the requested level or above.

    Every tool MUST go through this filter: records at "none" are invisible
    to agents (no metadata, no existence hint, no copy) — indistinguishable
    from a missing record. Clipboard tools additionally require the
    "metadata_and_tools" level via min_level.
    """
    floor = _ACCESS_ORDER.get(min_level, 1)
    return [r for r in load_records() if _ACCESS_ORDER.get(ai_access_level(r), 0) >= floor]


def ai_readable_records() -> list[dict[str, Any]]:
    """Back-compat alias: metadata-visible records."""
    return agent_visible_records(min_level="metadata")


def redact_record(record: dict[str, Any]) -> dict[str, Any]:
    """Project a record onto safe metadata fields only."""
    known = [record.get("primarySecret")]
    totp = record.get("totp")
    if isinstance(totp, dict):
        seed = totp.get("secret")
        if isinstance(seed, str):
            known.extend([seed, seed.lower(), seed.upper()])
    fields: dict[str, str] = {}
    # Swift encodes VaultField[], never the computed fieldMap. Older exports
    # can have a map only. An explicit hidden flag always wins.
    entries = record.get("fields") or []
    hidden_keys = set()
    if not entries:
        entries = [{"key": key, "value": value} for key, value in (record.get("fieldMap") or {}).items()]
    for entry in entries:
        key = str(entry.get("key", "")).strip().lower()
        value = entry.get("value")
        semantic = str(entry.get("semantic") or "").lower()
        if not isinstance(value, str) or not value:
            continue
        if entry.get("hidden", False) is not False or key in SECRET_FIELD_KEYS or (
            semantic and semantic not in METADATA_FIELD_KEYS and semantic not in {"uri", "text", "number"}
        ):
            hidden_keys.add(key)
            known.append(value)
            continue
        if key in METADATA_FIELD_KEYS:
            fields[key] = value
    for key in hidden_keys:
        known.append(fields.pop(key, None))
    if "username" in hidden_keys:
        known.extend([record.get("username"), record.get("subtitle")])
    variants = {
        variant for secret in known if isinstance(secret, str) and secret
        for variant in (secret, quote(secret, safe=""), quote_plus(secret), unquote(secret))
        if variant
    }

    def clean(value: Any) -> str:
        if not isinstance(value, str):
            return ""
        value = _scrub_uri(value)
        for variant in sorted(variants, key=len, reverse=True):
            value = value.replace(variant, "[REDACTED]")
        return value

    meta = {
        "id": clean(record.get("id")),
        "name": clean(record.get("name")),
        "type": clean(record.get("recordType") or record.get("templateType") or record.get("itemType")),
        "cluster": clean(record.get("clusterID") or record.get("clusterLabel")),
        "username": "" if "username" in hidden_keys else clean(fields.get("username") or record.get("username")),
        "subtitle": "" if "username" in hidden_keys else clean(record.get("subtitle")),
        "fields": {k: clean(v) for k, v in fields.items()},
        "tags": [clean(tag) for tag in record.get("tags") or [] if isinstance(tag, str)],
    }
    return {k: v for k, v in meta.items() if v}


def rank_records(records: list[dict[str, Any]], query: str) -> list[dict[str, Any]]:
    query = query.strip().casefold()
    if not query:
        return list(records)

    def score(record: dict[str, Any]) -> float:
        # Match exactly the visible projection. A match must never disclose
        # that a hidden or unlisted field contained a guessed value.
        visible = redact_record(record)
        hay = [visible.get(key, "") for key in ("name", "type", "cluster", "username", "subtitle")]
        hay.extend(visible.get("tags", []))
        hay.extend(visible.get("fields", {}).values())
        position = " ".join(hay).casefold().find(query)
        return 0 if position < 0 else 1 / (1 + position)

    scored = [(score(r), r) for r in records]
    return [r for s, r in sorted(scored, key=lambda pair: -pair[0]) if s > 0]


# --------------------------------------------------------------------------
# Tool implementations. Every user-visible payload passes through scrub().
# --------------------------------------------------------------------------

def tool_search_credentials(args: dict[str, Any]) -> dict[str, Any]:
    query = str(args.get("query", ""))
    limit = max(1, min(int(args.get("limit", 6)), 25))
    records = ai_readable_records()
    matches = rank_records(records, query)[:limit]
    report_audit("search", detail={"results": len(matches), "visible_total": len(records)})
    return {
        "content": [{
            "type": "text",
            "text": json.dumps({
                "count": len(matches),
                "total_records": len(records),
                "results": [scrub(redact_record(r)) for r in matches],
                "note": "Secrets are never included. Use copy_password to place "
                        "a secret on the clipboard.",
            }, ensure_ascii=False, indent=2),
        }]
    }


def tool_list_credentials(args: dict[str, Any]) -> dict[str, Any]:
    limit = max(1, min(int(args.get("limit", 25)), 100))
    records = ai_readable_records()
    ordered = sorted(records, key=lambda r: redact_record(r).get("name", ""))[:limit]
    report_audit("list", detail={"results": len(ordered), "visible_total": len(records)})
    return {
        "content": [{
            "type": "text",
            "text": json.dumps({
                "count": len(ordered),
                "total_records": len(records),
                "results": [scrub(redact_record(r)) for r in ordered],
            }, ensure_ascii=False, indent=2),
        }]
    }


def tool_get_credential(args: dict[str, Any]) -> dict[str, Any]:
    record_id = str(args.get("record_id", ""))
    for record in agent_visible_records(min_level="metadata"):
        if record.get("id") == record_id:
            payload = scrub(redact_record(record))
            level = ai_access_level(record)
            payload["ai_access"] = level
            secret = record.get("primarySecret")
            if isinstance(secret, str) and secret:
                if level == "metadata_and_tools":
                    payload["note"] = ("Plaintext is never returned. Use copy_password "
                                       "to place it on the clipboard"
                                       + (", copy_totp for its verification code."
                                          if isinstance(record.get("totp"), dict) and record["totp"].get("secret")
                                          else "."))
                else:
                    payload["note"] = ("Plaintext is never returned, and clipboard "
                                       "tools are disabled for this record "
                                       "(metadata-only access).")
            report_audit("get_record", record_id=record_id, allowed=True,
                         detail={"ai_access": level})
            return {
                "content": [{
                    "type": "text",
                    "text": json.dumps(payload, ensure_ascii=False, indent=2),
                }]
            }
    report_audit("get_record", allowed=False,
                 detail={"reason": "not found or not visible to agents"})
    return _tool_error("No record with id available to this tool.")


# A separate macOS process owns this timer, including after the MCP client
# disconnects. Only a constant program goes on argv. Its stdin stays private.
_CLIPBOARD_SCRIPT = r"""
ObjC.import("AppKit");
const board = $.NSPasteboard.generalPasteboard;
const data = $.NSFileHandle.fileHandleWithStandardInput.readDataToEndOfFile;
const text = $.NSString.alloc.initWithDataEncoding(data, $.NSUTF8StringEncoding);
const item = $.NSPasteboardItem.alloc.init;
if (!item.setStringForType(text, $.NSPasteboardTypeString) ||
    !item.setStringForType($(""), $("org.nspasteboard.ConcealedType"))) throw Error("item");
board.clearContents;
if (!board.writeObjects($.NSArray.arrayWithObject(item))) throw Error("write");
const generation = board.changeCount;
$.NSFileHandle.fileHandleWithStandardOutput.writeData($("ok\n").dataUsingEncoding($.NSUTF8StringEncoding));
$.NSThread.sleepForTimeInterval(30);
if (board.changeCount === generation) board.clearContents;
void 0;
"""


def copy_concealed(value: str) -> bool:
    """No plain pbcopy fallback: fail closed if concealment is unavailable."""
    try:
        worker = subprocess.Popen(
            ["/usr/bin/osascript", "-l", "JavaScript", "-e", _CLIPBOARD_SCRIPT],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        threading.Thread(target=worker.wait, daemon=True).start()
        with worker.stdin, worker.stdout:
            worker.stdin.write(value.encode())
            worker.stdin.close()
            ready, _, _ = select.select([worker.stdout], [], [], 5)
            return bool(ready) and worker.stdout.readline() == b"ok\n"
    except OSError:
        return False


def tool_copy_password(args: dict[str, Any]) -> dict[str, Any]:
    record_id = str(args.get("record_id", ""))
    for record in agent_visible_records(min_level="metadata_and_tools"):
        if record.get("id") == record_id:
            secret = record.get("primarySecret")
            if not isinstance(secret, str) or not secret:
                report_audit("copy_password", record_id=record_id, allowed=False,
                             detail={"reason": "no stored secret"})
                return _tool_error("This record has no stored password.")
            if not copy_concealed(secret):
                report_audit("copy_password", record_id=record_id, allowed=False,
                             detail={"reason": "clipboard write failed"})
                return _tool_error("Could not write a concealed clipboard item.")
            report_audit("copy_password", record_id=record_id, allowed=True)
            return {
                "content": [{
                    "type": "text",
                    "text": json.dumps({
                        "copied": True,
                        "record": redact_record(record).get("name"),
                        "hint": "The secret is on the clipboard and was NOT shown "
                                "in this conversation. Paste it where needed.",
                    }, ensure_ascii=False),
                }]
            }
    report_audit("copy_password", allowed=False,
                 detail={"reason": "not found or not visible to agents"})
    return _tool_error("No record with id available to this tool.")


def totp_code(secret: str, digits: int = 6, period: int = 30,
              algorithm: str = "SHA1", now: float | None = None) -> str:
    """RFC 6238 TOTP generation, pure stdlib. The seed stays in-process: only
    the generated code is emitted (and only onto the clipboard)."""
    import base64
    import struct
    import time

    if algorithm.upper() not in {"SHA1", "SHA256", "SHA512"} or not 6 <= digits <= 8 or not 15 <= period <= 120:
        raise ValueError("Invalid TOTP parameters")
    normalized = secret.replace(" ", "").replace("-", "").upper()
    if len(normalized.rstrip("=")) < 8:
        raise ValueError("Invalid TOTP seed")
    padded = normalized + "=" * ((8 - len(normalized) % 8) % 8)
    key = base64.b32decode(padded)
    counter = int((time.time() if now is None else now) // max(1, period))
    digest = hmac.new(
        key, struct.pack(">Q", counter), getattr(hashlib, algorithm.lower())
    ).digest()
    offset = digest[-1] & 0x0F
    binary = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return str(binary % (10 ** max(1, digits))).zfill(max(1, digits))


def tool_copy_totp(args: dict[str, Any]) -> dict[str, Any]:
    record_id = str(args.get("record_id", ""))
    for record in agent_visible_records(min_level="metadata_and_tools"):
        if record.get("id") == record_id:
            totp = record.get("totp")
            if not isinstance(totp, dict) or not totp.get("secret"):
                report_audit("copy_totp", record_id=record_id, allowed=False,
                             detail={"reason": "no TOTP seed"})
                return _tool_error("This record has no two-step verification seed.")
            code = totp_code(
                str(totp.get("secret")),
                digits=int(totp.get("digits") or 6),
                period=int(totp.get("period") or 30),
                algorithm=str(totp.get("algorithm") or "SHA1"),
            )
            if not copy_concealed(code):
                report_audit("copy_totp", record_id=record_id, allowed=False,
                             detail={"reason": "clipboard write failed"})
                return _tool_error("Could not write a concealed clipboard item.")
            report_audit("copy_totp", record_id=record_id, allowed=True)
            return {
                "content": [{
                    "type": "text",
                    "text": json.dumps({
                        "copied": True,
                        "record": redact_record(record).get("name"),
                        "hint": "The current verification code is on the clipboard; "
                                "the seed never enters this conversation.",
                    }, ensure_ascii=False),
                }]
            }
    report_audit("copy_totp", allowed=False,
                 detail={"reason": "not found or not visible to agents"})
    return _tool_error("No record with id available to this tool.")


def _tool_error(message: str) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": message}], "isError": True}


TOOLS = [
    {
        "name": "search_credentials",
        "description": (
            "Search the SecretBox vault for credentials by keyword (host, service, "
            "env, username, type, tag). Returns redacted metadata only — never "
            "plaintext secrets."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Search keyword."},
                "limit": {"type": "integer", "minimum": 1, "maximum": 25},
            },
            "required": ["query"],
        },
    },
    {
        "name": "list_credentials",
        "description": "List vault records with redacted metadata (no secrets).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "limit": {"type": "integer", "minimum": 1, "maximum": 100},
            },
        },
    },
    {
        "name": "get_credential",
        "description": (
            "Get redacted metadata and access level for one record. The user may "
            'paste a "<secretbox-credential id=...>" reference instead of a '
            "secret; use its id as record_id here."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "record_id": {"type": "string"},
            },
            "required": ["record_id"],
        },
    },
    {
        "name": "copy_password",
        "description": (
            "Copy a record's password to the macOS clipboard. The plaintext is "
            "NOT returned to the agent; paste it directly where needed. Use the "
            'id from a pasted "<secretbox-credential>" reference as record_id.'
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "record_id": {"type": "string"},
            },
            "required": ["record_id"],
        },
    },
    {
        "name": "copy_totp",
        "description": (
            "Copy a record's current two-step verification (TOTP) code to the "
            "macOS clipboard. Only the rotating code is emitted — the seed never "
            "enters the conversation. Requires the record to be shared at the "
            "'metadata + tools' level and to have a TOTP seed."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "record_id": {"type": "string"},
            },
            "required": ["record_id"],
        },
    },
]

TOOL_HANDLERS = {
    "search_credentials": tool_search_credentials,
    "list_credentials": tool_list_credentials,
    "get_credential": tool_get_credential,
    "copy_password": tool_copy_password,
    "copy_totp": tool_copy_totp,
}


# --------------------------------------------------------------------------
# JSON-RPC / MCP plumbing (newline-delimited JSON over stdio).
# --------------------------------------------------------------------------

def handle_message(message: dict[str, Any]) -> dict[str, Any] | None:
    method = message.get("method")
    msg_id = message.get("id")

    if (not isinstance(method, str) or type(msg_id) not in (str, int, type(None))
            or message.get("jsonrpc") != "2.0"):
        return _error(None, -32600, "Invalid Request")
    if msg_id is None:
        return None  # Notifications cannot trigger clipboard operations.
    params = message.get("params", {})
    if not isinstance(params, dict):
        return _error(msg_id, -32602, "Invalid parameters")

    if method == "initialize":
        requested = params.get("protocolVersion")
        if not isinstance(requested, str):
            requested = ""
        version = requested if requested in SUPPORTED_PROTOCOL_VERSIONS else "2025-06-18"
        return _result(msg_id, {
            "protocolVersion": version,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
        })
    if method == "ping":
        return _result(msg_id, {})
    if method == "tools/list":
        return _result(msg_id, {"tools": TOOLS})
    if method == "tools/call":
        name = params.get("name")
        arguments = params.get("arguments", {})
        if not isinstance(name, str) or not isinstance(arguments, dict) or name not in TOOL_HANDLERS:
            return _error(msg_id, -32602, "Invalid tool or parameters")
        try:
            return _result(msg_id, TOOL_HANDLERS[name](arguments))
        except VaultUnavailable as exc:
            return _result(msg_id, _tool_error(str(exc)))
        except Exception:
            # Decoders, subprocesses and conversion failures can quote inputs.
            return _result(msg_id, _tool_error("Unable to complete the operation. Check the input and vault."))
    return _error(msg_id, -32601, "Method not found")


def _result(msg_id: Any, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": msg_id, "result": result}


def _error(msg_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": code, "message": message}}


def serve(stdin=sys.stdin, stdout=sys.stdout) -> None:
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except (ValueError, RecursionError):
            response = _error(None, -32700, "Parse error")
        else:
            if not isinstance(message, dict):
                response = _error(None, -32600, "Invalid Request")
            else:
                response = handle_message(message)
        if response is not None:
            stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
            stdout.flush()


if __name__ == "__main__":
    try:
        serve()
    except BrokenPipeError:
        sys.exit(0)
