"""Resolve a stable release once for the workflow cache, checkout and artifact."""

import os
from pathlib import Path

from checkout import stable_tag
from configure import settings


if __name__ == "__main__":
    settings()
    if os.environ["COUNTRY"].upper() not in Path("scripts/countries.txt").read_text().split():
        raise ValueError("Invalid COUNTRY code")
    version = stable_tag(os.getenv("VERSION", "latest"))[1:]
    revision = Path("VERSION").read_text().strip()
    with Path(os.environ["GITHUB_OUTPUT"]).open("a") as output:
        print(f"version={version}", file=output)
        print(f"label=nbg7815-{version}-patches-{revision}-{os.environ['GITHUB_SHA'][:8]}", file=output)
