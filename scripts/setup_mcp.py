#!/usr/bin/env python3
"""Register the local SecretBox stdio adapter. Run --dry-run before installation
to see the affected paths. --check is read-only and returns nonzero on drift.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

try:
    import tomllib
except ImportError:  # Python 3.10 can use tomli (also installed with pytest).
    try:
        import tomli as tomllib
    except ImportError:
        tomllib = None

HOME = Path.home()
SERVER = Path(__file__).resolve().parents[1] / "mcp-server" / "secretbox_mcp.py"
COMMAND = [sys.executable, str(SERVER)]
CLIENTS = {
    "claude-code": (HOME / ".claude.json", "claude"),
    "claude-desktop": (HOME / "Library/Application Support/Claude/claude_desktop_config.json", None),
    "codex": (Path(os.getenv("CODEX_HOME") or HOME / ".codex") / "config.toml", "codex"),
    "opencode": (Path(os.getenv("XDG_CONFIG_HOME") or HOME / ".config") / "opencode/opencode.json", "opencode"),
}


def detected(name: str) -> bool:
    path, program = CLIENTS[name]
    if path.exists() or (program and shutil.which(program)):
        return True
    if name == "claude-desktop":
        return path.parent.is_dir() or Path("/Applications/Claude.app").exists()
    return name == "opencode" and path.with_suffix(".jsonc").exists()


def edit_json(text: str, opencode: bool, remove: bool, version: str = "auto") -> str:
    data = json.loads(text) if text.strip() else {}
    key = "mcp" if opencode else "mcpServers"
    if not isinstance(data, dict) or not isinstance(data.get(key, {}), dict):
        raise ValueError("unexpected JSON config")
    servers = data.setdefault(key, {})
    if opencode:
        # Never mix a v1 server map with the v2 mcp.servers container.
        v1 = any(isinstance(entry, dict) and ("type" in entry or "command" in entry or "url" in entry)
                 for name, entry in servers.items() if name != "servers")
        v2 = "servers" in servers
        if (v1 and (v2 or version == "2")) or (v2 and version == "1"):
            raise ValueError("conflicting OpenCode configuration versions")
        if not v1 and version != "1":
            servers = servers.setdefault("servers", {})
            if not isinstance(servers, dict):
                raise ValueError("unexpected OpenCode server map")
    if remove:
        if "secretbox" not in servers:
            return text
        del servers["secretbox"]
    else:
        original = servers.get("secretbox", {})
        if not isinstance(original, dict) or "url" in original:
            raise ValueError("unexpected server entry")
        updated = dict(original)
        if opencode:
            updated.update(type="local", command=COMMAND)
            # Both releases autostart local servers. Retain any explicit
            # v1 enabled or v2 disabled flag set by the operator.
        else:
            updated.update(command=COMMAND[0], args=COMMAND[1:])
        if updated == original:
            return text
        servers["secretbox"] = updated
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def edit_codex(text: str, remove: bool) -> str:
    """Edit only our two settings. Validate the entire semantic diff when
    modifying existing TOML, including multiline values and nested tables.
    """
    if text.strip() and not tomllib:
        raise ValueError("TOML validation requires Python 3.11+ or tomli")
    data = tomllib.loads(text) if text.strip() else {}
    servers = data.setdefault("mcp_servers", {})
    if not isinstance(servers, dict):
        raise ValueError("unexpected TOML config")
    if remove and "secretbox" not in servers:
        return text
    entry = servers.setdefault("secretbox", {})
    if not isinstance(entry, dict) or ("url" in entry and not remove):
        raise ValueError("unexpected TOML entry")
    if remove:
        del servers["secretbox"]
        if not servers and not re.search(r"(?m)^\s*\[mcp_servers\]", text):
            del data["mcp_servers"]
    else:
        if entry.get("command") == COMMAND[0] and entry.get("args") == COMMAND[1:]:
            return text
        entry.update(command=COMMAND[0], args=COMMAND[1:])

    header = "[mcp_servers.secretbox]"
    settings = [
        "command = " + json.dumps(COMMAND[0], ensure_ascii=False) + "\n",
        "args = " + json.dumps(COMMAND[1:], ensure_ascii=False) + "\n",
    ]
    output = []
    active = drop = found = False
    for line in text.splitlines(keepends=True):
        if line.lstrip().startswith("["):
            name = line.split("#", 1)[0].strip()
            active = name == header
            drop = remove and (active or name.startswith("[mcp_servers.secretbox."))
            if active and not remove:
                found = True
                output.extend([line.rstrip("\r\n") + "\n", *settings])
                continue
        if drop or (active and re.match(r"\s*(?:command|args)\s*=", line)):
            continue
        output.append(line)
    if not remove and not found:
        output.extend(["\n" if text.endswith("\n") or not text else "\n\n", header + "\n", *settings])
    result = "".join(output)
    if tomllib and tomllib.loads(result) != data:
        raise ValueError("unexpected TOML edit")
    return result


def save(path: Path, text: str, previous: bytes | None) -> None:
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
    try:
        temp.write_text(text, encoding="utf-8")
        if previous is not None:
            if path.read_bytes() != previous:
                raise ValueError("config changed while editing")
            with tempfile.NamedTemporaryFile(dir=path.parent, prefix=path.name + ".bak-", delete=False) as backup:
                backup.write(previous)
                print("  backup", backup.name)
            os.replace(temp, path)
        else:
            os.link(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def update(name: str, args: argparse.Namespace) -> bool:
    path, _ = CLIENTS[name]
    if name == "opencode" and path.with_suffix(".jsonc").exists():
        print("OpenCode uses JSONC. Preserve its comments and edit the secretbox entry manually.")
        if not args.remove:
            print(edit_json("", True, False, args.opencode_version))
        return False
    if path.is_symlink():
        path = path.resolve(strict=True)
    previous = path.read_bytes() if path.exists() else None
    text = previous.decode() if previous is not None else ""
    if name == "codex":
        result = edit_codex(text, args.remove)
    else:
        result = edit_json(text, name == "opencode", args.remove, args.opencode_version)
    if result == text:
        print(name, "unchanged", path)
        return True
    if args.check or args.dry_run:
        print(name, "would remove" if args.remove else "would update", path)
        return not args.check
    save(path, result, previous)
    print(name, "removed" if args.remove else "updated", path)
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in CLIENTS:
        parser.add_argument("--" + name, action="store_true")
    parser.add_argument("--opencode-version", choices=("auto", "1", "2"), default="auto",
                        help="preserve the existing server map, default to v2 for a fresh config")
    parser.add_argument("--all", action="store_true", help="only clients detected on this machine")
    parser.add_argument("--remove", action="store_true", help="remove registration")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="preview paths without writing")
    mode.add_argument("--check", action="store_true", help="verify registration without writing")
    args = parser.parse_args()
    selected = [name for name in CLIENTS if getattr(args, name.replace("-", "_")) or (args.all and detected(name))]
    if not selected:
        parser.error("No clients selected or detected. Specify a client such as --codex.")
    if not args.remove and not SERVER.is_file():
        parser.error(f"Missing server file {SERVER}")
    success = True
    for name in selected:
        try:
            success &= update(name, args)
        except (OSError, ValueError, TypeError) as error:
            # Config parsers can quote API keys. Do not echo their input.
            reason = "Use Python 3.11+ or install tomli to edit TOML." if name == "codex" and not tomllib else (
                "Check permissions, syntax and any custom SecretBox settings."
            )
            print(f"{name} failed ({type(error).__name__}). {reason}", file=sys.stderr)
            success = False
    return 0 if success else 1


if __name__ == "__main__":
    sys.exit(main())
