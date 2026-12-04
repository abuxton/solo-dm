# DM Step Pacing Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The DM responds to each AI player turn before play moves on: Enter accepts, text replies, or `/accept`, `/correct` or `/reject`. Typed slash commands interrupt players mid-thought, and a context-sensitive footer bar lists what can be done next.

**Architecture:** The engine gains an explicit round state machine (`RoundState`) driven by `Engine.handle()`, plus a thread-safe `Engine.interrupt()` checked at safe points. Action resolution returns a `TurnResult` recording exactly what each turn changed, so `/reject` can reverse it. The terminal runs the engine on one worker thread behind an input queue, while the main thread keeps a prompt_toolkit input line and footer live. `pacing = "flow"` keeps today's behaviour for the bake-off and headless runs.

**Tech Stack:** Python 3.13, existing dependencies only (prompt_toolkit `PromptSession` with `bottom_toolbar` and `patch_stdout`; `threading` and `queue` from the standard library).

**Spec:** `docs/superpowers/specs/2026-12-04-dm-step-pacing-design.md`

## Global Constraints

- No new dependencies.
- `[table] pacing` accepts `"step"` (default) or `"flow"`. Every existing behaviour is unchanged under `"flow"`, and the existing engine tests run with `pacing="flow"`.
- An empty Enter on an awaiting turn **accepts silently**. On idle it does nothing.
- Explicit event ids in `/accept`, `/correct` and `/reject` are written `#N`. Bare text is the reply to the awaiting turn.
- Only the worker thread calls `Engine.handle()`. The UI thread may call only `Engine.interrupt()` and `Engine.status()`.
- Visibility rules are unchanged: replies, corrections and rejections reach exactly the audience of the event they answer.

## Review Focus

1. **The DM types a command while nothing is awaiting** (e.g. `/reject` with no turn, `/accept` with no turn). Expect a one-line system hint, and no state change. Test in Task 3.
2. **`/reject` after the DM changed state in between** (`/damage`, then reject a cast). Only the turn's own slot and concentration changes are reversed. Test in Task 1.
3. **`/stop` or `/reject` arrives while the model call is in flight.** The landed reply is discarded and never logged, and the round ends (`/stop`) or moves on (`/reject`). Test in Task 4.
4. **Every remaining player passes.** The round completes without leaving the DM stuck awaiting a pass. Test in Task 3.
5. **Ctrl-C at any point** (idle, thinking, awaiting). Expect a "Save and quit?" confirmation, never a traceback. Test in Task 5.

---

### Task 1: `TurnResult` and exact refunds

**Files:**

- Modify: `src/solo_dm/engine/actions.py`, `src/solo_dm/state.py`, `src/solo_dm/engine/engine.py` (callers), `tests/engine/test_actions.py`
- Test: `tests/engine/test_actions.py`, `tests/test_state.py`

**Interfaces:**

