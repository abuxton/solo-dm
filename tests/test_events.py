import json
from pathlib import Path

from solo_dm.events import Channel, EventLog, masked_for_dm, visible_to_player


def _log() -> EventLog:
    log = EventLog(None)
    log.append(Channel.TABLE, "dm", "The doors open.")  # 1
    log.append(Channel.WHISPER, "vex", "Cover me.", recipients={"vex", "pip"})  # 2
    log.append(Channel.THOUGHT, "pip", "Why me?", recipients={"pip"})  # 3
    log.append(Channel.SYSTEM, "engine", "Back to you, DM.", recipients=set())  # 4
    log.append(Channel.DM_WHISPER, "dm", "You smell smoke.", recipients={"seren"})  # 5
    log.append(Channel.TO_DM, "brannoc", "I test the door.", recipients={"brannoc"})  # 6
    return log


def test_ids_sequential() -> None:
    assert [e.id for e in _log().all()] == [1, 2, 3, 4, 5, 6]


def test_table_visible_to_all() -> None:
    log = _log()
    for p in ("vex", "pip", "brannoc", "seren"):
        assert 1 in [e.id for e in log.visible_to(p)]


def test_whisper_visible_only_to_parties() -> None:
    log = _log()
    assert 2 in [e.id for e in log.visible_to("vex")]
    assert 2 in [e.id for e in log.visible_to("Pip")]
    assert 2 not in [e.id for e in log.visible_to("brannoc")]


def test_thought_only_author() -> None:
    log = _log()
    assert [e.id for e in log.visible_to("pip") if e.channel == Channel.THOUGHT] == [3]
    assert all(e.id != 3 for e in log.visible_to("vex"))


def test_system_visible_to_no_player() -> None:
    log = _log()
    assert not any(visible_to_player(log.get(4), p) for p in ("vex", "pip", "brannoc", "seren"))


def test_dm_whisper_only_named() -> None:
    log = _log()
    assert visible_to_player(log.get(5), "seren")
    assert not visible_to_player(log.get(5), "vex")
    assert visible_to_player(log.get(6), "brannoc")
    assert not visible_to_player(log.get(6), "seren")


def test_masked_for_dm_rules() -> None:
    log = _log()
    masked = {e.id for e in log.all() if masked_for_dm(e, True, set())}
    assert masked == {2, 3}
    assert {e.id for e in log.all() if masked_for_dm(e, True, {2})} == {3}
    assert not any(masked_for_dm(e, False, set()) for e in log.all())


def test_jsonl_appended_per_event(tmp_path: Path) -> None:
    path = tmp_path / "log.jsonl"
    log = EventLog(path)
    log.append(Channel.TABLE, "dm", "One")
    log.append(Channel.WHISPER, "vex", "Two", recipients={"vex", "pip"})
    lines = path.read_text().splitlines()
    assert len(lines) == 2
    second = json.loads(lines[1])
    assert second["id"] == 2 and second["channel"] == "whisper"
    assert sorted(second["recipients"]) == ["pip", "vex"]
    assert json.loads(lines[0])["recipients"] is None


def test_jsonl_serialises_roll_results(tmp_path: Path) -> None:
    from solo_dm.dice import RollResult

    path = tmp_path / "log.jsonl"
    EventLog(path).append(Channel.ROLL, "engine", "x", data={"to_hit": RollResult("1d20", 7, "t")})
    assert json.loads(path.read_text())["data"]["to_hit"] == {
        "expr": "1d20",
        "total": 7,
        "text": "t",
        "crit": False,
    }
