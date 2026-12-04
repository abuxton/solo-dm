"""Terminal front end: one scrolling chat, coloured by channel and speaker, with masking."""

from __future__ import annotations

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
        self._status = None

    # -- callbacks the engine calls ----------------------------------------------
    def on_event(self, event: Event) -> None:
        self._stop_status()
        self.console.print(render_for_dm(event, self.secrets_hidden, self.revealed))

    def on_thinking(self, name: str) -> None:
        self._stop_status()
        self._status = self.console.status(f"{name} is thinking…", spinner="dots")
        self._status.start()

    def _stop_status(self) -> None:
        if self._status is not None:
            self._status.stop()
            self._status = None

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

    # -- loop -----------------------------------------------------------------------
    def _confirm_end(self) -> None:
        self._stop_status()
        try:
            answer = self.ask("End session? (y/n) ")
        except (KeyboardInterrupt, EOFError):
            answer = "n"
        if answer.strip().lower().startswith("y"):
            self.engine.handle("/end")
        else:
            self.console.print("· Carrying on. Back to you, DM.", style="dim")

    def handle_line(self, text: str) -> None:
        if self.handle_display_command(text):
            return
        try:
            self.engine.handle(text)
        except KeyboardInterrupt:
            self._stop_status()
            self.console.print("· Interrupted.", style="dim")
            self._confirm_end()

    def run(self) -> None:
        from prompt_toolkit import PromptSession
        from prompt_toolkit.history import InMemoryHistory

        session: PromptSession = PromptSession(history=InMemoryHistory())
        self.ask = lambda prompt: session.prompt(prompt)
        while not self.engine.ended:
            try:
                text = session.prompt("DM ▸ ")
            except KeyboardInterrupt:
                self._confirm_end()
                continue
            except EOFError:
                self.engine.handle("/end")
                break
            self.handle_line(text)
        self._stop_status()
