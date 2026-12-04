import pytest
from conftest import ROOT, reply_json

from solo_dm.archetypes import load_archetypes, load_party
from solo_dm.config import ModelSettings, Settings, TableSettings
from solo_dm.engine.engine import Engine
from solo_dm.events import Channel, EventLog
from solo_dm.model_client import ScriptedClient
from solo_dm.scenario import load_scenario
from solo_dm.state import NothingToUndo

ARCS = load_archetypes(ROOT / "archetypes")
PARTY = load_party(ROOT / "party" / "starter")
NAMES = ["brannoc", "pip", "vex", "seren"]


def make(replies: list[str] | None = None, **table) -> tuple[Engine, ScriptedClient, list]:  # noqa: ANN001
    client = ScriptedClient(replies or [])
    seen: list = []
    table.setdefault("pacing", "flow")
    settings = Settings(model=ModelSettings(name="test"), table=TableSettings(**table))
    eng = Engine(
        settings,
        load_scenario(ROOT / "scenarios" / "example", "heist-watch"),
        PARTY,
        ARCS,
        client,
        EventLog(),
        on_event=seen.append,
    )
    eng.start()
    return eng, client, seen


def passes(n: int) -> list[str]:
    return [reply_json(**{"pass": True}) for _ in range(n)]


def speaker_order(client: ScriptedClient) -> list[str]:
    out = []
    for msgs, _ in client.calls:
        first = msgs[0]["content"].split("Your character sheet:\n", 1)[1]
        out.append(first.split(":", 1)[0].lower())
    return out


def test_start_appends_primer_to_knowledge() -> None:
    eng, _, seen = make()
    for name in NAMES:
        assert any("Reeve Hollis" in k for k in eng.state.pc(name).knowledge)
    assert any("tithe" in k for k in eng.state.pc("pip").knowledge)
    assert not any("tithe" in k for k in eng.state.pc("vex").knowledge)
    sys = [e for e in seen if e.channel == Channel.SYSTEM]
    assert (
        sys
        and "Dusk" in sys[0].text
        and "Brannoc" in sys[0].text
        and "reeve hands" in sys[0].text.lower()
    )
    with pytest.raises(NothingToUndo):
        eng.state.undo()


def test_events_reach_on_event() -> None:
    eng, _, seen = make(passes(4))
    eng.handle("Night falls.")
    assert [e.id for e in seen] == [e.id for e in eng.log.all()]


def test_narrate_runs_talk_round_all_pcs() -> None:
    eng, client, _ = make(passes(4))
    eng.handle("Night falls over the yard.")
    assert sorted(speaker_order(client)) == sorted(NAMES)
    assert "The DM just said: Night falls over the yard." in client.calls[0][0][-1]["content"]
    assert eng.log.all()[-1].text == "Back to you, DM."


def test_talk_round_stops_when_all_pass() -> None:
    eng, client, _ = make([reply_json(say="Hm.")] + passes(3) + passes(4))
    eng.handle("Night falls.")
    assert len(client.calls) == 8
    assert "Your party is reacting" in client.calls[4][0][-1]["content"]


def test_talk_round_capped_at_max_exchanges() -> None:
    eng, client, _ = make([reply_json(say="Chat!") for _ in range(8)], max_exchanges=2)
    eng.handle("Night falls.")
    assert len(client.calls) == 8


def test_to_only_named_pcs_respond() -> None:
    eng, client, _ = make(passes(1))
    eng.handle("/to vex You see footprints.")
    assert speaker_order(client) == ["vex"]
    whisper = next(e for e in eng.log.all() if e.channel == Channel.DM_WHISPER)
    assert whisper.recipients == frozenset({"vex"})


def test_addressed_pc_goes_first() -> None:
    eng, client, _ = make(passes(4))
    eng.handle("Seren, the reeve wants a word.")
    assert speaker_order(client)[0] == "seren"


def test_starting_pc_rotates_each_round() -> None:
    eng, client, _ = make(passes(8))
    eng.handle("One.")
    eng.handle("Two.")
    order = speaker_order(client)
    assert order[0] != order[4]


def test_bad_command_changes_nothing() -> None:
    eng, client, _ = make()
    before = {n: eng.state.pc(n).hp for n in NAMES}
    eng.handle("/damage nobody 5")
    last = eng.log.all()[-1]
    assert last.channel == Channel.SYSTEM and "brannoc" in last.text
    assert {n: eng.state.pc(n).hp for n in NAMES} == before
    assert client.calls == []


def test_invalid_model_output_never_crashes() -> None:
    eng, _, _ = make(["garbage"] * 2 + passes(3))
    eng.handle("Night falls.")
    assert any(e.channel == Channel.SYSTEM and "invalid twice" in e.text for e in eng.log.all())


def test_check_answers_private_request() -> None:
    req_reply = reply_json(
        to_dm="I check the loose board quietly.",
        action={"kind": "check", "name": "Investigation", "detail": "loose board"},
    )
    eng, _, _ = make([req_reply] + passes(3), max_exchanges=1)
    eng.handle("Vex, what do you do?")
    assert len(eng.pending) == 1
    req_id = next(iter(eng.pending))
    eng.handle(f"/check investigation req {req_id} dc 12")
    roll_ev = [e for e in eng.log.all() if e.channel == Channel.ROLL][-1]
    assert roll_ev.recipients == frozenset({"vex"})
    assert "Vex" in roll_ev.text
    dc_ev = eng.log.all()[-1]
    assert dc_ev.channel == Channel.SYSTEM and "vs DC 12" in dc_ev.text
    assert eng.pending == {}


def test_check_all_pcs_public() -> None:
    eng, _, _ = make()
    eng.handle("/check perception")
    rolls = [e for e in eng.log.all() if e.channel == Channel.ROLL]
    assert len(rolls) == 4 and all(r.recipients is None for r in rolls)


