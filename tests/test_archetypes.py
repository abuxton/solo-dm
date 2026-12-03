from pathlib import Path

from solo_dm.archetypes import ARCHETYPE_IDS, Archetype, load_archetypes

ROOT = Path(__file__).resolve().parents[1]


def test_five_archetypes_load() -> None:
    arcs = load_archetypes(ROOT / "archetypes")
    assert set(arcs) == {"guardian", "seeker", "shadow", "heart", "wildcard"} == set(ARCHETYPE_IDS)
    assert all(isinstance(a, Archetype) for a in arcs.values())


def test_archetype_fields_non_empty() -> None:
    for a in load_archetypes(ROOT / "archetypes").values():
        for field in ("name", "personality", "decision_style", "speech_style", "when_unsure"):
            assert getattr(a, field).strip(), f"{a.id}.{field} is empty"
        assert a.signature_behaviours, a.id
        assert set(a.party_relations) == set(ARCHETYPE_IDS) - {a.id}, a.id
