"""What Morphogen carries beside its code, and which Morphogen this is: the same from a checkout (the Claude Code plugin) and installed."""

from __future__ import annotations

import json
import subprocess
from importlib import metadata
from pathlib import Path

PACKAGE = Path(__file__).resolve().parent


def shipped(rel: str) -> Path:
    """A file such as schemas/question.v1.json: beside the package in a checkout, in it once installed (pyproject.toml, `force-include`)."""
    beside = PACKAGE.parent / rel
    return beside if (PACKAGE.parent / "pyproject.toml").is_file() and beside.exists() else PACKAGE / rel


def commit() -> str | None:
    """The commit this Morphogen was installed from (`git+https://...`), or that its checkout is at, or that its image was built from (the file COMMIT); None when none says."""
    if (PACKAGE.parent / "COMMIT").is_file():
        return (PACKAGE.parent / "COMMIT").read_text().strip() or None
    if (PACKAGE.parent / ".git").exists():
        r = subprocess.run(["git", "rev-parse", "HEAD"], cwd=PACKAGE.parent, capture_output=True, text=True)
        return r.stdout.strip() or None
    try:
        said = metadata.distribution("morphogen").read_text("direct_url.json")
    except metadata.PackageNotFoundError:
        return None
    return ((json.loads(said) if said else {}).get("vcs_info") or {}).get("commit_id")


def version() -> str:
    try:
        v = metadata.version("morphogen")
    except metadata.PackageNotFoundError:
        v = "not installed"
    return f"morphogen {v}" + (f" ({c[:12]})" if (c := commit()) else "")
