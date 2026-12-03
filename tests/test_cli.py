from pathlib import Path

import pytest
from conftest import ROOT

from solo_dm import cli
from solo_dm.model_client import ModelUnavailable, OllamaClient


def test_cli_check_example_ok(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["check", str(ROOT / "scenarios" / "example")]) == 0
    assert "OK" in capsys.readouterr().out


def test_cli_check_broken(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["check", str(tmp_path)]) == 1
    assert "scenario.yaml" in capsys.readouterr().out


def test_cli_play_preflight_failure_exit_2(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    cfg = tmp_path / "solo-dm.toml"
    cfg.write_text(f'[model]\nname = "nope:1b"\n[paths]\nlocal_dir = "{tmp_path / "local"}"\n')

    def boom(self: OllamaClient) -> None:
        raise ModelUnavailable("Model 'nope:1b' is not pulled — run: ollama pull nope:1b")

    monkeypatch.setattr(OllamaClient, "preflight", boom)
    code = cli.main(
        [
            "play",
            "--scenario",
            str(ROOT / "scenarios" / "example"),
            "--variant",
            "heist-watch",
            "--config",
            str(cfg),
        ]
    )
    out = capsys.readouterr()
    assert code == 2
    assert "ollama pull nope:1b" in out.out + out.err
    assert "Traceback" not in out.out + out.err


def test_cli_play_missing_config_exit_2(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code = cli.main(
        [
            "play",
            "--scenario",
            str(ROOT / "scenarios" / "example"),
            "--variant",
            "heist-watch",
            "--config",
            str(tmp_path / "none.toml"),
        ]
    )
    assert code == 2
    assert "model.name" in capsys.readouterr().out


def test_cli_import_needs_model(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code = cli.main(
        [
            "import",
            str(ROOT / "tests/fixtures/import/source.md"),
            "--name",
            "x",
            "--config",
            str(tmp_path / "none.toml"),
        ]
    )
    assert code == 2
    assert "model.name" in capsys.readouterr().out


def test_cli_import_refuses_unignored(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    cfg = tmp_path / "solo-dm.toml"
    cfg.write_text('[model]\nname = "m"\n')
    monkeypatch.setattr(OllamaClient, "preflight", lambda self: None)
    code = cli.main(
        [
            "import",
            str(ROOT / "tests/fixtures/import/source.md"),
            "--name",
            "x",
            "--config",
            str(cfg),
            "--out",
            str(ROOT / "docs"),
        ]
    )
    assert code == 2
    assert "gitignore" in capsys.readouterr().out
