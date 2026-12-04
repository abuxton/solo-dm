# Playing solo-dm: the DM's guide

You type; the party answers. Plain text is narration to the whole table. Lines starting with `/` are commands.

## How a turn works

1. **You narrate.** Every player gets a chance to respond. Anyone you name in your narration goes first, and the starting player rotates each round.
2. **Players respond** with any mix of table talk, whispers, a private note to you, a private thought, and one action, or they pass.
3. **Attacks and spells roll immediately** (to-hit and damage, or save DC and damage), spending slots automatically. You rule hit or miss and the effects. `/undo` reverses one you disallow.
4. **Everything else is a request.** For example: `Request #12 from Vex: check stealth — follow the gnome. Answer with /check, narrate, or ignore.` Nothing is rolled until you say so.
5. While anyone keeps talking or whispering, the party gets more passes to react to each other (up to `max_exchanges`, default 3). Then you see `Back to you, DM.`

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

Players may add small, plausible details about their own character and what they notice, like "the hinges are freshly oiled" or "there's a maker's mark on this sack". Like at a real table, **silence means yes**: anything you don't contradict stands.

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
