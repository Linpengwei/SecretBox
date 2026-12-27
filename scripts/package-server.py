#!/usr/bin/env python3
"""Package only public server sources. Never walk a checkout or a data folder."""
from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import re
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULES = (
    "__init__", "access", "ai", "audit", "config", "database", "hardening", "legacy",
    "main", "maintenance", "manage", "models", "redaction", "risk", "schemas", "security", "storage",
)
FILES = (
    "LICENSE", "DEPLOYMENT.md", "DEPLOYMENT.zh-CN.md", "compose.yaml", "scripts/secretbox",
    "server/Dockerfile", "server/.dockerignore", "server/docker-compose.yml", "server/requirements.lock",
    "server/requirements-runtime.txt", "server/app/static/dashboard.html",
    *(f"server/app/{name}.py" for name in MODULES),
)


def build(version: str, directory: Path) -> Path:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}", version):
        raise ValueError("Version must be a short alphanumeric release identifier.")
    prefix = f"secretbox-server-{version}"
    archive = directory / f"{prefix}.tar.gz"
    checksum = archive.with_suffix(".gz.sha256")
    directory.mkdir(parents=True, exist_ok=True)
    if any(p.exists() or p.is_symlink() for p in (archive, checksum)):
        raise FileExistsError("Choose a fresh output directory or version.")
    output = io.BytesIO()
    with gzip.GzipFile(fileobj=output, mode="wb", mtime=0, compresslevel=9) as compressed:
        with tarfile.open(fileobj=compressed, mode="w", format=tarfile.USTAR_FORMAT) as bundle:
            for name in sorted(FILES):
                path = ROOT / name
                if path.resolve() != path or not path.is_file():
                    raise ValueError(f"Expected a regular source file at {name}.")
                data = path.read_bytes()
                metadata = tarfile.TarInfo(f"{prefix}/{name}")
                metadata.mode = 0o755 if name == "scripts/secretbox" else 0o644
                metadata.size = len(data)
                bundle.addfile(metadata, io.BytesIO(data))
    data = output.getvalue()
    # A reader should never see a partial archive, even when packaging is interrupted.
    with tempfile.TemporaryDirectory(dir=directory) as work:
        payload = Path(work) / archive.name
        sidecar = Path(work) / checksum.name
        payload.write_bytes(data)
        sidecar.write_bytes(f"{hashlib.sha256(data).hexdigest()}  {archive.name}\n".encode("ascii"))
        archive.hardlink_to(payload)
        checksum.hardlink_to(sidecar)
    return archive


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", default="dev")
    parser.add_argument("--output", type=Path, default=ROOT / "artifacts")
    args = parser.parse_args()
    try:
        print(build(args.version, args.output))
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
