from pathlib import Path

import pytest

from solo_dm.config import ConfigError, load_settings


def test_load_settings_defaults(tmp_path: Path) -> None:
    cfg = tmp_path / "solo-dm.toml"
    cfg.write_text('[model]\nname = "x"\n')
    s = load_settings(cfg)
    assert s.model.name == "x"
    assert s.model.host == "http://localhost:11434"
    assert s.table.max_exchanges == 3
    assert s.table.view_window == 40
    assert s.table.combat_chatter is True
    assert s.paths.local_dir == Path("local")


def test_missing_model_name_raises(tmp_path: Path) -> None:
    cfg = tmp_path / "solo-dm.toml"
    cfg.write_text("[table]\nmax_exchanges = 2\n")
    with pytest.raises(ConfigError, match="model.name"):
        load_settings(cfg)


def test_missing_file_raises_naming_model_name(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="model.name"):
        load_settings(tmp_path / "absent.toml")


def test_example_bakeoff_config_is_complete_and_committable() -> None:
    import subprocess

    root = Path(__file__).resolve().parents[1]
    path = root / "scenarios" / "example" / "solo-dm.toml"
    s = load_settings(path)
    assert s.model.name and s.model.name != "CHANGE-ME"
    assert s.model.host == "http://localhost:11434"
    raw = path.read_text()
    keys = ("temperature", "num_ctx", "max_exchanges", "view_window", "combat_chatter", "local_dir")
    for key in keys:
        assert key in raw, f"{key} missing from the example config"
    ignored = subprocess.run(["git", "check-ignore", "-q", str(path)], cwd=root).returncode == 0
    assert not ignored, "the example config must not be gitignored"


def test_think_setting_optional(tmp_path: Path) -> None:
    cfg = tmp_path / "solo-dm.toml"
    cfg.write_text('[model]\nname = "x"\n')
    assert load_settings(cfg).model.think is None
    cfg.write_text('[model]\nname = "x"\nthink = false\n')
    assert load_settings(cfg).model.think is False


def test_example_defaults_match_bakeoff_winner() -> None:
    root = Path(__file__).resolve().parents[1]
    s = load_settings(root / "solo-dm.toml.example")
    assert s.model.name == "qwen3:30b-a3b"
    assert s.model.think is False
