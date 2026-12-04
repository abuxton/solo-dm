"""Terminal front end: one scrolling chat, coloured by channel and speaker, with masking."""

from __future__ import annotations

import queue
import re
import threading
import zlib
from typing import Any

from rich.console import Console
from rich.text import Text

from solo_dm.events import Channel, Event, masked_for_dm

PALETTE = ["cyan", "magenta", "green", "yellow", "bright_blue", "bright_red", "bright_cyan"]
CHANNEL_STYLE = {
    Channel.WHISPER: "italic",
    Channel.THOUGHT: "dim italic",
    Channel.TO_DM: "italic",
    Channel.DM_WHISPER: "italic bold",
    Channel.ROLL: "bold",
    Channel.ACTION: "",
    Channel.SYSTEM: "dim",
}


def _who(name: str) -> str:
    return {"dm": "DM", "engine": "Engine"}.get(name, name.title())


def _colour(name: str) -> str:
    if name in ("dm", "engine"):
        return "bold white"
    return PALETTE[zlib.crc32(name.encode()) % len(PALETTE)]


def _to(event: Event) -> list[str]:
    return event.data.get("to") or sorted((event.recipients or set()) - {event.author})


def render_for_dm(event: Event, secrets_hidden: bool, revealed: set[int]) -> Text:
    who = _who(event.author)
    if masked_for_dm(event, secrets_hidden, revealed):
        if event.channel == Channel.WHISPER:
            what = f"{who} whispered to {', '.join(_who(t) for t in _to(event))}"
        else:
            what = f"{who} had a private thought"
        return Text(f"🔒 #{event.id}  {what}", style="dim")

    line = Text(f"#{event.id} ", style="dim")
    style = CHANNEL_STYLE.get(event.channel, "")
    match event.channel:
        case Channel.TABLE if "rejects" in event.data:
            line.append(f"DM (rejects #{event.data.get('target')}): ", style="bold white")
            line.append(event.text)
        case Channel.TABLE if "responds_to" in event.data:
            line.append(f"DM → {_who(event.data.get('target_author', ''))}: ", style="bold white")
            line.append(event.text)
        case Channel.TABLE if "corrects" in event.data:
            line.append(f"DM (correcting #{event.data['corrects']}): ", style="bold white")
            line.append(event.text)
        case Channel.TABLE if "accepts" in event.data:
            line.append(f"DM (confirms #{event.data['accepts']})", style="bold white")
            if event.text:
                line.append(f": {event.text}")
        case Channel.TABLE:
            line.append(f"{who}: ", style=_colour(event.author))
            line.append(event.text if event.author == "dm" else f'"{event.text}"')
        case Channel.WHISPER:
            line.append(
                f"{who} → {', '.join(_who(t) for t in _to(event))} (whisper): ",
                style=_colour(event.author),
            )
            line.append(event.text, style=style)
        case Channel.THOUGHT:
            line.append(f"{who} (thought): ", style=_colour(event.author))
            line.append(event.text, style=style)
        case Channel.TO_DM:
            line.append(f"{who} → DM: ", style=_colour(event.author))
            line.append(event.text, style=style)
        case Channel.DM_WHISPER:
            names = ", ".join(_who(t) for t in sorted(event.recipients or []))
            line.append(f"DM → {names}: ", style="bold white")
            line.append(event.text, style=style)
        case Channel.ROLL:
            private = "" if event.recipients is None else " (private)"
            line.append(f"🎲 {event.text}{private}", style=style)
        case Channel.ACTION:
            private = "" if event.recipients is None else " (private)"
            line.append(f"» {event.text}{private}", style=_colour(event.author))
        case _:
            line.append(f"· {event.text}", style=style)
    return line


def footer_text(status: Any) -> str:
    """The command hints for the DM's current situation (shown under the input line)."""
    mark = {"done": "✓", "waiting": "✓", "thinking": "…", "next": ""}
    if status.mode == "thinking":
        names = " · ".join(f"{n} {mark[s]}".strip() for n, s in status.players)
        who = f"Round: {names}" if names else f"{status.current} is thinking…"
        return f"{who} │ /stop · /reject · type to reply when they finish"
    if status.mode == "awaiting":
        return (
            f"{status.current} ▸ Enter accepts · reply · /accept · /correct <text> · "
            "/reject [why] · /check … req N · /stop"
        )
    if status.mode == "round_complete":
        return "Round complete ▸ narrate · /more · /stop · /status · /help"
    if status.mode == "combat_npc":
        return f"{status.current}'s turn ▸ narrate it · /damage · /condition · /next"
    if status.in_combat:
        return "Combat ▸ /next · /damage · /heal · /deathsave · /combat end · /status"
    return "narrate · /to <pc> · /check · /combat start · /status · /secrets · /help"


