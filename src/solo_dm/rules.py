"""SRD 5.2.1 constants: abilities, skills and proficiency."""

from __future__ import annotations

ABILITIES = ("str", "dex", "con", "int", "wis", "cha")

SKILLS: dict[str, str] = {
    "acrobatics": "dex",
    "animal-handling": "wis",
    "arcana": "int",
    "athletics": "str",
    "deception": "cha",
    "history": "int",
    "insight": "wis",
    "intimidation": "cha",
    "investigation": "int",
    "medicine": "wis",
    "nature": "int",
    "perception": "wis",
    "performance": "cha",
    "persuasion": "cha",
    "religion": "int",
    "sleight-of-hand": "dex",
    "stealth": "dex",
    "survival": "wis",
}


def ability_mod(score: int) -> int:
    return (score - 10) // 2


def proficiency_bonus(level: int) -> int:
    return 2 + (max(1, level) - 1) // 4


def normalise_skill(name: str) -> str | None:
    key = "-".join(name.strip().lower().replace("_", " ").replace("-", " ").split())
    return key if key in SKILLS else None
