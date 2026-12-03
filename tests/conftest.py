from pathlib import Path

import pytest

from solo_dm.archetypes import load_party
from solo_dm.characters import CharacterSheet, load_sheet
from solo_dm.state import GameState

ROOT = Path(__file__).resolve().parents[1]
FIX = Path(__file__).parent / "fixtures"


@pytest.fixture
def fighter_sheet() -> CharacterSheet:
    return load_sheet(FIX / "characters" / "test_fighter.yaml")


@pytest.fixture
def wizard_sheet() -> CharacterSheet:
    return load_sheet(FIX / "characters" / "test_wizard.yaml")


@pytest.fixture
def state(fighter_sheet: CharacterSheet, wizard_sheet: CharacterSheet) -> GameState:
    return GameState.from_sheets([fighter_sheet, wizard_sheet])


@pytest.fixture
def starter_state() -> GameState:
    return GameState.from_sheets(load_party(ROOT / "party" / "starter").members)


SENTINEL = "DMONLY-SENTINEL"


def make_sentinel_scenario(dest: Path) -> Path:
    """Copy the example scenario and plant SENTINEL in every DM-only field."""
    import shutil

    import yaml

    src = ROOT / "scenarios" / "example"
    shutil.copytree(src, dest)
    for name in ("locations.yaml", "npcs.yaml", "items.yaml"):
        entries = yaml.safe_load((dest / name).read_text())
        for e in entries:
            e["dm"] = f"{SENTINEL} {e['dm']}"
        (dest / name).write_text(yaml.safe_dump(entries))
    vpath = dest / "variants" / "heist-watch.yaml"
    variant = yaml.safe_load(vpath.read_text())
    variant["start"] = f"{SENTINEL} {variant['start']}"
    for seg in variant["timeline"]:
        seg["dm"] = f"{SENTINEL} {seg['dm']}"
    vpath.write_text(yaml.safe_dump(variant))
    (dest / "dm_notes.md").write_text(f"{SENTINEL}\n" + (dest / "dm_notes.md").read_text())
    return dest


@pytest.fixture
def sentinel_dir(tmp_path: Path) -> Path:
    return make_sentinel_scenario(tmp_path / "sentinel")


def reply_json(**overrides: object) -> str:
    """A valid PlayerReply as JSON; override any top-level field or action."""
    import json

    base: dict = {
        "thought": "thinking",
        "say": None,
        "whispers": [],
        "to_dm": None,
        "action": {"kind": "none", "name": None, "target": None, "detail": "", "slot_level": None},
        "pass": False,
    }
    action = overrides.pop("action", None)
    if action:
        base["action"].update(action)
    base.update(overrides)
    return json.dumps(base)