- Produces: `TurnResult` (dataclass) with:
  - `author: str`
  - `event_ids: list[int]`
  - `main_event_id: int | None` (in priority order: the TABLE `say`, then the ACTION, then the TO_DM note, then the first whisper)
  - `requests: list[PendingRequest]`
  - `slots_spent: list[int]`
  - `concentration_before: str | None`
  - `concentration_changed: bool`
  - `has_content: bool` (true if there is any say, whisper, to_dm or non-`none` action, and it isn't a pass)
- `reply_to_events(...) -> TurnResult`, replacing `list[PendingRequest]`. `Engine._apply` uses `.requests`.
- Produces in `state.py`: `GameState.refund_slot(name, level) -> str` (undoable; adds one slot, never above the sheet's maximum).
- Produces in `actions.py`: `reverse_turn(turn: TurnResult, state: GameState) -> list[str]`, which refunds each slot in `slots_spent` and, if `concentration_changed`, restores `concentration_before` with `set_concentration`. Returns the descriptions.

- [ ] **Step 1: Write failing tests.**
  - `test_turn_result_records_events_and_main_event`: say plus action, so the main event is the TABLE event and `event_ids` holds every event posted.
  - `test_turn_result_main_event_falls_back_to_action`
  - `test_pass_turn_has_no_content`
  - `test_cast_records_slot_and_concentration` (Hold Person fixture from `test_concentration_replaces_previous`)
  - `test_reverse_turn_refunds_only_that_turn`: cast Burning Hands (slot 1 from 4 to 3), then `state.damage("tess", 5)`, then `reverse_turn`. Expect slot 1 back to 4 and Tess's HP still reduced.
  - `test_refund_slot_capped_at_max`
  - Update existing action tests to read `.requests`.
- [ ] **Step 2:** Run `uv run pytest tests/engine/test_actions.py tests/test_state.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4:** Run `uv run pytest -q`. Expected: PASS (the full suite, since callers changed).
- [ ] **Step 5: Commit** `feat: TurnResult records what each player turn changed, with exact reversal`.

### Task 2: Command syntax: `#id`, `/reject`, `/more`, `/stop`

**Files:**

- Modify: `src/solo_dm/engine/commands.py`, `tests/engine/test_commands.py`, `docs/playing.md` (syntax only; full docs in Task 6)

**Interfaces:**

- `/accept [#N] [text]` → `{"id": int | None, "text": str | None}`
- `/correct [#N] <text>` → same; text required
- `/reject [#N] [why]` → same
- `/more` → `{}`; `/stop` → `{}`
- A bare number is text, not an id: `/correct 3 goblins, not 2` gives `{"id": None, "text": "3 goblins, not 2"}`.

- [ ] **Step 1: Write failing tests.** `test_accept_without_id`, `test_accept_with_hash_id`, `test_correct_bare_number_is_text`, `test_correct_requires_text`, `test_reject_optional_why`, `test_more_and_stop`. Update `test_correct_and_accept_grammar` from #24 to the `#N` form.
- [ ] **Step 2:** Run `uv run pytest tests/engine/test_commands.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement**, adding the `USAGE` entries.
- [ ] **Step 4:** Run the tests again. Expected: PASS. Engine tests that use `/accept {id}` must move to `#{id}` in this task.
- [ ] **Step 5: Commit** `feat: #id syntax for accept/correct/reject; /reject, /more, /stop commands`.

### Task 3: Engine step state machine

**Files:**

- Modify: `src/solo_dm/config.py` (`TableSettings.pacing: Literal["step","flow"] = "step"`), `src/solo_dm/engine/engine.py`, `src/solo_dm/player/prompt.py`, `src/solo_dm/ui/terminal.py` (render the new DM events only), `solo-dm.toml.example`, `scenarios/example/solo-dm.toml`
- Modify: `tests/engine/test_engine.py` (the `make()` helper defaults to `pacing="flow"`)
- Create: `tests/engine/test_step_pacing.py`

**Interfaces:**

- `RoundState` (dataclass in `engine.py`):
  - `kind: Literal["talk","react","combat"]`
  - `responders: list[str]`
  - `queue: list[str]`
  - `situation: str`
  - `pass_no: int`
  - `awaiting: TurnResult | None`
- `Engine.round: RoundState | None`
- `Engine.status() -> EngineStatus`, a frozen dataclass:
  - `mode: Literal["idle","thinking","awaiting","round_complete","combat_npc"]`
  - `current: str | None` (display name)
  - `players: list[tuple[str, str]]` (pairs of display name and `"done"`, `"thinking"`, `"waiting"` or `"next"`)
  - `in_combat: bool`
- Step-mode `handle(text)`:
  - **When awaiting:**
    - `""` accepts silently and advances
    - plain text posts a reply (TABLE from `dm` to the turn's main event audience, with `data={"responds_to": id, "target_author", "target_text"}`) and advances
    - `/accept`, `/correct` and `/reject` with no id act on the awaiting turn and advance
    - `/stop` ends the round
    - anything else dispatches and does not advance
  - **Advancing** pops players from the queue and runs `_decide` and `_apply`:
    - a turn without content posts a SYSTEM line `<Name> passes.` and continues
    - incapacitated players are skipped
    - the first turn with content sets `awaiting`
    - an empty queue posts SYSTEM `Round complete — narrate, or /more for another pass.` and sets mode `round_complete`
  - **`/more`** starts a new pass over `responders` with the reacting situation.
  - **`/react`** runs a one-player round of kind `react`.
- **`/reject` on the awaiting turn:**
  - posts TABLE `dm` "That doesn't happen." plus the reason, to the main event's audience, with `data={"rejects": event_ids, "target_author", "target_text"}`
  - calls `reverse_turn`
  - removes the turn's requests from `pending`
  - advances
- **`/reject #N`** marks events and cancels requests, without refunds.
- **Combat:**
  - a PC's turn sets `awaiting`
  - `/next` while awaiting gives SYSTEM `Respond to <Name>'s turn first (Enter accepts).` and nothing changes
  - there is no end-of-round chatter in step mode
- **Flow mode:** exactly today's code paths.
- **`prompt.py`:**
  - events in any `rejects` list get the note `[rejected by the DM — it did not happen]`
  - a reject event renders as `[DM rejects <Name>'s "…"] …`
  - a reply event renders as `[DM, replying to <Name>] …`
- **`terminal.py`:** `#id DM (rejects #41): …` and `#id DM → <Name>: …` for replies.

- [ ] **Step 1: Write failing tests** in `test_step_pacing.py`, using `make(pacing="step")` and `ScriptedClient`:
  - `test_narration_runs_first_player_with_content_then_waits` (two scripted passes then a say: three calls, `status().mode == "awaiting"`, and the two `passes.` lines are posted)
  - `test_enter_accepts_silently_and_advances` (no new TABLE event, next player's call made)
  - `test_plain_text_is_reply_to_that_player` (TABLE `dm` with `responds_to` equal to the main event, recipients matching the main event's)
  - `test_accept_and_correct_default_to_awaiting_turn`
  - `test_reject_refunds_and_cancels` (cast and check request; reject; slot refunded; pending empty; the original marked in the next player's prompt)
  - `test_other_commands_do_not_advance` (`/status` while awaiting; no new model call)
  - `test_round_complete_then_more_and_stop`
  - `test_all_remaining_players_pass_completes_round`
  - `test_commands_without_awaiting_turn_hint` (`/reject` while idle gives a SYSTEM hint)
  - `test_react_waits_for_response`
  - `test_combat_pc_turn_waits_and_next_blocked`
  - `test_flow_mode_unchanged` (a smoke test: `make(pacing="flow")` and the old talk-round call counts)
  - `test_prompt_marks_rejected_events` (in `tests/player/test_prompt.py`)
- [ ] **Step 2:** Run `uv run pytest tests/engine/test_step_pacing.py tests/player/test_prompt.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4:** Run `uv run pytest -q`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: step pacing — the DM responds to each player turn`.

### Task 4: Interrupts at safe points

**Files:**

- Modify: `src/solo_dm/engine/engine.py`
- Test: `tests/engine/test_step_pacing.py`

**Interfaces:**

- `Engine.interrupt(kind: Literal["stop","skip"]) -> None` is thread-safe (it sets a field guarded by a `threading.Lock`). It's checked in `_decide` right after the model returns, before `_apply`:
  - **`skip`** discards the reply (nothing logged), posts SYSTEM `<Name>'s turn skipped (rejected before it landed).` and advances to the next player.
  - **`stop`** discards the reply and ends the round with SYSTEM `Round stopped.`
  - The flag is cleared once it has been handled.
- `Engine.busy: bool` is true while a model call is in flight, and `status().mode == "thinking"` then.

- [ ] **Step 1: Write failing tests**, using a client whose `generate` calls `engine.interrupt(...)` before returning a valid reply, which simulates the DM typing mid-call:
  - `test_stop_mid_call_discards_and_ends_round`: no TABLE from that player; `round is None`.
  - `test_skip_mid_call_moves_to_next_player`: the next player's call is made.
  - `test_interrupt_when_idle_is_ignored`
  - `test_status_thinking_while_busy`: a client that records `engine.status().mode` during `generate`.
- [ ] **Step 2:** Run the tests. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4:** Run `uv run pytest -q`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: slash interrupts — stop or skip a player mid-thought`.

### Task 5: Live input line, worker thread and footer bar

**Files:**

- Modify: `src/solo_dm/ui/terminal.py`, `src/solo_dm/cli.py` (unchanged wiring)
- Test: `tests/ui/test_terminal.py`

**Interfaces:**

- `footer_text(status: EngineStatus) -> str`, a pure function with the texts from the spec's footer table:
  - **thinking:** `Round: Vex ✓ · Pip … · Seren · Brannoc │ /stop · /reject · type to reply when they finish`
  - **awaiting:** `<Name> ▸ Enter accepts · reply · /accept · /correct <text> · /reject [why] · /check … req N · /stop`
  - **idle, round complete and combat_npc:** as in the spec table
- `TerminalUI.route_input(text: str) -> str` returns what it did (`"display"`, `"interrupt"`, `"queued"` or `"ignored"`):
  - display commands are handled locally
  - while `engine.busy`, `/stop` becomes `engine.interrupt("stop")` and `/reject…` becomes `engine.interrupt("skip")`
  - any other text (including plain text and other commands) is put on `self.inbox` (a `queue.Queue`)
  - an empty line while idle is ignored; an empty line while awaiting is queued (it accepts)
- `TerminalUI.run()`:
  - starts one daemon worker thread that loops `engine.handle(inbox.get())`
  - the main thread loops `PromptSession.prompt("DM ▸ ", bottom_toolbar=lambda: footer_text(engine.status()), refresh_interval=0.5)` inside `patch_stdout()`
  - Ctrl-C asks "Save and quit? (y/n)"; `y` queues `/end`, waits for the worker and exits
  - EOF does the same without asking
  - the loop ends when `engine.ended`
- Remove the old `handle_line` and `KeyboardInterrupt` path, and update its tests to `route_input`.

- [ ] **Step 1: Write failing tests:**
  - `test_footer_texts_per_mode` (one assertion per mode)
  - `test_route_input_interrupts_while_busy` (a fake engine with `busy=True` records the `interrupt` kinds)
  - `test_route_input_queues_text_and_commands`
  - `test_empty_line_queued_only_when_awaiting`
  - `test_display_commands_not_queued`
  - `test_ctrl_c_confirm_saves_and_quits` (inject the `ask` function, as today)
- [ ] **Step 2:** Run `uv run pytest tests/ui -q`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4:** Run `uv run pytest -q`. Expected: PASS. Then a manual check: `make play ARGS='--scenario scenarios/example --variant heist-watch'`. Narrate, watch one player land and the footer change, press Enter to accept, type `/stop` while the next player is thinking, then Ctrl-C and `y`. Expected: no tracebacks, and the session saved.
- [ ] **Step 5: Commit** `feat: live input line with footer bar; engine runs on a worker thread`.

### Task 6: Bake-off on flow pacing, docs, and Auction validation

**Files:**

- Modify: `src/solo_dm/bakeoff.py` (copy settings with `table.pacing = "flow"`), `tests/test_bakeoff.py`, `docs/playing.md`, `README.md`

- [ ] **Step 1: Write a failing test:** `test_bakeoff_forces_flow_pacing` (settings with `pacing="step"`; the run still completes with the scripted scene and no input).
- [ ] **Step 2:** Run it. Expected: FAIL (the step engine waits forever, or the scripted lines don't advance).
- [ ] **Step 3: Implement.** Rewrite the "How a turn works" section of `docs/playing.md` for step pacing: Enter, reply, `/accept`, `/correct`, `/reject`, `/more`, `/stop`, `#id`, typing while players think, the footer, and Ctrl-C. Add `pacing` to the settings docs and one line to the README.
- [ ] **Step 4:** Run `make lint test`. Expected: PASS. Then a scripted Auction validation run (as on #20) in **step** mode: a script feeds `""`, a reply, `/accept`, `/correct …` and `/reject …` responses in turn. Expected: no errors, the reject refunds, and the session saves.
- [ ] **Step 5: Commit** `docs: step pacing guide; bake-off pinned to flow pacing`.
