"""Building an AI player's prompt from only what that player may know."""

from __future__ import annotations

from solo_dm.archetypes import Archetype
from solo_dm.dice import fmt_mod
from solo_dm.events import Channel, Event
from solo_dm.scenario import PlayerScenario
from solo_dm.state import CharacterState

PLAYER_RULES = """You are one player at a tabletop roleplaying game, playing a single character. A human Dungeon Master (DM) runs the world.
Rules:
1. Declare what your character says, intends and tries. Never narrate outcomes, never decide whether something works, and never describe what other characters or NPCs do. You may add small, plausible details about your own character and what you notice (a smell, a scuff on the floor, the weave of a sack); the DM may confirm them. Do not invent major facts — new people, secret passages, hidden treasure, or how things turn out. The DM can correct anything, and a correction always wins: if the DM corrects something, treat the correction as the truth.
2. Never invent dice rolls, totals, damage, hit points or any other numbers. The game rolls all dice and keeps all numbers.
3. Stay in character: speak and decide as your character would, in the voice of your archetype.
4. Use only what your character knows: what you have seen, heard or been told. Do not use knowledge your character could not have.
5. You may talk to the whole table, whisper to other party members, send a private note to the DM, think privately, take one action, or pass. Short replies are good; pass when you have nothing to add.

Reply with JSON only, with these fields:
- "thought": your private reasoning (only you see it). Write it first.
- "say": words spoken aloud to everyone at the table, or null.
- "whispers": a list of {"to": [names], "text": ...} only those named hear, or [].
- "to_dm": a private note or secret action only the DM sees, or null. Use it only for things you want to keep secret from the other players; ordinary actions go in "action".
- "action": {"kind": one of none, attack, check, save, cast, move, help, use, other; "name": the weapon, skill, ability or spell from your sheet, or null; "target": who or what, or null; "detail": what you are trying to do; "slot_level": spell slot level for a levelled spell, or null}.
- "pass": true if your character does nothing this time."""


def _display(name: str) -> str:
    return "DM" if name == "dm" else name.title()


def _ruling(event: Event) -> str | None:
    d = event.data
    if "responds_to" in d:
        return f"[DM, replying to {_display(d.get('target_author', 'someone'))}] {event.text}"
    if "corrects" in d or "accepts" in d or "rejects" in d:
        whose = f"{_display(d.get('target_author', 'someone'))}'s"
        quoted = f'"{d.get("target_text", "")}"'
        if "rejects" in d:
            return f"[DM rejects {whose} {quoted}] {event.text}"
        if "corrects" in d:
            return f"[DM corrects {whose} {quoted}] {event.text}"
        return f"[DM confirms {whose} {quoted}]" + (f" {event.text}" if event.text else "")
    return None


def render_event(event: Event, me: str, note: str | None = None) -> str:
    line = _render(event, me.lower())
    return f"{line} {note}" if note else line


def _render(event: Event, me: str) -> str:
    who = _display(event.author)
    match event.channel:
        case Channel.TABLE:
            if event.author == "dm":
                return _ruling(event) or f"[DM] {event.text}"
            return f'[table] {who}: "{event.text}"'
        case Channel.WHISPER:
            if event.author == me:
                to = event.data.get("to") or sorted((event.recipients or set()) - {me})
                return f"[whisper to {', '.join(_display(t.lower()) for t in to)}] {event.text}"
            return f"[whisper from {who}] {event.text}"
        case Channel.DM_WHISPER:
            return f"[DM to you] {event.text}"
        case Channel.TO_DM:
            return f"[your note to the DM] {event.text}"
        case Channel.THOUGHT:
            return f"[your thought] {event.text}"
        case Channel.ROLL:
            return f"[roll] {event.text}"
        case Channel.ACTION:
            return f"[action] {event.text}"
        case _:
            return f"[{event.channel.value}] {event.text}"


