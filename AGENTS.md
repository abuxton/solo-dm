# Agent and contributor instructions — solo-dm

## Project purpose

A human Dungeon Master runs a tabletop game in a terminal for a party of AI players on a local Ollama model. The engine owns dice, numbers and visibility; the model only decides and talks.

## Rules

- Run `make lint test` before committing. CI runs markdownlint, ruff and pytest.
- **Never commit anything under `scenarios/local/` or `local/`** (except `scenarios/local/README.md`). Imported modules are often licensed for personal use only. A test enforces this.
- **The model never supplies numbers.** Any HP, slot, roll or total shown to the DM must come from the engine (`dice.py`, `state.py`).
- **Players only see what their character could know.** Player prompts are built from `EventLog.visible_to(player)` and `LoadedScenario.player` only. Never pass `LoadedScenario.dm` or the raw log to a player.
- Tests never touch the network; use `ScriptedClient` from `model_client.py`.
- No secrets or API keys in the repo. No model name hard-coded outside `solo-dm.toml.example`.
- Rules content comes from SRD 5.2.1 only (CC-BY 4.0, credited in the README).
- Dice expressions use Avrae/`d20` syntax (`1d20+5`, `2d20kh1+5`, `2d20kl1+5`).

## Layout

- `src/solo_dm/engine/`: turn loop, DM commands, action resolution
- `src/solo_dm/player/`: reply schema, prompt builder, agent
- `src/solo_dm/ui/terminal.py`: the only front end so far; keep game logic out of it
- `docs/superpowers/`: design spec and implementation plan