def test_combat_flow() -> None:
    eng, client, _ = make(passes(4))
    eng.handle("/combat start")
    rolls = [e for e in eng.log.all() if e.channel == Channel.ROLL]
    assert len(rolls) == 4 and all("initiative" in r.text.lower() for r in rolls)
    eng.handle("/init gnome 12")
    order = [(n, pc) for n, _, pc in eng.state.combat.order]
    for _name, is_pc in order:
        before = len(client.calls)
        eng.handle("/next")
        assert len(client.calls) - before == (1 if is_pc else 0)
        if not is_pc:
            assert "gnome's turn" in eng.log.all()[-1].text.lower()
    eng.handle("/combat end")
    assert eng.state.combat is None


def test_narrate_in_combat_no_talk_round() -> None:
    eng, client, _ = make()
    eng.handle("/combat start")
    eng.handle("The gnome lunges!")
    assert client.calls == []


def test_show_posts_public_text_only() -> None:
    eng, _, _ = make()
    eng.handle("/show yard")
    last = eng.log.all()[-1]
    assert last.channel == Channel.TABLE and last.text.startswith("A muddy")
    eng.handle("/show mouse")
    last = eng.log.all()[-1]
    assert last.channel == Channel.SYSTEM and "nothing read-aloud" in last.text
    eng.handle("/npc miller")
    assert eng.log.all()[-1].channel == Channel.SYSTEM


def test_undo_after_cast_refunds_slot() -> None:
    cast = reply_json(
        action={"kind": "cast", "name": "Magic Missile", "target": "rat", "slot_level": 1}
    )
    eng, _, _ = make([cast], max_exchanges=1)
    eng.handle("/to pip A rat!")
    assert eng.state.pc("pip").slots[1] == 3
    eng.handle("/undo")
    assert eng.state.pc("pip").slots[1] == 4


def test_damage_posts_table_and_system() -> None:
    eng, _, _ = make()
    eng.handle("/damage brannoc 5 fire")
    assert eng.state.pc("brannoc").hp == 26
    tail = eng.log.all()[-2:]
    assert {e.channel for e in tail} == {Channel.TABLE, Channel.SYSTEM}


def test_deathsave_posts_public_roll() -> None:
    eng, _, _ = make()
    eng.handle("/damage vex 100")
    eng.handle("/deathsave vex")
    roll_ev = [e for e in eng.log.all() if e.channel == Channel.ROLL][-1]
    assert roll_ev.recipients is None and "death save" in roll_ev.text.lower()


def test_end_sets_ended() -> None:
    eng, _, _ = make()
    eng.handle("/end")
    assert eng.ended


def test_reacting_pass_discourages_repeating_actions() -> None:
    eng, client, _ = make([reply_json(say="Hm.")] + passes(3) + passes(4))
    eng.handle("Night falls.")
    situation = client.calls[4][0][-1]["content"]
    assert "do not repeat" in situation.lower()


def test_negative_damage_or_heal_rejected() -> None:
    eng, _, _ = make()
    eng.handle("/heal seren -100")
    eng.handle("/damage seren -10")
    assert eng.state.pc("seren").hp == eng.state.pc("seren").sheet.hp_max
    assert "positive" in eng.log.all()[-1].text


def test_model_outage_mid_round_does_not_crash() -> None:
    class Down:
        def generate(self, messages: list[dict], schema: dict | None = None) -> str:
            raise ConnectionError("Ollama went away")

    eng, _, _ = make()
    for agent in eng.agents.values():
        agent.client = Down()
    eng.handle("You enter the tavern.")
    assert eng.log.all()[-1].text == "Back to you, DM."
    assert any("Ollama went away" in e.text for e in eng.log.all() if e.channel == Channel.SYSTEM)


def _whisper_then(eng: Engine) -> int:
    ev = eng.log.append(
        Channel.WHISPER,
        "pip",
        "The hinges are oiled.",
        recipients={"pip", "brannoc"},
        data={"to": ["brannoc"]},
    )
    return ev.id


def test_correct_posts_to_original_audience() -> None:
    eng, _, _ = make()
    wid = _whisper_then(eng)
    eng.handle(f"/correct #{wid} The hinges are rusted solid.")
    ev = eng.log.all()[-1]
    assert ev.channel == Channel.TABLE and ev.author == "dm"
    assert ev.data["corrects"] == wid and ev.data["target_author"] == "pip"
    assert ev.recipients == frozenset({"pip", "brannoc"})


def test_accept_public_event_goes_to_everyone() -> None:
    eng, _, _ = make()
    t = eng.log.append(Channel.TABLE, "vex", "There's a maker's mark here.")
    eng.handle(f"/accept #{t.id}")
    ev = eng.log.all()[-1]
    assert ev.data["accepts"] == t.id and ev.recipients is None


def test_correct_rejects_non_player_or_unknown_events() -> None:
    eng, _, _ = make()
    dm = eng.log.append(Channel.TABLE, "dm", "The wind howls.")
    eng.handle(f"/correct #{dm.id} It is calm.")
    assert eng.log.all()[-1].channel == Channel.SYSTEM
    assert "player" in eng.log.all()[-1].text
    eng.handle("/accept #999")
    assert eng.log.all()[-1].channel == Channel.SYSTEM
    assert "999" in eng.log.all()[-1].text


def test_show_and_npc_work_for_hidden_entries() -> None:
    eng, _, _ = make()
    eng.handle("/show mouse")
    assert "nothing read-aloud" in eng.log.all()[-1].text
    eng.handle("/npc mouse")
    assert "Wren" in eng.log.all()[-1].text
