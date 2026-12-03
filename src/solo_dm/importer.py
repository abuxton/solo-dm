"""Draft a scenario from source material (PDF, DOCX, Markdown) with the local model.

Output goes to a gitignored working folder and is a draft for the DM to review: anything
the model is unsure about stays DM-only, so a wrong guess hides information rather than
leaking it to the players.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ValidationError

from solo_dm.model_client import ModelClient
from solo_dm.scenario import ScenarioFile, VariantFile, check_scenario

SUPPORTED = (".pdf", ".docx", ".md", ".txt")


class SourceError(ValueError):
    """A source file cannot be read."""


class ImportRefused(RuntimeError):
    """The import would overwrite a draft or write somewhere git could track."""


class DraftError(RuntimeError):
    """The model could not produce a valid draft for one of the scenario files."""


class KindEntry(BaseModel):
    kind: Literal["location", "npc", "item"]
    id: str
    name: str
    public: str | None = None
    dm: str = ""


class KindEntryList(BaseModel):
    entries: list[KindEntry]


class PrimerFile(BaseModel):
    primer: str


class NotesFile(BaseModel):
    notes: str


SYSTEM = """You convert tabletop roleplaying adventure material into structured data for solo-dm, a program where a human DM runs a game for AI players.
Rules:
- Use only what the source says. Do not invent places, people, items or events. Leave a field empty or use an empty list when the source has nothing for it.
- Every entry has a "public" field and a "dm" field. Put text in "public" only if it is read-aloud description or something every character would obviously know. Everything else — secrets, motives, traps, monsters, solutions, what happens later — goes in "dm", and "public" is null. When unsure, use null.
- Ids are short lowercase words with hyphens, unique within the scenario.
- Reply with JSON only, matching the schema."""

TASKS: list[tuple[str, type[BaseModel], str]] = [
    (
        "scenario",
        ScenarioFile,
        'The scenario overview: title, system (use "dnd5e-2024"), recommended level, home base (where the party starts and returns), premise (what the players know at the start), default goal (what the party is trying to do), default action (something any character can always do when unsure, such as patrol a room or follow a lead).',
    ),
    (
        "entries",
        KindEntryList,
        "Every place, person, creature and notable object in the adventure, each listed exactly once with the one kind that fits best. "
        'kind "location": a place a character can stand in (room, hall, corridor, yard, building, tunnel). '
        'kind "npc": a person or creature, including guards, staff and monsters, and things that act (a mimic, animated armour, a living statue). '
        'kind "item": an object (weapon, treasure, magic item, auction lot, key, letter, document). '
        "Organisations, events and ideas are not entries. "
        "Each with kind, id, name, public text (or null) and dm-only notes.",
    ),
    (
        "variant",
        VariantFile,
        "The way this adventure is played for the variant named below: a dm-only start note (where play begins) and the timeline of segments in order, each with a segment number, title and dm-only events. Leave premise, default_goal, default_action and home_base null unless this variant changes them.",
    ),
    (
        "primer",
        PrimerFile,
        'The player primer: what the player characters know when play begins, written to the players in the second person ("You have been hired..."). Only things the characters would have been told. No secrets.',
    ),
    (
        "notes",
        NotesFile,
        "DM notes: anything else the DM needs that does not fit the other files (tone, errata, rules, advice). Markdown.",
    ),
]


def extract_text(path: Path) -> str:
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix not in SUPPORTED:
        raise SourceError(f"{path.name}: unsupported file type; supported: {', '.join(SUPPORTED)}")
    if suffix == ".pdf":
        import pypdf
        from pypdf.errors import DependencyError, PyPdfError

        try:
            reader = pypdf.PdfReader(str(path))
            return "\n\n".join((page.extract_text() or "").strip() for page in reader.pages)
        except DependencyError as exc:
            raise SourceError(
                f"{path.name} is encrypted (common for store-bought PDFs) and reading it needs "
                f"the 'cryptography' package: {exc}"
            ) from exc
        except (PyPdfError, ValueError, KeyError) as exc:
            raise SourceError(f"{path.name}: cannot read this PDF: {exc}") from exc
    if suffix == ".docx":
        import docx
        from docx.opc.exceptions import PackageNotFoundError

        try:
            doc = docx.Document(str(path))
        except (PackageNotFoundError, ValueError, KeyError) as exc:
            raise SourceError(f"{path.name}: cannot read this DOCX: {exc}") from exc
        parts = [p.text for p in doc.paragraphs if p.text.strip()]
        for table in doc.tables:
            for row in table.rows:
                parts.append(" | ".join(cell.text.strip() for cell in row.cells))
        return "\n\n".join(parts)
    return path.read_text()


def _chunks(text: str, limit: int) -> list[str]:
    if len(text) <= limit:
        return [text]
    out, current = [], ""
    for para in text.split("\n\n"):
        if current and len(current) + len(para) + 2 > limit:
            out.append(current)
            current = ""
        current = f"{current}\n\n{para}" if current else para
    if current:
        out.append(current)
    return out


def _merge_list(existing: list, items: list, dropped: list[str] | None = None) -> None:
    for item in items:
        if isinstance(item, dict) and item.get("id") is not None:
            if any(isinstance(e, dict) and e.get("id") == item["id"] for e in existing):
                if dropped is not None:
                    dropped.append(item["id"])
                continue
        elif isinstance(item, dict) and item.get("segment") is not None:
            if any(isinstance(e, dict) and e.get("segment") == item["segment"] for e in existing):
                continue
        existing.append(item)
    if existing and all(isinstance(e, dict) and "segment" in e for e in existing):
        existing.sort(key=lambda e: e["segment"])


def _merge(results: list[dict[str, Any]], dropped: list[str] | None = None) -> dict[str, Any]:
    merged: dict[str, Any] = {}
    for res in results:
        for key, value in res.items():
            if isinstance(value, list):
                _merge_list(merged.setdefault(key, []), value, dropped)
            elif key == "notes" and value:
                merged[key] = f"{merged[key]}\n\n{value}" if merged.get(key) else value
            elif value not in (None, "") and merged.get(key) in (None, ""):
                merged[key] = value
            else:
                merged.setdefault(key, value)
    return merged


def _drop_cross_file_duplicates(data: dict[str, dict[str, Any]]) -> list[tuple[str, str]]:
    """Keep the first entry for each id across locations, npcs, items (in that order)."""
    seen: set[str] = set()
    dropped: list[tuple[str, str]] = []
    for key in ("locations", "npcs", "items"):
        kept = []
        for e in data[key].get("entries", []):
            if e.get("id") in seen:
                dropped.append((key, e["id"]))
                continue
            seen.add(e.get("id"))
            kept.append(e)
        data[key]["entries"] = kept
    return dropped


def _check_target(out_root: Path, target: Path, force: bool) -> None:
    probe = out_root
    while not probe.exists():
        probe = probe.parent
    top = subprocess.run(
        ["git", "-C", str(probe), "rev-parse", "--show-toplevel"], capture_output=True, text=True
    )
    if top.returncode == 0:
        ignored = subprocess.run(
            ["git", "-C", top.stdout.strip(), "check-ignore", "-q", str(target.resolve())]
        )
        if ignored.returncode != 0:
            raise ImportRefused(
                f"{target} is not gitignored, so imported material could be committed. "
                "Import into scenarios/local/ (or add the folder to .gitignore)."
            )
    if target.exists() and not force:
        raise ImportRefused(f"{target} already exists; pass --force to overwrite the draft")


def _review(
    target: Path,
    data: dict[str, dict[str, Any]],
    sources: list[Path],
    dropped: list[tuple[str, str]],
) -> str:
    lines = [
        f"# Review: {target.name}",
        "",
        "This is a draft made by the local model. Read every file before playing.",
        "",
        "Sources: " + ", ".join(p.name for p in sources),
        "",
        "## Marked public (players can be shown this with /show)",
        "",
        "Confirm each of these is safe for the players to hear:",
        "",
    ]
    public, hidden = [], []
    for key in ("locations", "npcs", "items"):
        for e in data[key].get("entries", []):
            (public if e.get("public") else hidden).append((key, e))
    lines += [f"- `{e['id']}` ({k}): {e['public']}" for k, e in public] or ["- none"]
    lines += [
        "",
        "## DM-only (public is null)",
        "",
        "Promote read-aloud text to `public` where you want it:",
        "",
    ]
    lines += [f"- `{e['id']}` ({k}): {e.get('name', '')}" for k, e in hidden] or ["- none"]
    required = {
        "scenario": ("title", "home_base", "premise", "default_goal", "default_action"),
        "variant": ("start", "timeline"),
        "primer": ("primer",),
    }
    empty = [
        f"{key}.{field}"
        for key, fields in required.items()
        for field in fields
        if not data[key].get(field)
    ]
    lines += [
        "",
        "## Duplicates removed",
        "",
        "The model listed these ids more than once; only the first was kept:",
        "",
    ]
    lines += [
        f"- `{i}` (listed more than once)" if k == "entries" else f"- `{i}` (dropped from {k})"
        for k, i in dropped
    ] or ["- none"]
    lines += ["", "## Left empty by the model", ""]
    lines += [f"- {f}" for f in empty] or ["- nothing"]
    lines += [
        "",
        "## Not read",
        "",
        "- Images (maps, illustrations) were not interpreted. Describe rooms shown only on a map in `locations.yaml`.",
        "",
        "## Validation",
        "",
    ]
    problems = check_scenario(target)
    lines += [f"- {p}" for p in problems] or ["- `solo-dm check` found no problems."]
    lines += ["", f"Re-run `solo-dm check {target}` after editing."]
    return "\n".join(lines) + "\n"


def draft_scenario(
    sources: list[Path],
    name: str,
    variant: str,
    client: ModelClient,
    out_root: Path = Path("scenarios/local"),
    num_ctx: int = 16384,
    force: bool = False,
) -> Path:
    out_root = Path(out_root)
    target = out_root / name
    _check_target(out_root, target, force)
    text = "\n\n".join(f"=== {Path(p).name} ===\n{extract_text(Path(p))}" for p in sources)
    chunks = _chunks(text, num_ctx * 4 // 2)

    data: dict[str, dict[str, Any]] = {}
    repeated: list[str] = []
    for key, model, instruction in TASKS:
        results = []
        for i, chunk in enumerate(chunks, 1):
            part = f" (part {i} of {len(chunks)})" if len(chunks) > 1 else ""
            messages = [
                {"role": "system", "content": SYSTEM},
                {
                    "role": "user",
                    "content": f"Source material{part}:\n\n{chunk}\n\n---\nVariant: {variant}\n"
                    f"Produce: {instruction}",
                },
            ]
            results.append(_generate_valid(client, messages, model, key))
        data[key] = _merge(results, repeated if key == "entries" else None)
    entries = data.pop("entries", {}).get("entries", [])
    for key, kind in (("locations", "location"), ("npcs", "npc"), ("items", "item")):
        data[key] = {
            "entries": [
                {k: v for k, v in e.items() if k != "kind"}
                for e in entries
                if e.get("kind") == kind
            ]
        }
    dropped = [("entries", i) for i in repeated] + _drop_cross_file_duplicates(data)

    tmp = out_root / f".{name}.tmp"
    if tmp.exists():
        shutil.rmtree(tmp)
    try:
        _write_draft(tmp, data, variant)
    except Exception:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    if target.exists():
        shutil.rmtree(target)
    tmp.rename(target)
    (target / "REVIEW.md").write_text(_review(target, data, [Path(p) for p in sources], dropped))
    return target


def _generate_valid(
    client: ModelClient, messages: list[dict], model: type[BaseModel], key: str
) -> dict[str, Any]:
    raw = client.generate(messages, model.model_json_schema())
    try:
        return model.model_validate_json(raw).model_dump()
    except ValidationError as exc:
        retry = [
            *messages,
            {"role": "assistant", "content": raw},
            {
                "role": "user",
                "content": f"Your last reply was invalid: {exc.errors()[0]['msg']}. "
                "Reply again with complete, valid JSON.",
            },
        ]
        raw = client.generate(retry, model.model_json_schema())
        try:
            return model.model_validate_json(raw).model_dump()
        except ValidationError as exc2:
            raise DraftError(
                f"the model's {key} draft was invalid twice ({exc2.errors()[0]['msg']}); "
                "nothing was written. Try again, or a model with a larger context."
            ) from exc2


def _write_draft(target: Path, data: dict[str, dict[str, Any]], variant: str) -> None:
    target.mkdir(parents=True)
    (target / "variants").mkdir()
    scenario = data["scenario"] | {"variants": [variant]}
    (target / "scenario.yaml").write_text(
        yaml.safe_dump(scenario, sort_keys=False, allow_unicode=True)
    )
    for key in ("locations", "npcs", "items"):
        (target / f"{key}.yaml").write_text(
            yaml.safe_dump(data[key].get("entries", []), sort_keys=False, allow_unicode=True)
        )
    var = {k: v for k, v in data["variant"].items() if v is not None} | {"id": variant}
    (target / "variants" / f"{variant}.yaml").write_text(
        yaml.safe_dump(var, sort_keys=False, allow_unicode=True)
    )
    (target / "variants" / f"{variant}.primer.md").write_text(
        data["primer"].get("primer", "") + "\n"
    )
    (target / "dm_notes.md").write_text(data["notes"].get("notes", "") + "\n")
