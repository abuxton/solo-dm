from conftest import ROOT, reply_json

from solo_dm.archetypes import load_archetypes, load_party
from solo_dm.config import ModelSettings, Settings, TableSettings
from solo_dm.engine.engine import Engine
from solo_dm.events import Channel, EventLog
from solo_dm.model_client import ScriptedClient
from solo_dm.scenario import load_scenario

ARCS = load_archetypes(ROOT / "archetypes")
PARTY = load_party(ROOT / "party" / "starter")


def make(replies: list[str] | None = None, **table) -> tuple[Engine, ScriptedClient]:  # noqa: ANN001
    table.setdefault("pacing", "step")
    client = ScriptedClient(replies or [])
    settings = Settings(model=ModelSettings(name="test"), table=TableSettings(**table))
    eng = Engine(
        settings,
        load_scenario(ROOT / "scenarios" / "example", "heist-watch"),
        PARTY,
        ARCS,
        client,
        EventLog(),
    )
    eng.start()
    return eng, client


PASS = reply_json(**{"pass": True})


def say(text: str, **kw) -> str:  # noqa: ANN003
    return reply_json(say=text, **kw)


def speaker(client: ScriptedClient, i: int) -> str:
    first = client.calls[i][0][0]["content"].split("Your character sheet:\n", 1)[1]
    return first.split(":", 1)[0].lower()


def last(eng: Engine):  # noqa: ANN201
    return eng.log.all()[-1]


def test_narration_runs_first_player_with_content_then_waits() -> None:
    eng, client = make([PASS, PASS, say("I'll take the gate.")])
    eng.handle("Night falls over the yard.")
    assert len(client.calls) == 3
    status = eng.status()
    assert status.mode == "awaiting" and status.current is not None
    passes = [
        e for e in eng.log.all() if e.channel == Channel.SYSTEM and e.text.endswith("passes.")
    ]
    assert len(passes) == 2


def test_enter_accepts_silently_and_advances() -> None:
    eng, client = make([say("One."), say("Two.")])
    eng.handle("Night falls.")
    before = len([e for e in eng.log.all() if e.channel == Channel.TABLE and e.author == "dm"])
    eng.handle("")
    assert len(client.calls) == 2
    after = len([e for e in eng.log.all() if e.channel == Channel.TABLE and e.author == "dm"])
    assert after == before
    assert eng.status().mode == "awaiting"


def test_empty_enter_when_idle_does_nothing() -> None:
    eng, client = make()
    n = len(eng.log.all())
    eng.handle("")
    assert len(eng.log.all()) == n and client.calls == []


def test_plain_text_is_reply_to_that_player() -> None:
    eng, client = make([say("I hear something."), PASS, PASS, PASS])
    eng.handle("Night falls.")
    turn = eng.round.awaiting
    eng.handle("You do — a creak from the back of the granary.")
    reply = next(e for e in eng.log.all() if e.data.get("responds_to"))
    assert reply.author == "dm" and reply.channel == Channel.TABLE
    assert reply.data["responds_to"] == turn.main_event_id
    assert reply.recipients == eng.log.get(turn.main_event_id).recipients
    assert len(client.calls) == 4


def test_accept_and_correct_default_to_awaiting_turn() -> None:
    eng, client = make(
        [say("The hinges are oiled."), say("There's a mark on the sack."), PASS, PASS]
    )
    eng.handle("Night falls.")
    first = eng.round.awaiting.main_event_id
    eng.handle("/correct They are rusted solid.")
    assert any(e.data.get("corrects") == first for e in eng.log.all())
    second = eng.round.awaiting.main_event_id
    eng.handle("/accept")
    assert any(e.data.get("accepts") == second for e in eng.log.all())
    assert eng.status().mode == "round_complete"


