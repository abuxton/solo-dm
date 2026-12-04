"""Game state the engine owns: HP, slots, features, conditions, combat, undo."""

from __future__ import annotations

import copy
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Literal

from solo_dm.characters import CharacterSheet
from solo_dm.dice import RollResult, roll


class UnknownCharacter(KeyError):
    def __str__(self) -> str:
        return str(self.args[0])


class NoSlot(ValueError):
    """No spell slot of the requested level is left."""


class NothingToUndo(LookupError):
    """The undo stack is empty."""


@dataclass
class CharacterState:
    sheet: CharacterSheet
    hp: int
    temp_hp: int = 0
    slots: dict[int, int] = field(default_factory=dict)
    feature_uses: dict[str, int] = field(default_factory=dict)
    conditions: set[str] = field(default_factory=set)
    concentration: str | None = None
    death_saves: tuple[int, int] = (0, 0)
    inventory: list[str] = field(default_factory=list)
    coin: dict[str, int] = field(default_factory=dict)
    xp: int = 0
    knowledge: list[str] = field(default_factory=list)

    @classmethod
    def from_sheet(cls, sheet: CharacterSheet) -> CharacterState:
        return cls(
            sheet=sheet,
            hp=sheet.hp_max,
            slots=dict(sheet.spellcasting.slots) if sheet.spellcasting else {},
            feature_uses={f.name: f.uses for f in sheet.features if f.uses is not None},
            inventory=list(sheet.equipment),
            coin=dict(sheet.coin),
        )

    @property
    def name(self) -> str:
        return self.sheet.name


@dataclass
class Combat:
    order: list[tuple[str, int, bool]] = field(default_factory=list)
    index: int = -1
    round: int = 1

    def _sort(self) -> None:
        self.order.sort(key=lambda entry: entry[1], reverse=True)


