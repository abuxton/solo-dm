import json

import pytest

from solo_dm.player.schema import (
    PLAYER_REPLY_SCHEMA,
    Action,
    PlayerReply,
    ReplyError,
    Whisper,
    parse_reply,
    validate_reply,
)
from solo_dm.state import GameState

PARTY = ["tess", "odo"]


def reply(**kw) -> PlayerReply:
    base = {
        "thought": "t",
        "say": None,
        "whispers": [],
        "to_dm": None,
        "action": {"kind": "none", "name": None, "target": None, "detail": "", "slot_level": None},
        "pass": False,
    }
    base.update(kw)
    return PlayerReply.model_validate(base)


def test_schema_has_pass_and_thought_first() -> None:
    props = list(PLAYER_REPLY_SCHEMA["properties"])
    assert props[0] == "thought"
    assert "pass" in props and "pass_" not in props


def test_parse_reply_with_pass_alias() -> None:
    r = parse_reply(
        json.dumps(
            {
                "thought": "meh",
                "say": None,
                "whispers": [],
                "to_dm": None,
                "action": {
                    "kind": "none",
                    "name": None,
                    "target": None,
                    "detail": "",
                    "slot_level": None,
                },
                "pass": True,
            }
        )
    )
    assert r.pass_ is True


def test_parse_reply_malformed_raises() -> None:
    with pytest.raises(ReplyError):
        parse_reply("not json at all")
    with pytest.raises(ReplyError):
        parse_reply('{"thought": "x"}')


def test_validate_whisper_to_self_or_stranger(state: GameState) -> None:
    errs = validate_reply(
        reply(whispers=[Whisper(to=["tess"], text="hi")]), state.pc("tess"), PARTY
    )
    assert any("yourself" in e for e in errs)
    errs = validate_reply(reply(whispers=[Whisper(to=["Bob"], text="hi")]), state.pc("tess"), PARTY)
    assert any("Bob" in e and "odo" in e for e in errs)
    assert (
        validate_reply(reply(whispers=[Whisper(to=["Odo"], text="hi")]), state.pc("tess"), PARTY)
        == []
    )


def test_validate_unknown_weapon(state: GameState) -> None:
    errs = validate_reply(
        reply(action=Action(kind="attack", name="Greataxe", target="gnome")),
        state.pc("tess"),
        PARTY,
    )
    assert any("Greataxe" in e and "Longsword" in e for e in errs)
    ok = reply(action=Action(kind="attack", name="longsword", target="gnome"))
    assert validate_reply(ok, state.pc("tess"), PARTY) == []
    cantrip = reply(action=Action(kind="attack", name="Fire Bolt", target="gnome"))
    assert validate_reply(cantrip, state.pc("odo"), PARTY) == []


def test_validate_cast_unknown_spell(state: GameState) -> None:
    errs = validate_reply(
        reply(action=Action(kind="cast", name="Fireball")), state.pc("odo"), PARTY
    )
    assert any("Fireball" in e for e in errs)


def test_validate_cast_no_slot(state: GameState) -> None:
    state.pc("odo").slots[1] = 0
    errs = validate_reply(
        reply(action=Action(kind="cast", name="Burning Hands", slot_level=1)),
        state.pc("odo"),
        PARTY,
    )
    assert any("slot" in e for e in errs)
    low = reply(action=Action(kind="cast", name="Burning Hands", slot_level=0))
    assert any("level" in e for e in validate_reply(low, state.pc("odo"), PARTY))
    up = reply(action=Action(kind="cast", name="Burning Hands", slot_level=2))
    assert validate_reply(up, state.pc("odo"), PARTY) == []


def test_validate_cantrip_needs_no_slot(state: GameState) -> None:
    state.pc("odo").slots = {1: 0, 2: 0}
    r = reply(action=Action(kind="cast", name="Fire Bolt", target="rat"))
    assert validate_reply(r, state.pc("odo"), PARTY) == []


def test_validate_check_skill_names(state: GameState) -> None:
    assert (
        validate_reply(
            reply(action=Action(kind="check", name="Sleight of Hand")), state.pc("tess"), PARTY
        )
        == []
    )
    assert (
        validate_reply(reply(action=Action(kind="check", name="wis")), state.pc("tess"), PARTY)
        == []
    )
    errs = validate_reply(
        reply(action=Action(kind="check", name="lockpicking")), state.pc("tess"), PARTY
    )
    assert any("lockpicking" in e for e in errs)


def test_validate_levelled_attack_spell_must_be_cast(starter_state: GameState) -> None:
    seren = starter_state.pc("seren")
    seren.slots = {1: 0, 2: 0}
    r = reply(action=Action(kind="attack", name="Guiding Bolt", target="orc"))
    errs = validate_reply(r, seren, ["brannoc", "pip", "vex", "seren"])
    assert any("cast" in e and "Guiding Bolt" in e for e in errs)
