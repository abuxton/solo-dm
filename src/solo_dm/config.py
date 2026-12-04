"""Settings loaded from solo-dm.toml."""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ValidationError


class ConfigError(Exception):
    """Raised when solo-dm.toml is missing a required key or has an invalid value."""


class ModelSettings(BaseModel):
    host: str = "http://localhost:11434"
    name: str
    temperature: float = 0.8
    num_ctx: int = 16384
    # True/False turns a thinking model's reasoning on/off; None leaves the model's default.
    think: bool | None = None


class TableSettings(BaseModel):
    # "step": each player turn waits for the DM; "flow": whole talk-rounds (headless runs).
    pacing: Literal["step", "flow"] = "step"
    max_exchanges: int = 3
    view_window: int = 40
    combat_chatter: bool = True


class PathSettings(BaseModel):
    local_dir: Path = Path("local")


class Settings(BaseModel):
    model: ModelSettings
    table: TableSettings = TableSettings()
    paths: PathSettings = PathSettings()


def load_settings(path: Path | None = None) -> Settings:
    """Load settings; every key has a default except model.name."""
    path = path or Path("solo-dm.toml")
    data: dict = {}
    if path.exists():
        with path.open("rb") as fh:
            data = tomllib.load(fh)
    if not data.get("model", {}).get("name"):
        raise ConfigError(
            f"model.name is not set in {path} — copy solo-dm.toml.example and choose a model"
        )
    try:
        return Settings.model_validate(data)
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()
        )
        raise ConfigError(f"invalid settings in {path}: {problems}") from exc
