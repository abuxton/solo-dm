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


def test_ctrl_c_during_engine_handle_offers_end() -> None:
    calls: list[str] = []

    class Eng:
        log = _log()
        ended = False

        def handle(self, text: str) -> None:
            calls.append(text)
            if text != "/end":
                raise KeyboardInterrupt

    console = Console(record=True, width=120, color_system=None)
    ui = TerminalUI(Eng(), console, ask=lambda prompt: "y")
    ui.handle_line("Night falls.")
    assert calls == ["Night falls.", "/end"]


def test_ctrl_c_answer_no_keeps_playing() -> None:
    class Eng:
        log = _log()
        ended = False

        def handle(self, text: str) -> None:
            raise KeyboardInterrupt

    def ask(prompt: str) -> str:
        raise KeyboardInterrupt  # second Ctrl-C at the confirm prompt

    ui = TerminalUI(Eng(), Console(record=True, color_system=None), ask=ask)
    ui.handle_line("Night falls.")  # must not raise


def test_render_correction_and_confirmation() -> None:
    log = _log()
    c = log.append(Channel.TABLE, "dm", "The hinges are rusted.", data={"corrects": 4})
    a = log.append(Channel.TABLE, "dm", "", data={"accepts": 4})
    assert "DM (correcting #4): The hinges are rusted." in render_for_dm(c, True, set()).plain
    assert "DM (confirms #4)" in render_for_dm(a, True, set()).plain