@dataclass
class GameState:
    pcs: dict[str, CharacterState]
    combat: Combat | None = None
    _undo: list[tuple[str, dict[str, CharacterState], Combat | None]] = field(
        default_factory=list, repr=False
    )

    @classmethod
    def from_sheets(cls, sheets: list[CharacterSheet]) -> GameState:
        return cls(pcs={s.name.lower(): CharacterState.from_sheet(s) for s in sheets})

    # -- lookup ---------------------------------------------------------------
    def pc(self, name: str) -> CharacterState:
        key = name.strip().lower()
        if key not in self.pcs:
            raise UnknownCharacter(
                f"unknown character {name!r}; party: {', '.join(sorted(self.pcs))}"
            )
        return self.pcs[key]

    @property
    def names(self) -> list[str]:
        return list(self.pcs)

    # -- undo -----------------------------------------------------------------
    @contextmanager
    def _change(self, desc: str) -> Iterator[None]:
        snapshot = (desc, copy.deepcopy(self.pcs), copy.deepcopy(self.combat))
        yield
        self._undo.append(snapshot)

    def undo(self) -> str:
        if not self._undo:
            raise NothingToUndo("nothing to undo")
        desc, pcs, combat = self._undo.pop()
        self.pcs, self.combat = pcs, combat
        return f"Undid: {desc}"

    # -- HP -------------------------------------------------------------------
    def damage(self, name: str, n: int, kind: str | None = None) -> str:
        pc = self.pc(name)
        desc = f"{pc.name} takes {n}{' ' + kind if kind else ''} damage"
        with self._change(desc):
            absorbed = min(pc.temp_hp, n)
            pc.temp_hp -= absorbed
            pc.hp = max(0, pc.hp - (n - absorbed))
        return f"{desc} (HP {pc.hp}/{pc.sheet.hp_max})"

    def heal(self, name: str, n: int) -> str:
        pc = self.pc(name)
        desc = f"{pc.name} heals {n}"
        with self._change(desc):
            pc.hp = min(pc.sheet.hp_max, pc.hp + n)
            pc.death_saves = (0, 0)
            pc.conditions.discard("stable")
        return f"{desc} (HP {pc.hp}/{pc.sheet.hp_max})"

    # -- resources --------------------------------------------------------------
    def spend_slot(self, name: str, level: int) -> str:
        pc = self.pc(name)
        if pc.slots.get(level, 0) <= 0:
            raise NoSlot(f"{pc.name} has no level {level} spell slots left")
        desc = f"{pc.name} spends a level {level} spell slot"
        with self._change(desc):
            pc.slots[level] -= 1
        return f"{desc} ({pc.slots[level]} left)"

    def refund_slot(self, name: str, level: int) -> str:
        pc = self.pc(name)
        maximum = pc.sheet.spellcasting.slots.get(level, 0) if pc.sheet.spellcasting else 0
        desc = f"{pc.name} regains a level {level} spell slot"
        with self._change(desc):
            pc.slots[level] = min(maximum, pc.slots.get(level, 0) + 1)
        return f"{desc} ({pc.slots[level]} left)"

    def _feature_key(self, pc: CharacterState, feature: str) -> str:
        key = next((k for k in pc.feature_uses if k.lower() == feature.strip().lower()), None)
        if key is None:
            options = ", ".join(pc.feature_uses) or "none"
            raise ValueError(f"{pc.name} has no limited-use feature {feature!r}; have: {options}")
        return key

    def use_feature(self, name: str, feature: str) -> str:
        pc = self.pc(name)
        key = self._feature_key(pc, feature)
        if pc.feature_uses[key] <= 0:
            raise ValueError(f"{pc.name} has no uses of {key} left")
        desc = f"{pc.name} uses {key}"
        with self._change(desc):
            pc.feature_uses[key] -= 1
        return f"{desc} ({pc.feature_uses[key]} left)"

    def rest(self, kind: Literal["short", "long"]) -> str:
        desc = f"{kind} rest"
        with self._change(desc):
            for pc in self.pcs.values():
                for feat in pc.sheet.features:
                    if feat.uses is None:
                        continue
                    if kind == "long" or feat.recharge == "short":
                        pc.feature_uses[feat.name] = feat.uses
                if kind == "long":
                    pc.hp = pc.sheet.hp_max
                    pc.temp_hp = 0
                    pc.death_saves = (0, 0)
                    pc.conditions -= {"stable"}
                    if pc.sheet.spellcasting:
                        pc.slots = dict(pc.sheet.spellcasting.slots)
        return f"The party takes a {kind} rest"

    def set_concentration(self, name: str, spell: str | None) -> str | None:
        """Start (or end, with None) concentration; returns the spell that was dropped."""
        pc = self.pc(name)
        previous = pc.concentration
        with self._change(f"{pc.name} concentrates on {spell}" if spell else "concentration ends"):
            pc.concentration = spell
        return previous

    # -- conditions, items, coin, xp, knowledge -------------------------------
    def add_condition(self, name: str, label: str) -> str:
        pc = self.pc(name)
        desc = f"{pc.name} is {label.lower()}"
        with self._change(desc):
            pc.conditions.add(label.lower())
        return desc

    def remove_condition(self, name: str, label: str) -> str:
        pc = self.pc(name)
        desc = f"{pc.name} is no longer {label.lower()}"
        with self._change(desc):
            pc.conditions.discard(label.lower())
        return desc

    def give(self, name: str, item: str) -> str:
        pc = self.pc(name)
        desc = f"{pc.name} gains {item}"
        with self._change(desc):
            pc.inventory.append(item)
        return desc

    def take(self, name: str, item: str) -> str:
        pc = self.pc(name)
        match = next((i for i in pc.inventory if i.lower() == item.strip().lower()), None)
        if match is None:
            raise ValueError(f"{pc.name} does not have {item!r}")
        desc = f"{pc.name} loses {match}"
        with self._change(desc):
            pc.inventory.remove(match)
        return desc

    def adjust_coin(self, name: str, coin: str, delta: int) -> str:
        pc = self.pc(name)
        new = pc.coin.get(coin, 0) + delta
        if new < 0:
            raise ValueError(f"{pc.name} only has {pc.coin.get(coin, 0)} {coin}")
        desc = f"{pc.name} {'gains' if delta >= 0 else 'spends'} {abs(delta)} {coin}"
        with self._change(desc):
            pc.coin[coin] = new
        return desc

    def add_xp(self, names: list[str], n: int) -> str:
        pcs = [self.pc(nm) for nm in names]
        desc = f"{', '.join(p.name for p in pcs)} gain {n} XP"
        with self._change(desc):
            for p in pcs:
                p.xp += n
        return desc

    def add_knowledge(self, name: str, text: str) -> str:
        pc = self.pc(name)
        desc = f"{pc.name} learns something"
        with self._change(desc):
            pc.knowledge.append(text)
        return desc

    # -- death saves ------------------------------------------------------------
    def death_save(self, name: str) -> RollResult:
        pc = self.pc(name)
        result = roll("1d20")
        with self._change(f"{pc.name} death save"):
            ok, bad = pc.death_saves
            if result.total == 20:
                pc.hp, ok, bad = 1, 0, 0
            elif result.total == 1:
                bad += 2
            elif result.total >= 10:
                ok += 1
            else:
                bad += 1
            ok, bad = min(ok, 3), min(bad, 3)
            pc.death_saves = (ok, bad)
            if bad >= 3:
                pc.conditions.add("dead")
            elif ok >= 3:
                pc.conditions.add("stable")
        return result

    # -- combat -----------------------------------------------------------------
    def start_combat(self, pc_rolls: dict[str, int]) -> None:
        combat = Combat(
            order=[(self.pc(n).sheet.name.lower(), v, True) for n, v in pc_rolls.items()]
        )
        combat._sort()
        self.combat = combat

    def add_initiative(self, name: str, value: int, is_pc: bool = False) -> None:
        if self.combat is None:
            raise ValueError("not in combat; use /combat start first")
        self.combat.order.append((name, value, is_pc))
        self.combat._sort()

    def next_turn(self) -> tuple[str, bool]:
        if self.combat is None or not self.combat.order:
            raise ValueError("not in combat; use /combat start first")
        c = self.combat
        c.index += 1
        if c.index >= len(c.order):
            c.index = 0
            c.round += 1
        name, _, is_pc = c.order[c.index]
        return name, is_pc

    def end_combat(self) -> None:
        self.combat = None
