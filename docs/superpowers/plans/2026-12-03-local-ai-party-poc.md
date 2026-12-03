# solo-dm Local AI Party PoC Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A terminal program in which a human DM runs a D&D 5e (2024 SRD) scenario for a party of AI players driven by a local Ollama model, with engine-rolled dice, per-player visibility channels, maskable secrets, a scenario importer, and complete session logs.

**Architecture:** A small Python engine owns the event log, channels, game state, dice and turn loop. Each AI player is one structured-output Ollama call built only from the events that player may see. Front ends (terminal now, Discord later) only render events and pass DM input; display-only concerns (secret masking) live in the front end.

**Tech Stack:** Python 3.13 via uv (`requires-python >=3.12`), `d20` (Avrae dice), `pydantic` v2, `pyyaml`, `ollama`, `prompt_toolkit` + `rich`, `pypdf`, `python-docx`; `pytest`, `ruff`. CLI uses `argparse`.

**Spec:** `docs/superpowers/specs/2026-12-03-local-ai-party-poc-design.md`

## Global Constraints

- Python: `requires-python = ">=3.12"`; `.python-version` pins `3.13` (the Mac's system 3.15 may be too new for `d20` 1.1.2, last released 2024).
- Runtime dependencies are exactly: `d20`, `pydantic>=2`, `pyyaml`, `ollama`, `prompt_toolkit`, `rich`, `pypdf`, `python-docx`. Dev: `pytest`, `ruff`. Adding any other dependency needs the owner's agreement.
- The only network access is the Ollama host from config (default `http://localhost:11434`). Tests never touch the network: they use `ScriptedClient`.
- No model name is hard-coded outside `solo-dm.toml.example`.
- Nothing from *The Dwarven Auction* or the owner's companion doc is committed. `scenarios/local/` (except its README) and `local/` are gitignored; a test enforces it.
- Game system id is the string `dnd5e-2024`. Rules content comes from SRD 5.2.1 only; README credits it as CC-BY 4.0.
- Dice expressions use Avrae/`d20` syntax: `1d20+5`, `2d20kh1+5` (advantage), `2d20kl1+5` (disadvantage); a zero modifier is written `1d20`, a negative one `1d20-1`.
- The model never supplies a number that the engine shows as a roll, HP, slot or total.
- Markdown must pass the existing markdownlint config; Python must pass `ruff check` and `ruff format --check`.

## Review Focus

1. **Ollama not running or model not pulled.** `solo-dm play` should stop at start-up with one clear line saying which (and the `ollama pull` command), not a traceback. Test in Task 8.
2. **The model misbehaves mid-session** (invalid JSON, whisper to someone not in the party or to itself, a spell it doesn't have, a slot it has spent). Expect one retry with the error, then a pass plus a DM notice; never a crash, never negative slots. Tests in Tasks 9 and 10.
3. **DM typos** (unknown command, unknown PC name, misspelt skill, `sleight of hand` with spaces). Expect a helpful `system` event listing valid options and no state change. Test in Task 13.
4. **Ctrl-C or a crash mid-session.** Everything up to that point should already be on disk: `log.jsonl` is appended per event, and `/end` is not required to keep the record. Test in Task 14.
5. **Long sessions outgrowing the context window.** Older visible events collapse into a per-player recap built only from that player's view. Test in Task 10.

---

## File Structure

```text
pyproject.toml, .python-version, solo-dm.toml.example, Makefile, .gitignore
src/solo_dm/
  __init__.py
  config.py            Settings loaded from solo-dm.toml
  dice.py              d20 wrapper, modifier formatting
  rules.py             SRD constants: abilities, skill→ability map, proficiency by level
  characters.py        CharacterSheet model, loader, roll-expression builders
  archetypes.py        Archetype model, loader
  state.py             CharacterState, GameState, combat tracker, undo
  events.py            Channel, Event, EventLog, visibility rules, jsonl append
  scenario.py          Scenario models (player/DM split), loader, primer
  model_client.py      ModelClient protocol, OllamaClient, ScriptedClient
  player/schema.py     PlayerReply model, JSON schema, validate_reply
  player/prompt.py     Prompt builder, event rendering for a player
  player/agent.py      PlayerAgent: decide (retry/fallback), recap
  engine/actions.py    Option C action resolution
  engine/commands.py   DM command parser
  engine/engine.py     Engine facade, talk-round, combat flow, command dispatch
  session_io.py        Session directory, log.md, status.yaml
  ui/terminal.py       Renderer, masking, REPL
  importer.py          Text extraction, model drafting, REVIEW.md
  bakeoff.py           Scripted-scene model comparison
  cli.py               argparse entry point: play, import, check, bakeoff
archetypes/{guardian,seeker,shadow,heart,wildcard}.yaml
party/starter/{brannoc,pip,vex,seren,ember}.yaml
scenarios/example/...   (original, committed)
scenarios/local/README.md
tests/...               mirrors src modules; tests/fixtures/ holds scripted model replies
```

---

### Task 1: Project scaffold and repo clean-up

**Files:**

- Create: `pyproject.toml`, `.python-version`, `solo-dm.toml.example`, `src/solo_dm/__init__.py`, `src/solo_dm/config.py`, `scenarios/local/README.md`, `tests/test_config.py`, `tests/test_repo_hygiene.py`, `.github/workflows/python.yml`
- Modify: `Makefile`, `.gitignore` (create if absent)
- Delete: `docs/skills/`, `docs/prompts/`, `docs/instructions/system-instructions.md`, `.github/copilot-instructions.md` (archetype text from `docs/instructions/player-instructions.md` moves to YAML in Task 4; delete that file there)

**Interfaces:**

- Produces: `Settings` (pydantic) with `model.host: str`, `model.name: str`, `model.temperature: float = 0.8`, `model.num_ctx: int = 16384`, `table.max_exchanges: int = 3`, `table.view_window: int = 40`, `table.combat_chatter: bool = True`, `paths.local_dir: Path = Path("local")`; `load_settings(path: Path | None) -> Settings` (missing file → defaults, but `model.name` missing → `ConfigError` naming the key).

- [ ] **Step 1: Write failing tests.** `test_load_settings_defaults` (file with only `[model] name="x"` gives `max_exchanges == 3`, `view_window == 40`, host `http://localhost:11434`); `test_missing_model_name_raises` (`ConfigError`, message contains `model.name`); `test_local_folders_not_tracked` (run `git ls-files scenarios/local local`; the only allowed path is `scenarios/local/README.md`).
- [ ] **Step 2:** Run `uv run pytest tests/test_config.py tests/test_repo_hygiene.py -v`. Expected: FAIL (import errors).
- [ ] **Step 3: Scaffold.** `uv init --package`-style layout with the dependencies in Global Constraints, console script `solo-dm = "solo_dm.cli:main"` (stub `main` printing usage), ruff config (line length 100). `.gitignore`: `.venv/`, `local/`, `scenarios/local/*`, `!scenarios/local/README.md`, `__pycache__/`. `solo-dm.toml.example` documents every setting. `scenarios/local/README.md` explains the folder is for imported/private material and never committed. Makefile targets: `install` (`uv sync` + markdownlint), `lint` (markdownlint + `uv run ruff check` + `uv run ruff format --check`), `test` (`uv run pytest`), `play`, `import`, `check`, `bakeoff` (pass-through `ARGS=`). CI workflow `python.yml`: `astral-sh/setup-uv`, `uv sync`, ruff, pytest. Delete the OpenAI/Copilot material listed above.
- [ ] **Step 4:** Run `make lint test`. Expected: all pass.
- [ ] **Step 5: Commit** `chore: scaffold python package, config, CI; remove OpenAI/Copilot docs`.

### Task 2: Dice and SRD constants

**Files:**

- Create: `src/solo_dm/dice.py`, `src/solo_dm/rules.py`, `tests/test_dice.py`, `tests/test_rules.py`

**Interfaces:**

- Produces: `RollResult(expr: str, total: int, text: str)` (frozen dataclass; `text` is d20's rendered result such as `1d20 (14) + 5 = 19`); `roll(expr: str) -> RollResult` (raises `DiceError` on bad syntax); `fmt_mod(n: int) -> str` (`0 → ""`, `3 → "+3"`, `-1 → "-1"`); `d20_expr(mod: int, adv: Literal["adv","dis"] | None = None) -> str`.
- Produces in `rules.py`: `ABILITIES = ("str","dex","con","int","wis","cha")`; `SKILLS: dict[str, str]` mapping the 18 SRD skill ids (hyphenated, for example `sleight-of-hand`, `animal-handling`) to an ability; `ability_mod(score: int) -> int`; `proficiency_bonus(level: int) -> int`; `normalise_skill(name: str) -> str | None` (case-insensitive, accepts spaces or hyphens, returns `None` if unknown).

- [ ] **Step 1: Write failing tests.** `test_fmt_mod` (`0,3,-1` cases above); `test_d20_expr` (`d20_expr(5) == "1d20+5"`, `d20_expr(5,"adv") == "2d20kh1+5"`, `d20_expr(-1,"dis") == "2d20kl1-1"`, `d20_expr(0) == "1d20"`); `test_roll_bounds` (1000 rolls of `1d20+5` all in 6..25); `test_roll_bad_expr_raises` (`DiceError`); `test_proficiency_bonus` (levels 1,4,5,9,17 → 2,2,3,4,6); `test_ability_mod` (8→-1, 10→0, 15→2); `test_normalise_skill` (`"Sleight of Hand" → "sleight-of-hand"`, `"perception" → "perception"`, `"lockpicking" → None`); `test_skills_complete` (`len(SKILLS) == 18`).
- [ ] **Step 2:** Run `uv run pytest tests/test_dice.py tests/test_rules.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** using `d20.roll(expr)`; wrap `d20.RollSyntaxError`/`d20.errors.*` in `DiceError`. Confirm `import d20` works on the pinned Python; if not, pin `.python-version` to 3.12 and note it in the commit.
- [ ] **Step 4:** Run the tests again. Expected: PASS.
- [ ] **Step 5: Commit** `feat: dice wrapper on d20 and SRD constants`.

### Task 3: Character sheets and roll expressions

**Files:**

- Create: `src/solo_dm/characters.py`, `tests/test_characters.py`, `tests/fixtures/characters/test_fighter.yaml`, `tests/fixtures/characters/test_wizard.yaml`

**Interfaces:**

- Consumes: `rules.*`, `dice.d20_expr`, `dice.fmt_mod`.
- Produces: pydantic `Weapon(name, ability: Literal["str","dex","finesse"], damage: str, damage_type: str, proficient: bool = True, properties: list[str] = [])`; `Spell(name, level: int, attack: bool = False, save: str | None = None, damage: str | None = None, damage_type: str | None = None, concentration: bool = False)`; `Feature(name, uses: int | None, recharge: Literal["short","long"] | None, text: str)`; `Spellcasting(ability: str, cantrips: list[Spell], prepared: list[Spell], slots: dict[int, int])`; `CharacterSheet(id, name, archetype: str, species, char_class, subclass: str | None, level, background, abilities: dict[str,int], saves_proficient: list[str], skills_proficient: list[str], skills_expertise: list[str] = [], hp_max: int, ac: int, speed: int, weapons: list[Weapon], spellcasting: Spellcasting | None, features: list[Feature], equipment: list[str], coin: dict[str,int], look: str, backstory: str, personal_goal: str)`.
- Produces methods: `prof -> int`; `mod(ability) -> int`; `skill_mod(skill) -> int`; `check_expr(skill_or_ability: str, adv=None) -> str`; `save_expr(ability, adv=None) -> str`; `initiative_expr() -> str`; `attack_exprs(weapon_name) -> tuple[str, str]` (to-hit, damage); `spell_attack_expr(adv=None) -> str`; `spell_save_dc() -> int`; `find_weapon(name)`, `find_spell(name)` (case-insensitive, `None` if absent); `load_sheet(path: Path) -> CharacterSheet` (YAML; raises `SheetError` naming the file and field on validation failure).

- [ ] **Step 1: Write failing tests** against the fixtures (fixture Fighter: level 3, STR 16 DEX 12, proficient in athletics and perception, longsword `1d8` str; fixture Wizard: INT 16, Fire Bolt cantrip `attack: true, damage: 1d10`, Burning Hands level 1 `save: dex, damage: 3d6`, slots `{1: 4, 2: 2}`): `test_skill_check_proficient` (`fighter.check_expr("athletics") == "1d20+5"`); `test_skill_check_unproficient_adv` (`fighter.check_expr("arcana","adv") == "2d20kh1"`); `test_expertise_doubles_prof`; `test_attack_exprs` (`fighter.attack_exprs("Longsword") == ("1d20+5", "1d8+3")`); `test_finesse_uses_better_mod`; `test_spell_attack_and_dc` (`wizard.spell_attack_expr() == "1d20+5"`, `wizard.spell_save_dc() == 13`); `test_find_spell_case_insensitive`; `test_load_sheet_error_names_field` (missing `hp_max` → `SheetError` containing `hp_max`).
- [ ] **Step 2:** Run `uv run pytest tests/test_characters.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** in `characters.py`.
- [ ] **Step 4:** Run the tests again. Expected: PASS.
- [ ] **Step 5: Commit** `feat: character sheet model and roll expressions`.

### Task 4: Archetypes and starter party

**Files:**

- Create: `src/solo_dm/archetypes.py`, `archetypes/{guardian,seeker,shadow,heart,wildcard}.yaml`, `party/starter/{brannoc,pip,vex,seren,ember}.yaml`, `party/starter/party.yaml`, `tests/test_archetypes.py`, `tests/test_starter_party.py`
- Delete: `docs/instructions/player-instructions.md`

**Interfaces:**

- Consumes: `load_sheet`.
- Produces: `Archetype(id, name, personality, decision_style, speech_style, signature_behaviours: list[str], when_unsure: str, party_relations: dict[str, str])`; `load_archetypes(dir: Path) -> dict[str, Archetype]`; `Party(name, members: list[CharacterSheet], optional: list[str])` and `load_party(dir: Path, include_optional: bool = False) -> Party` (reads `party.yaml`: `members: [brannoc, pip, vex, seren]`, `optional: [ember]`; raises if a member's `archetype` is not a known archetype id).

Starter party (level 3, SRD 5.2.1 content only; exact stats are the implementer's call within SRD rules):

| id | Name | Archetype | Species / class (SRD subclass) / background |
| -- | ---- | --------- | ------------------------------------------- |
| brannoc | Brannoc | guardian | Dwarf Fighter (Champion), Soldier |
| pip | Pip | seeker | Gnome Wizard (Evoker), Sage |
| vex | Vex | shadow | Tiefling Rogue (Thief), Criminal |
| seren | Seren | heart | Human Cleric (Life Domain), Acolyte |
| ember | Ember | wildcard | Halfling Sorcerer (Draconic Sorcery), Criminal or Sage; optional fifth |

Archetype text comes from the current `player-instructions.md` (Guardian, Seeker, Shadow, Heart, Wildcard), with "Typical class" removed and `when_unsure` added (Guardian: hold position and protect; Seeker: examine the most unusual thing in reach; Shadow: scout ahead or watch from cover; Heart: talk to the nearest person; Wildcard: do the most interesting thing available). Each pregen has a one-line `personal_goal` that works without any scenario (for example Vex wants a souvenir from every job).

- [ ] **Step 1: Write failing tests.** `test_five_archetypes_load` (ids are exactly the five); `test_archetype_fields_non_empty`; `test_starter_party_loads` (4 members; 5 with `include_optional=True`); `test_starter_party_is_level_3_and_valid` (every sheet level 3, `hp_max > 0`, `10 <= ac <= 20`, every listed skill normalises, casters have `spellcasting`, every weapon's `attack_exprs` and every damage expression rolls without `DiceError`); `test_unknown_archetype_rejected` (temporary party dir pointing at `archetype: bard` raises).
- [ ] **Step 2:** Run `uv run pytest tests/test_archetypes.py tests/test_starter_party.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** the loaders and write the YAML data files.
- [ ] **Step 4:** Run the tests again. Expected: PASS.
- [ ] **Step 5: Commit** `feat: archetypes and level-3 starter party`.

### Task 5: Game state and undo

**Files:**

- Create: `src/solo_dm/state.py`, `tests/test_state.py`

**Interfaces:**

- Consumes: `CharacterSheet`, `roll`.
- Produces: `CharacterState(sheet: CharacterSheet, hp: int, temp_hp: int = 0, slots: dict[int,int], feature_uses: dict[str,int], conditions: set[str], concentration: str | None, death_saves: tuple[int,int], inventory: list[str], coin: dict[str,int], xp: int, knowledge: list[str])` built by `CharacterState.from_sheet(sheet)`.
- Produces: `GameState(pcs: dict[str, CharacterState])` keyed by lower-case character name, with `pc(name) -> CharacterState` (raises `UnknownCharacter` listing valid names); mutators that each push an undo snapshot and return a short description: `damage(name, n, kind=None)`, `heal(name, n)`, `spend_slot(name, level)` (raises `NoSlot` if none left at that level), `use_feature(name, feature)`, `add_condition` / `remove_condition`, `give` / `take` / `adjust_coin(name, coin, delta)` / `add_xp(names, n)`, `rest(kind: Literal["short","long"])`, `add_knowledge(name, text)`, `death_save(name) -> RollResult` (rolls `1d20`; 10+ success, 9- failure, natural 1 counts as two failures, natural 20 sets HP to 1 and clears the saves; three successes stabilises, three failures adds the `dead` condition); `undo() -> str` (raises `NothingToUndo`).
- Produces: `Combat` on `GameState.combat: Combat | None`, with `order: list[tuple[str, int, bool]]` (name, initiative, is_pc) sorted high to low, `index`, `round`; methods `GameState.start_combat(pc_rolls: dict[str,int])`, `add_initiative(name, value, is_pc=False)`, `next_turn() -> tuple[str, bool]`, `end_combat()`.

- [ ] **Step 1: Write failing tests.** `test_damage_uses_temp_hp_first`; `test_hp_floor_zero_and_heal_cap_max`; `test_spend_slot_and_no_slot_raises` (never negative); `test_long_rest_restores_hp_slots_features`; `test_short_rest_restores_short_features_only`; `test_undo_reverts_last_change` (damage then undo restores HP; spend_slot then undo refunds); `test_undo_empty_raises`; `test_unknown_character_lists_names`; `test_combat_order_and_rounds` (sorted order; `next_turn` wraps and increments `round`); `test_death_save_rules` (monkeypatched rolls for 1, 9, 10 and 20 give the SRD outcomes above).
- [ ] **Step 2:** Run `uv run pytest tests/test_state.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement.** Undo snapshots are `copy.deepcopy` of `pcs` and `combat`, pushed by a private `_change(desc)` context manager.
- [ ] **Step 4:** Run the tests again. Expected: PASS.
- [ ] **Step 5: Commit** `feat: game state with undo and combat tracker`.

### Task 6: Event log, channels and visibility

**Files:**

- Create: `src/solo_dm/events.py`, `tests/test_events.py`

**Interfaces:**

- Produces: `Channel(StrEnum)` = `TABLE, DM_WHISPER, TO_DM, WHISPER, THOUGHT, ROLL, ACTION, SYSTEM`; `Event(id: int, ts: datetime, channel: Channel, author: str, recipients: frozenset[str] | None, text: str, data: dict = {})`, where `recipients=None` means every player, an empty frozenset means DM only, and names are lower-case; `EventLog(jsonl_path: Path | None)` with `append(channel, author, text, recipients=None, data=None) -> Event` (assigns sequential ids from 1 and, if a path is set, appends the event as one JSON line and flushes immediately), `all() -> list[Event]`, `get(id) -> Event`, `visible_to(player: str) -> list[Event]`; free functions `visible_to_player(event, player) -> bool` and `masked_for_dm(event, secrets_hidden: bool, revealed: set[int]) -> bool` (true only for `WHISPER` and `THOUGHT` when hidden and not revealed).
- Recipient rules used by later tasks: TABLE and ACTION → `None`; DM_WHISPER → named PCs; TO_DM → `{author}`; WHISPER → `{author} | to`; THOUGHT → `{author}`; ROLL → `None`, or the same recipients as the private exchange it answers; SYSTEM → `frozenset()`.

- [ ] **Step 1: Write failing tests.** `test_ids_sequential`; `test_table_visible_to_all`; `test_whisper_visible_only_to_parties` (Vex→Pip visible to vex and pip, not brannoc); `test_thought_only_author`; `test_system_visible_to_no_player`; `test_dm_whisper_only_named`; `test_masked_for_dm_rules` (whisper and thought masked when hidden; table, to_dm and dm_whisper never; revealed ids unmasked; visible mode never masks); `test_jsonl_appended_per_event` (after two appends and no close, the file has two parseable lines).
- [ ] **Step 2:** Run `uv run pytest tests/test_events.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4:** Run the tests again. Expected: PASS.
- [ ] **Step 5: Commit** `feat: event log with channel visibility and jsonl persistence`.

### Task 7: Scenario format, loader and example scenario

**Files:**

- Create: `src/solo_dm/scenario.py`, `scenarios/example/` (`scenario.yaml`, `locations.yaml`, `npcs.yaml`, `items.yaml`, `dm_notes.md`, `variants/heist-watch.yaml`, `variants/heist-watch.primer.md`, `variants/heist-watch.primer.pip.md`, `bakeoff.yaml`), `tests/test_scenario.py`, `tests/fixtures/scenario_sentinel/` (copy of the example with every DM-only field containing `DMONLY-SENTINEL`)

**Interfaces:**

- Produces YAML formats. `scenario.yaml`: `title, system, level, home_base, premise, default_goal, default_action, variants: [ids]`. `locations.yaml`, `npcs.yaml`, `items.yaml`: lists of `{id, name, public: str | null, dm: str}` (`public` null means nothing is read-aloud). `variants/<id>.yaml`: `{id, name, premise?, default_goal?, default_action?, home_base?, start: str (DM-only), timeline: [{segment: int, title: str, dm: str}]}` (optional fields override `scenario.yaml`). `variants/<id>.primer.md` and optional `variants/<id>.primer.<character-id>.md`.
- Produces models: `Entry(id, name, public: str | None)`, `DMEntry(id, name, dm: str)`; `PlayerScenario(title, system, home_base, premise, default_goal, default_action, primer: str, character_primers: dict[str,str], entries: dict[str, Entry])`; `DMScenario(start, timeline, dm_notes, entries: dict[str, DMEntry])`; `LoadedScenario(player: PlayerScenario, dm: DMScenario)`; `load_scenario(dir: Path, variant: str) -> LoadedScenario` (raises `ScenarioError` listing every problem found, with file and field); `check_scenario(dir: Path) -> list[str]` (problems across all variants; empty list means OK).
- The example scenario is original: a short night watch at a village granary, the party on guard, three timeline segments. The `bakeoff.yaml` file is a list of 6–10 scripted DM inputs (narration, one `/to`, one `/check`, one combat start) used by Task 17.

- [ ] **Step 1: Write failing tests.** `test_load_example`; `test_variant_overrides_goal`; `test_character_primer_loaded` (`character_primers["pip"]` is present); `test_player_scenario_has_no_dm_strings` (serialise `loaded.player` with `model_dump_json()`; `DMONLY-SENTINEL` must not appear); `test_dm_scenario_has_sentinels` (guards the fixture itself); `test_check_reports_all_errors` (a broken copy missing `default_goal` and with a timeline `segment` that isn't an integer returns at least 2 messages naming both); `test_unknown_variant_lists_variants`.
- [ ] **Step 2:** Run `uv run pytest tests/test_scenario.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** `scenario.py` and write the example scenario files.
- [ ] **Step 4:** Run the tests again. Expected: PASS.
- [ ] **Step 5: Commit** `feat: scenario format with player/DM split and example scenario`.

### Task 8: Model client

**Files:**

- Create: `src/solo_dm/model_client.py`, `tests/test_model_client.py`

**Interfaces:**

- Produces: `class ModelClient(Protocol): def generate(self, messages: list[dict], schema: dict | None = None) -> str` (returns raw text; JSON text when `schema` is given); `OllamaClient(host, model, temperature, num_ctx)` calling `ollama.Client(host=host).chat(model=..., messages=..., format=schema, options={"temperature":..., "num_ctx":...})`; `OllamaClient.preflight() -> None`, which raises `ModelUnavailable` with message `Cannot reach Ollama at <host> — is it running? (ollama serve)` or `Model '<name>' is not pulled — run: ollama pull <name>`; `ScriptedClient(replies: list[str])` with `.calls: list[tuple[list[dict], dict | None]]`, raising `AssertionError("ScriptedClient exhausted")` when it runs out of replies.

- [ ] **Step 1: Write failing tests.** `test_scripted_client_returns_in_order_and_records`; `test_scripted_client_exhausted`; `test_preflight_unreachable` (monkeypatch `ollama.Client.list` to raise `ConnectionError`; message contains `ollama serve`); `test_preflight_missing_model` (monkeypatch `list` to return other models; message contains `ollama pull <name>`).
- [ ] **Step 2:** Run `uv run pytest tests/test_model_client.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4:** Run the tests again. Expected: PASS.
- [ ] **Step 5: Commit** `feat: model client protocol, Ollama client, scripted fake`.

### Task 9: Player reply schema, validation and prompt builder

**Files:**

- Create: `src/solo_dm/player/__init__.py`, `src/solo_dm/player/schema.py`, `src/solo_dm/player/prompt.py`, `tests/player/test_schema.py`, `tests/player/test_prompt.py`

**Interfaces:**

- Consumes: `CharacterState`, `Archetype`, `PlayerScenario`, `Event`, `Channel`.
- Produces in `schema.py`: `Whisper(to: list[str], text: str)`; `Action(kind: Literal["none","attack","check","save","cast","move","help","use","other"], name: str | None, target: str | None, detail: str = "", slot_level: int | None)`; `PlayerReply(thought: str, say: str | None, whispers: list[Whisper] = [], to_dm: str | None, action: Action, pass_: bool = Field(alias="pass"))` with `PLAYER_REPLY_SCHEMA: dict` (from `PlayerReply.model_json_schema(by_alias=True)`); `parse_reply(text: str) -> PlayerReply` (raises `ReplyError`); `validate_reply(reply, me: CharacterState, party: list[str]) -> list[str]`, returning error strings for: whisper recipient not in party or equal to self; `attack` whose `name` is not a weapon or attack cantrip; `cast` whose spell is not known or prepared; `cast` with `slot_level` below the spell's level, or no slot left at that level (cantrips need no slot); `check` whose `name` is not a skill or ability.
- Produces in `prompt.py`: `PLAYER_RULES: str` (the five rules from the spec's "Agent prompt construction" step 1, verbatim in spirit, including "declare intent; never narrate outcomes or other characters' actions" and "never invent dice rolls or numbers"); `render_event(event: Event, me: str) -> str` (for example `[table] Brannoc: "..."`, `[whisper from Vex] ...`, `[whisper to Pip] ...`, `[DM to you] ...`, `[your note to the DM] ...`, `[your thought] ...`, `[roll] Vex Stealth: 1d20+5 = 17`, `[action] Pip: cast Fire Bolt at gnome`); `sheet_summary(state: CharacterState) -> str` (current HP/max, AC, slots remaining, conditions, weapons with to-hit, spells, features with uses left, inventory, coin); `build_player_messages(me: CharacterState, archetype: Archetype, scenario: PlayerScenario, view: list[Event], recap: str | None, situation: str) -> list[dict]` (system message holds the rules, archetype, sheet summary, personal goal, `knowledge`, premise, goal, default action and home base; user message holds the optional recap, the rendered view and the situation).

- [ ] **Step 1: Write failing tests.** `test_parse_reply_with_pass_alias`; `test_parse_reply_malformed_raises`; `test_validate_whisper_to_self_or_stranger`; `test_validate_unknown_weapon`; `test_validate_cast_no_slot` (wizard with level-1 slots at 0 casting Burning Hands → error mentioning slots); `test_validate_cantrip_needs_no_slot`; `test_validate_check_skill_names`; `test_render_event_whisper_directions`; `test_prompt_contains_rules_sheet_and_knowledge` (HP reads `HP 21/21` from state, not sheet; knowledge text present); `test_prompt_excludes_other_players_secrets` (log with a Vex→Seren whisper; Pip's messages built from `log.visible_to("pip")` do not contain it); `test_prompt_excludes_dm_only_scenario` (loading `tests/fixtures/scenario_sentinel`, no message contains `DMONLY-SENTINEL`).
- [ ] **Step 2:** Run `uv run pytest tests/player -v`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4:** Run the tests again. Expected: PASS.
- [ ] **Step 5: Commit** `feat: player reply schema, validation and prompt builder`.

### Task 10: Player agent

**Files:**

- Create: `src/solo_dm/player/agent.py`, `tests/player/test_agent.py`, `tests/fixtures/replies/*.json`

**Interfaces:**

- Consumes: `ModelClient`, `build_player_messages`, `parse_reply`, `validate_reply`, `PLAYER_REPLY_SCHEMA`, `EventLog`.
- Produces: `PlayerAgent(name: str, archetype: Archetype, client: ModelClient, view_window: int)`; `decide(state: GameState, scenario: PlayerScenario, log: EventLog, party: list[str], situation: str) -> tuple[PlayerReply, list[str]]` (returns the reply and any warnings for the DM); `pass_reply() -> PlayerReply`.
- Behaviour: build the prompt from `log.visible_to(name)`. If there are more than `view_window` visible events, the older ones are summarised into a recap with one schema-less `client.generate` call over only those events, cached by the id of the last event covered and extended incrementally. On a parse or validation failure, retry once with an extra user message: `Your last reply was invalid: <errors>. Reply again as valid JSON.` A second failure returns `pass_reply()` and a warning `"<Name>'s reply was invalid twice (<errors>); they pass."`.

- [ ] **Step 1: Write failing tests** (with `ScriptedClient`): `test_decide_valid_first_time` (one call; schema passed); `test_decide_retries_once_with_error_text` (second call's last message contains the validation error); `test_decide_two_failures_pass_with_warning`; `test_recap_only_from_own_view` (60 events, 10 of them a Vex→Seren whisper; Pip's recap call content excludes them; recap requested once, then reused on the next decide); `test_view_window_limits_verbatim_events` (only the last 40 visible events are rendered verbatim).
- [ ] **Step 2:** Run `uv run pytest tests/player/test_agent.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4:** Run the tests again. Expected: PASS.
- [ ] **Step 5: Commit** `feat: player agent with retry, fallback and private recap`.

### Task 11: Action resolution (option C)

**Files:**

- Create: `src/solo_dm/engine/__init__.py`, `src/solo_dm/engine/actions.py`, `tests/engine/test_actions.py`

**Interfaces:**

- Consumes: `PlayerReply`, `GameState`, `EventLog`, `roll`, sheet expression builders.
- Produces: `PendingRequest(id: int, pc: str, kind: str, name: str | None, detail: str, private: bool)`; `reply_to_events(reply, author: str, log: EventLog, state: GameState) -> list[PendingRequest]`. In order it appends: THOUGHT (if `thought`), TABLE (`say`), one WHISPER per whisper, TO_DM (`to_dm`), then the action:
  - `attack`: ACTION event, then a ROLL event with to-hit and damage (`data={"to_hit": RollResult, "damage": RollResult, "target": ...}`). A d20 natural 20 is flagged `crit: true` and the damage dice are rolled twice per SRD.
  - `cast`: spend the slot via `state.spend_slot` (undoable; none for cantrips), set `concentration` to the spell name if the spell needs it (replacing any earlier one, with a SYSTEM note to the DM), an ACTION event, then a ROLL event: a spell attack roll if `attack`, a damage roll if `damage`, and the save DC in `data` if `save`.
  - `check`, `save`, `use`, `help`, `other`: an ACTION event plus a `PendingRequest` (and a SYSTEM event to the DM: `Request #<id> from <Name>: <kind> <name> — <detail>. Answer with /check, narrate, or ignore.`). No roll.
  - `move`: ACTION event only.
  - `none` or `pass`: no action event.
  - When the reply's `to_dm` is set and the action is a request, the request is `private=True` and its ACTION event goes to `frozenset({author})` instead of the table.

- [ ] **Step 1: Write failing tests.** `test_say_whisper_thought_channels` (recipients per Task 6 rules); `test_attack_rolls_immediately` (ROLL event with `to_hit.expr == "1d20+5"` for the fixture fighter); `test_crit_doubles_damage_dice` (monkeypatch `roll` so the to-hit d20 shows 20; the damage expression rolls `2d8+3`); `test_cast_spends_slot_and_rolls`; `test_cantrip_no_slot`; `test_check_is_request_not_roll` (no ROLL event; one `PendingRequest`; a SYSTEM event mentions `/check`); `test_private_request_not_on_table`; `test_pass_emits_nothing`.
- [ ] **Step 2:** Run `uv run pytest tests/engine/test_actions.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4:** Run the tests again. Expected: PASS.
- [ ] **Step 5: Commit** `feat: option-C action resolution`.

### Task 12: DM command parser

**Files:**

- Create: `src/solo_dm/engine/commands.py`, `tests/engine/test_commands.py`

**Interfaces:**

- Produces: `Command(name: str, args: dict)`; `parse_dm_input(text: str, pc_names: list[str], entry_ids: list[str]) -> Command`. Plain text becomes `Command("narrate", {"text", "addressed": [pc names mentioned in the text]})`. Invalid input raises `CommandError` whose message is a one-line usage hint plus valid options.
- Grammar (case-insensitive; PC lists are comma-separated; a skill may be written `sleight of hand` or `sleight-of-hand`):
  `/to <pcs> <text>`; `/check <skill|ability> [pcs] [dc N] [adv|dis] [private] [req N]`; `/save <ability> [pcs] [dc N] [adv|dis]`; `/roll <expr> [public]`; `/damage <pc> <n> [type]`; `/heal <pc> <n>`; `/condition <pc> add|remove <label>`; `/give <pc> <item...>`; `/take <pc> <item...>`; `/coin <pc> <±n><cp|sp|ep|gp|pp>`; `/xp <pcs> <n>`; `/combat start|end`; `/init <name> <n>`; `/next`; `/react <pc> <trigger...>`; `/rest short|long`; `/deathsave <pc>`; `/status [pc]`; `/segment <n>`; `/show <entry id>`; `/scene`; `/npc <id>`; `/item <id>`; `/undo`; `/save-session`; `/end`; `/help`.
- `/secrets` and `/reveal` are **not** engine commands (the front end handles them, Task 15); the parser rejects them with the hint `display command — handled by the terminal`.

- [ ] **Step 1: Write failing tests.** `test_plain_text_narrate_and_addressed` (`"Pip, what do you see?"` → addressed `["pip"]`); `test_check_full_grammar` (`/check sleight of hand vex dc 15 adv` → skill `sleight-of-hand`, pcs `["vex"]`, dc 15, adv); `test_check_defaults_all_pcs`; `test_check_answers_request` (`req 7`); `test_unknown_command_hint` (`/chekc` → `CommandError` mentioning `/check`); `test_unknown_pc_lists_names`; `test_unknown_skill_lists_skills`; `test_show_requires_known_entry`; `test_coin_parse` (`/coin vex -5gp`).
- [ ] **Step 2:** Run `uv run pytest tests/engine/test_commands.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement.** Use `difflib.get_close_matches` for the "did you mean" hints.
- [ ] **Step 4:** Run the tests again. Expected: PASS.
- [ ] **Step 5: Commit** `feat: DM command parser`.

### Task 13: Engine — talk-rounds, combat and command dispatch

**Files:**

- Create: `src/solo_dm/engine/engine.py`, `tests/engine/test_engine.py`

**Interfaces:**

- Consumes: everything above.
- Produces: `Engine(settings: Settings, scenario: LoadedScenario, party: Party, archetypes: dict[str, Archetype], client: ModelClient, log: EventLog, on_event: Callable[[Event], None] = lambda e: None, on_thinking: Callable[[str], None] = lambda name: None)`; `Engine.start() -> None` (adds the primer and any character primer to each PC's `knowledge`; posts a SYSTEM event holding the DM start notes, segment 1 of the timeline, and the party roster); `Engine.handle(text: str) -> None` (parse, then dispatch; `CommandError` becomes a SYSTEM event with the hint and changes no state); `Engine.ended: bool`; `Engine.pending: dict[int, PendingRequest]`.
- `on_event` is called by wrapping `log.append`, so the front end sees events as they happen. `on_thinking(name)` is called before each model call.
- Talk-round (after `narrate` or `/to`): responders are all PCs (for `narrate`) or only the named PCs (for `/to`). Order rotates the starting PC each round, and any addressed PCs go first. For pass 1 through `max_exchanges`: each responder calls `decide` with situation `"The DM just said: <text>"` on pass 1, or `"Your party is reacting. Respond if you want to, or pass."` after that, then runs `reply_to_events`. Validation warnings become SYSTEM events. The round stops early when a full pass has no `say` and no whisper. Afterwards a SYSTEM event reads `Back to you, DM.`
- Combat: `/combat start` rolls `initiative_expr()` per PC (ROLL events, public), then posts SYSTEM `Enter NPC initiatives with /init <name> <n>, then /next.` `/next` advances the turn. On a PC's turn, that PC alone gets `decide` with a combat situation (round, whose turn, their status) and one exchange. On an NPC's turn, SYSTEM `<NPC>'s turn — narrate it, apply effects, then /next.` When `combat_chatter` is on, at the end of each round every PC may give one `say` only (other fields ignored). `/combat end` clears combat. Narration during combat does **not** start a talk-round.
- `/check` and `/save` roll per PC with `check_expr` or `save_expr` (ROLL events). They are public unless `private` is set or they answer a private request (`req N`), in which case recipients are that PC. Each result is shown to the DM against the DC in a SYSTEM event (`Vex: 17 vs DC 15 — success`). `req N` removes the pending request.
- `/react <pc> <trigger>`: that PC gets one `decide` with situation `"Reaction opportunity: <trigger>. Use your reaction or pass."`.
- `/show <id>`: posts the entry's `public` text to TABLE, or SYSTEM `nothing read-aloud for <id>` if `public` is null. `/scene`, `/npc` and `/item` post DM-only text as SYSTEM events. `/segment n` posts a SYSTEM event with that segment's DM notes.
- State commands call the `GameState` mutators and post a SYSTEM event with the returned description (HP changes are also posted to TABLE as `Brannoc takes 5 damage.`). `/undo` posts the undone description.
- `/end` and `/save-session` call `session_io` (Task 14). `/end` sets `ended`.

- [ ] **Step 1: Write failing tests** (with `ScriptedClient` and the example scenario plus starter party): `test_start_appends_primer_to_knowledge`; `test_narrate_runs_talk_round_all_pcs` (4 decide calls on pass 1); `test_talk_round_stops_when_all_pass`; `test_talk_round_capped_at_max_exchanges`; `test_to_only_named_pcs_respond`; `test_addressed_pc_goes_first`; `test_bad_command_changes_nothing` (`/damage nobody 5` → SYSTEM hint; state unchanged; no model call); `test_check_answers_private_request`; `test_combat_flow` (start → PC initiatives rolled → `/init gnome 12` → `/next` reaches the right actor; the PC turn gets exactly 1 decide call; NPC turn makes 0 calls); `test_narrate_in_combat_no_talk_round`; `test_show_posts_public_text_only`; `test_undo_after_cast_refunds_slot`; `test_deathsave_posts_public_roll`.
- [ ] **Step 2:** Run `uv run pytest tests/engine/test_engine.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4:** Run the full suite with `uv run pytest`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: engine turn loop, combat flow and command dispatch`.

### Task 14: Session output

**Files:**

- Create: `src/solo_dm/session_io.py`, `tests/test_session_io.py`

**Interfaces:**

- Produces: `new_session_dir(local_dir: Path, scenario_title: str) -> Path` (`local/sessions/<YYYY-MM-DD_HHMM>-<slug>/`, created at session start so that `log.jsonl` is written incrementally from the first event); `write_log_md(log: EventLog, path: Path) -> None` (every event in full with `#id`, time, channel label, author and recipients; masked channels shown in full); `write_status(state: GameState, scenario: PlayerScenario, path: Path, outcome_note: str = "") -> None` (`local/campaign/status.yaml`: per PC HP, slots, features, conditions, coin, inventory, XP, knowledge; plus the scenario title and date); `Engine` calls `write_log_md` and `write_status` on `/save-session` and `/end`.

- [ ] **Step 1: Write failing tests.** `test_log_md_includes_whispers_and_thoughts_in_full`; `test_status_contains_knowledge_and_hp`; `test_jsonl_survives_without_end` (run an engine with a few events, never call `/end`, and read back the full `log.jsonl`); `test_session_dir_created_at_start`.
- [ ] **Step 2:** Run `uv run pytest tests/test_session_io.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4:** Run the tests again. Expected: PASS.
- [ ] **Step 5: Commit** `feat: session log and campaign status output`.

### Task 15: Terminal front end and `solo-dm play`

**Files:**

- Create: `src/solo_dm/ui/__init__.py`, `src/solo_dm/ui/terminal.py`, `src/solo_dm/cli.py`, `tests/ui/test_terminal.py`, `tests/test_cli.py`

**Interfaces:**

- Consumes: `Engine`, `masked_for_dm`, `load_settings`, `load_scenario`, `load_party`, `load_archetypes`, `OllamaClient.preflight`.
- Produces: `render_for_dm(event: Event, secrets_hidden: bool, revealed: set[int]) -> rich.text.Text`. Masked events render as `🔒 #14  Vex whispered to Pip` or `🔒 #15  Pip had a private thought`. Unmasked events show `#id`, a channel label and the speaker, coloured per channel and per PC (colours are the implementer's call). ROLL events show the d20 text. SYSTEM events are dimmed.
- Produces: `TerminalUI(engine, console, secrets_hidden: bool)` with `handle_display_command(text) -> bool`: `/secrets hidden|visible` sets the mode, posts nothing to the engine and prints confirmation; `/reveal <id>` reprints that event unmasked; `/reveal all` reprints every masked event so far. `run()` is a prompt_toolkit loop with history, Ctrl-C asks "End session? (y/n)", Ctrl-D ends, and a spinner `"<Name> is thinking…"` comes from `on_thinking`.
- `cli.py`: `solo-dm play --scenario PATH --variant ID [--party party/starter] [--with-optional] [--secrets hidden|visible] [--config solo-dm.toml]`, which runs preflight (printing the `ModelUnavailable` message and exiting with code 2), then load, `engine.start()`, `ui.run()`. Subcommands `import`, `check` and `bakeoff` are wired in Tasks 16–17. `solo-dm check DIR` prints `check_scenario` results (exit code 1 if there are problems).

- [ ] **Step 1: Write failing tests.** `test_masked_render_hides_content` (rendered plain text contains `🔒 #14` and `Vex whispered to Pip`, not the whisper text); `test_visible_mode_shows_content`; `test_reveal_one_and_all` (TerminalUI on a recording console); `test_secrets_toggle_mid_session`; `test_display_commands_not_sent_to_engine`; `test_cli_play_preflight_failure_exit_2` (monkeypatch preflight to raise; the message is printed with no traceback); `test_cli_check_example_ok` (exit code 0).
- [ ] **Step 2:** Run `uv run pytest tests/ui tests/test_cli.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4:** Run the tests again. Expected: PASS. Then run a manual smoke test: `uv run solo-dm play --scenario scenarios/example --variant heist-watch` with Ollama running and a model pulled. Narrate one line, `/check perception`, `/secrets visible`, `/end`, and confirm `local/sessions/...` holds `log.md`, `log.jsonl` and the status file.
- [ ] **Step 5: Commit** `feat: terminal front end with secret masking and play command`.

### Task 16: Scenario importer

**Files:**

- Create: `src/solo_dm/importer.py`, `tests/test_importer.py`, `tests/fixtures/import/source.md`, `tests/fixtures/import/source.docx`, `tests/fixtures/import/source.pdf` (tiny original texts), `tests/fixtures/import/replies/*.json`
- Modify: `src/solo_dm/cli.py` (the `import` subcommand)

**Interfaces:**

- Consumes: `ModelClient`, scenario models, `check_scenario`.
- Produces: `extract_text(path: Path) -> str` (`.pdf` via `pypdf.PdfReader` page text, `.docx` via `docx.Document` paragraphs and tables, `.md`/`.txt` read directly; any other extension raises `SourceError` naming the supported types); `draft_scenario(sources: list[Path], name: str, variant: str, client: ModelClient, out_root: Path = Path("scenarios/local"), num_ctx: int = 16384) -> Path`.
- Behaviour: draft files in this order with one schema-constrained call each: `scenario.yaml`, `locations.yaml`, `npcs.yaml`, `items.yaml`, `variants/<variant>.yaml`, `variants/<variant>.primer.md`, `dm_notes.md`. The schemas come from the Task 7 models. Every call's system prompt says: *mark text `public` only if it is read-aloud or something every character would know; otherwise leave `public` null and put it in `dm`*. If the source text is longer than about half of `num_ctx` (roughly 4 characters per token), it is chunked by heading or page and the per-file drafts are merged (lists concatenated by `id`, scalars from the first non-empty chunk). Output goes to `out_root/<name>/`. Refuse if the target exists unless `--force` is passed. Finally, write `REVIEW.md` listing: every entry marked public (so the DM can confirm it), every entry with `public: null`, fields the model left empty, a reminder that map images were not read, and the result of `check_scenario`.
- CLI: `solo-dm import FILES... --name NAME [--variant guards] [--force]`. Refuse when `out_root` is not under a gitignored path (check with `git check-ignore`) and print why.

- [ ] **Step 1: Write failing tests.** `test_extract_md_docx_pdf` (each fixture yields its known sentence); `test_extract_unsupported`; `test_draft_writes_loadable_scenario` (`ScriptedClient` replies → `load_scenario(out, "guards")` succeeds); `test_draft_defaults_to_dm_only` (a reply that omits `public` produces a null `public` in YAML); `test_review_md_lists_public_entries_and_map_warning`; `test_refuses_existing_without_force`; `test_refuses_non_ignored_output` (`out_root=tmp git repo path` that is not ignored).
- [ ] **Step 2:** Run `uv run pytest tests/test_importer.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement.** Build the fixture `.docx` and `.pdf` once with a small script under `tests/fixtures/import/make_fixtures.py` (python-docx; for the PDF, a minimal hand-written PDF byte string is fine) and commit the outputs.
- [ ] **Step 4:** Run the tests again. Expected: PASS.
- [ ] **Step 5: Commit** `feat: scenario importer drafting into scenarios/local`.

### Task 17: Model bake-off

**Files:**

- Create: `src/solo_dm/bakeoff.py`, `tests/test_bakeoff.py`
- Modify: `src/solo_dm/cli.py` (the `bakeoff` subcommand)

**Interfaces:**

- Consumes: `Engine`, `OllamaClient`, `scenarios/example/bakeoff.yaml`.
- Produces: `BakeoffResult(model: str, replies: int, invalid_first_try: int, fallbacks: int, mean_seconds: float, transcript_path: Path)`; `run_bakeoff(models: list[str], scene: Path, settings: Settings, seed: int = 7) -> list[BakeoffResult]`. For each model: `random.seed(seed)` so dice are identical, then a headless Engine plays every scripted DM line in turn. A client wrapper counts invalid replies and times each call. Writes `local/bakeoff/<timestamp>/<model>.md` (transcript in full) and `summary.md` (a table of the metrics plus an empty "Owner's verdict" column per model for in-character quality, archetype distinctness and rule-following).
- CLI: `solo-dm bakeoff --models a,b,c [--scene scenarios/example/bakeoff.yaml]`.

- [ ] **Step 1: Write failing tests.** `test_bakeoff_with_scripted_clients` (patch the client factory to return `ScriptedClient`s; `summary.md` has one row per model; counts match the scripted invalid replies); `test_same_seed_same_dice` (two runs produce identical ROLL totals).
- [ ] **Step 2:** Run `uv run pytest tests/test_bakeoff.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4:** Run the tests again. Expected: PASS. Then run a manual check: `ollama pull` two candidate models and run `uv run solo-dm bakeoff --models <a>,<b>`.
- [ ] **Step 5: Commit** `feat: model bake-off over a scripted scene`.

### Task 18: Documentation

**Files:**

- Modify: `README.md`, `docs/related-projects.md`
- Create: `docs/playing.md` (DM command reference and channel/secret guide), `AGENTS.md` (repo-agnostic contributor/agent instructions replacing the deleted Copilot file: `make lint test`, never commit `scenarios/local` or `local`, the model never supplies numbers)

**Interfaces:** none (docs only).

- [ ] **Step 1:** Rewrite `README.md`: what solo-dm is now (local AI party, human DM), a quick start (`brew install ollama`, `ollama pull <model>`, `uv sync`, `cp solo-dm.toml.example solo-dm.toml`, `uv run solo-dm play --scenario scenarios/example --variant heist-watch`), importing your own module into `scenarios/local/` and why it stays out of git, the architecture diagram from the spec, links to the spec and plan, and the SRD 5.2.1 CC-BY 4.0 attribution statement in the form the SRD requires. Remove the OpenAI/Copilot prerequisites.
- [ ] **Step 2:** Prune `docs/related-projects.md`. Remove placeholder links (`github.com/microsoft` "Copilot Skills", `github.com/` "if-archive", the mislabelled module template) and OpenAI-specific entries. Add Ollama, avrae/d20, `downfallx/dnd-5e-srd-markdown`, and the Open Table Manifesto parts 1–2.
- [ ] **Step 3:** Write `docs/playing.md` covering every command from Task 12, plus `/secrets` and `/reveal`.
- [ ] **Step 4:** Run `make lint`. Expected: PASS.
- [ ] **Step 5: Commit** `docs: rewrite README and add DM guide for the local PoC`.

### Task 19: Import and play The Dwarven Auction (owner acceptance)

**Files:** none committed. Output goes to `scenarios/local/dwarven-auction/` and `local/`.

- [ ] **Step 1:** `uv run solo-dm import "~/Google Drive/My Drive/gaming/DnD/modules/The Auction [tA]/The_Dwarven_Auction_(One_Page_Adventure).pdf" "~/Google Drive/My Drive/gaming/DnD/modules/The Auction [tA]/The Auction - A Layer cake of One page adventures.docx" --name dwarven-auction --variant guards` (with the model picked by the bake-off).
- [ ] **Step 2:** Review using `REVIEW.md`. Describe the six rooms from the map. Apply the errata (one mimic guarding a chosen lot). Add the NPC roles, the Mark of Silverstone and the four timeline segments. Promote read-aloud text to `public`. Check the primer covers the guards' briefing.
- [ ] **Step 3:** Run `uv run solo-dm check scenarios/local/dwarven-auction`. Expected: no problems. Run `git status`. Expected: nothing under `scenarios/local/` is listed.
- [ ] **Step 4:** Play the guard variant from arrival to the end of segment four with the starter party. Use `/secrets hidden` for part of the session and `visible` for the rest, and `/end` back at home base.
- [ ] **Step 5:** Record the results against the spec's success criteria 1–8, and post a summary comment on abuxton/rcg#106 for the blog.
