"""Command-line entry point: play, import, check, bakeoff."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _cmd_check(args: argparse.Namespace) -> int:
    from solo_dm.scenario import check_scenario

    problems = check_scenario(Path(args.directory))
    if not problems:
        print(f"OK: {args.directory} is playable")
        return 0
    print(f"{len(problems)} problem(s) in {args.directory}:")
    for p in problems:
        print(f"  - {p}")
    return 1


def _cmd_play(args: argparse.Namespace) -> int:
    from rich.console import Console

    from solo_dm.archetypes import PartyError, load_archetypes, load_party
    from solo_dm.config import ConfigError, load_settings
    from solo_dm.engine.engine import Engine
    from solo_dm.events import EventLog
    from solo_dm.model_client import ModelUnavailable, OllamaClient
    from solo_dm.scenario import ScenarioError, load_scenario
    from solo_dm.session_io import make_session_writer, new_session_dir
    from solo_dm.ui.terminal import TerminalUI

    try:
        settings = load_settings(Path(args.config))
        scenario = load_scenario(Path(args.scenario), args.variant)
        party = load_party(Path(args.party), include_optional=args.with_optional)
        archetypes = load_archetypes(Path(args.archetypes))
    except (ConfigError, ScenarioError, PartyError) as exc:
        print(f"solo-dm: {exc}")
        return 2
    m = settings.model
    client = OllamaClient(m.host, m.name, m.temperature, m.num_ctx, think=m.think)
    try:
        client.preflight()
    except ModelUnavailable as exc:
        print(f"solo-dm: {exc}")
        return 2

    local = settings.paths.local_dir
    session_dir = new_session_dir(local, scenario.player.title)
    console = Console(force_terminal=True)
    ui = TerminalUI(None, console, secrets_hidden=args.secrets == "hidden")
    engine = Engine(
        settings,
        scenario,
        party,
        archetypes,
        client,
        EventLog(session_dir / "log.jsonl"),
        on_event=ui.on_event,
        on_thinking=ui.on_thinking,
        session_writer=make_session_writer(session_dir, local),
    )
    ui.engine = engine
    console.print(
        f"[dim]Session folder: {session_dir}  ·  model: {m.name}  ·  secrets: {args.secrets}[/dim]"
    )
    engine.start()
    ui.run()
    return 0


def _cmd_import(args: argparse.Namespace) -> int:
    from solo_dm.config import ConfigError, load_settings
    from solo_dm.importer import DraftError, ImportRefused, SourceError, draft_scenario
    from solo_dm.model_client import ModelUnavailable, OllamaClient

    try:
        settings = load_settings(Path(args.config))
    except ConfigError as exc:
        print(f"solo-dm: {exc}")
        return 2
    m = settings.model
    client = OllamaClient(m.host, m.name, 0.2, m.num_ctx, think=m.think)
    try:
        client.preflight()
        print(f"Drafting {args.name!r} from {len(args.files)} file(s) with {m.name}…")
        out = draft_scenario(
            [Path(f).expanduser() for f in args.files],
            args.name,
            args.variant,
            client,
            out_root=Path(args.out),
            num_ctx=m.num_ctx,
            force=args.force,
        )
    except (ModelUnavailable, SourceError, ImportRefused, DraftError, FileNotFoundError) as exc:
        print(f"solo-dm: {exc}")
        return 2
    print(f"Draft written to {out}. Read {out / 'REVIEW.md'} next.")
    return 0


def _cmd_bakeoff(args: argparse.Namespace) -> int:
    from solo_dm.bakeoff import run_bakeoff
    from solo_dm.config import ConfigError, load_settings
    from solo_dm.model_client import ModelUnavailable, OllamaClient

    try:
        settings = load_settings(Path(args.config))
    except ConfigError as exc:
        print(f"solo-dm: {exc}")
        return 2
    models = [m.strip() for m in args.models.split(",") if m.strip()]
    m = settings.model
    try:
        for name in models:
            OllamaClient(m.host, name, m.temperature, m.num_ctx).preflight()
    except ModelUnavailable as exc:
        print(f"solo-dm: {exc}")
        return 2
    results = run_bakeoff(models, Path(args.scene), settings)
    for r in results:
        print(
            f"{r.model}: {r.replies} replies, {r.invalid_first_try} invalid first try, "
            f"{r.fallbacks} fallbacks, {r.mean_seconds:.1f}s per call"
        )
    if results:
        print(f"Transcripts and summary: {results[0].transcript_path.parent}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="solo-dm", description="A human DM and an AI party.")
    sub = parser.add_subparsers(dest="command", required=True)

    play = sub.add_parser("play", help="run a session as DM with an AI party")
    play.add_argument("--scenario", required=True, help="scenario directory")
    play.add_argument("--variant", required=True, help="variant id from scenario.yaml")
    play.add_argument("--party", default=str(PROJECT_ROOT / "party" / "starter"))
    play.add_argument("--with-optional", action="store_true", help="include optional members")
    play.add_argument("--archetypes", default=str(PROJECT_ROOT / "archetypes"))
    play.add_argument("--secrets", choices=["hidden", "visible"], default="hidden")
    play.add_argument("--config", default="solo-dm.toml")
    play.set_defaults(func=_cmd_play)

    check = sub.add_parser("check", help="validate a scenario directory")
    check.add_argument("directory")
    check.set_defaults(func=_cmd_check)

    imp = sub.add_parser("import", help="draft a scenario into scenarios/local/")
    imp.add_argument("files", nargs="+", help="PDF, DOCX or Markdown source files")
    imp.add_argument("--name", required=True, help="scenario folder name")
    imp.add_argument("--variant", default="guards", help="variant id to draft")
    imp.add_argument("--out", default=str(PROJECT_ROOT / "scenarios" / "local"))
    imp.add_argument("--force", action="store_true", help="overwrite an existing draft")
    imp.add_argument("--config", default="solo-dm.toml")
    imp.set_defaults(func=_cmd_import)

    bake = sub.add_parser("bakeoff", help="compare local models on a scripted scene")
    bake.add_argument("--models", required=True, help="comma-separated Ollama model names")
    bake.add_argument(
        "--scene", default=str(PROJECT_ROOT / "scenarios" / "example" / "bakeoff.yaml")
    )
    bake.add_argument("--config", default="solo-dm.toml")
    bake.set_defaults(func=_cmd_bakeoff)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
