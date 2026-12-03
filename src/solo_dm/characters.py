"""SRD 5.2.1 character sheets and the roll expressions built from them."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ValidationError

from solo_dm.dice import d20_expr, fmt_mod
from solo_dm.rules import ABILITIES, SKILLS, ability_mod, normalise_skill, proficiency_bonus

Adv = Literal["adv", "dis"] | None


class SheetError(ValueError):
    """Raised when a character sheet file is missing fields or has invalid values."""


class Weapon(BaseModel):
    name: str
    ability: Literal["str", "dex", "finesse"]
    damage: str
    damage_type: str
    proficient: bool = True
    properties: list[str] = []


class Spell(BaseModel):
    name: str
    level: int
    attack: bool = False
    save: str | None = None
    damage: str | None = None
    damage_type: str | None = None
    concentration: bool = False


class Feature(BaseModel):
    name: str
    uses: int | None = None
    recharge: Literal["short", "long"] | None = None
    text: str = ""


class Spellcasting(BaseModel):
    ability: str
    cantrips: list[Spell] = []
    prepared: list[Spell] = []
    slots: dict[int, int] = {}


class CharacterSheet(BaseModel):
    id: str
    name: str
    archetype: str
    species: str
    char_class: str
    subclass: str | None = None
    level: int
    background: str
    abilities: dict[str, int]
    saves_proficient: list[str] = []
    skills_proficient: list[str] = []
    skills_expertise: list[str] = []
    hp_max: int
    ac: int
    speed: int = 30
    weapons: list[Weapon] = []
    spellcasting: Spellcasting | None = None
    features: list[Feature] = []
    equipment: list[str] = []
    coin: dict[str, int] = {}
    look: str = ""
    backstory: str = ""
    personal_goal: str = ""

    @property
    def prof(self) -> int:
        return proficiency_bonus(self.level)

    def mod(self, ability: str) -> int:
        return ability_mod(self.abilities[ability])

    def skill_mod(self, skill: str) -> int:
        key = normalise_skill(skill)
        if key is None:
            raise ValueError(f"unknown skill {skill!r}; valid skills: {', '.join(SKILLS)}")
        proficient = {normalise_skill(s) for s in self.skills_proficient}
        expert = {normalise_skill(s) for s in self.skills_expertise}
        bonus = 2 * self.prof if key in expert else self.prof if key in proficient else 0
        return self.mod(SKILLS[key]) + bonus

    def check_expr(self, skill_or_ability: str, adv: Adv = None) -> str:
        name = skill_or_ability.strip().lower()
        if name in ABILITIES:
            return d20_expr(self.mod(name), adv)
        return d20_expr(self.skill_mod(name), adv)

    def save_expr(self, ability: str, adv: Adv = None) -> str:
        ability = ability.strip().lower()
        if ability not in ABILITIES:
            raise ValueError(f"unknown ability {ability!r}; valid: {', '.join(ABILITIES)}")
        bonus = self.prof if ability in self.saves_proficient else 0
        return d20_expr(self.mod(ability) + bonus, adv)

    def initiative_expr(self) -> str:
        return d20_expr(self.mod("dex"))

    def _weapon_mod(self, weapon: Weapon) -> int:
        if weapon.ability == "finesse":
            return max(self.mod("str"), self.mod("dex"))
        return self.mod(weapon.ability)

    def attack_exprs(self, weapon_name: str, adv: Adv = None) -> tuple[str, str]:
        weapon = self.find_weapon(weapon_name)
        if weapon is None:
            names = ", ".join(w.name for w in self.weapons) or "none"
            raise ValueError(f"{self.name} has no weapon {weapon_name!r}; weapons: {names}")
        mod = self._weapon_mod(weapon)
        to_hit = d20_expr(mod + (self.prof if weapon.proficient else 0), adv)
        return to_hit, f"{weapon.damage}{fmt_mod(mod)}"

    def _cast_mod(self) -> int:
        if self.spellcasting is None:
            raise ValueError(f"{self.name} is not a spellcaster")
        return self.mod(self.spellcasting.ability)

    def spell_attack_expr(self, adv: Adv = None) -> str:
        return d20_expr(self._cast_mod() + self.prof, adv)

    def spell_save_dc(self) -> int:
        return 8 + self._cast_mod() + self.prof

    def find_weapon(self, name: str) -> Weapon | None:
        key = name.strip().lower()
        return next((w for w in self.weapons if w.name.lower() == key), None)

    def find_spell(self, name: str) -> Spell | None:
        if self.spellcasting is None:
            return None
        key = name.strip().lower()
        spells = self.spellcasting.cantrips + self.spellcasting.prepared
        return next((s for s in spells if s.name.lower() == key), None)


def load_sheet(path: Path) -> CharacterSheet:
    try:
        data = yaml.safe_load(path.read_text())
    except yaml.YAMLError as exc:
        raise SheetError(f"{path}: invalid YAML: {exc}") from exc
    try:
        return CharacterSheet.model_validate(data)
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()
        )
        raise SheetError(f"{path}: {problems}") from exc
