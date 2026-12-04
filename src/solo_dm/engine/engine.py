"""The engine: takes DM input, runs talk-rounds and combat turns, and records events."""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from solo_dm.archetypes import Archetype, Party
from solo_dm.config import Settings
from solo_dm.dice import DiceError, roll
from solo_dm.engine.actions import PendingRequest, TurnResult, reply_to_events, reverse_turn
from solo_dm.engine.commands import USAGE, Command, CommandError, parse_dm_input
from solo_dm.events import Channel, Event, EventLog
from solo_dm.model_client import ModelClient
from solo_dm.player.agent import PlayerAgent
from solo_dm.player.prompt import sheet_summary
from solo_dm.player.schema import PlayerReply
from solo_dm.scenario import LoadedScenario
from solo_dm.state import GameState, NothingToUndo

SessionWriter = Callable[["Engine", bool], Path | None]

REACTING = (
    "Your party is reacting to what was just said. Reply to them if you want to, or pass. "
    "Do not repeat an action you already declared."
)


@dataclass
class RoundState:
    """A step-paced round: players act one at a time and the DM answers each turn."""

    kind: Literal["talk", "react", "combat"]
    responders: list[str]
    queue: list[str]
    situation: str
    pass_no: int = 1
    awaiting: TurnResult | None = None
    done: list[str] = field(default_factory=list)
    complete: bool = False


@dataclass(frozen=True)
class EngineStatus:
    mode: Literal["idle", "thinking", "awaiting", "round_complete", "combat_npc"]
    current: str | None
    players: list[tuple[str, str]]
    in_combat: bool