def test_reject_refunds_and_cancels() -> None:
    cast = reply_json(
        action={"kind": "cast", "name": "Magic Missile", "target": "rat", "slot_level": 1}
    )
    eng, client = make([cast, PASS, PASS, PASS])
    eng.handle("Pip, a rat!")
    assert eng.state.pc("pip").slots[1] == 3
    turn = eng.round.awaiting
    eng.handle("/reject Pip is out of position.")
    assert eng.state.pc("pip").slots[1] == 4
    rej = next(e for e in eng.log.all() if e.data.get("rejects"))
    assert set(turn.event_ids) <= set(rej.data["rejects"])
    assert "That doesn't happen." in rej.text and "out of position" in rej.text
    # the next player's prompt marks the rejected turn
    later = client.calls[1][0][-1]["content"]
    assert "[rejected by the DM — it did not happen]" in later


def test_reject_cancels_request() -> None:
    req = reply_json(action={"kind": "check", "name": "Investigation", "detail": "loose board"})
    eng, _ = make([req, PASS, PASS, PASS])
    eng.handle("Vex, the back wall.")
    assert len(eng.pending) == 1
    eng.handle("/reject")
    assert eng.pending == {}


def test_other_commands_do_not_advance() -> None:
    eng, client = make([say("Hm."), PASS, PASS, PASS])
    eng.handle("Night falls.")
    eng.handle("/status")
    eng.handle("/check perception vex")
    assert len(client.calls) == 1
    assert eng.status().mode == "awaiting"


def test_round_complete_then_more_and_stop() -> None:
    eng, client = make([say("A."), PASS, PASS, PASS, say("B."), PASS, PASS, PASS])
    eng.handle("Night falls.")
    eng.handle("")
    assert eng.status().mode == "round_complete"
    assert "/more" in last(eng).text
    eng.handle("/more")
    assert "reacting" in client.calls[4][0][-1]["content"].lower()
    assert eng.status().mode == "awaiting"
    eng.handle("/stop")
    assert eng.round is None and eng.status().mode == "idle"


def test_all_remaining_players_pass_completes_round() -> None:
    eng, _ = make([PASS, PASS, PASS, PASS])
    eng.handle("Night falls.")
    assert eng.status().mode == "round_complete"


def test_commands_without_awaiting_turn_hint() -> None:
    eng, _ = make()
    eng.handle("/reject")
    assert last(eng).channel == Channel.SYSTEM and "waiting" in last(eng).text
    eng.handle("/accept")
    assert last(eng).channel == Channel.SYSTEM and "#" in last(eng).text
    eng.handle("/more")
    assert last(eng).channel == Channel.SYSTEM


def test_react_waits_for_response() -> None:
    eng, client = make([say("I raise my shield!")])
    eng.handle("/react brannoc the gnome swings")
    assert eng.status().mode == "awaiting"
    eng.handle("")
    assert eng.round is None
    assert "Back to you" in last(eng).text


def test_combat_pc_turn_waits_and_next_blocked() -> None:
    eng, client = make([say("Have at you!")])
    eng.handle("/combat start")
    first_pc = eng.state.combat.order[0][0]
    eng.handle("/next")
    assert eng.status().mode == "awaiting" and len(client.calls) == 1
    eng.handle("/next")
    assert "Respond to" in last(eng).text and len(client.calls) == 1
    eng.handle("")
    assert eng.round is None
    assert first_pc


def test_flow_mode_unchanged() -> None:
    eng, client = make([PASS, PASS, PASS, PASS], pacing="flow")
    eng.handle("Night falls.")
    assert len(client.calls) == 4
    assert last(eng).text == "Back to you, DM."


class InterruptingClient:
    """Simulates the DM typing an interrupt while the model call is in flight."""

    def __init__(self, interrupt_on_call: int, kind: str) -> None:
        self.engine: Engine | None = None
        self.calls = 0
        self.on, self.kind = interrupt_on_call, kind
        self.modes: list[str] = []

    def generate(self, messages: list[dict], schema: dict | None = None) -> str:
        self.calls += 1
        self.modes.append(self.engine.status().mode)
        if self.calls == self.on:
            self.engine.interrupt(self.kind)
        return say(f"Line {self.calls}.")


def make_interrupting(on: int, kind: str) -> tuple[Engine, InterruptingClient]:
    eng, _ = make()
    client = InterruptingClient(on, kind)
    client.engine = eng
    for agent in eng.agents.values():
        agent.client = client
    return eng, client


