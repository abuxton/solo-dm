"""Archetype personalities and party loading."""

from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import BaseModel, ValidationError

from solo_dm.characters import CharacterSheet, SheetError, load_sheet

ARCHETYPE_IDS = ("guardian", "seeker", "shadow", "heart", "wildcard")


class PartyError(ValueError):
    """Raised when a party or archetype file is invalid."""


class Archetype(BaseModel):
    id: str
    name: str
    personality: str
    decision_style: str
    speech_style: str
    signature_behaviours: list[str]
    when_unsure: str
    party_relations: dict[str, str] = {}


class Party(BaseModel):
    name: str
    members: list[CharacterSheet]
    optional: list[str] = []


def load_archetypes(directory: Path) -> dict[str, Archetype]:
    result: dict[str, Archetype] = {}
    for path in sorted(directory.glob("*.yaml")):
        try:
            arc = Archetype.model_validate(yaml.safe_load(path.read_text()))
        except (yaml.YAMLError, ValidationError) as exc:
            raise PartyError(f"{path}: {exc}") from exc
        result[arc.id] = arc
    return result


def load_party(directory: Path, include_optional: bool = False) -> Party:
    index = directory / "party.yaml"
    if not index.exists():
        raise PartyError(f"{index} not found")
    spec = yaml.safe_load(index.read_text()) or {}
    ids = list(spec.get("members", []))
    optional = list(spec.get("optional", []))
    if include_optional:
        ids += optional
    members: list[CharacterSheet] = []
    for cid in ids:
        try:
            sheet = load_sheet(directory / f"{cid}.yaml")
        except (SheetError, FileNotFoundError) as exc:
            raise PartyError(str(exc)) from exc
        if sheet.archetype not in ARCHETYPE_IDS:
            raise PartyError(
                f"{cid}.yaml: unknown archetype {sheet.archetype!r}; "
                f"valid: {', '.join(ARCHETYPE_IDS)}"
            )
        members.append(sheet)
    return Party(name=spec.get("name", directory.name), members=members, optional=optional)
