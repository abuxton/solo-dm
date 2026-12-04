# Playing solo-dm: the DM's guide

You type; the party answers. Plain text is narration to the whole table. Lines starting with `/` are commands.

## How a turn works

solo-dm uses **step pacing** by default: the players take turns one at a time, and you answer each turn before the next player goes.

1. **You narrate.** The first player answers. Anyone you name in your narration goes first, and the starting player rotates each round.
2. **The player's turn lands:** any mix of table talk, whispers, a private note to you, a private thought, and one action. Players who pass are shown as `Seren passes.` and skipped. Downed players are skipped too.
3. **You respond** to that turn, then the next player goes:

   | You type | What happens |
   | -------- | ------------ |
   | *Enter* | Accept silently |
   | plain text | Accept, and post it as your reply to that player ("That's right, Vex — the corridor is empty.") |
   | `/accept [reply]` | Accept out loud, with an optional reply |
   | `/correct <text>` | Overrule the turn; your correction is the reply and always wins |
   | `/reject [why]` | The turn doesn't happen: it's struck from every player's view, its requests are cancelled, any spell slot or concentration it used is refunded, and its rolls are void |
   | any other command | Runs without moving play on, e.g. `/check stealth vex dc 14 req 12` to answer the player's request |

4. **When everyone has had a turn** you see `Round complete — narrate, or /more for another pass.` `/more` lets the party react to each other once more. `/stop` ends a round at any time.
5. **Attacks and spells roll immediately** when declared, and you rule hit or miss. **Everything else is a request** for you to answer with `/check`, narration, or nothing.

In combat, `/next` gives each PC their turn, and their turn waits for your response the same way. `/next` won't move on until you've answered.

### Typing while players think

The input line stays live while a player is thinking:

- **`/stop`** throws away what that player was about to say and ends the round.
- **`/reject`** skips that player (their reply never appears) and moves on to the next.
- **Anything else you type** waits and runs as soon as their turn lands. Plain text becomes your reply to that turn.

An Enter on its own while a player is thinking does nothing, so you can't accept a turn you haven't seen.

### The footer

The bar under the input line always shows what you can do right now, for example:

```text
Round: Vex ✓ · Pip … · Seren · Brannoc │ /stop · /reject · type to reply when they finish
Vex ▸ Enter accepts · reply · /accept · /correct <text> · /reject [why] · /check … req N · /stop
```

**Ctrl-C** asks whether to save and quit.

### Flow pacing

`pacing = "flow"` in `solo-dm.toml` brings back the old behaviour: after your narration every player answers in turn, with follow-up passes (up to `max_exchanges`), and nothing waits for you. The bake-off always uses flow pacing.

## Channels

| Channel | Who sees it | On your screen |
| ------- | ----------- | -------------- |
| Table | everyone | `#4 Brannoc: "Hold the line."` |
| DM → player (`/to`) | you and the named players | `#5 DM → Vex: You smell smoke.` |
| Player → DM | you and that player | `#6 Vex → DM: I pocket a cookie.` |
| Whisper | the players involved, and you | `#7 Vex → Pip (whisper): …` or masked |
| Thought | that player, and you | `#8 Pip (thought): …` or masked |
| Roll | everyone, or private | `#9 🎲 Vex Stealth check: 1d20 (12) + 7 = 19` |
| Action | everyone, or private | `#10 » Pip: cast Fire Bolt at gnome` |
| System | you only | `#11 · Back to you, DM.` |

## Details players add

Players may add small, plausible details about their own character and what they notice, like "the hinges are freshly oiled" or "there's a maker's mark on this sack". Accepting the turn (Enter, a reply or `/accept`) accepts the detail; `/correct` or `/reject` overrules it. Earlier turns can be ruled on by id:

- `/accept #20` confirms #20 out loud. Add a reply if you like: `/accept #20 Good eye — it's Aldo's mark.`
- `/correct #20 The hinges are rusted solid.` overrules #20. The correction always wins.