class TerminalUI:
    def __init__(
        self,
        engine: Any,
        console: Console | None = None,
        secrets_hidden: bool = True,
        ask: Any = None,
    ):
        self.engine = engine
        self.ask = ask or (lambda prompt: input(prompt))
        self.console = console or Console()
        self.secrets_hidden = secrets_hidden
        self.revealed: set[int] = set()
        self.inbox: queue.Queue[tuple[str, str | None] | None] = queue.Queue()

    # -- callbacks the engine calls ----------------------------------------------
    def on_event(self, event: Event) -> None:
        self.console.print(render_for_dm(event, self.secrets_hidden, self.revealed))

    def on_thinking(self, name: str) -> None:
        """Who is thinking is shown in the footer, which refreshes on its own."""

    # -- display commands ---------------------------------------------------------
    def handle_display_command(self, text: str) -> bool:
        parts = text.strip().split()
        if not parts or parts[0].lower() not in ("/secrets", "/reveal"):
            return False
        cmd, args = parts[0].lower(), [p.lower() for p in parts[1:]]
        if cmd == "/secrets":
            if args not in (["hidden"], ["visible"]):
                self.console.print("usage: /secrets hidden|visible", style="dim")
                return True
            self.secrets_hidden = args[0] == "hidden"
            self.console.print(f"· Secrets are now {args[0]}.", style="dim")
            return True
        log = self.engine.log
        if args == ["all"]:
            masked = [e for e in log.all() if masked_for_dm(e, True, self.revealed)]
            for e in masked:
                self.revealed.add(e.id)
                self.console.print(render_for_dm(e, False, self.revealed))
            if not masked:
                self.console.print("· Nothing left to reveal.", style="dim")
            return True
        if len(args) != 1 or not args[0].lstrip("#").isdigit():
            self.console.print("usage: /reveal <id>|all", style="dim")
            return True
        eid = int(args[0].lstrip("#"))
        try:
            event = log.get(eid)
        except KeyError:
            self.console.print(f"· no event #{eid}", style="dim")
            return True
        self.revealed.add(eid)
        self.console.print(render_for_dm(event, False, self.revealed))
        return True

    # -- input routing -------------------------------------------------------------
    def route_input(self, text: str) -> str:
        """Decide what a line typed by the DM does: display, interrupt, queue or nothing."""
        if self.handle_display_command(text):
            return "display"
        stripped = text.strip()
        low = stripped.lower()
        target = None
        if self.engine.busy:
            if low == "/end":
                self.engine.interrupt("stop")
                self.console.print(
                    "· Saving once the current player finishes thinking…", style="dim"
                )
                self.inbox.put((text, None))
                return "queued"
            if low == "/stop" or low.startswith("/stop "):
                if self.engine.interrupt("stop"):
                    return "interrupt"
            elif (low == "/reject" or low.startswith("/reject ")) and not re.match(
                r"/reject #\d", low
            ):
                if self.engine.interrupt("skip"):
                    return "interrupt"
            elif not stripped:
                return "ignored"  # an idle Enter must not accept a turn not yet seen
            elif not low.startswith("/") or re.match(r"/(accept|correct)( |$)(?!#)", low):
                # A reply typed while a player thinks is meant for that player's turn.
                status = self.engine.status()
                if status.mode == "thinking" and status.current:
                    target = status.current.lower()
        if not stripped and self.engine.status().mode != "awaiting":
            return "ignored"
        self.inbox.put((text, target))
        return "queued"

    def footer(self) -> str:
        try:
            return footer_text(self.engine.status())
        except Exception:  # the worker changed state mid-read; the next refresh will be right
            return "narrate · /help"

    def confirm_quit(self) -> bool:
        try:
            answer = self.ask("Save and quit? (y/n) ")
        except (KeyboardInterrupt, EOFError):
            answer = "n"
        if answer.strip().lower().startswith("y"):
            if self.engine.busy and self.engine.interrupt("stop"):
                self.console.print(
                    "· Saving once the current player finishes thinking…", style="dim"
                )
            self.inbox.put(("/end", None))
            return True
        self.console.print("· Carrying on.", style="dim")
        return False

    # -- loop -----------------------------------------------------------------------
    def wait_for_worker(self, worker: threading.Thread) -> bool:
        """Wait for the engine to finish (and save). A second Ctrl-C quits without waiting."""
        interrupted = False
        while worker.is_alive():
            try:
                worker.join(timeout=1)
            except KeyboardInterrupt:
                if interrupted:
                    self.console.print("· Quitting without waiting for the save.", style="bold red")
                    return False
                interrupted = True
                self.console.print(
                    "· Still saving — press Ctrl-C again to quit without saving.", style="dim"
                )
        return True

    def _worker(self) -> None:
        while True:
            item = self.inbox.get()
            if item is None:
                return
            text, target = item
            try:
                self.engine.handle(text, for_player=target) if target else self.engine.handle(text)
            except Exception as exc:  # never let the worker die silently
                self.console.print(f"· Engine error: {exc}", style="bold red")
            if self.engine.ended:
                return

    def run(self) -> None:
        from prompt_toolkit import PromptSession
        from prompt_toolkit.history import InMemoryHistory
        from prompt_toolkit.patch_stdout import patch_stdout

        session: PromptSession = PromptSession(history=InMemoryHistory())
        self.ask = lambda prompt: session.prompt(prompt)
        worker = threading.Thread(target=self._worker, name="solo-dm-engine", daemon=True)
        worker.start()
        with patch_stdout(raw=True):
            while worker.is_alive() and not self.engine.ended:
                try:
                    text = session.prompt(
                        "DM ▸ ",
                        bottom_toolbar=self.footer,
                        refresh_interval=0.5,
                    )
                except KeyboardInterrupt:
                    if self.confirm_quit():
                        break
                    continue
                except EOFError:
                    self.inbox.put(("/end", None))
                    break
                self.route_input(text)
                if text.strip().lower() == "/end":
                    break
            self.wait_for_worker(worker)
        self.inbox.put(None)
