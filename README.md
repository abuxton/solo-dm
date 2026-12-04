# solo-dm

> You run the game. A party of AI players, running on a local model on your own machine, plays it.

## Overview

**solo-dm** lets a human Dungeon Master (DM) run a tabletop roleplaying game for a party of AI players. Each player is a local model (via [Ollama](https://ollama.com)) with an **archetype** personality (Guardian, Seeker, Shadow, Heart or Wildcard) layered on a D&D 5e (2024, SRD 5.2.1) character sheet.

A human table is still better. This is for the nights when one isn't available, and an experiment in whether AI players can be good table-mates. Background: [AI Dungeon Masters — But What About AI Players?](https://redcirclegames.co.uk/posts/2026/05/14/ai-dungeon-masters-but-what-about-ai-players.html)

What the proof of concept does:

- **The program rolls every die** with [Avrae's `d20` engine](https://github.com/avrae/d20) and keeps every number (HP, spell slots, conditions, initiative). The model never does arithmetic.
- **Option C rolling.** Attacks and spells roll the moment they are declared. Everything else (searching, persuading, sneaking) comes to you as a request, and you decide whether to roll and which skill applies.
- **Players talk to each other** on separate channels: table talk, whispers, private notes to the DM and private thoughts. Each player sees only what their character could know, and that is enforced in code, not by asking the model nicely.
- **Secrets can be masked.** Play with whispers and thoughts hidden (`🔒 #14  Vex whispered to Pip`) or visible, switch mid-session, and reveal them when you like. The session log always has everything.
- **Open Table style.** Pregenerated characters, a player primer of what they know, a default goal and default action, and self-contained sessions that end back at home base (after the Alexandrian's [Open Table Manifesto](https://thealexandrian.net/wordpress/38643/roleplaying-games/open-table-manifesto)).
- **A scenario importer** drafts the scenario format from a PDF, DOCX or Markdown module into a gitignored folder for you to review.

The terminal is the first front end. Discord is planned to replace it.

## Architecture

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

Design: [`docs/superpowers/specs/2026-12-03-local-ai-party-poc-design.md`](docs/superpowers/specs/2026-12-03-local-ai-party-poc-design.md) · Plan: [`docs/superpowers/plans/2026-12-03-local-ai-party-poc.md`](docs/superpowers/plans/2026-12-03-local-ai-party-poc.md)

## Quick start

Prerequisites: macOS or Linux, [uv](https://docs.astral.sh/uv/), [Ollama](https://ollama.com), and about 20 GB of memory free for a 14–30B model.

```bash
git clone https://github.com/abuxton/solo-dm.git
cd solo-dm
uv sync                                   # Python 3.13 and dependencies
ollama pull <model>                       # a general chat model; see "Choosing a model"
cp solo-dm.toml.example solo-dm.toml      # then set model.name = "<model>"
uv run solo-dm play --scenario scenarios/example --variant heist-watch
```

Narrate in plain text. Players take turns one at a time and each turn waits for you: Enter accepts, or reply, `/accept`, `/correct` or `/reject`. A footer under the input line shows what you can do. [`docs/playing.md`](docs/playing.md) is the full DM guide.

### Choosing a model

Every player shares one model, so it only needs to fit in memory once. Compare candidates on the same scripted scene, with identical dice:

```bash
uv run solo-dm bakeoff --models qwen3:30b-a3b,gemma3:27b
```

Transcripts and a summary table land in `local/bakeoff/<timestamp>/`. Read them and fill in the verdict column. [`scenarios/example/README.md`](scenarios/example/README.md) walks through the whole bake-off from a fresh machine, with a complete example config in [`scenarios/example/solo-dm.toml`](scenarios/example/solo-dm.toml).

## Your own modules

```bash
uv run solo-dm import path/to/module.pdf path/to/notes.docx --name my-module --variant guards
# read scenarios/local/my-module/REVIEW.md, edit the YAML, then:
uv run solo-dm check scenarios/local/my-module
uv run solo-dm play --scenario scenarios/local/my-module --variant guards
```

The importer only drafts. It marks anything it is unsure about as DM-only, does not read maps, and can get things wrong, so review every file.

**`scenarios/local/` is gitignored.** Published modules are usually licensed for personal use only, so anything imported stays on your machine. The importer refuses to write anywhere git would track. Session logs and campaign status go in `local/`, which is gitignored too.

## Repository layout

```text
src/solo_dm/        engine, players, dice, state, scenario loader, importer, terminal UI, CLI
archetypes/         the five archetype personalities (YAML)
party/starter/      level-3 pregenerated party (YAML)
scenarios/example/  The Granary Watch, a tiny original scenario
scenarios/local/    your imported scenarios (gitignored)
tests/              pytest suite; no model needed (scripted fake client)
docs/               DM guide, design spec and implementation plan
```

## Development

```bash
make test     # uv run pytest
make lint     # markdownlint + ruff
```

See [`AGENTS.md`](AGENTS.md) for contributor and coding-agent rules.

## Related projects

See [`docs/related-projects.md`](docs/related-projects.md).

## Licence and attribution

The solo-dm code and original content are released into the public domain. See [LICENSE](LICENSE).

This work includes material from the System Reference Document 5.2.1 ("SRD 5.2.1") by Wizards of the Coast LLC, available at <https://www.dndbeyond.com/srd>. The SRD 5.2.1 is licensed under the Creative Commons Attribution 4.0 International License, available at <https://creativecommons.org/licenses/by/4.0/legalcode>.

Dice are rolled with [d20](https://github.com/avrae/d20) by the Avrae team (MIT).
