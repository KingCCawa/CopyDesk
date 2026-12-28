"""Optional public GitHub App metadata shared by desktop builds and the verifier."""
import os
from pathlib import Path
import re
import sys


CLIENT_ENV = "COPYDESK_GITHUB_CLIENT_ID"
CLIENT_FILE = "copydesk-github-client.txt"


def _public_id(value):
    # This value is public in a distributed build. Reject numeric App IDs,
    # paths, tokens, long secrets and multi-line configuration.
    value = value.strip()
    if value and not re.fullmatch(r"[A-Za-z][a-zA-Z0-9.]{7,31}", value):
        raise ValueError("Expected a public GitHub App client ID")
    return value


def add_client_metadata(args, work):
    """Only opt-in build metadata is bundled. No profile or .env lookup."""
    value = _public_id(os.getenv(CLIENT_ENV, ""))
    if value:
        path = Path(work) / CLIENT_FILE
        path.write_text(value, encoding="ascii")
        args.extend(["--add-data", f"{path}:."])


def public_client_id(default=""):
    try:
        override = _public_id(os.getenv(CLIENT_ENV, ""))
        if override:
            return override
        root = getattr(sys, "_MEIPASS", None)
        if root and getattr(sys, "frozen", False):
            path = Path(root) / CLIENT_FILE
            if path.is_file():
                return _public_id(path.read_text(encoding="ascii"))
        return _public_id(default)
    except (OSError, ValueError):
        # A broken optional integration must not prevent startup or CLI use.
        return ""
