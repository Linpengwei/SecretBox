#!/usr/bin/env python3
"""Check the repository's local Markdown links and public language pairs offline."""
from __future__ import annotations

import re
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
PAIRS = (
    "README", "AGENTS", "ROADMAP", "TESTING", "DEPLOYMENT", "RELEASING", "SECURITY", "CONTRIBUTING",
    "BETA_NOTES", "CODE_OF_CONDUCT", "server/README", "mcp-server/README",
)
LINK = re.compile(r"\[[^\]]*\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)")
HTML_LINK = re.compile(r"""<(?:a|img)\b[^>]*?\b(?:src|href)\s*=\s*["']([^"']+)["']""", re.IGNORECASE)
HEADING = re.compile(r"^#{1,6}\s+(.+?)\s*#*\s*$")


def content(path: Path):
    fenced = False
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if line.lstrip().startswith(("```", "~~~")):
            fenced = not fenced
        elif not fenced:
            yield number, line


def anchors(path: Path) -> set[str]:
    names = set()
    for _, line in content(path):
        if match := HEADING.match(line):
            slug = re.sub(r"[^\w -]", "", match.group(1).lower()).replace(" ", "-")
            name, suffix = slug, 0
            while name in names:
                suffix += 1
                name = f"{slug}-{suffix}"
            names.add(name)
        names.update(re.findall(r'<a (?:id|name)="([^"]+)"', line))
    return names


def check() -> int:
    docs = {path for directory in ("", ".github", "server", "server/docs", "mcp-server", "MAUI", "testsets/persona200")
            for path in (ROOT / directory).glob("*.md")}
    errors = []
    for stem in PAIRS:
        left, right = (ROOT / (stem + suffix) for suffix in (".md", ".zh-CN.md"))
        for path, peer in ((left, right), (right, left)):
            if path not in docs or f"]({peer.name})" not in path.read_text(encoding="utf-8"):
                errors.append(f"{path.relative_to(ROOT)}: missing file or navigation link to {peer.name}")

    headings = {p: anchors(p) for p in docs}
    count = 0
    for path in sorted(docs):
        for number, line in content(path):
            line = re.sub(r"`[^`]*`", "", line)
            for value in LINK.findall(line) + HTML_LINK.findall(line):
                url = urlsplit(value)
                if url.scheme or url.netloc:
                    continue
                count += 1
                target = (path.parent / unquote(url.path)).resolve() if url.path else path
                if not target.is_relative_to(ROOT) or not target.exists():
                    reason = "missing local path"
                elif url.fragment and target in headings and unquote(url.fragment) not in headings[target]:
                    reason = "missing section"
                else:
                    continue
                errors.append(f"{path.relative_to(ROOT)}:{number}: {reason} {value}")
    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 1
    print(f"Checked {count} local links in {len(docs)} documents and {len(PAIRS)} language pairs.")
    return 0


if __name__ == "__main__":
    raise SystemExit(check())
