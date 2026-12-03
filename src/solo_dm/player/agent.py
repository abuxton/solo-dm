"""One AI player: builds its private view, asks the model, validates, retries once."""

from __future__ import annotations

from solo_dm.archetypes import Archetype
from solo_dm.events import Event, EventLog
from solo_dm.model_client import ModelClient
from solo_dm.player.prompt import build_player_messages, render_event
from solo_dm.player.schema import (
    PLAYER_REPLY_SCHEMA,
    Action,
    PlayerReply,
    ReplyError,
    parse_reply,
    validate_reply,
)
from solo_dm.scenario import PlayerScenario
from solo_dm.state import GameState

RECAP_INSTRUCTIONS = (
    "You keep a running summary for {name}, a player character in a tabletop game. "
    "Summarise the events below from {name}'s point of view in under 200 words: who is "
    "who, what happened, what {name} said and decided, and anything still unresolved. "
    "Include only what is in the events. Plain prose, no lists."
)


def pass_reply() -> PlayerReply:
    return PlayerReply(
        thought="(no valid reply)",
        say=None,
        whispers=[],
        to_dm=None,
        action=Action(kind="none"),
        pass_=True,
    )


class PlayerAgent:
    def __init__(
        self, name: str, archetype: Archetype, client: ModelClient, view_window: int
    ) -> None:
        self.name = name.lower()
        self.archetype = archetype
        self.client = client
        self.view_window = view_window
        self._recap: str | None = None
        self._recap_upto = 0  # id of the last event the recap covers

    def _update_recap(self, older: list[Event]) -> str | None:
        if not older:
            return self._recap
        new = [e for e in older if e.id > self._recap_upto]
        if not new:
            return self._recap
        display = self.name.title()
        parts = []
        if self._recap:
            parts.append(f"Summary so far:\n{self._recap}")
        parts.append("New events:\n" + "\n".join(render_event(e, self.name) for e in new))
        messages = [
            {"role": "system", "content": RECAP_INSTRUCTIONS.format(name=display)},
            {"role": "user", "content": "\n\n".join(parts)},
        ]
        try:
            self._recap = self.client.generate(messages, None).strip()
        except Exception:  # a failed recap only costs context; keep playing
            return self._recap
        self._recap_upto = new[-1].id
        return self._recap

    def decide(
        self,
        state: GameState,
        scenario: PlayerScenario,
        log: EventLog,
        party: list[str],
        situation: str,
    ) -> tuple[PlayerReply, list[str]]:
        me = state.pc(self.name)
        visible = log.visible_to(self.name)
        unrecapped = [e for e in visible if e.id > self._recap_upto]
        batch = max(1, self.view_window // 4)
        if self.view_window and len(unrecapped) > self.view_window + batch:
            # Fold the oldest events into the recap in batches, not on every turn.
            self._update_recap(unrecapped[: -self.view_window])
            unrecapped = [e for e in visible if e.id > self._recap_upto]
        recent, recap = unrecapped, self._recap
        messages = build_player_messages(me, self.archetype, scenario, recent, recap, situation)

        errors: list[str] = []
        raw = ""
        for attempt in range(2):
            if attempt == 1:
                messages = [
                    *messages,
                    {"role": "assistant", "content": raw},
                    {
                        "role": "user",
                        "content": f"Your last reply was invalid: {'; '.join(errors)}. "
                        "Reply again as valid JSON.",
                    },
                ]
            try:
                raw = self.client.generate(messages, PLAYER_REPLY_SCHEMA)
            except Exception as exc:  # Ollama down, model unloaded, timeout...
                warning = f"{me.name} could not reach the model ({exc}); they pass."
                return pass_reply(), [warning]
            try:
                reply = parse_reply(raw)
            except ReplyError as exc:
                errors = [str(exc)]
                continue
            errors = validate_reply(reply, me, party)
            if not errors:
                return reply, []
        warning = f"{me.name}'s reply was invalid twice ({'; '.join(errors)}); they pass."
        return pass_reply(), [warning]
