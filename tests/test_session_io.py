import json
from pathlib import Path

import yaml
from conftest import ROOT

from solo_dm.archetypes import load_archetypes, load_party
from solo_dm.config import ModelSettings, Settings
from solo_dm.engine.engine import Engine
from solo_dm.events import Channel, EventLog
from solo_dm.model_client import ScriptedClient
from solo_dm.scenario import load_scenario
from solo_dm.session_io import make_session_writer, new_session_dir, write_log_md, write_status
from solo_dm.state import GameState

SC = load_scenario(ROOT / "scenarios" / "example", "heist-watch")


def _engine(tmp_path: Path) -> tuple[Engine, Path]:
    sdir = new_session_dir(tmp_path / "local", SC.player.title)
    eng = Engine(
        Settings(model=ModelSettings(name="t")),
        SC,
        load_party(ROOT / "party" / "starter"),
        load_archetypes(ROOT / "archetypes"),
        ScriptedClient([]),
        EventLog(sdir / "log.jsonl"),
        session_writer=make_session_writer(sdir, tmp_path / "local"),
    )
    eng.start()
    return eng, sdir


def test_session_dir_created_at_start(tmp_path: Path) -> None:
    d = new_session_dir(tmp_path / "local", "The Granary Watch!")
    assert d.is_dir()
    assert d.parent == tmp_path / "local" / "sessions"
    assert d.name.endswith("-the-granary-watch")
    d2 = new_session_dir(tmp_path / "local", "The Granary Watch!")
    assert d2 != d and d2.is_dir()


def test_log_md_includes_whispers_and_thoughts_in_full(tmp_path: Path) -> None:
    log = EventLog()
    log.append(Channel.TABLE, "dm", "Night falls.")
    log.append(
        Channel.WHISPER, "vex", "WHISPER-TEXT", recipients={"vex", "pip"}, data={"to": ["pip"]}
    )
    log.append(Channel.THOUGHT, "pip", "THOUGHT-TEXT", recipients={"pip"})
    out = tmp_path / "log.md"
    write_log_md(log, out)
    text = out.read_text()
    assert "WHISPER-TEXT" in text and "THOUGHT-TEXT" in text
    assert "#2" in text and "whisper" in text and "Vex → Pip" in text


def test_status_contains_knowledge_and_hp(starter_state: GameState, tmp_path: Path) -> None:
    starter_state.damage("vex", 4)
    starter_state.add_knowledge("vex", "The miller lies.")
    out = tmp_path / "status.yaml"
    write_status(starter_state, SC.player, out, "Wren was spared.")
    data = yaml.safe_load(out.read_text())
    assert data["scenario"] == "The Granary Watch" and data["variant"] == "heist-watch"
    assert data["outcome"] == "Wren was spared."
    vex = data["characters"]["vex"]
    assert vex["hp"] == 20 and vex["hp_max"] == 24
    assert vex["knowledge"] == ["The miller lies."]


def test_jsonl_survives_without_end(tmp_path: Path) -> None:
    eng, sdir = _engine(tmp_path)
    eng.handle("/check perception")
    lines = (sdir / "log.jsonl").read_text().splitlines()
    assert len(lines) == len(eng.log.all()) >= 5
    assert json.loads(lines[-1])["id"] == eng.log.all()[-1].id


def test_end_writes_log_and_status(tmp_path: Path) -> None:
    eng, sdir = _engine(tmp_path)
    eng.handle("/damage brannoc 3")
    eng.handle("/end")
    assert (sdir / "log.md").exists()
    status = yaml.safe_load((tmp_path / "local" / "campaign" / "status.yaml").read_text())
    assert status["characters"]["brannoc"]["hp"] == 28
    assert (sdir / "status.yaml").exists()
    assert "Session saved to" in eng.log.all()[-2].text
