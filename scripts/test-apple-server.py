#!/usr/bin/env python3
"""Exercise the shipping Swift client and FastAPI over a real loopback socket."""
from __future__ import annotations

import os
import subprocess
import tempfile
from pathlib import Path

from disposable_server import disposable_server

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "SecretBox" / "SecretBox"


def main():
    env = os.environ.copy()
    env.setdefault("DEVELOPER_DIR", "/Applications/Xcode.app/Contents/Developer")
    with tempfile.TemporaryDirectory(prefix="sb-apple-") as directory:
        binary = Path(directory) / "ServerContract"
        files = ["AppModels", "CaptureClassification", "CaptureExtraction", "CaptureParser", "CaptureRules",
                 "LocalVaultBackup", "PlatformSupport", "RecordStore", "SecretBoxAPI", "SecretBoxAppModel", "TOTPEngine"]
        subprocess.run([
            "xcrun", "swiftc", "-parse-as-library", "-default-isolation", "MainActor",
            *(APP / f"{name}.swift" for name in files),
            ROOT / "scripts" / "ServerContract.swift", "-o", binary,
        ], check=True, env=env, timeout=180)
        with disposable_server() as (url, owner, audit):
            # Keep the short-lived tokens out of command line arguments and logs.
            subprocess.run([binary, url], input=f"{owner}\n{audit}\n", text=True, check=True, timeout=90)
    print("Verified the Swift client against a disposable local server.")


if __name__ == "__main__":
    main()
