# DM step pacing, slash interrupts and the footer bar: Design

Date: 2026-12-04
Status: Approved by the owner (2026-12-04)
Builds on: `2026-12-03-local-ai-party-poc-design.md`, #24 (`/accept` and `/correct`)

## Intent

From the owner's first human-in-the-loop playtest of *The Dwarven Auction*:

- **The DM is firehosed.** One narration sets off every player plus follow-up passes before the DM gets the keyboard back.
- **Every player contribution needs a DM response** before play moves on: reply directly, accept and reply, or correct and reply.
- **The DM must be able to interrupt** and reject what a player said or did.
- **The commands available right now** should sit in a footer bar, not in the DM's memory.

## Decisions (owner)

1. **Step pacing is the default.** After the DM narrates, one player takes a turn, then play waits for the DM.
2. **The DM responds to each player turn before play moves on** (owner, updated after review):
   - **An empty Enter accepts the turn silently** and moves on to the next player.
   - **Plain text** accepts the player's turn and is posted as the DM's reply ("That's right, Vex — the corridor is empty").
   - **`/accept [text]`** accepts, with an optional reply.
   - **`/correct <text>`** corrects the turn; the correction is the reply.
   - **`/reject [why]`** says the turn did not happen.
   - **Other commands** (`/check … req N`, `/damage`, `/status`, …) work at any time and do not move play on.
3. **Interrupts are slash commands, not Ctrl-C.** The DM can type while players are thinking. Ctrl-C only saves and quits.
4. **A footer bar** under an input line that is always live lists the commands that make sense in the current context.

## Non-goals

