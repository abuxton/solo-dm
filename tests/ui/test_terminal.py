from types import SimpleNamespace

from rich.console import Console

from solo_dm.events import Channel, EventLog
from solo_dm.ui.terminal import TerminalUI, render_for_dm


def _log() -> EventLog:
    log = EventLog()
    log.append(Channel.TABLE, "dm", "Night falls.")  # 1
    log.append(
        Channel.WHISPER, "vex", "WHISPER-TEXT", recipients={"vex", "pip"}, data={"to": ["pip"]}
    )  # 2
    log.append(Channel.THOUGHT, "pip", "THOUGHT-TEXT", recipients={"pip"})  # 3
    log.append(Channel.TABLE, "brannoc", "Hold the line.")  # 4
    return log


def _ui(hidden: bool = True) -> tuple[TerminalUI, Console, EventLog]:
    log = _log()
    console = Console(record=True, width=120, color_system=None)
    ui = TerminalUI(SimpleNamespace(log=log), console, secrets_hidden=hidden)
    return ui, console, log


def test_masked_render_hides_content() -> None:
    log = _log()
    w = render_for_dm(log.get(2), True, set()).plain
    assert "🔒 #2" in w and "Vex whispered to Pip" in w and "WHISPER-TEXT" not in w
    t = render_for_dm(log.get(3), True, set()).plain
    assert "🔒 #3" in t and "Pip had a private thought" in t and "THOUGHT-TEXT" not in t
    assert "Night falls." in render_for_dm(log.get(1), True, set()).plain


def test_visible_mode_shows_content() -> None:
    log = _log()
    w = render_for_dm(log.get(2), False, set()).plain
    assert "#2" in w and "WHISPER-TEXT" in w and "Vex → Pip" in w
    assert '"Hold the line."' in render_for_dm(log.get(4), False, set()).plain


def test_reveal_one_and_all() -> None:
    ui, console, _ = _ui()
    assert ui.handle_display_command("/reveal 2")
    out = console.export_text()
    assert "WHISPER-TEXT" in out and "THOUGHT-TEXT" not in out
    assert 2 in ui.revealed
    ui.handle_display_command("/reveal all")
    assert "THOUGHT-TEXT" in console.export_text()
    assert ui.revealed == {2, 3}


def test_reveal_bad_id() -> None:
    ui, console, _ = _ui()
    ui.handle_display_command("/reveal 99")
    assert "no event #99" in console.export_text()


def test_secrets_toggle_mid_session() -> None:
    ui, console, log = _ui(hidden=True)
    ui.on_event(log.get(2))
    assert "WHISPER-TEXT" not in console.export_text(clear=True)
    ui.handle_display_command("/secrets visible")
    assert ui.secrets_hidden is False
    ui.on_event(log.get(3))
    assert "THOUGHT-TEXT" in console.export_text(clear=True)
    ui.handle_display_command("/secrets hidden")
    assert ui.secrets_hidden is True


def test_display_commands_not_sent_to_engine() -> None:
    ui, _, _ = _ui()
    assert ui.handle_display_command("/secrets visible") is True
    assert ui.handle_display_command("/reveal all") is True
    assert ui.handle_display_command("/check perception") is False
    assert ui.handle_display_command("Night falls.") is False


from solo_dm.engine.engine import EngineStatus  # noqa: E402
from solo_dm.ui.terminal import footer_text  # noqa: E402


def st(mode: str, current: str | None = None, players=None, combat: bool = False) -> EngineStatus:  # noqa: ANN001
    return EngineStatus(mode, current, players or [], combat)


def test_footer_texts_per_mode() -> None:
    assert footer_text(st("idle")).startswith("narrate")
    assert "/combat start" in footer_text(st("idle"))
    think = footer_text(
        st("thinking", "Pip", [("Vex", "done"), ("Pip", "thinking"), ("Seren", "next")])
    )
    assert "Vex ✓" in think and "Pip …" in think and "Seren" in think
    assert "/stop" in think and "/reject" in think
    wait = footer_text(st("awaiting", "Vex"))
    assert wait.startswith("Vex ▸ Enter accepts") and "/correct" in wait and "/reject" in wait
    assert "/more" in footer_text(st("round_complete"))
    assert "/next" in footer_text(st("combat_npc", "gnome", combat=True))
    assert "/next" in footer_text(st("idle", combat=True))


class FakeEngine:
    def __init__(self, mode: str = "idle", busy: bool = False) -> None:
        self.log = _log()
        self.ended = False
        self.busy = busy
        self.mode = mode
        self.interrupts: list[str] = []

    def status(self) -> EngineStatus:
        return st(self.mode)

    def interrupt(self, kind: str) -> None:
        self.interrupts.append(kind)


def _ui_for(engine: FakeEngine, ask=None) -> TerminalUI:  # noqa: ANN001
    return TerminalUI(engine, Console(record=True, color_system=None), ask=ask)


def test_route_input_interrupts_while_busy() -> None:
    eng = FakeEngine("thinking", busy=True)
    ui = _ui_for(eng)
    assert ui.route_input("/stop") == "interrupt"
    assert ui.route_input("/reject not now") == "interrupt"
    assert eng.interrupts == ["stop", "skip"]
    assert ui.inbox.empty()


def test_route_input_queues_text_and_commands() -> None:
    eng = FakeEngine("thinking", busy=True)
    ui = _ui_for(eng)
    assert ui.route_input("Nice try, Vex.") == "queued"
    assert ui.route_input("/check perception vex") == "queued"
    assert [ui.inbox.get(), ui.inbox.get()] == ["Nice try, Vex.", "/check perception vex"]


def test_empty_line_queued_only_when_awaiting() -> None:
    assert _ui_for(FakeEngine("idle")).route_input("") == "ignored"
    assert _ui_for(FakeEngine("thinking", busy=True)).route_input("") == "ignored"
    ui = _ui_for(FakeEngine("awaiting"))
    assert ui.route_input("") == "queued" and ui.inbox.get() == ""


def test_display_commands_not_queued() -> None:
    ui = _ui_for(FakeEngine("awaiting"))
    assert ui.route_input("/secrets visible") == "display"
    assert ui.route_input("/reveal all") == "display"
    assert ui.inbox.empty()


def test_ctrl_c_confirm_saves_and_quits() -> None:
    ui = _ui_for(FakeEngine("idle"), ask=lambda prompt: "y")
    assert ui.confirm_quit() is True
    assert ui.inbox.get() == "/end"
    no = _ui_for(FakeEngine("idle"), ask=lambda prompt: "n")
    assert no.confirm_quit() is False and no.inbox.empty()

    def boom(prompt: str) -> str:
        raise KeyboardInterrupt

    assert _ui_for(FakeEngine("idle"), ask=boom).confirm_quit() is False


def test_render_correction_and_confirmation() -> None:
    log = _log()
    c = log.append(Channel.TABLE, "dm", "The hinges are rusted.", data={"corrects": 4})
    a = log.append(Channel.TABLE, "dm", "", data={"accepts": 4})
    assert "DM (correcting #4): The hinges are rusted." in render_for_dm(c, True, set()).plain
    assert "DM (confirms #4)" in render_for_dm(a, True, set()).plain
