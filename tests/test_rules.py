from solo_dm.rules import ABILITIES, SKILLS, ability_mod, normalise_skill, proficiency_bonus


def test_proficiency_bonus() -> None:
    assert [proficiency_bonus(lv) for lv in (1, 4, 5, 9, 17)] == [2, 2, 3, 4, 6]


def test_ability_mod() -> None:
    assert ability_mod(8) == -1
    assert ability_mod(10) == 0
    assert ability_mod(15) == 2


def test_normalise_skill() -> None:
    assert normalise_skill("Sleight of Hand") == "sleight-of-hand"
    assert normalise_skill("perception") == "perception"
    assert normalise_skill("animal_handling") == "animal-handling"
    assert normalise_skill("lockpicking") is None


def test_skills_complete() -> None:
    assert len(SKILLS) == 18
    assert set(SKILLS.values()) <= set(ABILITIES)
    assert SKILLS["stealth"] == "dex"
    assert SKILLS["insight"] == "wis"