- Cancelling an in-flight model request. The request runs to completion and its result is discarded if the DM stopped or rejected it.
- Multi-pane terminal layouts, maps (#23) or Discord.
- Changing how dice, channels or visibility work.

## Design

### Pacing setting

`[table] pacing = "step" | "flow"` (default `"step"`). `"flow"` keeps today's behaviour: full talk-rounds with automatic follow-up passes. The bake-off and any headless or scripted runs keep using it.

### The round as a state machine (engine)

The engine gains an explicit round state instead of running a whole talk-round inside one `handle()` call.

- **`RoundState`:**
  - `queue`: players still to act this pass, in turn order (the addressed player first, then rotating starters, as today)
  - `awaiting`: the player whose turn is waiting for a DM response, or `None`
  - `turn`: the event ids and state changes that turn produced
  - `pass_no`
  - `situation`: the text the players are reacting to
- **Narration (`plain text` when no round is active), or `/to`:** starts a round and runs the **first** player only, then sets `awaiting`.
- **A DM response while `awaiting`:**
  - plain text, `/accept`, `/correct` or `/reject` resolves that turn (see below), then runs the **next** player in the queue and waits again
  - when the queue is empty: `Round complete — narrate, or /more for another pass.`
- **`/more`:** a new pass over the same players with the situation "Your party is reacting to what was just said…". This replaces automatic follow-up passes and should cut most of the repetition in #26.
- **`/stop`:** ends the round. Remaining players don't act.
- **Combat:** a PC's combat turn also ends `awaiting` and is resolved the same way. `/next` advances initiative only once the turn is resolved. NPC turns are unchanged.

### Resolving a turn

A turn is everything one player produced in one decision: thought, speech, whispers, note to the DM, action and any rolls. The engine records:

- the turn's event ids
- the depth of the undo stack before the turn was applied
- any pending requests the turn created

| DM input | Posted event (to the turn's audience) | Effect |
| -------- | ------------------------------------- | ------ |
| plain text | `TABLE` from the DM, `data.responds_to = <turn's main event>`, `accepted: true` | accepted |
| `/accept [text]` | as today (#24), defaulting to the awaiting turn's main event | accepted |
| `/correct <text>` | as today (#24), defaulting to the awaiting turn's main event | corrected |
| empty Enter | nothing posted | accepted silently |
| `/reject [why]` | `TABLE` from the DM: `data.rejects = [turn event ids]`, text "That doesn't happen." + why | Every rejected event is marked `[rejected by the DM — it did not happen]` in player prompts; the turn's state changes are undone (slots and features refunded); its pending requests are cancelled; its rolls are void |

The turn's **main event** is its table speech if there is one, otherwise its action, then its note to the DM, then its whisper. A response to a whisper or a private note goes only to that audience, as with `/correct` today.

`/accept <id>`, `/correct <id> <text>` and `/reject <id>` still take an explicit id for any earlier player event. `/reject <id>` on an older turn only marks the events and cancels requests; it cannot refund state.

### Interrupts and the always-live input

- **The terminal runs the engine on a worker thread.** The input line (prompt_toolkit, with `patch_stdout`) stays live, so output scrolls above it while the DM types.
- **Input typed while a player is thinking** is queued and handled at the next **safe point**, i.e. after the current model call returns:
  - **`/stop`:** discard the in-flight turn and end the round.
  - **`/reject [why]`:** discard the in-flight turn, as a rejection, and wait for the DM.
  - **`/pause`:** keep the in-flight turn, then wait for the DM's response as normal. Only useful in `flow` pacing, since step pacing always waits.
  - **plain text:** treated as the DM's response to the turn in flight, applied as soon as it lands.
  - **other commands:** run at the safe point, in order.
- **The thinking indicator names the player** and shows the round: `Round: Vex ✓ · Pip … · Seren · Brannoc`.
- **Ctrl-C** saves the session and quits, after one confirmation.

Engine calls stay single-threaded: only the worker thread touches the engine, and the UI only enqueues input and renders events.

### Footer bar

prompt_toolkit's `bottom_toolbar` is refreshed whenever the state changes.

| Context | Footer |
| ------- | ------ |
| Idle | `narrate · /to <pc> · /check · /combat start · /status · /secrets · /help` |
| Player thinking | `Round: … │ /stop · /reject · type to reply when they finish` |
| Awaiting a response for a player | `<Name> ▸ reply (accepts) · /accept · /correct <text> · /reject [why] · /check … req N · /stop` |
| Round complete | `narrate · /more · /status · /help` |
| Combat, NPC turn | `narrate the NPC · /damage · /condition · /next` |

### Player prompts

Rejected events render with `[rejected by the DM — it did not happen]`, and the DM's reject message reads `[DM rejects <Name>'s "…"] That doesn't happen. <why>`, like corrections today. DM replies posted by plain text render as `[DM, replying to <Name>] …`.

## Testing

- **Engine state machine** (headless, `ScriptedClient`):
  - narration runs exactly one player
  - an empty response accepts silently: it advances and posts nothing
  - plain text, `/accept`, `/correct` and `/reject` each advance to the next player
  - `/reject` refunds a slot spent by a cast and cancels the turn's request
  - other commands don't advance
  - `/more` starts a pass; `/stop` ends the round
  - combat turns wait for a response before `/next`
  - `flow` pacing behaves as today, so the existing tests pass unchanged with `pacing = "flow"`
- **Interrupt queue:** a fake slow client and a fake UI queue prove that `/stop` and `/reject` discard the in-flight turn, and that queued plain text becomes the response to the turn in flight.
- **Footer:** the context-to-text function, tested per state.
- **Manual:** a live run on the Auction, typing `/stop` mid-thought.

## Left to the builder

- Exact footer wording and styling.
- Whether the worker thread lives in the UI or a small runner module.
- How the main event is shown in the awaiting prompt (for example a one-line echo of what the player did).

## Resolutions from the builder check (designer's calls)

1. **Refunds reverse the turn's own changes; they don't roll back snapshots.** The turn record stores exactly what the turn changed (spell slots spent by level, feature uses, the concentration value before) and `/reject` reverses just those. So `/damage` or anything else the DM did in between is untouched, and `/undo` in between can't break it. State-changing commands stay allowed while a turn is waiting.
2. **A pass needs no response.** A turn with no speech, whisper, note or action (a pass, or a thought only) shows as a dim `Seren passes.` and play moves straight on to the next player. Incapacitated players are skipped the same way. "Narration runs one player" therefore means one player *with something to say*; the engine keeps going until a turn has content or the pass ends. This follows the owner's rule that DM responses are for player input, and avoids a firehose of "X passes".
3. **`/reject` while a player is thinking skips that player.** The discarded reply is never logged. A DM-only note says `Pip's turn skipped (rejected before it landed)`, and play moves on to the next player. `/stop` does the same but ends the round. `/reject` after a turn has landed works as in the table above.
4. **Other player decisions:**
   - `/react` is a turn like any other, and waits for a response.
   - **End-of-round combat chatter is off in step pacing** (it's the firehose); it stays in `flow`.
   - `/next` with nothing waiting behaves exactly as today; `/next` while a PC's turn is waiting says that turn needs a response first.
5. **Explicit event ids are written `#N`** (`/accept #20`, `/correct #20 …`, `/reject #20`), matching the `#20` the DM sees on screen. Without `#`, the text is the reply to the waiting turn, so `/correct 3 goblins, not 2` is unambiguous. This breaks the #24 syntax, which is fine before release; the docs and tests are updated.
