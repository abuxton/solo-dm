import shutil
from pathlib import Path

import pytest
import yaml
from conftest import ROOT, SENTINEL

from solo_dm.scenario import ScenarioError, check_scenario, load_scenario

EXAMPLE = ROOT / "scenarios" / "example"


def test_load_example() -> None:
    sc = load_scenario(EXAMPLE, "heist-watch")
    assert sc.player.title == "The Granary Watch"
    assert sc.player.system == "dnd5e-2024"
    assert "Reeve Hollis" in sc.player.primer
    assert sc.player.entries["yard"].public.startswith("A muddy")
    assert "mouse" not in sc.player.entries
    assert sc.player.entries["reeve"].kind == "npc"
    assert sc.dm.entries["miller"].dm.startswith("Has been selling")
    assert [s.segment for s in sc.dm.timeline] == [1, 2, 3]
    assert "original" in sc.dm.dm_notes


def test_variant_overrides_goal(tmp_path: Path) -> None:
    d = tmp_path / "s"
    shutil.copytree(EXAMPLE, d)
    v = yaml.safe_load((d / "variants" / "heist-watch.yaml").read_text())
    v["default_goal"] = "Catch the miller red-handed."
    (d / "variants" / "heist-watch.yaml").write_text(yaml.safe_dump(v))
    assert load_scenario(d, "heist-watch").player.default_goal == "Catch the miller red-handed."


def test_character_primer_loaded() -> None:
    sc = load_scenario(EXAMPLE, "heist-watch")
    assert "tithe" in sc.player.character_primers["pip"]
    assert "vex" not in sc.player.character_primers


def test_player_scenario_has_no_dm_strings(sentinel_dir: Path) -> None:
    sc = load_scenario(sentinel_dir, "heist-watch")
    assert SENTINEL not in sc.player.model_dump_json()


def test_dm_scenario_has_sentinels(sentinel_dir: Path) -> None:
    sc = load_scenario(sentinel_dir, "heist-watch")
    dump = sc.dm.model_dump_json()
    assert dump.count(SENTINEL) >= 1 + 3 + 9 + 1


def test_check_reports_all_errors(tmp_path: Path) -> None:
    d = tmp_path / "s"
    shutil.copytree(EXAMPLE, d)
    s = yaml.safe_load((d / "scenario.yaml").read_text())
    del s["default_goal"]
    (d / "scenario.yaml").write_text(yaml.safe_dump(s))
    v = yaml.safe_load((d / "variants" / "heist-watch.yaml").read_text())
    v["timeline"][0]["segment"] = "first"
    (d / "variants" / "heist-watch.yaml").write_text(yaml.safe_dump(v))
    problems = check_scenario(d)
    joined = "\n".join(problems)
    assert len(problems) >= 2
    assert "default_goal" in joined
    assert "segment" in joined
    with pytest.raises(ScenarioError):
        load_scenario(d, "heist-watch")


def test_check_example_ok() -> None:
    assert check_scenario(EXAMPLE) == []


def test_unknown_variant_lists_variants() -> None:
    with pytest.raises(ScenarioError, match="heist-watch"):
        load_scenario(EXAMPLE, "patrons")


def test_hidden_entries_not_on_player_side() -> None:
    sc = load_scenario(EXAMPLE, "heist-watch")
    assert "mouse" not in sc.player.entries  # Wren has no public text
    assert "Wren" not in sc.player.model_dump_json()
    assert "mouse" in sc.dm.entries
    assert all(e.public for e in sc.player.entries.values())
