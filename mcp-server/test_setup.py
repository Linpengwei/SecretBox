"""Run the installer with a completely separate home, config and search path."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

SETUP = Path(__file__).resolve().parents[1] / "scripts/setup_mcp.py"


def run(home, *args, code=0):
    proc = subprocess.run(
        [sys.executable, str(SETUP), *args], env={"HOME": str(home), "PATH": str(home / "bin")},
        text=True, capture_output=True, timeout=10,
    )
    assert proc.returncode == code, (proc.stdout, proc.stderr)
    return proc.stdout + proc.stderr


def test_preview_check_update_preserves_other_data_and_uninstall(tmp_path):
    config = tmp_path / ".claude.json"
    config.write_text('{"mcpServers":{"other":{},"secretbox":{"env":{"EXAMPLE":"private-marker"}}}}')
    before = config.read_bytes()
    for args, code in [(["--dry-run"], 0), (["--check"], 1)]:
        output = run(tmp_path, "--claude-code", *args, code=code)
        assert "private-marker" not in output and config.read_bytes() == before
    assert list(tmp_path.iterdir()) == [config]
    run(tmp_path, "--claude-code")
    updated = json.loads(config.read_text())["mcpServers"]
    assert updated["secretbox"]["command"] == sys.executable
    assert Path(updated["secretbox"]["args"][0]).is_file()
    assert updated["secretbox"]["env"] == {"EXAMPLE": "private-marker"}
    run(tmp_path, "--claude-code", "--check")
    run(tmp_path, "--claude-code")
    backups = list(tmp_path.glob(".claude.json.bak-*"))
    assert len(backups) == 1 and backups[0].read_bytes() == before
    assert not (backups[0].stat().st_mode & 0o077)
    run(tmp_path, "--claude-code", "--remove")
    run(tmp_path, "--claude-code", "--remove", "--check")
    assert json.loads(config.read_text())["mcpServers"] == {"other": {}}


def test_codex_preserves_custom_options_and_other_sections(tmp_path):
    config = tmp_path / ".codex/config.toml"
    config.parent.mkdir()
    section = '[other]\nvalue = "other"\n'
    config.write_text('# header\n[mcp_servers.secretbox]\ncommand="old"\nargs=[]\nenabled=false\n'
                      '[mcp_servers.secretbox.env]\nEXAMPLE="private"\n' + section)
    run(tmp_path, "--codex")
    run(tmp_path, "--codex", "--check")
    result = config.read_text()
    assert result.startswith("# header") and result.endswith(section)
    assert 'EXAMPLE="private"' in result and "enabled=false" in result
    run(tmp_path, "--codex", "--remove")
    assert config.read_text() == "# header\n" + section


@pytest.mark.parametrize("path,client", [
    (".claude.json", "--claude-code"), (".codex/config.toml", "--codex"),
    (".config/opencode/opencode.jsonc", "--opencode"),
])
def test_unparseable_or_commented_configs_remain_untouched(tmp_path, path, client):
    config = tmp_path / path
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text("{ private-marker")
    assert "private-marker" not in run(tmp_path, client, code=1)
    assert config.read_text() == "{ private-marker"
    assert list(config.parent.iterdir()) == [config]


def test_all_uses_detection(tmp_path):
    (tmp_path / ".claude.json").write_text("{}")
    output = run(tmp_path, "--all", "--dry-run")
    assert "claude-code" in output and "codex" not in output and "opencode" not in output


@pytest.mark.parametrize("version", ["1", "2"])
def test_opencode_preserves_the_existing_version_and_opt_out(tmp_path, version):
    config = tmp_path / ".config/opencode/opencode.json"
    run(tmp_path, "--opencode", "--opencode-version", version)
    data = json.loads(config.read_text())
    servers = data["mcp"] if version == "1" else data["mcp"]["servers"]
    assert list(servers) == ["secretbox"]
    assert servers["secretbox"]["type"] == "local"
    assert "enabled" not in servers["secretbox"] and "disabled" not in servers["secretbox"]
    opt_out = {"enabled": False} if version == "1" else {"disabled": True}
    servers["secretbox"].update(**opt_out, command=["old"])
    servers["other"] = {"type": "local", "command": ["other"]}
    config.write_text(json.dumps(data))
    run(tmp_path, "--opencode")
    run(tmp_path, "--opencode", "--check")
    mcp = json.loads(config.read_text())["mcp"]
    current = mcp if version == "1" else mcp["servers"]
    assert current["other"] == servers["other"]
    assert current["secretbox"] == {**opt_out, "type": "local", "command": [sys.executable, str(SETUP.parent.parent / "mcp-server/secretbox_mcp.py")]}
    run(tmp_path, "--opencode", "--opencode-version", "2" if version == "1" else "1", code=1)
    run(tmp_path, "--opencode", "--remove")
    assert "secretbox" not in config.read_text()
