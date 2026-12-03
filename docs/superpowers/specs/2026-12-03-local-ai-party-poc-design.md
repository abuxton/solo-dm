# solo-dm Proof of Concept — Local AI Party: Design

Date: 2026-12-03
Status: Draft for review

## Intent

The owner wants to run tabletop games as the human Dungeon Master without needing four to six people free at the same time. AI agents play the party. A human table is still better; this is for when one isn't available, and as an experiment in whether AI players can be good table-mates.

The proof of concept (PoC) answers one question: **can a local model on a 32 GB Apple Silicon Mac play a believable party through a real one-shot, with the human as DM, in a terminal?**

The test scenario is **The Dwarven Auction** (OR15 Publishing one-page adventure) in its original form: the party are hired security guards for a one-hour auction split into four segments.

## Goals

1. The DM runs `solo-dm` in a local terminal, loads a scenario and a party of pregenerated characters, and plays the scenario from start to finish.
2. Each player character is played by a local model (via Ollama) using one of five **archetype** personalities (Guardian, Seeker, Shadow, Heart, Wildcard) layered on a D&D 5e (2024, SRD 5.2.1) character sheet.
3. The program rolls all player dice, using Avrae's `d20` library and dice syntax, and tracks all numbers (HP, spell slots, conditions, initiative). The model never does arithmetic or bookkeeping.
4. Players talk to each other as well as to the DM, over separate channels with enforced visibility (table, whispers, private notes to the DM, private thoughts).
5. The DM can play with secret channels hidden (masked) or visible, toggle between them, and reveal masked messages on demand.
6. Every session writes a complete log (all channels, all dice) and an end-of-session campaign status file.
7. The game engine is independent of the terminal so a Discord front end can replace it later.

## Non-goals (for the PoC)

- Discord, voice, Foundry VTT or any other front end.
- An AI DM, AI narration of outcomes, or AI-run NPCs. The human DM does all of that.
- Pathfinder support. The data formats should not preclude it, but only D&D 5e (2024 SRD) is built.
- Full rules automation (enemy stat blocks, automatic hit resolution against AC, conditions with mechanical effects, spell effect automation).
- Character creation wizard. Pregens are hand-written data files.
- Multi-session campaign memory beyond the status file written at session end.
- The other variants of The Auction (Keys to the Chest, Dialing it In, The Patrons). The scenario format must leave room for them.
- Hosted model providers. The model client interface should allow one later, but none is built.

## Anti-goals (failure even if it technically works)

- **Players narrate outcomes.** An AI player that writes "the gnome falls dead" or "I find the secret door" has taken the DM's job. Players declare intent; the DM decides results.
- **The model keeps the numbers.** Any HP, slot or roll total that comes from model text rather than the engine is a bug.
- **Metagaming through leaked context.** A player's prompt containing anything its character could not know (another player's whisper, a DM whisper to someone else, module secrets) is a bug, regardless of whether the model "behaves".
- **Copyrighted module text in the public repo.** The Dwarven Auction and the owner's companion document must never be committed.
- **Endless chatter.** Talk between players must always end and hand control back to the DM.

## Constraints

- **Hardware:** Apple M-series Mac, 32 GB unified memory. One 14–30B model at 4-bit quantisation at a time. All players share one model, called sequentially.
- **Runtime:** Ollama (already installed via Homebrew). Python (3.12+; the Mac has 3.15) managed with `uv`.
- **Licensing:** the repo is public and released into the public domain (Unlicense). SRD 5.2.1 content is CC-BY 4.0 and may be used with attribution. The Dwarven Auction PDF is "personal use only"; the owner's companion doc (`The Auction - A Layer cake of One page adventures.docx`) quotes it at length. Both live at `~/Google Drive/My Drive/gaming/DnD/modules/The Auction [tA]/` and stay outside the repo.
- **Existing CI:** markdownlint runs on all `.md` files. Python lint/test CI is added by this work.
- **Speed is not a constraint.** The owner accepts slow turns in exchange for players talking to each other.

## Approaches considered