class Engine:
    def __init__(
        self,
        settings: Settings,
        scenario: LoadedScenario,
        party: Party,
        archetypes: dict[str, Archetype],
        client: ModelClient,
        log: EventLog,
        on_event: Callable[[Event], None] = lambda e: None,
        on_thinking: Callable[[str], None] = lambda name: None,
        session_writer: SessionWriter | None = None,
    ) -> None:
        self.settings = settings
        self.scenario = scenario
        self.party = party
        self.client = client
        self.log = log
        self.on_event = on_event
        self.on_thinking = on_thinking
        self.session_writer = session_writer
        self.state = GameState.from_sheets(party.members)
        self.names = self.state.names
        self.agents = {
            n: PlayerAgent(
                n, archetypes[self.state.pc(n).sheet.archetype], client, settings.table.view_window
            )
            for n in self.names
        }
        self.pending: dict[int, PendingRequest] = {}
        self.round: RoundState | None = None
        self.busy = False
        self._thinking: str | None = None
        self._step = settings.table.pacing == "step"
        self._interrupt: str | None = None
        self._interrupt_lock = threading.Lock()
        self.ended = False
        self._rotation = 0
        self._orig_append = log.append
        log.append = self._append  # type: ignore[method-assign]

    # -- plumbing -------------------------------------------------------------
    def _append(self, *args, **kwargs) -> Event:  # noqa: ANN002, ANN003
        event = self._orig_append(*args, **kwargs)
        self.on_event(event)
        return event

    def _system(self, text: str, **data) -> Event:  # noqa: ANN003
        return self.log.append(Channel.SYSTEM, "engine", text, recipients=set(), data=data)

    def _display(self, name: str) -> str:
        return self.state.pc(name).name

    # -- lifecycle --------------------------------------------------------------
    def start(self) -> None:
        sp = self.scenario.player
        for name in self.names:
            pc = self.state.pc(name)
            self.state.add_knowledge(name, sp.primer)
            extra = sp.character_primers.get(pc.sheet.id) or sp.character_primers.get(name)
            if extra:
                self.state.add_knowledge(name, extra)
        self.state._undo.clear()
        dm = self.scenario.dm
        roster = "; ".join(
            f"{p.name} ({p.sheet.species} {p.sheet.char_class} {p.sheet.level}, "
            f"{p.sheet.archetype})"
            for p in self.state.pcs.values()
        )
        seg = dm.timeline[0] if dm.timeline else None
        parts = [f"{sp.title} — variant: {sp.variant}", f"Party: {roster}"]
        if dm.start:
            parts.append(f"Start: {dm.start}")
        if seg:
            parts.append(f"Segment {seg.segment} — {seg.title}: {seg.dm}")
        parts.append("Narrate to begin. Type /help for commands.")
        self._system("\n".join(parts))

    def handle(self, text: str, for_player: str | None = None) -> None:
        """Handle one line from the DM.

        for_player: set when the DM typed a reply while that player was still thinking; the
        reply is only used if that player's turn is the one now waiting.
        """
        if self.ended:
            return
        stripped = text.strip()
        if for_player is not None:
            aw = self._awaiting()
            if aw is None or aw.author != for_player.lower():
                self._system(
                    f"{self._display(for_player.lower())}'s turn ended without waiting for you — "
                    f'your reply was not sent: "{stripped}"'
                )
                return
        entry_ids = list(self.scenario.dm.entries)
        try:
            if self._awaiting() is not None and not stripped.startswith("/"):
                # Enter accepts silently; any other plain text accepts and replies.
                if stripped:
                    self._reply(stripped)
                else:
                    self._finish_turn()
                return
            if not stripped:
                return
            cmd = parse_dm_input(text, self.names, entry_ids)
            self._dispatch(cmd)
        except CommandError as exc:
            self._system(str(exc))
        except (ValueError, KeyError, DiceError) as exc:
            self._system(f"Could not do that: {exc}")

    # -- talk-rounds ------------------------------------------------------------
    def _decide(self, name: str, situation: str) -> PlayerReply | None:
        self.on_thinking(self._display(name))
        self.busy, self._thinking = True, name
        try:
            reply, warnings = self.agents[name].decide(
                self.state, self.scenario.player, self.log, self.names, situation
            )
        finally:
            self.busy, self._thinking = False, None
        with self._interrupt_lock:
            kind, self._interrupt = self._interrupt, None
        if kind == "stop":
            self.round = None
            self._system(
                f"Round stopped while {self._display(name)} was thinking. Back to you, DM."
            )
            return None
        if kind == "skip":
            self._system(f"{self._display(name)}'s turn skipped (rejected before it landed).")
            return None
        for w in warnings:
            self._system(w)
        return reply

    def interrupt(self, kind: Literal["stop", "skip"]) -> bool:
        """Thread-safe: ask the engine to stop the round or skip the player now thinking.

        Applied when the in-flight model call returns. Returns False if nobody was thinking
        (for example the reply landed a moment ago), so the caller can handle it normally.
        """
        with self._interrupt_lock:
            if self.busy:
                self._interrupt = kind
                return True
            return False

    def _apply(self, name: str, reply: PlayerReply | None) -> TurnResult | None:
        if reply is None:
            return None
        try:
            turn = reply_to_events(reply, name, self.log, self.state)
        except (ValueError, KeyError, DiceError) as exc:
            self._system(f"{self._display(name)}'s action could not be resolved: {exc}")
            return None
        for req in turn.requests:
            self.pending[req.id] = req
        return turn

    # -- step pacing --------------------------------------------------------------
    def _order(self, responders: list[str], addressed: list[str]) -> list[str]:
        if not responders:
            return []
        k = self._rotation % len(responders)
        order = responders[k:] + responders[:k]
        self._rotation += 1
        first = [n for n in addressed if n in order]
        return first + [n for n in order if n not in first]

    def _awaiting(self) -> TurnResult | None:
        return self.round.awaiting if self.round else None

    def _start_round(
        self, kind: str, responders: list[str], addressed: list[str], situation: str
    ) -> None:
        queue = self._order(responders, addressed) if kind == "talk" else list(responders)
        self.round = RoundState(kind, list(responders), queue, situation)
        self._advance()

    def _advance(self) -> None:
        r = self.round
        while r is not None and r.queue:
            name = r.queue.pop(0)
            if self._incapacitated(name):
                r.done.append(name)
                continue
            reply = self._decide(name, r.situation)
            if self.round is not r:  # stopped while thinking
                return
            r.done.append(name)
            if reply is None:  # skipped while thinking
                continue
            turn = self._apply(name, reply)
            if turn is not None and turn.has_content:
                r.awaiting = turn
                return
            self._system(f"{self._display(name)} passes.")
        if r is None:
            return
        if r.kind == "talk":
            r.complete = True
            self._system("Round complete — narrate, or /more for another pass.")
        else:
            self.round = None
            self._system(
                "Back to you, DM — /next when ready." if r.kind == "combat" else "Back to you, DM."
            )

    def _finish_turn(self) -> None:
        if self.round is not None:
            self.round.awaiting = None
            self._advance()

    def _turn_target(self, turn: TurnResult) -> Event:
        return self.log.get(turn.main_event_id)

    def _reply(self, text: str) -> None:
        target = self._turn_target(self.round.awaiting)
        self.log.append(
            Channel.TABLE,
            "dm",
            text,
            recipients=target.recipients,
            data={
                "responds_to": target.id,
                "target": target.id,
                "target_author": target.author,
                "target_text": target.text,
            },
        )
        self._finish_turn()

    def status(self) -> EngineStatus:
        """Safe to call from another thread: every field is read once into a local."""
        r, busy, thinking, combat = self.round, self.busy, self._thinking, self.state.combat
        awaiting = r.awaiting if r is not None else None
        players: list[tuple[str, str]] = []
        if r is not None:
            for n in list(r.done):
                state = "waiting" if awaiting is not None and awaiting.author == n else "done"
                players.append((self._display(n), state))
            if thinking:
                players.append((self._display(thinking), "thinking"))
            players += [(self._display(n), "next") for n in list(r.queue) if n != thinking]
        npc = None
        if combat is not None and 0 <= combat.index < len(combat.order):
            entry = combat.order[combat.index]
            npc = None if entry[2] else entry[0]
        if busy:
            mode, current = "thinking", self._display(thinking) if thinking else None
        elif awaiting is not None:
            mode, current = "awaiting", self._display(awaiting.author)
        elif r is not None and r.complete:
            mode, current = "round_complete", None
        elif npc is not None:
            mode, current = "combat_npc", npc
        else:
            mode, current = "idle", None
        return EngineStatus(mode, current, players, combat is not None)

    def _talk_round(self, responders: list[str], addressed: list[str], opening: str) -> None:
        if not responders:
            return
        k = self._rotation % len(responders)
        order = responders[k:] + responders[:k]
        self._rotation += 1
        first = [n for n in addressed if n in order]
        order = first + [n for n in order if n not in first]
        for exchange in range(self.settings.table.max_exchanges):
            situation = (
                opening
                if exchange == 0
                else (
                    "Your party is reacting to what was just said. "
                    "Reply to them if you want to, or pass. "
                    "Do not repeat an action you already declared."
                )
            )
            activity = False
            for name in order:
                if self._incapacitated(name):
                    continue
                reply = self._decide(name, situation)
                if reply is None:
                    continue
                self._apply(name, reply)
                if not reply.pass_ and (reply.say or reply.whispers):
                    activity = True
            if not activity:
                break
        self._system("Back to you, DM.")

    def _incapacitated(self, name: str) -> bool:
        pc = self.state.pc(name)
        return pc.hp <= 0 or "dead" in pc.conditions

    # -- dispatch ---------------------------------------------------------------
    def _dispatch(self, cmd: Command) -> None:
        a = cmd.args
        handler = getattr(self, f"_cmd_{cmd.name.replace('-', '_')}")
        handler(a)

    def _cmd_narrate(self, a: dict) -> None:
        self.log.append(Channel.TABLE, "dm", a["text"])
        if self.state.combat is not None:
            return
        situation = f"The DM just said: {a['text']}"
        if self._step:
            self._start_round("talk", self.names, a["addressed"], situation)
        else:
            self._talk_round(self.names, a["addressed"], situation)

    def _cmd_to(self, a: dict) -> None:
        self.log.append(Channel.DM_WHISPER, "dm", a["text"], recipients=a["pcs"])
        if self.state.combat is not None or self._awaiting() is not None:
            return
        situation = f"The DM told you privately: {a['text']}"
        if self._step:
            self._start_round("talk", a["pcs"], a["pcs"], situation)
        else:
            self._talk_round(a["pcs"], a["pcs"], situation)

    def _roll_for(self, kind: str, a: dict, label: str, expr_for: Callable[[str], str]) -> None:
        req = None
        if a.get("req") is not None:
            req = self.pending.get(a["req"])
            if req is None:
                open_ids = ", ".join(f"#{i}" for i in self.pending) or "none"
                raise CommandError(f"no open request #{a['req']}; open requests: {open_ids}")
        pcs = a["pcs"] or ([req.pc] if req else self.names)
        private = a.get("private") or (req is not None and req.private)
        for name in pcs:
            r = roll(expr_for(name))
            recipients = {name} if private else None
            self.log.append(
                Channel.ROLL,
                "engine",
                f"{self._display(name)} {label}: {r.text}",
                recipients=recipients,
                data={"roll": r, "kind": kind},
            )
            if a.get("dc") is not None:
                ok = "success" if r.total >= a["dc"] else "failure"
                self._system(f"{self._display(name)}: {r.total} vs DC {a['dc']} — {ok}")
        if req is not None:
            del self.pending[req.id]

    def _cmd_check(self, a: dict) -> None:
        skill = a["skill"]
        label = skill.upper() if len(skill) == 3 else skill.replace("-", " ").title()
        self._roll_for(
            "check",
            a,
            f"{label} check",
            lambda n: self.state.pc(n).sheet.check_expr(skill, a["adv"]),
        )

    def _cmd_save(self, a: dict) -> None:
        ab = a["ability"]
        self._roll_for(
            "save",
            a,
            f"{ab.upper()} save",
            lambda n: self.state.pc(n).sheet.save_expr(ab, a["adv"]),
        )

    def _cmd_roll(self, a: dict) -> None:
        r = roll(a["expr"])
        self.log.append(
            Channel.ROLL,
            "dm",
            f"DM rolls {r.text}",
            recipients=None if a["public"] else set(),
            data={"roll": r},
        )

    def _cmd_damage(self, a: dict) -> None:
        desc = self.state.damage(a["pc"], a["n"], a["type"])
        kind = f" {a['type']}" if a["type"] else ""
        self.log.append(
            Channel.TABLE, "dm", f"{self._display(a['pc'])} takes {a['n']}{kind} damage."
        )
        self._system(desc)
        if self.state.pc(a["pc"]).hp == 0:
            self._system(
                f"{self._display(a['pc'])} is down. Use /deathsave {a['pc']} on their turns."
            )

    def _cmd_heal(self, a: dict) -> None:
        desc = self.state.heal(a["pc"], a["n"])
        self.log.append(Channel.TABLE, "dm", f"{self._display(a['pc'])} regains {a['n']} HP.")
        self._system(desc)

    def _cmd_condition(self, a: dict) -> None:
        fn = self.state.add_condition if a["op"] == "add" else self.state.remove_condition
        self._system(fn(a["pc"], a["label"]))

    def _cmd_give(self, a: dict) -> None:
        self._system(self.state.give(a["pc"], a["item"]))

    def _cmd_take(self, a: dict) -> None:
        self._system(self.state.take(a["pc"], a["item"]))

    def _cmd_coin(self, a: dict) -> None:
        self._system(self.state.adjust_coin(a["pc"], a["coin"], a["delta"]))

    def _cmd_xp(self, a: dict) -> None:
        self._system(self.state.add_xp(a["pcs"], a["n"]))

    def _cmd_combat(self, a: dict) -> None:
        self.round = None
        if a["op"] == "end":
            self.state.end_combat()
            self._system("Combat over.")
            return
        rolls = {}
        for name in self.names:
            r = roll(self.state.pc(name).sheet.initiative_expr())
            rolls[name] = r.total
            self.log.append(
                Channel.ROLL,
                "engine",
                f"{self._display(name)} initiative: {r.text}",
                data={"roll": r, "kind": "initiative"},
            )
        self.state.start_combat(rolls)
        self._system("Enter NPC initiatives with /init <name> <n>, then /next.")

    def _cmd_init(self, a: dict) -> None:
        self.state.add_initiative(a["name"], a["value"])
        order = ", ".join(f"{n} {v}" for n, v, _ in self.state.combat.order)
        self._system(f"Initiative order: {order}")

    def _cmd_next(self, a: dict) -> None:
        if self.state.combat is None:
            raise CommandError("not in combat; use /combat start first")
        if self._awaiting() is not None:
            raise CommandError(
                f"Respond to {self._display(self._awaiting().author)}'s turn first (Enter accepts)."
            )
        c = self.state.combat
        wrapping = c.index == len(c.order) - 1 and c.index >= 0
        if wrapping and self.settings.table.combat_chatter and not self._step:
            self._chatter(c.round)
        name, is_pc = self.state.next_turn()
        if not is_pc:
            self._system(f"Round {c.round}: {name}'s turn — narrate it, apply effects, then /next.")
            return
        pc = self.state.pc(name)
        if self._incapacitated(name):
            self._system(f"Round {c.round}: {pc.name} is down — /deathsave {name}, then /next.")
            return
        self._system(f"Round {c.round}: {pc.name}'s turn.")
        situation = (
            f"Combat, round {c.round}. It is your turn, {pc.name}. "
            f"You have {pc.hp}/{pc.sheet.hp_max} HP. Declare your action, any bonus action, "
            "and where you move."
        )
        if self._step:
            self._start_round("combat", [name], [name], situation)
            return
        self._apply(name, self._decide(name, situation))
        self._system("Back to you, DM — /next when ready.")

    def _chatter(self, rnd: int) -> None:
        for name in self.names:
            if self._incapacitated(name):
                continue
            reply = self._decide(
                name,
                f"End of combat round {rnd}. You may say one short line to the table, or pass.",
            )
            if reply is not None and reply.say and not reply.pass_:
                self.log.append(Channel.TABLE, name, reply.say)

    def _cmd_react(self, a: dict) -> None:
        name = a["pc"]
        if self._step:
            situation = f"Reaction opportunity: {a['trigger']}. Use your reaction or pass."
            self._start_round("react", [name], [name], situation)
            return
        reply = self._decide(
            name, f"Reaction opportunity: {a['trigger']}. Use your reaction or pass."
        )
        self._apply(name, reply)
        self._system("Back to you, DM.")

    def _cmd_rest(self, a: dict) -> None:
        self._system(self.state.rest(a["kind"]))
        self.log.append(Channel.TABLE, "dm", f"The party takes a {a['kind']} rest.")

    def _cmd_deathsave(self, a: dict) -> None:
        r = self.state.death_save(a["pc"])
        pc = self.state.pc(a["pc"])
        self.log.append(
            Channel.ROLL,
            "engine",
            f"{pc.name} death save: {r.text}",
            data={"roll": r, "kind": "death_save"},
        )
        ok, bad = pc.death_saves
        status = (
            "dead" if "dead" in pc.conditions else "stable" if "stable" in pc.conditions else ""
        )
        if pc.hp > 0:
            status = "back on their feet with 1 HP"
        self._system(f"{pc.name}: {ok} successes, {bad} failures{f' — {status}' if status else ''}")

    def _cmd_status(self, a: dict) -> None:
        if a["pc"]:
            self._system(sheet_summary(self.state.pc(a["pc"])))
            return
        lines = []
        for pc in self.state.pcs.values():
            slots = ", ".join(f"L{lv}:{n}" for lv, n in sorted(pc.slots.items()))
            conds = ", ".join(sorted(pc.conditions))
            lines.append(
                f"{pc.name}: HP {pc.hp}/{pc.sheet.hp_max}"
                f"{f', slots {slots}' if slots else ''}{f', {conds}' if conds else ''}"
            )
        if self.pending:
            lines.append(
                "Open requests: "
                + "; ".join(
                    f"#{r.id} {self._display(r.pc)} {r.kind} {r.name or ''}".rstrip()
                    for r in self.pending.values()
                )
            )
        if self.state.combat:
            c = self.state.combat
            lines.append(f"Combat round {c.round}: " + ", ".join(f"{n} {v}" for n, v, _ in c.order))
        self._system("\n".join(lines))

    def _cmd_segment(self, a: dict) -> None:
        seg = next((s for s in self.scenario.dm.timeline if s.segment == a["n"]), None)
        if seg is None:
            have = ", ".join(str(s.segment) for s in self.scenario.dm.timeline) or "none"
            raise CommandError(f"no segment {a['n']}; segments: {have}")
        self._system(f"Segment {seg.segment} — {seg.title}: {seg.dm}", segment=seg.segment)

    def _cmd_show(self, a: dict) -> None:
        entry = self.scenario.player.entries.get(a["id"])
        if entry and entry.public:
            self.log.append(Channel.TABLE, "dm", entry.public, data={"show": entry.id})
        else:
            self._system(f"nothing read-aloud for {a['id']} — narrate it yourself")

    def _cmd_scene(self, a: dict) -> None:
        dm = self.scenario.dm
        lines = [f"Start: {dm.start}"] + [f"Segment {s.segment} — {s.title}" for s in dm.timeline]
        lines.append(
            "Ids: " + ", ".join(f"{e.id} ({e.kind})" for e in self.scenario.dm.entries.values())
        )
        self._system("\n".join(lines))

    def _cmd_npc(self, a: dict) -> None:
        e = self.scenario.dm.entries[a["id"]]
        self._system(f"{e.name} ({e.kind}): {e.dm}")

    _cmd_item = _cmd_npc

    RULABLE = (Channel.TABLE, Channel.WHISPER, Channel.TO_DM, Channel.ACTION)

    def _ruling_target(self, event_id: int) -> Event:
        try:
            target = self.log.get(event_id)
        except KeyError:
            raise CommandError(f"no event #{event_id}") from None
        if target.author not in self.names or target.channel not in self.RULABLE:
            raise CommandError(
                f"#{event_id} is not something a player said or did; only player events "
                "can be accepted or corrected"
            )
        return target

    def _post_ruling(self, kind: str, a: dict) -> None:
        on_turn = a["id"] is None
        if on_turn:
            turn = self._awaiting()
            if turn is None:
                raise CommandError("no player turn is waiting; give an event id, e.g. /accept #20")
            target = self._turn_target(turn)
        else:
            target = self._ruling_target(a["id"])
        self.log.append(
            Channel.TABLE,
            "dm",
            a["text"] or "",
            recipients=target.recipients,
            data={
                kind: target.id,
                "target": target.id,
                "target_author": target.author,
                "target_text": target.text,
            },
        )
        if on_turn:
            self._finish_turn()

    def _cmd_correct(self, a: dict) -> None:
        self._post_ruling("corrects", a)

    def _cmd_accept(self, a: dict) -> None:
        self._post_ruling("accepts", a)

    def _cmd_reject(self, a: dict) -> None:
        turn = None
        waiting = self._awaiting()
        if waiting is not None and a["id"] in waiting.event_ids:
            a = {**a, "id": None}  # "#N" of the waiting turn means that turn
        if a["id"] is not None:
            target = self._ruling_target(a["id"])
            rejected = [target.id]
        else:
            turn = self._awaiting()
            if turn is None:
                raise CommandError("no player turn is waiting to reject; use /reject #id")
            target = self._turn_target(turn)
            rejected = list(turn.event_ids)
        text = "That doesn't happen." + (f" {a['text']}" if a["text"] else "")
        self.log.append(
            Channel.TABLE,
            "dm",
            text,
            recipients=target.recipients,
            data={
                "rejects": rejected,
                "target": target.id,
                "target_author": target.author,
                "target_text": target.text,
            },
        )
        for rid in [r.id for r in turn.requests] if turn else rejected:
            self.pending.pop(rid, None)
        if turn is not None:
            for note in reverse_turn(turn, self.state):
                self._system(note)
            self._finish_turn()

    def _cmd_more(self, a: dict) -> None:
        r = self.round
        if not self._step or r is None:
            raise CommandError("no round to continue; narrate to start one")
        if r.awaiting is not None:
            raise CommandError("respond to the waiting turn first (Enter accepts)")
        r.queue = self._order(r.responders, [])
        r.situation, r.pass_no, r.complete, r.done = REACTING, r.pass_no + 1, False, []
        self._advance()

    def _cmd_stop(self, a: dict) -> None:
        if self.round is None:
            raise CommandError("no round in progress")
        self.round = None
        self._system("Round stopped. Back to you, DM.")

    def _cmd_undo(self, a: dict) -> None:
        try:
            self._system(self.state.undo())
        except NothingToUndo:
            self._system("Nothing to undo.")

    def _save(self, final: bool) -> None:
        if self.session_writer is None:
            self._system("Session output is not configured; nothing written.")
            return
        out = self.session_writer(self, final)
        if out is not None:
            self._system(f"Session saved to {out}")

    def _cmd_save_session(self, a: dict) -> None:
        self._save(final=False)

    def _cmd_end(self, a: dict) -> None:
        self._save(final=True)
        self._system("Session ended.")
        self.ended = True

    def _cmd_help(self, a: dict) -> None:
        self._system(
            "Plain text narrates to the table. Commands:\n"
            + "\n".join(USAGE.values())
            + "\n/secrets hidden|visible, /reveal <id>|all (display)"
        )
