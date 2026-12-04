import pytest
from conftest import reply_json

from solo_dm.dice import RollResult
from solo_dm.engine import actions
from solo_dm.engine.actions import reply_to_events, reverse_turn
from solo_dm.events import Channel, EventLog
from solo_dm.player.schema import parse_reply
from solo_dm.state import GameState


def _run(state: GameState, author: str, **kw):  # noqa: ANN202
    log = EventLog()
    turn = reply_to_events(parse_reply(reply_json(**kw)), author, log, state)
    return log.all(), turn.requests


def test_say_whisper_thought_channels(state: GameState) -> None:
    events, pending = _run(
        state,
        "tess",
        thought="hmm",
        say="Hold!",
        to_dm="I eye the miller.",
        whispers=[{"to": ["Odo"], "text": "watch him"}],
    )
    by = {e.channel: e for e in events}
    assert by[Channel.THOUGHT].recipients == frozenset({"tess"})
    assert by[Channel.TABLE].recipients is None and by[Channel.TABLE].text == "Hold!"
    assert by[Channel.WHISPER].recipients == frozenset({"tess", "odo"})
    assert by[Channel.WHISPER].data["to"] == ["odo"]
    assert by[Channel.TO_DM].recipients == frozenset({"tess"})
    assert pending == []


def test_attack_rolls_immediately(state: GameState, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(actions, "roll", lambda expr: RollResult(expr, 12, "x", crit=False))
    events, pending = _run(
        state, "tess", action={"kind": "attack", "name": "Longsword", "target": "gnome"}
    )
    roll_ev = next(e for e in events if e.channel == Channel.ROLL)
    assert roll_ev.data["to_hit"].expr == "1d20+5"
    assert roll_ev.data["damage"].expr == "1d8+3"
    assert roll_ev.data["target"] == "gnome"
    assert roll_ev.recipients is None
    assert any(e.channel == Channel.ACTION and "Longsword" in e.text for e in events)
    assert pending == []


def test_crit_doubles_damage_dice(state: GameState, monkeypatch: pytest.MonkeyPatch) -> None:
    seen = []

    def fake(expr: str) -> RollResult:
        seen.append(expr)
        return RollResult(expr, 25, "x", crit=expr.startswith("1d20"))

    monkeypatch.setattr(actions, "roll", fake)
    events, _ = _run(
        state, "tess", action={"kind": "attack", "name": "Longsword", "target": "gnome"}
    )
    assert seen == ["1d20+5", "2d8+3"]
    roll_ev = next(e for e in events if e.channel == Channel.ROLL)
    assert roll_ev.data["crit"] is True


def test_cast_spends_slot_and_rolls(state: GameState) -> None:
    events, _ = _run(
        state,
        "odo",
        action={"kind": "cast", "name": "Burning Hands", "target": "rats", "slot_level": 1},
    )
    assert state.pc("odo").slots[1] == 3
    roll_ev = next(e for e in events if e.channel == Channel.ROLL)
    assert roll_ev.data["save_dc"] == 13
    assert roll_ev.data["save"] == "dex"
    assert roll_ev.data["damage"].expr == "3d6"
    state.undo()
    assert state.pc("odo").slots[1] == 4


def test_cast_attack_spell_rolls_to_hit(state: GameState) -> None:
    events, _ = _run(state, "odo", action={"kind": "cast", "name": "Fire Bolt", "target": "rat"})
    roll_ev = next(e for e in events if e.channel == Channel.ROLL)
    assert roll_ev.data["to_hit"].expr == "1d20+5"
    assert state.pc("odo").slots == {1: 4, 2: 2}


def test_cantrip_no_slot(state: GameState) -> None:
    state.pc("odo").slots = {1: 0, 2: 0}
    events, _ = _run(state, "odo", action={"kind": "attack", "name": "Fire Bolt", "target": "rat"})
    assert any(e.channel == Channel.ROLL for e in events)


def test_concentration_replaces_previous(wizard_sheet, fighter_sheet) -> None:  # noqa: ANN001
    sheet = wizard_sheet.model_copy(deep=True)
    from solo_dm.characters import Spell

    sheet.spellcasting.prepared.append(
        Spell(name="Hold Person", level=2, save="wis", concentration=True)
    )
    sheet.spellcasting.prepared.append(Spell(name="Web", level=2, save="dex", concentration=True))
    st = GameState.from_sheets([sheet, fighter_sheet])
    _run(
        st,
        "odo",
        action={"kind": "cast", "name": "Hold Person", "target": "guard", "slot_level": 2},
    )
    assert st.pc("odo").concentration == "Hold Person"
    events, _ = _run(
        st, "odo", action={"kind": "cast", "name": "Web", "target": "hall", "slot_level": 2}
    )
    assert st.pc("odo").concentration == "Web"
    assert any(e.channel == Channel.SYSTEM and "Hold Person" in e.text for e in events)


def test_check_is_request_not_roll(state: GameState) -> None:
    events, pending = _run(
        state,
        "tess",
        action={
            "kind": "check",
            "name": "Investigation",
            "target": "statue",
            "detail": "look for a switch",
        },
    )
    assert not any(e.channel == Channel.ROLL for e in events)
    assert len(pending) == 1
    req = pending[0]
    assert req.pc == "tess" and req.name == "Investigation" and req.private is False
    action_ev = next(e for e in events if e.channel == Channel.ACTION)
    assert req.id == action_ev.id and action_ev.recipients is None
    sys_ev = next(e for e in events if e.channel == Channel.SYSTEM)
    assert f"Request #{req.id}" in sys_ev.text and "/check" in sys_ev.text


def test_private_request_not_on_table(state: GameState) -> None:
    events, pending = _run(
        state,
        "tess",
        to_dm="I quietly pocket a cookie",
        action={"kind": "use", "name": None, "target": "cookie"},
    )
    assert pending[0].private is True
    action_ev = next(e for e in events if e.channel == Channel.ACTION)
    assert action_ev.recipients == frozenset({"tess"})


def test_move_is_action_only(state: GameState) -> None:
    events, pending = _run(state, "tess", action={"kind": "move", "detail": "to the gate"})
    assert [e.channel for e in events] == [Channel.THOUGHT, Channel.ACTION]
    assert pending == []


def test_pass_emits_nothing(state: GameState) -> None:
    events, pending = _run(state, "tess", **{"pass": True, "say": "ignored"})
    assert [e.channel for e in events] == [Channel.THOUGHT]
    assert pending == []


def _turn(state: GameState, author: str, **kw):  # noqa: ANN202
    log = EventLog()
    return log, reply_to_events(parse_reply(reply_json(**kw)), author, log, state)


def test_turn_result_records_events_and_main_event(state: GameState) -> None:
    log, turn = _turn(state, "tess", say="Hold!", action={"kind": "move", "detail": "to the gate"})
    assert turn.author == "tess"
    assert turn.event_ids == [e.id for e in log.all()]
    main = log.get(turn.main_event_id)
    assert main.channel == Channel.TABLE and main.text == "Hold!"
    assert turn.has_content is True


def test_turn_result_main_event_falls_back_to_action(state: GameState) -> None:
    log, turn = _turn(state, "tess", action={"kind": "check", "name": "Perception"})
    assert log.get(turn.main_event_id).channel == Channel.ACTION
    assert len(turn.requests) == 1


def test_pass_turn_has_no_content(state: GameState) -> None:
    _, turn = _turn(state, "tess", **{"pass": True})
    assert turn.has_content is False and turn.main_event_id is None
    _, thought_only = _turn(state, "tess")
    assert thought_only.has_content is False


def test_cast_records_slot_and_concentration(wizard_sheet, fighter_sheet) -> None:  # noqa: ANN001
    from solo_dm.characters import Spell

    sheet = wizard_sheet.model_copy(deep=True)
    sheet.spellcasting.prepared.append(
        Spell(name="Hold Person", level=2, save="wis", concentration=True)
    )
    st = GameState.from_sheets([sheet, fighter_sheet])
    st.pc("odo").concentration = "Shield of Faith"
    _, turn = _turn(st, "odo", action={"kind": "cast", "name": "Hold Person", "slot_level": 2})
    assert turn.slots_spent == [2]
    assert turn.concentration_changed is True and turn.concentration_before == "Shield of Faith"


def test_reverse_turn_refunds_only_that_turn(state: GameState) -> None:
    _, turn = _turn(state, "odo", action={"kind": "cast", "name": "Burning Hands", "slot_level": 1})
    assert state.pc("odo").slots[1] == 3
    state.damage("tess", 5)
    notes = reverse_turn(turn, state)
    assert state.pc("odo").slots[1] == 4
    assert state.pc("tess").hp == 23
    assert notes


def test_refund_slot_capped_at_max(state: GameState) -> None:
    state.refund_slot("odo", 1)
    assert state.pc("odo").slots[1] == 4
