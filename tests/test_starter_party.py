import shutil
from pathlib import Path

import pytest

from solo_dm.archetypes import PartyError, load_party
from solo_dm.dice import roll
from solo_dm.rules import normalise_skill

ROOT = Path(__file__).resolve().parents[1]
STARTER = ROOT / "party" / "starter"


def test_starter_party_loads() -> None:
    party = load_party(STARTER)
    assert [m.id for m in party.members] == ["brannoc", "pip", "vex", "seren"]
    assert party.optional == ["ember"]
    full = load_party(STARTER, include_optional=True)
    assert [m.id for m in full.members][-1] == "ember"
    assert len(full.members) == 5


def test_starter_party_is_level_3_and_valid() -> None:
    for pc in load_party(STARTER, include_optional=True).members:
        assert pc.level == 3, pc.id
        assert pc.hp_max > 0
        assert 10 <= pc.ac <= 20
        assert pc.personal_goal.strip()
        for s in pc.skills_proficient + pc.skills_expertise:
            assert normalise_skill(s), f"{pc.id}: bad skill {s}"
        if pc.char_class in {"Wizard", "Cleric", "Sorcerer"}:
            assert pc.spellcasting is not None, pc.id
        for w in pc.weapons:
            for expr in pc.attack_exprs(w.name):
                roll(expr)
        if pc.spellcasting:
            roll(pc.spell_attack_expr())
            for sp in pc.spellcasting.cantrips + pc.spellcasting.prepared:
                if sp.damage:
                    roll(sp.damage)


def test_unknown_archetype_rejected(tmp_path: Path) -> None:
    party_dir = tmp_path / "p"
    shutil.copytree(STARTER, party_dir)
    sheet = party_dir / "vex.yaml"
    sheet.write_text(sheet.read_text().replace("archetype: shadow", "archetype: bard"))
    with pytest.raises(PartyError, match="bard"):
        load_party(party_dir)
