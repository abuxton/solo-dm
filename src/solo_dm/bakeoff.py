"""Play the same scripted scene with several local models, with identical dice, and compare."""

from __future__ import annotations

import io
import random
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import yaml
from rich.console import Console

from solo_dm.archetypes import load_archetypes, load_party
from solo_dm.config import Settings
from solo_dm.engine.engine import Engine
from solo_dm.events import Channel, EventLog
from solo_dm.model_client import ModelClient, OllamaClient
from solo_dm.scenario import load_scenario
from solo_dm.ui.terminal import render_for_dm

PROJECT_ROOT = Path(__file__).resolve().parents[2]
RETRY_PREFIX = "Your last reply was invalid"


@dataclass
class BakeoffResult:
    model: str
    replies: int
    invalid_first_try: int
    fallbacks: int
    mean_seconds: float
    transcript_path: Path


class _Counting:
    def __init__(self, inner: ModelClient) -> None:
        self.inner = inner
        self.replies = 0
        self.retries = 0
        self.seconds: list[float] = []

    def generate(self, messages: list[dict], schema: dict | None = None) -> str:
        start = time.perf_counter()
        out = self.inner.generate(messages, schema)
        self.seconds.append(time.perf_counter() - start)
        if schema is not None:
            if messages and str(messages[-1].get("content", "")).startswith(RETRY_PREFIX):
                self.retries += 1
            else:
                self.replies += 1
        return out


def _safe(name: str) -> str:
    return name.replace(":", "_").replace("/", "_")


def run_bakeoff(
    models: list[str],
    scene: Path,
    settings: Settings,
    seed: int = 7,
    client_factory: Callable[[str], ModelClient] | None = None,
    scenario_dir: Path = PROJECT_ROOT / "scenarios" / "example",
    variant: str = "heist-watch",
) -> list[BakeoffResult]:
    # Scripted scenes can't answer each player turn, so the bake-off always uses flow pacing.
    settings = settings.model_copy(
        update={"table": settings.table.model_copy(update={"pacing": "flow"})}
    )
    m = settings.model
    factory = client_factory or (
        lambda name: OllamaClient(m.host, name, m.temperature, m.num_ctx, think=m.think)
    )
    lines = yaml.safe_load(Path(scene).read_text())
    out_dir = Path(settings.paths.local_dir) / "bakeoff" / f"{datetime.now():%Y-%m-%d_%H%M%S}"
    out_dir.mkdir(parents=True, exist_ok=True)
    scenario = load_scenario(scenario_dir, variant)
    archetypes = load_archetypes(PROJECT_ROOT / "archetypes")
    results = []
    for model in models:
        random.seed(seed)
        client = _Counting(factory(model))
        log = EventLog()
        engine = Engine(
            settings,
            scenario,
            load_party(PROJECT_ROOT / "party" / "starter"),
            archetypes,
            client,
            log,
        )
        engine.start()
        for line in lines:
            engine.handle(line)
        console = Console(record=True, width=120, color_system=None, file=io.StringIO())
        for e in log.all():
            console.print(render_for_dm(e, False, set()))
        path = out_dir / f"{_safe(model)}.md"
        path.write_text(f"# Bake-off transcript: {model}\n\n```text\n{console.export_text()}```\n")
        fallbacks = sum(
            1 for e in log.all() if e.channel == Channel.SYSTEM and "invalid twice" in e.text
        )
        mean = sum(client.seconds) / len(client.seconds) if client.seconds else 0.0
        results.append(BakeoffResult(model, client.replies, client.retries, fallbacks, mean, path))

    rows = [
        "| Model | Replies | Invalid first try | Fallbacks | Mean s/call | Owner's verdict |",
        "| ----- | ------- | ----------------- | --------- | ----------- | --------------- |",
    ]
    rows += [
        f"| {r.model} | {r.replies} | {r.invalid_first_try} | {r.fallbacks} | "
        f"{r.mean_seconds:.1f} | |"
        for r in results
    ]
    (out_dir / "summary.md").write_text(
        "# Model bake-off\n\n"
        f"Scene: `{scene}` (seed {seed}, identical dice for every model).\n\n"
        + "\n".join(rows)
        + "\n\nJudge each transcript for: staying in character, distinct archetype voices, "
        "never narrating outcomes or inventing facts, and useful use of whispers and notes.\n"
    )
    return results