Both go to the same people who saw the original, so a correction to a whisper only reaches the people in that whisper. In each player's prompt the original is marked *confirmed* or *corrected — see below*, so the model stops building on anything you corrected. Only things players said or did can be accepted or corrected. Players are told not to invent major facts (new people, secret passages, outcomes); correct those when they slip through.

## Secrets

- Start with `--secrets hidden` (the default) or `--secrets visible`.
- `/secrets hidden` or `/secrets visible` switches mid-session.
- When hidden, whispers and thoughts appear as `🔒 #14  Vex whispered to Pip`.
- `/reveal 14` shows one; `/reveal all` shows every masked line so far.
- Masking changes only your screen. Players see exactly what their channels allow either way, and the session log always has everything in full.

## Commands

| Command | What it does |
| ------- | ------------ |
| *plain text* | Narrate to the table and start a talk-round |
| `/to <pc[,pc]> <text>` | Tell only those players something; only they respond |
| `/check <skill\|ability> [pcs] [dc N] [adv\|dis] [private] [req N]` | Roll checks (all PCs by default). `req N` answers request #N and rolls for that PC, privately if the request was private |
| `/save <ability> [pcs] [dc N] [adv\|dis]` | Saving throws |
| `/roll <expr> [public]` | Roll anything (just for you unless `public`) |
| `/damage <pc> <n> [type]`, `/heal <pc> <n>` | Change HP |
| `/condition <pc> add\|remove <label>` | Conditions |
| `/give <pc> <item>`, `/take <pc> <item>` | Inventory |
| `/coin <pc> <±n><cp\|sp\|ep\|gp\|pp>` | Coin, for example `/coin vex -5gp` |
| `/xp <pcs> <n>` | Experience |
| `/combat start\|end` | Start combat (rolls PC initiative) or end it |
| `/init <name> <n>` | Add an NPC to the initiative order |
| `/next` | Next turn. A PC's turn asks that player for their action; an NPC's turn is yours to narrate |
| `/react <pc> <trigger>` | Offer one PC an out-of-turn reaction |
| `/deathsave <pc>` | Roll a death saving throw |
| `/rest short\|long` | Rest and recover per SRD |
| `/status [pc]` | Party summary (HP, slots, conditions, open requests, initiative) or one full sheet |
| `/segment <n>` | Show the DM notes for a timeline segment |
| `/show <id>` | Read a location's, NPC's or item's player-facing text to the table |
| `/scene`, `/npc <id>`, `/item <id>` | Your DM-only notes |
| `/accept [#id] [reply]` | Confirm a detail a player added |
| `/correct [#id] <text>` | Overrule a detail a player added; the correction wins |
| `/reject [#id] [why]` | Say the waiting turn (or event #id) didn't happen |
| `/more`, `/stop` | Another pass for the party; end the round |
| `/undo` | Reverse the last change to the game state |
| `/save-session` | Write the session log and status now |
| `/end` | Save and end the session (normally once the party is back at home base) |
| `/help` | List commands |
| `/secrets hidden\|visible`, `/reveal <id>\|all` | Display only (see Secrets) |

Skills can be written with spaces or hyphens (`sleight of hand`, `sleight-of-hand`). Typos get a "did you mean" hint and change nothing.

## What the players know

At the start of a session each character's **knowledge** gets the scenario's player primer, plus any primer for that character alone. After that, they know only what happens in front of them: your narration, `/show` text, and what they are told. Your DM notes never reach them.

## After the session

Everything lives in `local/sessions/<date_time>-<scenario>/`:

- `log.jsonl`: every event, written as it happens (nothing is lost on a crash or Ctrl-C)
- `log.md`: the readable log, with whispers and thoughts in full
- `status.yaml`: each character's HP, slots, coin, inventory, XP and knowledge (also copied to `local/campaign/status.yaml`)
