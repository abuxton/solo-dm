from pathlib import Path

from conftest import ROOT, SENTINEL

from solo_dm.archetypes import load_archetypes
from solo_dm.events import Channel, EventLog
from solo_dm.player.prompt import PLAYER_RULES, build_player_messages, render_event, sheet_summary
from solo_dm.scenario import load_scenario
from solo_dm.state import GameState

ARCS = load_archetypes(ROOT / "archetypes")
EXAMPLE = load_scenario(ROOT / "scenarios" / "example", "heist-watch")


def _text(messages: list[dict]) -> str:
    return "\n".join(m["content"] for m in messages)


def test_render_event_whisper_directions() -> None:
    log = EventLog()
    e = log.append(
        Channel.WHISPER, "vex", "Cover me.", recipients={"vex", "pip"}, data={"to": ["pip"]}
    )
    assert render_event(e, "pip") == "[whisper from Vex] Cover me."
    assert render_event(e, "vex") == "[whisper to Pip] Cover me."
    t = log.append(Channel.TABLE, "brannoc", "Hold the line.")
    assert render_event(t, "pip") == '[table] Brannoc: "Hold the line."'
    d = log.append(Channel.TABLE, "dm", "The door opens.")
    assert render_event(d, "pip") == "[DM] The door opens."
    w = log.append(Channel.DM_WHISPER, "dm", "You smell smoke.", recipients={"pip"})
    assert render_event(w, "pip") == "[DM to you] You smell smoke."
    n = log.append(Channel.TO_DM, "pip", "I pocket it.", recipients={"pip"})
    assert render_event(n, "pip") == "[your note to the DM] I pocket it."
    th = log.append(Channel.THOUGHT, "pip", "Hmm.", recipients={"pip"})
    assert render_event(th, "pip") == "[your thought] Hmm."
    r = log.append(Channel.ROLL, "engine", "Vex Stealth: 1d20+7 = 17")
    assert render_event(r, "pip") == "[roll] Vex Stealth: 1d20+7 = 17"
    a = log.append(Channel.ACTION, "pip", "Pip: cast Fire Bolt at gnome")
    assert render_event(a, "pip") == "[action] Pip: cast Fire Bolt at gnome"


def test_sheet_summary_uses_state(state: GameState) -> None:
    state.damage("tess", 7)
    s = sheet_summary(state.pc("tess"))
    assert "HP 21/28" in s
    assert "AC 16" in s
    assert "Longsword" in s and "+5" in s
    assert "Second Wind" in s


def test_prompt_contains_rules_sheet_and_knowledge(state: GameState) -> None:
    state.damage("tess", 7)
    state.add_knowledge("tess", "The reeve pays two silver.")
    msgs = build_player_messages(
        state.pc("tess"), ARCS["guardian"], EXAMPLE.player, [], None, "The DM just said: hello"
    )
    assert msgs[0]["role"] == "system" and msgs[-1]["role"] == "user"
    sys_text = msgs[0]["content"]
    assert PLAYER_RULES in sys_text
    assert "HP 21/28" in sys_text
    assert "The reeve pays two silver." in sys_text
    assert "Prove she is more than hired muscle." in sys_text
    assert EXAMPLE.player.default_action in sys_text
    assert "The Guardian" in sys_text
    assert "The DM just said: hello" in msgs[-1]["content"]


def test_prompt_includes_recap_when_given(state: GameState) -> None:
    msgs = build_player_messages(
        state.pc("tess"), ARCS["guardian"], EXAMPLE.player, [], "Earlier: we caught a rat.", "x"
    )
    assert "Earlier: we caught a rat." in msgs[-1]["content"]


def test_prompt_excludes_other_players_secrets(starter_state: GameState) -> None:
    log = EventLog()
    log.append(Channel.TABLE, "dm", "Night falls.")
    log.append(
        Channel.WHISPER, "vex", "SECRET-PLAN", recipients={"vex", "seren"}, data={"to": ["seren"]}
    )
    log.append(Channel.THOUGHT, "seren", "SECRET-THOUGHT", recipients={"seren"})
    msgs = build_player_messages(
        starter_state.pc("pip"), ARCS["seeker"], EXAMPLE.player, log.visible_to("pip"), None, "x"
    )
    text = _text(msgs)
    assert "Night falls." in text
    assert "SECRET-PLAN" not in text and "SECRET-THOUGHT" not in text


def test_prompt_excludes_dm_only_scenario(sentinel_dir: Path, state: GameState) -> None:
    sc = load_scenario(sentinel_dir, "heist-watch")
    msgs = build_player_messages(state.pc("odo"), ARCS["seeker"], sc.player, [], None, "x")
    assert SENTINEL not in _text(msgs)


def test_rules_allow_small_details_but_dm_has_final_say() -> None:
    assert "Only the DM describes the world" not in PLAYER_RULES
    assert "small, plausible details" in PLAYER_RULES
    assert "The DM can correct anything" in PLAYER_RULES
    assert "to_dm" in PLAYER_RULES and "only for things you want to keep secret" in PLAYER_RULES


def test_corrected_and_confirmed_events_are_marked(state: GameState) -> None:
    log = EventLog()
    a = log.append(Channel.TABLE, "odo", "The hinges are freshly oiled.")
    b = log.append(Channel.TABLE, "tess", "There is a maker's mark on the sack.")
    log.append(
        Channel.TABLE,
        "dm",
        "The hinges are rusted solid.",
        data={"corrects": a.id, "target_author": "odo", "target_text": a.text},
    )
    log.append(
        Channel.TABLE,
        "dm",
        "",
        data={"accepts": b.id, "target_author": "tess", "target_text": b.text},
    )
    msgs = build_player_messages(
        state.pc("odo"), ARCS["seeker"], EXAMPLE.player, log.visible_to("odo"), None, "x"
    )
    text = _text(msgs)
    assert '"The hinges are freshly oiled." [corrected by the DM — see below]' in text
    assert '"There is a maker\'s mark on the sack." [confirmed by the DM]' in text
    assert (
        '[DM corrects Odo\'s "The hinges are freshly oiled."] The hinges are rusted solid.' in text
    )
    assert "[DM confirms Tess's \"There is a maker's mark on the sack.\"]" in text


def test_prompt_marks_rejected_events_and_replies(state: GameState) -> None:
    log = EventLog()
    a = log.append(Channel.TABLE, "odo", "I cast a fireball.")
    log.append(
        Channel.TABLE,
        "dm",
        "That doesn't happen. You don't know that spell.",
        data={"rejects": [a.id], "target": a.id, "target_author": "odo", "target_text": a.text},
    )
    b = log.append(Channel.TABLE, "tess", "I check the gate.")
    log.append(
        Channel.TABLE,
        "dm",
        "It's latched.",
        data={"responds_to": b.id, "target_author": "tess", "target_text": b.text},
    )
    text = _text(
        build_player_messages(
            state.pc("odo"), ARCS["seeker"], EXAMPLE.player, log.visible_to("odo"), None, "x"
        )
    )
    assert '"I cast a fireball." [rejected by the DM — it did not happen]' in text
    assert "[DM rejects Odo's \"I cast a fireball.\"] That doesn't happen." in text
    assert "[DM, replying to Tess] It's latched." in text
