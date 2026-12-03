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
