import pytest

from solo_dm import state as state_mod
from solo_dm.dice import RollResult
from solo_dm.state import GameState, NoSlot, NothingToUndo, UnknownCharacter


def test_from_sheet_starts_full(state: GameState) -> None:
    tess = state.pc("Tess")
    assert tess.hp == 28 and tess.temp_hp == 0
    assert tess.feature_uses == {"Second Wind": 2}
    assert state.pc("odo").slots == {1: 4, 2: 2}
    assert tess.inventory == ["chain mail", "shield"]
    assert tess.knowledge == []


def test_damage_uses_temp_hp_first(state: GameState) -> None:
    state.pc("tess").temp_hp = 5
    desc = state.damage("tess", 8, "slashing")
    assert state.pc("tess").temp_hp == 0
    assert state.pc("tess").hp == 25
    assert "Tess" in desc and "8" in desc


def test_hp_floor_zero_and_heal_cap_max(state: GameState) -> None:
    state.damage("tess", 100)
    assert state.pc("tess").hp == 0
    state.heal("tess", 500)
    assert state.pc("tess").hp == 28


def test_spend_slot_and_no_slot_raises(state: GameState) -> None:
    for _ in range(2):
        state.spend_slot("odo", 2)
    assert state.pc("odo").slots[2] == 0
    with pytest.raises(NoSlot):
        state.spend_slot("odo", 2)
    with pytest.raises(NoSlot):
        state.spend_slot("odo", 3)
    assert state.pc("odo").slots[2] == 0


def test_long_rest_restores_hp_slots_features(state: GameState) -> None:
    state.damage("tess", 10)
    state.use_feature("tess", "second wind")
    state.spend_slot("odo", 1)
    state.rest("long")
    assert state.pc("tess").hp == 28
    assert state.pc("tess").feature_uses["Second Wind"] == 2
    assert state.pc("odo").slots[1] == 4


def test_short_rest_restores_short_features_only(state: GameState) -> None:
    state.use_feature("tess", "Second Wind")
    state.spend_slot("odo", 1)
    state.damage("tess", 5)
    state.rest("short")
    assert state.pc("tess").feature_uses["Second Wind"] == 2
    assert state.pc("odo").slots[1] == 3
    assert state.pc("tess").hp == 23


def test_undo_reverts_last_change(state: GameState) -> None:
    state.damage("tess", 5)
    state.spend_slot("odo", 1)
    assert "slot" in state.undo().lower()
    assert state.pc("odo").slots[1] == 4
    state.undo()
    assert state.pc("tess").hp == 28


def test_undo_empty_raises(state: GameState) -> None:
    with pytest.raises(NothingToUndo):
        state.undo()


def test_unknown_character_lists_names(state: GameState) -> None:
    with pytest.raises(UnknownCharacter, match="odo") as exc:
        state.pc("nobody")
    assert "tess" in str(exc.value)


def test_inventory_coin_xp_knowledge(state: GameState) -> None:
    state.give("tess", "Mark of Silverstone")
    assert "Mark of Silverstone" in state.pc("tess").inventory
    state.take("tess", "mark of silverstone")
    assert "Mark of Silverstone" not in state.pc("tess").inventory
    with pytest.raises(ValueError):
        state.take("tess", "crown")
    state.adjust_coin("tess", "gp", -4)
    assert state.pc("tess").coin["gp"] == 6
    with pytest.raises(ValueError):
        state.adjust_coin("tess", "gp", -100)
    state.add_xp(["tess", "odo"], 50)
    assert state.pc("odo").xp == 50
    state.add_knowledge("odo", "You were hired as security.")
    assert state.pc("odo").knowledge == ["You were hired as security."]


def test_conditions(state: GameState) -> None:
    state.add_condition("tess", "Prone")
    assert "prone" in state.pc("tess").conditions
    state.remove_condition("tess", "prone")
    assert state.pc("tess").conditions == set()


def test_combat_order_and_rounds(state: GameState) -> None:
    state.start_combat({"tess": 12, "odo": 18})
    state.add_initiative("Gnome", 15)
    assert [n for n, _, _ in state.combat.order] == ["odo", "Gnome", "tess"]
    assert state.next_turn() == ("odo", True)
    assert state.combat.round == 1
    assert state.next_turn() == ("Gnome", False)
    assert state.next_turn() == ("tess", True)
    assert state.next_turn() == ("odo", True)
    assert state.combat.round == 2
    state.end_combat()
    assert state.combat is None


def _fixed(n: int):
    return lambda expr: RollResult(expr, n, f"1d20 ({n}) = {n}")


def test_death_save_rules(state: GameState, monkeypatch: pytest.MonkeyPatch) -> None:
    state.damage("tess", 100)
    monkeypatch.setattr(state_mod, "roll", _fixed(10))
    state.death_save("tess")
    assert state.pc("tess").death_saves == (1, 0)
    monkeypatch.setattr(state_mod, "roll", _fixed(9))
    state.death_save("tess")
    assert state.pc("tess").death_saves == (1, 1)
    monkeypatch.setattr(state_mod, "roll", _fixed(1))
    state.death_save("tess")
    assert state.pc("tess").death_saves == (1, 3)
    assert "dead" in state.pc("tess").conditions


def test_death_save_nat20_and_stabilise(state: GameState, monkeypatch: pytest.MonkeyPatch) -> None:
    state.damage("odo", 100)
    monkeypatch.setattr(state_mod, "roll", _fixed(20))
    state.death_save("odo")
    assert state.pc("odo").hp == 1
    assert state.pc("odo").death_saves == (0, 0)
    state.damage("tess", 100)
    monkeypatch.setattr(state_mod, "roll", _fixed(15))
    for _ in range(3):
        state.death_save("tess")
    assert "stable" in state.pc("tess").conditions