| Approach | Summary | Trade-off | Decision |
| -------- | ------- | --------- | -------- |
| **A. Own engine + Ollama directly** | A small Python engine owns turn order, channels, dice and state; each player is one Ollama call with a prompt built from what that player can see; JSON-schema-constrained output. | Full control of visibility, dice and chatter limits; light; easy to swap the front end or model. We write the loop ourselves. | **Chosen** by the owner: "smaller, lighter and easier to replace later". |
| B. Multi-agent framework (AutoGen / CrewAI / LangGraph) | Framework handles agent group chat. | Shared-conversation model fights per-player visibility; tool calling is flaky with local models; heavy, fast-moving dependencies. | Rejected. |
| C. SillyTavern group chat | No code. | No dice, no hidden channels, no state, nothing to build on. | Rejected (fine as a one-off vibe check). |

## Decisions made with the owner

- Human is DM; AI plays the party. Local model, on the Mac, in a terminal first; Discord later.
- D&D 5e using the SRD (reference: <https://github.com/downfallx/dnd-5e-srd-markdown>, SRD 5.2.1, 2024 rules).
- Players are archetype personalities layered on SRD characters.
- First scenario: The Dwarven Auction (PDF is the module; the companion docx is the owner's own expansion with variants, errata, NPC ideas, extra items and an auction bidding mechanic).
- Characters are pregenerated or lightly generated, in the spirit of the Alexandrian's Open Table Manifesto (quick start, self-contained session, default goal, default action, return to home base).
- **The program rolls the dice**, using the same engine Avrae uses so the move to Discord is consistent. Avrae itself is a likely later integration.
- **Players intercommunicate.** Slow is acceptable.
- **Visible and invisible channels**, with a **toggle** between hidden and visible secrets, **masking** in the chat screen, and **reveal later or on toggle**.
- Build approach A.
- Existing `docs/` material may be rewritten; OpenAI and Copilot material is removed.
- **Player agency over world details (added after the bake-off, #24):** players may add small, plausible details about their own character and what they notice. Silence is acceptance; the DM confirms with `/accept <id>` or overrules with `/correct <id> <text>`, and corrections always win. Inventing *major* facts and narrating *outcomes* remain anti-goals.
- **When dice roll (option C, "game-like feel"):** attacks and spells roll the moment they are declared; everything else (searching, persuading, sneaking) is posted to the DM as a *request*, and the DM decides whether a roll happens and which skill applies.
- **Player primer:** converting a scenario produces a primer of what the characters know at the start. It is appended to each character's state at session start. In the PoC every character is new, so the primer is all they know; a later version will keep player state and experience across sessions.
- **Scenario conversion is part of the engine.** `solo-dm` includes an importer that turns source material (PDF, DOCX, Markdown) into the scenario format. Output goes to a gitignored working folder in the repo, where it can be reviewed and used but is never committed. The Dwarven Auction stays outside the repo and is imported into that folder.

## Design

### Architecture

```text
┌───────────────────────── solo-dm ──────────────────────────┐
│                                                            │
│  Front end (terminal REPL)        later: Discord adapter    │
│        │  DM input / rendered events                       │
│        ▼                                                    │
│  Engine ── Turn loop ── Channel router ── Event log         │
│     │          │              │                             │
│     │          ▼              ▼                             │
│     │     Player agents   Per-player view builder           │
│     │          │                                            │
│     │          ▼                                            │
│     │     Model client (Ollama, JSON schema output)         │
│     │                                                       │
│     ├── Dice (avrae/d20)                                    │
│     ├── Game state (sheets, HP, slots, conditions, init)    │
│     └── Loaders: party, archetypes, scenario                │
└────────────────────────────────────────────────────────────┘
```

The engine exposes a small interface the front end calls: submit DM input, receive a stream of events. The front end only renders events and reads input. It holds no game logic.

### Event log and channels

Everything that happens is an **event** appended to a single ordered log: DM narration, player speech, whispers, actions, dice results, state changes, system notices. Each event has an id (sequential integer), a timestamp, an author, a channel, a recipient list, and a payload.

| Channel | Author → recipients | Visible to players | Masked for DM when secrets hidden |
| ------- | ------------------- | ------------------ | --------------------------------- |
| `table` | anyone → everyone | all | no |
| `dm_whisper` | DM → one or more players | named players | no (DM wrote it) |
| `to_dm` | player → DM | author only | no (addressed to DM) |
| `whisper` | player → one or more players | author + named players | **yes** |
| `thought` | player → nobody | author only | **yes** |
| `roll` | engine → everyone | all, unless the roll belongs to a `to_dm` or `dm_whisper` exchange, in which case same recipients as that exchange | follows the channel it belongs to |
| `system` | engine → DM | none | no |

**View builder (the core of anti-metagaming):** a player's prompt is built only from events whose recipient list includes that player. This is enforced in one function with unit tests; agents never receive the raw log.

**DM display modes:**

- `--secrets hidden` (default) or `--secrets visible` at start-up; `/secrets hidden|visible` during play.
- In hidden mode a masked event renders as a placeholder carrying its id, author and channel but not its content, for example `🔒 #14  Vex whispered to Pip`.
- `/reveal <id>` shows one masked event; `/reveal all` shows every masked event so far.
- Masking affects the DM's screen only. It never changes what players see or do.

### Turn loop

The DM types; the engine reacts. Two modes.

**Free play (exploration and social):**

1. The DM enters narration (plain text goes to `table`) or a command.
2. The engine starts a **talk-round**. Each player gets one opportunity to respond, in an order the engine picks (default: rotate who goes first each round so no one always leads; a player addressed by name in the DM's text goes first).
3. A player response is one structured reply (see Player output schema) containing a mix of: table speech, whispers, a note to the DM, a declared action, a private thought — or a pass.
4. Declared actions are handled by kind:
   - **Attacks and spells resolve immediately.** The engine rolls to-hit and damage (or posts the spell's save DC and damage roll), spends the slot or feature, and shows the result to the DM, who rules hit/miss and effects. `/undo` reverses it if the DM disallows the action.
   - **Everything else is a request.** "I search the statue", "I try to talk the guard round", "I sneak after the gnome" are posted to the DM as a pending request with the player's suggested skill. Nothing is rolled. The DM answers with `/check` (choosing the skill, DC and advantage), narrates a result with no roll, or ignores it.
5. If anyone spoke on `table` or whispered, the round may continue so others can react, up to `max_exchanges` passes over the party (configurable, default 3). The round ends when every player passes or the limit is hit. Control returns to the DM.

**Combat:**

1. `/combat start` rolls initiative for every PC (engine) and asks the DM to enter NPC initiatives (or `/roll` them).
2. On each PC's turn, only that PC acts: one structured reply with action, bonus action, movement description, optional speech. Other players may not take actions out of turn; table chatter between turns is limited to a single optional line per player per round (configurable).
3. On NPC turns the engine prompts the DM; the DM narrates and applies effects with commands (for example `/damage Brannoc 5`).
4. `/combat end` leaves combat mode.

The DM can interrupt any time with a command; `/next` skips the rest of a talk-round.

### Player output schema

Ollama's structured output (`format` = JSON schema) constrains every player reply. Draft schema (the builder may refine field names):

```json
{
  "thought": "string — private reasoning, written first",
  "say": "string or null — spoken aloud at the table",
  "whispers": [{ "to": ["character name"], "text": "string" }],
  "to_dm": "string or null — private note/action declared only to the DM",
  "action": {
    "kind": "none | attack | check | save | cast | move | help | use | other",
    "name": "weapon, skill, ability or spell name from the sheet",
    "target": "string or null",
    "detail": "string — free text intent",
    "slot_level": "integer or null"
  },
  "pass": "boolean — true if the character does nothing this exchange"
}
```

- `thought` comes first so the model reasons before committing.
- The engine validates names in `action` against the character sheet (weapon, skill, spell known/prepared). Invalid or malformed output is retried once with the validation error included; a second failure becomes a pass with a `system` event to the DM.
- An action declared via `to_dm` is routed privately (for example "I pocket a cookie" or "I check the statue for a switch"); it is a request like any other non-attack action, and any roll the DM calls for goes only to the DM and that player.

### Dice and mechanics

- Library: `d20` (<https://github.com/avrae/d20>, MIT). Expressions use Avrae syntax (`1d20+5`, `2d20kh1+5` advantage, `2d20kl1+5` disadvantage).
- The engine builds expressions from the sheet: attacks (to-hit, damage), ability checks and skill checks (proficiency, expertise), saving throws, spell attacks and save DCs, initiative, death saves.
- Advantage/disadvantage: the DM can apply it to a pending check (`/check stealth Vex adv`), and a player may request it in `detail`; the DM decides.
- The engine does **not** know monster AC or DCs in the PoC. It reports totals; the DM rules hit/miss/success.
- State the engine tracks: HP (current, max, temp), spell slots, limited-use features (for example Second Wind, Channel Divinity), conditions (as labels), initiative order, concentration flag, death saves, inventory and coin. Spending a slot or feature on a declared action happens automatically; HP changes come from DM commands.
- `/roll <expr>` lets the DM roll anything; the result posts to the DM only by default (`/roll <expr> public` to show the table).

### DM commands (initial set)

| Command | Effect |
| ------- | ------ |
| plain text | Narration on `table`, starts a talk-round |
| `/to <pc[,pc]> <text>` | DM whisper; only those players respond |
| `/check <skill or ability> [pc,...] [dc] [adv/dis]` | Engine rolls for the named PCs (default all); DC, if given, is shown to the DM only |
| `/save <ability> [pc,...] [dc] [adv/dis]` | Saving throws |
| `/roll <expr> [public]` | Free roll |
| `/damage <pc> <n> [type]`, `/heal <pc> <n>` | HP changes |
| `/condition <pc> add/remove <label>` | Conditions |
| `/combat start/end`, `/next` | Mode and flow |
| `/rest short/long` | Recover per SRD |
| `/status [pc]` | Show sheet/state summary |
| `/segment <n>` | Mark scenario progress (for The Auction's four segments); appears in the log |
| `/show <location, npc or item id>` | Post that entry's player-facing text to `table` (read-aloud convenience) and mark it revealed |
| `/give <pc> <item>`, `/take <pc> <item>`, `/coin <pc> <±amount>`, `/xp <pc[,pc]> <n>` | Inventory, coin and XP changes |
| `/react <pc> <trigger text>` | Prompt one PC for an out-of-turn reaction (opportunity attack, Shield, etc.) |
| `/undo` | Reverse the last engine state change (refunds a spent slot/feature, reverts HP) |
| `/secrets hidden/visible`, `/reveal <id>/all` | Display mode |
| `/save-session`, `/end` | Write log/status; `/end` also closes the session |

### Characters and archetypes

Two layers, kept as separate data files so any archetype can sit on any character:

- **Archetype** (`archetypes/<name>.yaml`): personality, decision style, speech style, signature behaviours, what they do when unsure (their version of the default action), and how they treat the other archetypes. Five ship: Guardian, Seeker, Shadow, Heart, Wildcard (rewritten from the current `docs/instructions/player-instructions.md`).
- **Character** (`party/<party>/<name>.yaml`): SRD 5.2.1 character sheet — species, class, level, background, ability scores, proficiencies, HP, AC, attacks, spells, features, equipment, coin — plus a name, a short look/voice note, a one-line backstory, and a **personal goal** (a small private motive that gives the character a reason to act independently; shown only to that player).

A shipped **starter party** of four level-3 pregens (Guardian Fighter, Seeker Wizard, Shadow Rogue, Heart Cleric) with a Wildcard Sorcerer as an optional fifth, built from SRD 5.2.1 only. Level 3 is the builder's call on what suits The Dwarven Auction (a mimic, armed gnomes and a wizard's portal) — the DM can rebalance. Pregens are original content and committed to the repo.

### Scenarios

A scenario is a directory of YAML/Markdown files loaded by path. Format:

- `scenario.yaml`: title, system (`dnd5e-2024`), recommended level, **premise** (what the players know), **home base**, **default goal**, **default action**, list of variants.
- `locations.yaml`: rooms with player-facing descriptions and DM-only notes kept apart.
- `npcs.yaml`, `items.yaml`: with player-facing and DM-only fields.
- `variants/<name>.yaml`: per-variant premise, goal, default action, starting positions and a **timeline** (segments with DM-only events).
- `dm_notes.md`: anything else for the DM.
- `primer.md` per variant (`variants/<name>.primer.md`): **the player primer** — what the characters know when play begins (for the guard variant: who hired them, the pay, the chief of security's instructions, the rooms they have been told about, the use of lethal force). Optional per-character additions (`primer.<character>.md`) for things only one character knows.

**Players know only what the DM has revealed.** Apart from the premise, default goal, default action and home base, no scenario content enters a player prompt automatically. Locations, NPCs and items reach players only through events: DM narration, or `/show <id>`, which posts the entry's player-facing text to `table`. DM-only fields are shown to the DM via `/scene`, `/npc`, `/item` commands and can never be posted with `/show`. The loader enforces the split (DM-only fields are held in a separate structure the prompt builder cannot reach); tests check that no DM-only string appears in any player prompt. *(Builder-check resolution, designer's call.)*

Storage:

- `scenarios/example/` (committed): a tiny original scenario in the same format, used by tests and as documentation.
- `scenarios/local/` (gitignored, with a committed `README.md` explaining it): the working folder the importer writes into. Material there can be reviewed, edited and played but never enters version control. A test fails if any file under `scenarios/local/` other than the README is tracked by git.
- The Dwarven Auction source files stay where they are (outside the repo) and are imported into `scenarios/local/dwarven-auction/`. The import covers the original guard variant; the owner's companion doc supplies errata (single mimic guarding a chosen lot), NPC roles, the Mark of Silverstone, and the extra items.

### Character knowledge and the primer

Each character's state has a `knowledge` section, kept separate from the sheet. At session start the engine appends the variant primer (and any per-character primer) to it. The prompt builder includes `knowledge` with the character sheet. In the PoC every character is new, so `knowledge` starts empty and holds only the primer. At `/end`, `campaign/status.yaml` stores each character's knowledge so that a later version can carry knowledge and experience forward between sessions; the PoC does not read it back.

### Scenario importer

`solo-dm import <source files...> --name <scenario> [--variant <name>]` drafts a scenario from source material.

1. **Extract text** from PDF (`pypdf` or similar), DOCX (`python-docx`, or macOS `textutil`) and Markdown. Images (such as the module's map) are not interpreted; the DM describes rooms in review.
2. **Draft each file with the local model** using structured output (one JSON-schema call per file: `scenario.yaml`, `locations.yaml`, `npcs.yaml`, `items.yaml`, the variant and timeline, the primer, `dm_notes.md`). Source text is chunked if it exceeds the context length.
3. **Safe by default:** the draft marks every field DM-only except the primer and text the model identifies as read-aloud or common knowledge. The DM promotes anything else to player-facing during review. A wrong guess therefore hides information rather than leaking it.
4. **Write to `scenarios/local/<name>/`** with a `REVIEW.md` checklist (what the importer was unsure of, missing pieces such as room descriptions from the map, which fields it marked player-facing).
5. **Validate:** `solo-dm check <scenario dir>` loads the scenario with the same loader the game uses and reports schema errors.

The importer is a drafting aid: the DM reviews and edits the files by hand before play. Its output quality is judged on The Dwarven Auction; editing by hand to reach a playable state is expected and acceptable for the PoC.

### Agent prompt construction

Per call, a player prompt contains, in order:

1. Fixed player rules: you are one player at a tabletop game; declare intent, never narrate outcomes or other characters' actions; never invent rolls or numbers; stay in character; use only what your character knows.
2. Archetype profile.
3. Character sheet summary (rendered by the engine from current state, so HP and slots are always correct), personal goal, and the character's `knowledge` (which includes the primer).
4. Scenario premise, default goal, default action, home base.
5. This player's view of the log: the last N visible events verbatim (configurable, default 40), with older events collapsed into a short engine-written recap of the same player's view (the recap is generated by the model from that player's visible events only).
6. The current prompt (what just happened, whose turn, what is being asked).

### Model

- Model name, Ollama host, temperature and context length are settings in `solo-dm.toml`. No model is hard-coded.
- A **model bake-off** is an early work item: a script plays a fixed short scene (scripted DM inputs from the example scenario) with each candidate model and saves transcripts for the owner to judge on staying in character, respecting the rules in the prompt, valid JSON rate and seconds per reply. Candidates are mid-sized general/instruct models that fit 32 GB, not the coder models currently installed.
- The model client is a small interface (`generate(messages, schema) -> dict`) so tests use a scripted fake and a hosted provider could be added later.

### Session lifecycle (Open Table)

1. `solo-dm play --scenario <path> --variant guards --party starter [--secrets hidden|visible]`.
2. Engine loads everything, shows the DM the premise, party and the DM-only first-segment notes.
3. The DM opens with narration; play proceeds.
4. `/end` (normally once the party has returned to home base): write `sessions/<timestamp>/log.md` (human-readable, all channels, all rolls, masked items included in full), `log.jsonl` (machine-readable events), and `campaign/status.yaml` (each PC's HP, slots, conditions, coin, inventory, XP/notes; scenario outcome note). `sessions/` and `campaign/` live in a gitignored `local/` folder in the repo by default (configurable).
5. `solo-dm play --resume` is out of scope; the status file is enough to seed the next session's pregens by hand.

### Repository changes

- Python package `src/solo_dm/` with `pyproject.toml` (uv), `pytest`, `ruff`.
- Rewrite `README.md`, `.github/copilot-instructions.md` (or replace with a repo-agnostic agent instructions file), and `docs/`: archetypes become data files; the OpenAI/Copilot skill and prompt docs are removed or replaced by design docs. Fix the content errors found in review (combat example, non-SRD citations, broken related-project links) only where the material survives.
- `Makefile` targets become real: `install` (uv sync + markdownlint), `lint`, `test`, `play`, `bakeoff`.
- CI adds a Python job (ruff + pytest with the fake model client).
- `.gitignore` covers `scenarios/local/*` (except its README), `local/` (sessions and campaign output), `.venv`.
- README credits SRD 5.2.1 (CC-BY 4.0) as the licence requires.

## Success criteria for the PoC

1. The owner imports The Dwarven Auction with `solo-dm import`, reviews and corrects the draft in `scenarios/local/`, and it passes `solo-dm check`.
2. The owner plays The Dwarven Auction (guard variant) from arrival to the end of segment four, in one sitting, on the Mac, in the terminal.
3. Every die roll and number on screen comes from the engine.
4. Unit tests prove the view builder never leaks an event to a player outside its recipient list, and the loader never passes DM-only scenario fields to players.
5. Players use more than one channel unprompted during the session (at least one whisper or `to_dm` note).
6. The owner can switch secret display modes mid-session and reveal masked events.
7. The session log can be read afterwards and is complete.
8. The owner's judgement: the party felt like players, not a single voice — distinguishable archetypes, at least one moment that surprised the DM.

## Left to the builder

- Internal module layout, class names, and exact event/schema field names.
- The terminal library (for example `prompt_toolkit` + `rich`), colours and formatting, as long as masked events and channel labels are clear.
- Talk-round ordering heuristics beyond the defaults above.
- Recap/summary prompt wording and when to trigger it.
- Pregen stat details within SRD 5.2.1.
- Which models enter the bake-off.
- PDF/DOCX extraction libraries and the importer's chunking strategy.

## Later (after the PoC)

Persistent player state and experience across sessions (reading back each character's knowledge and status), Discord front end (with Avrae-compatible rolls or Avrae itself), SRD rules lookup for players and DM (search over the SRD markdown), the other Auction variants and the owner's auction bidding mechanic, persistent campaign memory and resume, Pathfinder 2e, voice, Foundry VTT.
