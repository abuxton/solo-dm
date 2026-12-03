"""The ordered event log and who may see each event.

Recipient rules (names are lower-case character names):
  TABLE, ACTION  -> None (every player)
  DM_WHISPER     -> the named PCs
  TO_DM, THOUGHT -> {author}
  WHISPER        -> {author} | to
  ROLL           -> None, or the recipients of the private exchange it answers
  SYSTEM         -> frozenset() (DM only)
The DM sees every event; WHISPER and THOUGHT may be masked on the DM's screen.
"""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any


class Channel(StrEnum):
    TABLE = "table"
    DM_WHISPER = "dm_whisper"
    TO_DM = "to_dm"
    WHISPER = "whisper"
    THOUGHT = "thought"
    ROLL = "roll"
    ACTION = "action"
    SYSTEM = "system"


MASKABLE = frozenset({Channel.WHISPER, Channel.THOUGHT})


@dataclass(frozen=True)
class Event:
    id: int
    ts: datetime
    channel: Channel
    author: str
    recipients: frozenset[str] | None
    text: str
    data: dict[str, Any] = field(default_factory=dict)

    def to_json(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "ts": self.ts.isoformat(),
            "channel": self.channel.value,
            "author": self.author,
            "recipients": None if self.recipients is None else sorted(self.recipients),
            "text": self.text,
            "data": self.data,
        }


def _json_default(value: Any) -> Any:
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return dataclasses.asdict(value)
    if isinstance(value, (set, frozenset)):
        return sorted(value)
    return str(value)


def visible_to_player(event: Event, player: str) -> bool:
    return event.recipients is None or player.lower() in event.recipients


def masked_for_dm(event: Event, secrets_hidden: bool, revealed: set[int]) -> bool:
    return secrets_hidden and event.channel in MASKABLE and event.id not in revealed


class EventLog:
    def __init__(self, jsonl_path: Path | None = None) -> None:
        self._events: list[Event] = []
        self.jsonl_path = jsonl_path

    def append(
        self,
        channel: Channel,
        author: str,
        text: str,
        recipients: Iterable[str] | None = None,
        data: dict[str, Any] | None = None,
    ) -> Event:
        event = Event(
            id=len(self._events) + 1,
            ts=datetime.now(UTC),
            channel=channel,
            author=author,
            recipients=None if recipients is None else frozenset(r.lower() for r in recipients),
            text=text,
            data=data or {},
        )
        self._events.append(event)
        if self.jsonl_path is not None:
            self.jsonl_path.parent.mkdir(parents=True, exist_ok=True)
            with self.jsonl_path.open("a") as fh:
                fh.write(json.dumps(event.to_json(), default=_json_default) + "\n")
                fh.flush()
        return event

    def all(self) -> list[Event]:
        return list(self._events)

    def get(self, event_id: int) -> Event:
        if not 1 <= event_id <= len(self._events):
            raise KeyError(f"no event #{event_id}")
        return self._events[event_id - 1]

    def visible_to(self, player: str) -> list[Event]:
        return [e for e in self._events if visible_to_player(e, player)]
