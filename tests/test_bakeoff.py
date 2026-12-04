import re
from pathlib import Path

from conftest import ROOT, reply_json

from solo_dm.bakeoff import run_bakeoff
from solo_dm.config import ModelSettings, PathSettings, Settings

SCENE = ROOT / "scenarios" / "example" / "bakeoff.yaml"


class CycleClient:
    """Answers forever: optionally an invalid reply before every valid one."""

    def __init__(self, invalid_first: bool) -> None:
        self.invalid_first = invalid_first
        self._bad_next = invalid_first

    def generate(self, messages: list[dict], schema: dict | None = None) -> str:
        if schema is None:
            return "recap"
        if self._bad_next:
            self._bad_next = False
            return "{broken"
        self._bad_next = self.invalid_first
        return reply_json(say="Aye.", **{"pass": False})


def _settings(tmp_path: Path) -> Settings:
    return Settings(model=ModelSettings(name="x"), paths=PathSettings(local_dir=tmp_path / "local"))


def test_bakeoff_with_scripted_clients(tmp_path: Path) -> None:
    factory = {"good:1b": CycleClient(False), "flaky:2b": CycleClient(True)}
    results = run_bakeoff(
        ["good:1b", "flaky:2b"],
        SCENE,
        _settings(tmp_path),
        client_factory=lambda name: factory[name],
    )
    good, flaky = results
    assert good.model == "good:1b" and good.replies > 0
    assert good.invalid_first_try == 0 and good.fallbacks == 0
    assert flaky.invalid_first_try == flaky.replies
    assert good.transcript_path.exists() and good.transcript_path.name == "good_1b.md"
    summary = (good.transcript_path.parent / "summary.md").read_text()
    assert summary.count("| good:1b |") == 1 and summary.count("| flaky:2b |") == 1
    assert "Owner's verdict" in summary


def _rolls(path: Path) -> list[str]:
    return re.findall(r"🎲 .*", path.read_text())


def test_same_seed_same_dice(tmp_path: Path) -> None:
    a = run_bakeoff(
        ["m"], SCENE, _settings(tmp_path / "a"), client_factory=lambda n: CycleClient(False)
    )
    b = run_bakeoff(
        ["m"], SCENE, _settings(tmp_path / "b"), client_factory=lambda n: CycleClient(False)
    )
    ra, rb = _rolls(a[0].transcript_path), _rolls(b[0].transcript_path)
    assert ra and ra == rb


class CountingCycle(CycleClient):
    def __init__(self) -> None:
        super().__init__(False)
        self.n = 0

    def generate(self, messages: list[dict], schema: dict | None = None) -> str:
        self.n += 1
        return super().generate(messages, schema)


def test_bakeoff_forces_flow_pacing(tmp_path: Path) -> None:
    from solo_dm.config import TableSettings

    flow, step = CountingCycle(), CountingCycle()
    base = _settings(tmp_path / "flow")
    run_bakeoff(
        ["m"],
        SCENE,
        base.model_copy(update={"table": TableSettings(pacing="flow")}),
        client_factory=lambda n: flow,
    )
    step_settings = _settings(tmp_path / "step").model_copy(
        update={"table": TableSettings(pacing="step")}
    )
    run_bakeoff(["m"], SCENE, step_settings, client_factory=lambda n: step)
    assert step.n == flow.n > 0
