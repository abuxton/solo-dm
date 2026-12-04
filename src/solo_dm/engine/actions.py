"""Option C: attacks and spells roll at once; everything else becomes a request to the DM."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from solo_dm.dice import RollResult, roll
from solo_dm.events import Channel, EventLog
from solo_dm.player.schema import PlayerReply
from solo_dm.state import GameState

REQUEST_KINDS = frozenset({"check", "save", "use", "help", "other"})


@dataclass(frozen=True)
class PendingRequest:
    id: int
    pc: str
    kind: str
    name: str | None
    detail: str
    private: bool


def double_dice(expr: str) -> str:
    return re.sub(r"(\d+)d(\d+)", lambda m: f"{int(m.group(1)) * 2}d{m.group(2)}", expr, count=1)


def _describe(display: str, verb: str, reply: PlayerReply) -> str:
    a = reply.action
    parts = [f"{display}: {verb}"]
    if a.name:
        parts.append(a.name)
    if a.target:
        parts.append(f"at {a.target}" if verb in ("attack", "cast") else f"({a.target})")
    text = " ".join(parts)
    return f"{text} — {a.detail}" if a.detail else text


def _attack_roll(to_hit_expr: str, dmg_expr: str) -> tuple[RollResult, RollResult]:
    to_hit = roll(to_hit_expr)
    damage = roll(double_dice(dmg_expr) if to_hit.crit else dmg_expr)
    return to_hit, damage


@dataclass
class TurnResult:
    """Everything one player turn produced and changed, so the DM can answer or reverse it."""

    author: str
    event_ids: list[int] = field(default_factory=list)
    main_event_id: int | None = None
    requests: list[PendingRequest] = field(default_factory=list)
    slots_spent: list[int] = field(default_factory=list)
    slots_after: dict[int, int] = field(default_factory=dict)
    concentration_before: str | None = None
    concentration_changed: bool = False
    has_content: bool = False


MAIN_PRIORITY = (Channel.TABLE, Channel.ACTION, Channel.TO_DM, Channel.WHISPER)


def reply_to_events(reply: PlayerReply, author: str, log: EventLog, state: GameState) -> TurnResult:
    author = author.lower()
    me = state.pc(author)
    start = len(log.all())
    slots_before = dict(me.slots)
    conc_before = me.concentration
    requests = _resolve(reply, author, log, state)
    me = state.pc(author)
    events = [e for e in log.all()[start:] if e.author == author]
    main = next((e.id for ch in MAIN_PRIORITY for e in events if e.channel == ch), None)
    spent: list[int] = []
    for level, before in slots_before.items():
        spent += [level] * max(0, before - me.slots.get(level, 0))
    return TurnResult(
        author=author,
        event_ids=[e.id for e in log.all()[start:]],
        main_event_id=main,
        requests=requests,
        slots_spent=spent,
        slots_after=dict(me.slots),
        concentration_before=conc_before,
        concentration_changed=me.concentration != conc_before,
        has_content=main is not None,
    )


def reverse_turn(turn: TurnResult, state: GameState) -> list[str]:
    """Undo exactly what this turn changed (slots, concentration); leave everything else."""
    notes = []
    pc = state.pc(turn.author)
    for level in sorted(set(turn.slots_spent)):
        spent = turn.slots_spent.count(level)
        # Refund only what is still spent: an /undo in between may already have refunded it.
        still_spent = turn.slots_after.get(level, 0) + spent - pc.slots.get(level, 0)
        for _ in range(max(0, min(spent, still_spent))):
            notes.append(state.refund_slot(turn.author, level))
    if turn.concentration_changed:
        state.set_concentration(turn.author, turn.concentration_before)
        notes.append(f"{state.pc(turn.author).name}'s concentration restored")
    return notes


def _resolve(
    reply: PlayerReply, author: str, log: EventLog, state: GameState
) -> list[PendingRequest]:
    author = author.lower()
    me = state.pc(author)
    sheet = me.sheet
    display = sheet.name
    if reply.thought:
        log.append(Channel.THOUGHT, author, reply.thought, recipients={author})
    if reply.pass_:
        return []
    if reply.say:
        log.append(Channel.TABLE, author, reply.say)
    for w in reply.whispers:
        to = [t.lower() for t in w.to]
        log.append(Channel.WHISPER, author, w.text, recipients={author, *to}, data={"to": to})
    if reply.to_dm:
        log.append(Channel.TO_DM, author, reply.to_dm, recipients={author})

    a = reply.action
    if a.kind == "none":
        return []

    if a.kind == "attack":
        log.append(Channel.ACTION, author, _describe(display, "attack", reply))
        spell = sheet.find_spell(a.name or "")
        if sheet.find_weapon(a.name or "") is not None:
            to_hit_expr, dmg_expr = sheet.attack_exprs(a.name or "")
            dtype = sheet.find_weapon(a.name or "").damage_type
        else:  # attack cantrip
            to_hit_expr, dmg_expr, dtype = (
                sheet.spell_attack_expr(),
                spell.damage,
                spell.damage_type,
            )
        to_hit, damage = _attack_roll(to_hit_expr, dmg_expr)
        crit = " CRITICAL HIT!" if to_hit.crit else ""
        log.append(
            Channel.ROLL,
            "engine",
            f"{display} attacks {a.target or 'the target'} with {a.name}: to hit {to_hit.text}; "
            f"damage {damage.text} {dtype}.{crit}",
            data={"to_hit": to_hit, "damage": damage, "target": a.target, "crit": to_hit.crit},
        )
        return []

    if a.kind == "cast":
        spell = sheet.find_spell(a.name or "")
        slot = None
        if spell.level > 0:
            slot = a.slot_level if a.slot_level is not None else spell.level
            state.spend_slot(author, slot)
        verb_text = _describe(display, "cast", reply)
        if slot:
            verb_text += f" (level {slot} slot)"
        log.append(Channel.ACTION, author, verb_text)
        if spell.concentration:
            dropped = state.set_concentration(author, spell.name)
            if dropped and dropped != spell.name:
                log.append(
                    Channel.SYSTEM,
                    "engine",
                    f"{display} stops concentrating on {dropped} to cast {spell.name}.",
                    recipients=set(),
                )
        data: dict = {"spell": spell.name, "slot_level": slot, "target": a.target}
        parts = []
        if spell.attack:
            to_hit, damage = _attack_roll(sheet.spell_attack_expr(), spell.damage or "0")
            data.update(to_hit=to_hit, damage=damage, crit=to_hit.crit)
            parts.append(f"spell attack {to_hit.text}")
            if spell.damage:
                parts.append(f"damage {damage.text} {spell.damage_type or ''}".rstrip())
            if to_hit.crit:
                parts.append("CRITICAL HIT!")
        else:
            if spell.save:
                data.update(save=spell.save, save_dc=sheet.spell_save_dc())
                parts.append(f"{spell.save.upper()} save DC {sheet.spell_save_dc()}")
            if spell.damage:
                damage = roll(spell.damage)
                data["damage"] = damage
                parts.append(f"damage {damage.text} {spell.damage_type or ''}".rstrip())
        if parts:
            log.append(
                Channel.ROLL, "engine", f"{display} — {spell.name}: " + "; ".join(parts), data=data
            )
        return []

    if a.kind == "move":
        log.append(Channel.ACTION, author, _describe(display, "move", reply))
        return []

    # Requests: the DM decides whether anything is rolled.
    private = bool(reply.to_dm)
    ev = log.append(
        Channel.ACTION,
        author,
        _describe(display, a.kind, reply),
        recipients={author} if private else None,
    )
    req = PendingRequest(ev.id, author, a.kind, a.name, a.detail, private)
    suggestion = f"{a.kind} {a.name}" if a.name else a.kind
    log.append(
        Channel.SYSTEM,
        "engine",
        f"Request #{req.id} from {display}{' (private)' if private else ''}: {suggestion}"
        f"{f' — {a.detail}' if a.detail else ''}. Answer with /check, narrate, or ignore.",
        recipients=set(),
        data={"request": req.id},
    )
    return [req]
