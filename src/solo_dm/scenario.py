"""Scenario format and loader, with a hard split between player-facing and DM-only content.

Player prompts may only ever be built from `LoadedScenario.player`. DM-only text lives in
`LoadedScenario.dm`, a separate object the prompt builder never receives.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ValidationError

EntryKind = Literal["location", "npc", "item"]
ENTRY_FILES: dict[str, EntryKind] = {
    "locations.yaml": "location",
    "npcs.yaml": "npc",
    "items.yaml": "item",
}


class ScenarioError(ValueError):
    """Raised with every problem found while loading a scenario."""


# -- file formats ------------------------------------------------------------


class ScenarioFile(BaseModel):
    title: str
    system: str
    level: int | None = None
    home_base: str
    premise: str
    default_goal: str
    default_action: str
    variants: list[str]


class EntryFile(BaseModel):
    id: str
    name: str
    public: str | None = None
    dm: str = ""


class Segment(BaseModel):
    segment: int
    title: str
    dm: str


class VariantFile(BaseModel):
    id: str
    name: str
    premise: str | None = None
    default_goal: str | None = None
    default_action: str | None = None
    home_base: str | None = None
    start: str = ""
    timeline: list[Segment] = []


# -- loaded views ------------------------------------------------------------


class Entry(BaseModel):
    id: str
    kind: EntryKind
    name: str
    public: str | None


class DMEntry(BaseModel):
    id: str
    kind: EntryKind
    name: str
    dm: str


class PlayerScenario(BaseModel):
    title: str
    system: str
    variant: str
    home_base: str
    premise: str
    default_goal: str
    default_action: str
    primer: str
    character_primers: dict[str, str]
    entries: dict[str, Entry]


class DMScenario(BaseModel):
    start: str
    timeline: list[Segment]
    dm_notes: str
    entries: dict[str, DMEntry]


class LoadedScenario(BaseModel):
    player: PlayerScenario
    dm: DMScenario


# -- loading -----------------------------------------------------------------


def _fmt(path: Path, exc: ValidationError, prefix: str = "") -> list[str]:
    out = []
    for e in exc.errors():
        loc = ".".join(str(p) for p in e["loc"])
        out.append(f"{path.name}: {prefix}{loc}: {e['msg']}")
    return out


def _read_yaml(path: Path, problems: list[str]) -> Any:
    if not path.exists():
        problems.append(f"{path.name}: file not found")
        return None
    try:
        return yaml.safe_load(path.read_text())
    except yaml.YAMLError as exc:
        problems.append(f"{path.name}: invalid YAML: {exc}")
        return None


def _load_scenario_file(directory: Path, problems: list[str]) -> ScenarioFile | None:
    path = directory / "scenario.yaml"
    raw = _read_yaml(path, problems)
    if raw is None:
        return None
    try:
        return ScenarioFile.model_validate(raw)
    except ValidationError as exc:
        problems.extend(_fmt(path, exc))
        return None


def _load_entries(directory: Path, problems: list[str]) -> list[tuple[EntryKind, EntryFile]]:
    out: list[tuple[EntryKind, EntryFile]] = []
    seen: set[str] = set()
    for fname, kind in ENTRY_FILES.items():
        path = directory / fname
        if not path.exists():
            continue
        raw = _read_yaml(path, problems) or []
        if not isinstance(raw, list):
            problems.append(f"{fname}: expected a list of entries")
            continue
        for i, item in enumerate(raw):
            try:
                entry = EntryFile.model_validate(item)
            except ValidationError as exc:
                problems.extend(_fmt(path, exc, prefix=f"[{i}]."))
                continue
            if entry.id in seen:
                problems.append(f"{fname}: duplicate id {entry.id!r}")
            seen.add(entry.id)
            out.append((kind, entry))
    return out


def _load_variant(directory: Path, variant: str, problems: list[str]) -> VariantFile | None:
    path = directory / "variants" / f"{variant}.yaml"
    raw = _read_yaml(path, problems)
    if raw is None:
        return None
    try:
        return VariantFile.model_validate(raw)
    except ValidationError as exc:
        problems.extend(_fmt(path, exc))
        return None


def _collect(directory: Path, variant: str, problems: list[str]) -> LoadedScenario | None:
    sc = _load_scenario_file(directory, problems)
    entries = _load_entries(directory, problems)
    if sc is not None and variant not in sc.variants:
        problems.append(f"unknown variant {variant!r}; variants: {', '.join(sc.variants)}")
        return None
    var = _load_variant(directory, variant, problems)
    primer_path = directory / "variants" / f"{variant}.primer.md"
    if not primer_path.exists():
        problems.append(f"variants/{primer_path.name}: file not found (the player primer)")
    if problems or sc is None or var is None:
        return None
    prefix = f"{variant}.primer."
    character_primers = {
        p.name[len(prefix) : -len(".md")].lower(): p.read_text().strip()
        for p in sorted((directory / "variants").glob(f"{prefix}*.md"))
    }
    notes = directory / "dm_notes.md"
    player = PlayerScenario(
        title=sc.title,
        system=sc.system,
        variant=variant,
        home_base=var.home_base or sc.home_base,
        premise=var.premise or sc.premise,
        default_goal=var.default_goal or sc.default_goal,
        default_action=var.default_action or sc.default_action,
        primer=primer_path.read_text().strip(),
        character_primers=character_primers,
        # Only entries with read-aloud text exist on the player side: a hidden entry's name
        # (e.g. "Mimic") is itself a secret.
        entries={
            e.id: Entry(id=e.id, kind=k, name=e.name, public=e.public)
            for k, e in entries
            if e.public
        },
    )
    dm = DMScenario(
        start=var.start,
        timeline=sorted(var.timeline, key=lambda s: s.segment),
        dm_notes=notes.read_text() if notes.exists() else "",
        entries={e.id: DMEntry(id=e.id, kind=k, name=e.name, dm=e.dm) for k, e in entries},
    )
    return LoadedScenario(player=player, dm=dm)


def load_scenario(directory: Path, variant: str) -> LoadedScenario:
    problems: list[str] = []
    loaded = _collect(Path(directory), variant, problems)
    if loaded is None:
        raise ScenarioError(f"{directory}: " + "; ".join(problems))
    return loaded


def check_scenario(directory: Path) -> list[str]:
    """Every problem across all variants; an empty list means the scenario is playable."""
    directory = Path(directory)
    problems: list[str] = []
    sc = _load_scenario_file(directory, problems)
    if sc is None:
        _load_entries(directory, problems)
        vdir = directory / "variants"
        for path in sorted(vdir.glob("*.yaml")) if vdir.exists() else []:
            _load_variant(directory, path.stem, problems)
        return problems
    for variant in sc.variants:
        found: list[str] = []
        _collect(directory, variant, found)
        problems.extend(p for p in found if p not in problems)
    return problems