def test_stop_mid_call_discards_and_ends_round() -> None:
    eng, client = make_interrupting(1, "stop")
    eng.handle("Night falls.")
    assert client.calls == 1
    assert eng.round is None
    assert not any(e.channel == Channel.TABLE and e.author != "dm" for e in eng.log.all())
    assert "Round stopped" in last(eng).text


def test_skip_mid_call_moves_to_next_player() -> None:
    eng, client = make_interrupting(1, "skip")
    eng.handle("Night falls.")
    assert client.calls == 2
    assert any("skipped" in e.text for e in eng.log.all() if e.channel == Channel.SYSTEM)
    spoke = [e for e in eng.log.all() if e.channel == Channel.TABLE and e.author != "dm"]
    assert [e.text for e in spoke] == ["Line 2."]
    assert eng.status().mode == "awaiting"


def test_interrupt_when_idle_is_ignored() -> None:
    eng, _ = make()
    eng.interrupt("stop")
    eng.handle("/status")
    assert eng.round is None
    assert not any("Round stopped" in e.text for e in eng.log.all())


def test_status_thinking_while_busy() -> None:
    eng, client = make_interrupting(99, "stop")
    eng.handle("Night falls.")
    assert client.modes[0] == "thinking"
    assert eng.busy is False


def test_interrupt_in_flow_mode_does_not_crash() -> None:
    eng, _ = make(pacing="flow")
    client = InterruptingClient(1, "stop")
    client.engine = eng
    for agent in eng.agents.values():
        agent.client = client
    eng.handle("Night falls.")
    eng.handle("/react pip a rat")
    assert eng.log.all()[-1].channel == Channel.SYSTEM


def test_reply_meant_for_a_player_who_passed_is_not_sent_to_another() -> None:
    eng, _ = make([PASS, say("Seren here."), PASS, PASS])
    eng.handle("Night falls.")  # first player passes, the second speaks and waits
    awaiting = eng.round.awaiting.author
    passer = next(n for n in eng.round.done if n != awaiting)
    eng.handle("Hold that thought.", for_player=passer)
    assert not any(e.data.get("responds_to") for e in eng.log.all())
    assert eng.round.awaiting is not None and eng.round.awaiting.author == awaiting
    assert "not sent" in last(eng).text


def test_reply_for_the_waiting_player_is_sent() -> None:
    eng, _ = make([say("Vex here."), PASS, PASS, PASS])
    eng.handle("Night falls.")
    who = eng.round.awaiting.author
    eng.handle("Good.", for_player=who)
    assert any(e.data.get("responds_to") for e in eng.log.all())


def test_status_survives_fields_cleared_mid_read() -> None:
    eng, _ = make([say("Hm."), PASS, PASS, PASS])
    eng.handle("Night falls.")
    real = eng._display

    def clearing(name):  # noqa: ANN001, ANN202
        eng.round.awaiting = None  # the worker finishes the turn mid-read
        return real(name)

    eng._display = clearing
    eng.status()  # must not raise


def test_undo_then_reject_does_not_refund_twice() -> None:
    cast = reply_json(
        action={"kind": "cast", "name": "Magic Missile", "target": "rat", "slot_level": 1}
    )
    eng, _ = make([cast, PASS, PASS, PASS])
    eng.state.pc("pip").slots[1] = 2
    eng.handle("Pip, a rat!")
    assert eng.state.pc("pip").slots[1] == 1
    eng.handle("/undo")
    assert eng.state.pc("pip").slots[1] == 2
    eng.handle("/reject")
    assert eng.state.pc("pip").slots[1] == 2


def test_reject_with_id_of_waiting_turn_rejects_the_turn() -> None:
    cast = reply_json(
        say="Missiles!", action={"kind": "cast", "name": "Magic Missile", "slot_level": 1}
    )
    eng, client = make([cast, PASS, PASS, PASS])
    eng.handle("Pip, a rat!")
    main = eng.round.awaiting.main_event_id
    eng.handle(f"/reject #{main}")
    assert eng.state.pc("pip").slots[1] == 4
    assert eng.status().mode == "round_complete"


def test_interrupt_returns_whether_it_was_taken() -> None:
    eng, _ = make()
    assert eng.interrupt("stop") is False
