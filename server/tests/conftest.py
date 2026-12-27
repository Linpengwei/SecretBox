"""Pytest bootstrap.

The suite must never touch the developer's database and must not depend on
their shell environment. Both settings are read at import time by
`app.config`, so they are pinned here, before any test module imports the app:

- the development keys are accepted by definition (the suite runs on them);
- use only an explicit test URL or a throwaway file. Ignore DATABASE_URL from
  developer shells because several tests delete whole tables.
"""
from __future__ import annotations

import atexit
import os
import shutil
import tempfile
from pathlib import Path

for _name in ("ENCRYPTION_KEY", "FINGERPRINT_KEY", "SECRETBOX_API_TOKEN", "SECRETBOX_AUDIT_TOKEN"):
    os.environ.pop(_name, None)
    os.environ.pop(_name + "_FILE", None)
os.environ.pop("SECRETBOX_CORS_ORIGINS", None)
os.environ["SECRETBOX_RATE_LIMIT"] = "1"
os.environ["SECRETBOX_DEV"] = "1"

if os.environ.get("SECRETBOX_TEST_DATABASE_URL"):
    os.environ["DATABASE_URL"] = os.environ["SECRETBOX_TEST_DATABASE_URL"]
else:
    _database_dir = Path(tempfile.mkdtemp(prefix="secretbox-tests-"))
    os.environ["DATABASE_URL"] = f"sqlite:///{_database_dir / 'tests.db'}"
    atexit.register(shutil.rmtree, _database_dir, ignore_errors=True)