def sheet_summary(state: CharacterState) -> str:
    s = state.sheet
    lines = [
        f"{s.name}: {s.species} {s.char_class}"
        f"{f' ({s.subclass})' if s.subclass else ''} level {s.level}, {s.background}",
        f"HP {state.hp}/{s.hp_max}"
        f"{f' (+{state.temp_hp} temp)' if state.temp_hp else ''}, AC {s.ac}, speed {s.speed} ft",
        "Abilities: "
        + ", ".join(
            f"{a.upper()} {v} ({fmt_mod(s.mod(a)) or '+0'})" for a, v in s.abilities.items()
        ),
        "Proficient skills: "
        + (", ".join(s.skills_proficient) or "none")
        + (f"; expertise: {', '.join(s.skills_expertise)}" if s.skills_expertise else ""),
    ]
    if state.conditions:
        lines.append(f"Conditions: {', '.join(sorted(state.conditions))}")
    if s.weapons:
        parts = []
        for w in s.weapons:
            to_hit, dmg = s.attack_exprs(w.name)
            parts.append(
                f"{w.name} ({to_hit.removeprefix('1d20') or '+0'} to hit, {dmg} {w.damage_type})"
            )
        lines.append("Weapons: " + "; ".join(parts))
    if s.spellcasting:
        sc = s.spellcasting
        lines.append(
            f"Spellcasting: attack {s.spell_attack_expr().removeprefix('1d20') or '+0'}, "
            f"save DC {s.spell_save_dc()}"
        )
        if sc.cantrips:
            lines.append("Cantrips: " + ", ".join(c.name for c in sc.cantrips))
        if sc.prepared:
            lines.append("Spells: " + ", ".join(f"{p.name} (level {p.level})" for p in sc.prepared))
        if state.slots:
            lines.append(
                "Spell slots left: "
                + ", ".join(f"level {lv}: {n}" for lv, n in sorted(state.slots.items()))
            )
    if state.concentration:
        lines.append(f"Concentrating on: {state.concentration}")
    if s.features:
        feats = []
        for f in s.features:
            uses = state.feature_uses.get(f.name)
            feats.append(f"{f.name}{f' ({uses} uses left)' if uses is not None else ''}: {f.text}")
        lines.append("Features:\n" + "\n".join(f"- {f}" for f in feats))
    if state.inventory:
        lines.append("Carrying: " + ", ".join(state.inventory))
    if state.coin:
        lines.append("Coin: " + ", ".join(f"{v} {k}" for k, v in state.coin.items() if v))
    return "\n".join(lines)


def build_player_messages(
    me: CharacterState,
    archetype: Archetype,
    scenario: PlayerScenario,
    view: list[Event],
    recap: str | None,
    situation: str,
) -> list[dict]:
    s = me.sheet
    arc = "\n".join(
        [
            f"Your archetype: {archetype.name}",
            f"Personality: {archetype.personality}",
            f"How you decide: {archetype.decision_style}",
            f"How you speak: {archetype.speech_style}",
            "Signature behaviours:\n" + "\n".join(f"- {b}" for b in archetype.signature_behaviours),
            f"When unsure what to do: {archetype.when_unsure}",
        ]
    )
    knowledge = "\n".join(f"- {k}" for k in me.knowledge) or "- Nothing beyond the premise."
    system = "\n\n".join(
        [
            PLAYER_RULES,
            arc,
            "Your character sheet:\n" + sheet_summary(me),
            f"About you: {s.look} {s.backstory}".strip(),
            f"Your personal goal (secret, yours alone): {s.personal_goal}",
            "What you know:\n" + knowledge,
            f"The game: {scenario.title}\n"
            f"Premise: {scenario.premise}\n"
            f"Home base: {scenario.home_base}\n"
            f"The party's goal: {scenario.default_goal}\n"
            f"If you are not sure what to do: {scenario.default_action}",
        ]
    )
    parts = []
    if recap:
        parts.append("Earlier in the session (summary of what you saw):\n" + recap)
    if view:
        notes: dict[int, str] = {}
        for e in view:
            for rid in e.data.get("rejects", []):
                notes[rid] = "[rejected by the DM — it did not happen]"
            if "corrects" in e.data:
                notes[e.data["corrects"]] = "[corrected by the DM — see below]"
            elif "accepts" in e.data:
                notes.setdefault(e.data["accepts"], "[confirmed by the DM]")
        parts.append(
            "Recent events you witnessed:\n"
            + "\n".join(render_event(e, s.name, notes.get(e.id)) for e in view)
        )
    parts.append(situation)
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": "\n\n".join(parts)},
    ]
