from pathlib import Path

import pytest
import yaml

from solo_dm.characters import CharacterSheet, SheetError, load_sheet

FIX = Path(__file__).parent / "fixtures" / "characters"


@pytest.fixture
def fighter() -> CharacterSheet:
    return load_sheet(FIX / "test_fighter.yaml")


@pytest.fixture
def wizard() -> CharacterSheet:
    return load_sheet(FIX / "test_wizard.yaml")


def test_skill_check_proficient(fighter: CharacterSheet) -> None:
    assert fighter.prof == 2
    assert fighter.check_expr("athletics") == "1d20+5"


def test_skill_check_unproficient_adv(fighter: CharacterSheet) -> None:
    assert fighter.check_expr("arcana", "adv") == "2d20kh1"


def test_ability_check_and_save(fighter: CharacterSheet) -> None:
    assert fighter.check_expr("str") == "1d20+3"
    assert fighter.save_expr("con") == "1d20+4"
    assert fighter.save_expr("cha", "dis") == "2d20kl1-1"
    assert fighter.initiative_expr() == "1d20+1"


def test_expertise_doubles_prof(wizard: CharacterSheet) -> None:
    assert wizard.check_expr("Arcana") == "1d20+7"
    assert wizard.check_expr("history") == "1d20+5"


def test_attack_exprs(fighter: CharacterSheet) -> None:
    assert fighter.attack_exprs("Longsword") == ("1d20+5", "1d8+3")


def test_finesse_uses_better_mod(wizard: CharacterSheet, fighter: CharacterSheet) -> None:
    assert fighter.attack_exprs("dagger") == ("1d20+5", "1d4+3")


def test_spell_attack_and_dc(wizard: CharacterSheet) -> None:
    assert wizard.spell_attack_expr() == "1d20+5"
    assert wizard.spell_attack_expr("adv") == "2d20kh1+5"
    assert wizard.spell_save_dc() == 13


def test_find_spell_case_insensitive(wizard: CharacterSheet) -> None:
    assert wizard.find_spell("fire bolt").level == 0
    assert wizard.find_spell("BURNING HANDS").save == "dex"
    assert wizard.find_spell("Fireball") is None
    assert wizard.find_weapon("quarterstaff").damage == "1d6"
    assert wizard.find_weapon("bow") is None


def test_unknown_skill_raises(fighter: CharacterSheet) -> None:
    with pytest.raises(ValueError, match="lockpicking"):
        fighter.check_expr("lockpicking")


def test_load_sheet_error_names_field(tmp_path: Path) -> None:
    data = yaml.safe_load((FIX / "test_fighter.yaml").read_text())
    del data["hp_max"]
    bad = tmp_path / "bad.yaml"
    bad.write_text(yaml.safe_dump(data))
    with pytest.raises(SheetError, match="hp_max") as exc:
        load_sheet(bad)
    assert "bad.yaml" in str(exc.value)
