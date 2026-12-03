"""Command-line entry point."""

from __future__ import annotations

import sys

USAGE = """usage: solo-dm <command> [options]

commands:
  play      run a session as DM with an AI party
  import    draft a scenario from PDF/DOCX/Markdown into scenarios/local/
  check     validate a scenario directory
  bakeoff   compare local models on a scripted scene
"""


def main(argv: list[str] | None = None) -> int:
    print(USAGE, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
