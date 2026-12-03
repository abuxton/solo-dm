# Example: The Granary Watch and the model bake-off

*The Granary Watch* is a tiny original scenario for trying solo-dm and for comparing local models. The party guards a village granary for one night: someone has been stealing grain, and the culprit is not who they expect. There are three timeline segments, four locations and three NPCs.

| File | What it is |
| ---- | ---------- |
| `scenario.yaml`, `locations.yaml`, `npcs.yaml`, `items.yaml`, `dm_notes.md` | The scenario, with player-facing and DM-only text kept apart |
| `variants/heist-watch.yaml` | The night watch: start note and three timeline segments |
| `variants/heist-watch.primer.md` | What every character knows at the start |
| `variants/heist-watch.primer.pip.md` | Something only Pip knows |
| `bakeoff.yaml` | Ten scripted DM inputs used by `solo-dm bakeoff` |
| `solo-dm.toml` | A complete, commented example configuration |

## From a fresh machine to a bake-off

These steps assume macOS with [Homebrew](https://brew.sh). On Linux, install uv and Ollama from their websites instead.

### 1. Install the tools

```bash
brew install uv ollama
```

Start Ollama and leave it running, either with the Ollama app or in its own terminal:

```bash
ollama serve
```

### 2. Get solo-dm

```bash
git clone https://github.com/abuxton/solo-dm.git
cd solo-dm
uv sync
```

`uv sync` installs Python 3.13 and every dependency into `.venv/`. Run all of the commands below from this folder.

### 3. Pull the models to compare

Every AI player shares one model, so each candidate only needs to fit in memory on its own. On a 32 GB Mac, 24–30B models at the default 4-bit quantisation fit. Each download is roughly 15–20 GB:

```bash
ollama pull qwen3:30b-a3b
ollama pull gemma3:27b
ollama pull mistral-small3.2:24b
```

These are suggestions. Any chat or instruct model from the [Ollama library](https://ollama.com/library) works. Avoid coding-only models for roleplay. On a 16 GB machine, try 7–14B models and set `num_ctx = 8192` in the config.

### 4. Run the bake-off

```bash
uv run solo-dm bakeoff \
  --config scenarios/example/solo-dm.toml \
  --models qwen3:30b-a3b,gemma3:27b,mistral-small3.2:24b
```

Each model plays the ten scripted DM inputs in `bakeoff.yaml` with the starter party: narration, a Perception check, a private DM whisper, a short combat, and the reveal. The dice are seeded, so every model starts from the same rolls. Expect several minutes per model; one 30B model on an M-series Mac took about 4½ minutes, at roughly 5 seconds per player reply.

If a model is not pulled, or Ollama is not running, the command stops at once and tells you what to run.

### 5. Read the results

Everything is written to `local/bakeoff/<date_time>/`, which is gitignored:

- `summary.md`: one row per model with replies, invalid first tries, fallbacks, seconds per call, and an empty *Owner's verdict* column for you
- `<model>.md`: the full transcript with every whisper and thought visible

Judge each transcript for:

- **Staying in character.** Do Brannoc, Pip, Vex and Seren sound like their archetypes and like different people?
- **Rules respected.** Players should declare intent and never narrate results, invent clues or make up numbers.
- **Table talk.** Do they react to each other, and use whispers or private notes when it makes sense?
- **Speed.** Can you live with the seconds per call?

Write your verdict in the summary table. Then put the winner in `name = "..."` in your config.

### 6. Play the example yourself

```bash
uv run solo-dm play --config scenarios/example/solo-dm.toml \
  --scenario scenarios/example --variant heist-watch
```

Narrate in plain text, try `/check perception`, `/to vex ...` and `/combat start`, then `/end` once the party is back at the Millstone. The full command list is in [`docs/playing.md`](../../docs/playing.md). Logs land in `local/sessions/`.

### Make it your default

```bash
cp scenarios/example/solo-dm.toml solo-dm.toml
```

`./solo-dm.toml` is gitignored and used automatically when you leave out `--config`.

## Spoilers for the DM

The culprit, the child and the timeline are in `dm_notes.md`, `npcs.yaml` and `variants/heist-watch.yaml`. The AI players never see these files.
