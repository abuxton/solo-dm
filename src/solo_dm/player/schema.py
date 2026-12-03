"""The structured reply every AI player gives, and its validation against the sheet."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from solo_dm.rules import ABILITIES, normalise_skill
from solo_dm.state import CharacterState

ActionKind = Literal["none", "attack", "check", "save", "cast", "move", "help", "use", "other"]


class ReplyError(ValueError):
    """The model's reply is not valid JSON matching the reply schema."""


class Whisper(BaseModel):
    to: list[str]
    text: str


class Action(BaseModel):
    kind: ActionKind
    name: str | None = None
    target: str | None = None
    detail: str = ""
    slot_level: int | None = None


class PlayerReply(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    thought: str
    say: str | None
    whispers: list[Whisper] = []
    to_dm: str | None
    action: Action
    pass_: bool = Field(alias="pass")


PLAYER_REPLY_SCHEMA: dict = PlayerReply.model_json_schema(by_alias=True)


def parse_reply(text: str) -> PlayerReply:
    try:
        return PlayerReply.model_validate_json(text)
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(str(p) for p in e['loc']) or 'reply'}: {e['msg']}" for e in exc.errors()
        )
        raise ReplyError(problems) from exc


def validate_reply(reply: PlayerReply, me: CharacterState, party: list[str]) -> list[str]:
    errors: list[str] = []
    my_name = me.name.lower()
    others = [p for p in party if p.lower() != my_name]
    for w in reply.whispers:
        for target in w.to:
            if target.lower() == my_name:
                errors.append("you cannot whisper to yourself")
            elif target.lower() not in {p.lower() for p in party}:
                errors.append(
                    f"whisper recipient {target!r} is not in the party; you can whisper to: "
                    f"{', '.join(others)}"
                )
    act = reply.action
    sheet = me.sheet
    if act.kind == "attack":
        spell = sheet.find_spell(act.name or "")
        if sheet.find_weapon(act.name or "") is None and spell and spell.level > 0:
            errors.append(
                f'{spell.name} is a level {spell.level} spell: use action kind "cast" '
                f'with a slot_level, not "attack"'
            )
        elif sheet.find_weapon(act.name or "") is None and not (spell and spell.attack):
            options = [w.name for w in sheet.weapons]
            if sheet.spellcasting:
                options += [s.name for s in sheet.spellcasting.cantrips if s.attack]
            errors.append(
                f"you have no weapon or attack cantrip called {act.name!r}; "
                f"you can attack with: {', '.join(options) or 'nothing'}"
            )
    elif act.kind == "cast":
        spell = sheet.find_spell(act.name or "")
        if spell is None:
            known = (
                [s.name for s in sheet.spellcasting.cantrips + sheet.spellcasting.prepared]
                if sheet.spellcasting
                else []
            )
            errors.append(
                f"you do not know or have not prepared {act.name!r}; "
                f"your spells: {', '.join(known) or 'none'}"
            )
        elif spell.level > 0:
            level = act.slot_level if act.slot_level is not None else spell.level
            if level < spell.level:
                errors.append(f"{spell.name} needs a slot of at least level {spell.level}")
            elif me.slots.get(level, 0) <= 0:
                left = {lv: n for lv, n in me.slots.items() if n > 0}
                errors.append(
                    f"you have no level {level} spell slots left; remaining slots: "
                    f"{', '.join(f'level {lv}: {n}' for lv, n in sorted(left.items())) or 'none'}"
                )
    elif act.kind in ("check", "save"):
        name = (act.name or "").strip().lower()
        if name not in ABILITIES and normalise_skill(name) is None:
            errors.append(
                f"{act.name!r} is not a skill or ability; use a skill such as Perception "
                f"or an ability (str, dex, con, int, wis, cha)"
            )
    return errors
