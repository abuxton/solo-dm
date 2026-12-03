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
