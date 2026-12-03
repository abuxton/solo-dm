from conftest import ROOT, reply_json

from solo_dm.archetypes import load_archetypes
from solo_dm.events import Channel, EventLog
from solo_dm.model_client import ScriptedClient
from solo_dm.player.agent import PlayerAgent
from solo_dm.player.schema import PLAYER_REPLY_SCHEMA
from solo_dm.scenario import load_scenario
from solo_dm.state import GameState

ARCS = load_archetypes(ROOT / "archetypes")
SC = load_scenario(ROOT / "scenarios" / "example", "heist-watch").player
PARTY = ["brannoc", "pip", "vex", "seren"]


def _agent(name: str, replies: list[str], window: int = 40) -> tuple[PlayerAgent, ScriptedClient]:
    client = ScriptedClient(replies)
    arc = {"brannoc": "guardian", "pip": "seeker", "vex": "shadow", "seren": "heart"}[name]
    return PlayerAgent(name, ARCS[arc], client, window), client


def test_decide_valid_first_time(starter_state: GameState) -> None:
    agent, client = _agent("pip", [reply_json(say="Hello!")])
    reply, warnings = agent.decide(starter_state, SC, EventLog(), PARTY, "The DM just said: hi")
    assert reply.say == "Hello!"
    assert warnings == []
    assert len(client.calls) == 1
    assert client.calls[0][1] == PLAYER_REPLY_SCHEMA


def test_decide_retries_once_with_error_text(starter_state: GameState) -> None:
    bad = reply_json(action={"kind": "attack", "name": "Greataxe", "target": "rat"})
    good = reply_json(action={"kind": "attack", "name": "Longsword", "target": "rat"})
    agent, client = _agent("brannoc", [bad, good])
    reply, warnings = agent.decide(starter_state, SC, EventLog(), PARTY, "x")
    assert reply.action.name == "Longsword"
    assert warnings == []
    retry_msgs = client.calls[1][0]
    assert retry_msgs[-2] == {"role": "assistant", "content": bad}
    assert "invalid" in retry_msgs[-1]["content"] and "Greataxe" in retry_msgs[-1]["content"]


def test_decide_two_failures_pass_with_warning(starter_state: GameState) -> None:
    agent, client = _agent("pip", ["{not json", '{"thought": "x"}'])
    reply, warnings = agent.decide(starter_state, SC, EventLog(), PARTY, "x")
    assert reply.pass_ is True
    assert len(warnings) == 1 and "Pip" in warnings[0] and "invalid twice" in warnings[0]
    assert len(client.calls) == 2


def _busy_log() -> EventLog:
    log = EventLog()
    for i in range(50):
        log.append(Channel.TABLE, "dm", f"narration-{i:02d}")
        if i < 10:
            log.append(
                Channel.WHISPER,
                "vex",
                f"VEX-SECRET-{i}",
                recipients={"vex", "seren"},
                data={"to": ["seren"]},
            )
    return log


def test_recap_only_from_own_view(starter_state: GameState) -> None:
    log = _busy_log()
    agent, client = _agent("pip", ["RECAP-TEXT", reply_json(), reply_json()])
    agent.decide(starter_state, SC, log, PARTY, "x")
    recap_msgs, recap_schema = client.calls[0]
    recap_text = "\n".join(m["content"] for m in recap_msgs)
    assert recap_schema is None
    assert "narration-00" in recap_text and "narration-09" in recap_text
    assert "VEX-SECRET" not in recap_text
    assert "RECAP-TEXT" in client.calls[1][0][-1]["content"]
    agent.decide(starter_state, SC, log, PARTY, "x")
    assert len(client.calls) == 3


def test_view_window_limits_verbatim_events(starter_state: GameState) -> None:
    log = _busy_log()
    agent, client = _agent("pip", ["recap", reply_json()])
    agent.decide(starter_state, SC, log, PARTY, "x")
    user = client.calls[1][0][-1]["content"]
    verbatim = user.split("Recent events you witnessed:")[1]
    assert "narration-49" in verbatim and "narration-10" in verbatim
    assert "narration-09" not in verbatim


class Exploding:
    def __init__(self, exc: BaseException) -> None:
        self.exc = exc

    def generate(self, messages: list[dict], schema: dict | None = None) -> str:
        raise self.exc


def test_model_error_becomes_pass_with_warning(starter_state: GameState) -> None:
    agent = PlayerAgent("pip", ARCS["seeker"], Exploding(ConnectionError("refused")), 40)
    reply, warnings = agent.decide(starter_state, SC, EventLog(), PARTY, "x")
    assert reply.pass_ is True
    assert len(warnings) == 1 and "model" in warnings[0].lower() and "refused" in warnings[0]


def test_recap_error_keeps_going(starter_state: GameState) -> None:
    log = _busy_log()

    class RecapFails:
        def generate(self, messages: list[dict], schema: dict | None = None) -> str:
            if schema is None:
                raise ConnectionError("down")
            return reply_json(say="Still here.")

    agent = PlayerAgent("pip", ARCS["seeker"], RecapFails(), 40)
    reply, _ = agent.decide(starter_state, SC, log, PARTY, "x")
    assert reply.say == "Still here."
