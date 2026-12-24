"""Settings for running on a web host. With none of them set, the app is local only."""
from __future__ import annotations

import os


def names() -> list[str]:
    """Web addresses the app answers to. Render sets the first one itself; SPINE_HOSTS adds others, split by commas."""
    given = [os.environ.get("RENDER_EXTERNAL_HOSTNAME", ""), *os.environ.get("SPINE_HOSTS", "").split(",")]
    return [n.strip() for n in given if n.strip()]


def setup_code() -> str:
    """The secret a person must type to create the owner account on a web host."""
    return os.environ.get("SPINE_SETUP_CODE", "").strip()
