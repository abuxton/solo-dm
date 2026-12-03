"""Session output: a readable full log, and the campaign status file."""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

import yaml

from solo_dm.events import Channel, EventLog
from solo_dm.scenario import PlayerScenario
from solo_dm.state import GameState

if TYPE_CHECKING:
    from solo_dm.engine.engine import Engine, SessionWriter

LABELS = {
    Channel.TABLE: "table",
    Channel.DM_WHISPER: "DM whisper",
    Channel.TO_DM: "note to DM",
    Channel.WHISPER: "whisper",
    Channel.THOUGHT: "thought",
    Channel.ROLL: "roll",
    Channel.ACTION: "action",
    Channel.SYSTEM: "system",
}


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "session"


def new_session_dir(local_dir: Path, scenario_title: str) -> Path:
    base = Path(local_dir) / "sessions"
    stem = f"{datetime.now():%Y-%m-%d_%H%M}-{_slug(scenario_title)}"
    path, n = base / stem, 2
    while path.exists():
        path, n = base / f"{stem}-{n}", n + 1
    path.mkdir(parents=True)
    return path


def _who(name: str) -> str:
    return {"dm": "DM", "engine": "Engine"}.get(name, name.title())


def write_log_md(log: EventLog, path: Path) -> None:
    lines = ["# Session log", ""]
    for e in log.all():
        who = _who(e.author)
        if e.channel == Channel.WHISPER:
            to = e.data.get("to") or sorted((e.recipients or set()) - {e.author})
            who = f"{who} → {', '.join(_who(t) for t in to)}"
        elif e.channel == Channel.DM_WHISPER:
            who = f"DM → {', '.join(_who(t) for t in sorted(e.recipients or []))}"
        body = e.text.replace("\n", "\n  ")
        lines.append(f"- **#{e.id}** `{e.ts:%H:%M:%S}` *{LABELS[e.channel]}* — **{who}**: {body}")
    path.write_text("\n".join(lines) + "\n")


def write_status(
    state: GameState, scenario: PlayerScenario, path: Path, outcome_note: str = ""
) -> None:
    chars = {}
    for key, pc in state.pcs.items():
        chars[key] = {
            "name": pc.name,
            "hp": pc.hp,
            "hp_max": pc.sheet.hp_max,
            "temp_hp": pc.temp_hp,
            "slots": dict(pc.slots),
            "feature_uses": dict(pc.feature_uses),
            "conditions": sorted(pc.conditions),
            "death_saves": list(pc.death_saves),
            "coin": dict(pc.coin),
            "inventory": list(pc.inventory),
            "xp": pc.xp,
            "knowledge": list(pc.knowledge),
        }
    data = {
        "scenario": scenario.title,
        "variant": scenario.variant,
        "date": f"{datetime.now():%Y-%m-%d %H:%M}",
        "outcome": outcome_note,
        "characters": chars,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True))


def make_session_writer(session_dir: Path, local_dir: Path) -> SessionWriter:
    def writer(engine: Engine, final: bool) -> Path:
        write_log_md(engine.log, session_dir / "log.md")
        write_status(engine.state, engine.scenario.player, session_dir / "status.yaml")
        write_status(
            engine.state, engine.scenario.player, Path(local_dir) / "campaign" / "status.yaml"
        )
        return session_dir

    return writer
