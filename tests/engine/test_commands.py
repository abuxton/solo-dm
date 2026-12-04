import pytest

from solo_dm.engine.commands import Command, CommandError, parse_dm_input

PCS = ["brannoc", "pip", "vex", "seren"]
IDS = ["yard", "granary", "reeve", "ledger"]


def p(text: str) -> Command:
    return parse_dm_input(text, PCS, IDS)


def test_plain_text_narrate_and_addressed() -> None:
    c = p("Pip, what do you see? Vex is behind you.")
    assert c.name == "narrate"
    assert c.args["text"] == "Pip, what do you see? Vex is behind you."
    assert c.args["addressed"] == ["pip", "vex"]
    assert p("The wind howls.").args["addressed"] == []


def test_check_full_grammar() -> None:
    c = p("/check sleight of hand vex dc 15 adv")
    assert c.name == "check"
    assert c.args == {
        "skill": "sleight-of-hand",
        "pcs": ["vex"],
        "dc": 15,
        "adv": "adv",
        "private": False,
        "req": None,
    }


def test_check_defaults_all_pcs() -> None:
    c = p("/check Perception")
    assert c.args["skill"] == "perception" and c.args["pcs"] is None and c.args["dc"] is None


def test_check_ability_and_pc_list() -> None:
    c = p("/check dex pip,seren dis")
    assert c.args["skill"] == "dex" and c.args["pcs"] == ["pip", "seren"] and c.args["adv"] == "dis"


def test_check_answers_request() -> None:
    c = p("/check investigation brannoc req 7 private")
    assert c.args["req"] == 7 and c.args["private"] is True and c.args["pcs"] == ["brannoc"]


def test_save_grammar() -> None:
    c = p("/save wis seren dc 13")
    assert c.name == "save" and c.args == {
        "ability": "wis",
        "pcs": ["seren"],
        "dc": 13,
        "adv": None,
    }


def test_unknown_command_hint() -> None:
    with pytest.raises(CommandError, match="/check"):
        p("/chekc perception")


def test_unknown_pc_lists_names() -> None:
    with pytest.raises(CommandError, match="brannoc"):
        p("/damage nobody 5")
    with pytest.raises(CommandError, match="pip"):
        p("/check perception bob")


def test_unknown_skill_lists_skills() -> None:
    with pytest.raises(CommandError, match="stealth"):
        p("/check lockpicking vex")


def test_show_requires_known_entry() -> None:
    assert p("/show yard").args == {"id": "yard"}
    with pytest.raises(CommandError, match="granary"):
        p("/show attic")


def test_coin_parse() -> None:
    assert p("/coin vex -5gp").args == {"pc": "vex", "coin": "gp", "delta": -5}
    assert p("/coin vex +12sp").args == {"pc": "vex", "coin": "sp", "delta": 12}
    with pytest.raises(CommandError):
        p("/coin vex lots")


def test_misc_commands() -> None:
    assert p("/to pip,vex You hear a click.").args == {
        "pcs": ["pip", "vex"],
        "text": "You hear a click.",
    }
    assert p("/roll 2d6+3 public").args == {"expr": "2d6+3", "public": True}
    assert p("/damage Brannoc 7 fire").args == {"pc": "brannoc", "n": 7, "type": "fire"}
    assert p("/heal seren 4").args == {"pc": "seren", "n": 4}
    assert p("/condition vex add Prone").args == {"pc": "vex", "op": "add", "label": "prone"}
    assert p("/give pip Mark of Silverstone").args == {"pc": "pip", "item": "Mark of Silverstone"}
    assert p("/xp pip,vex 50").args == {"pcs": ["pip", "vex"], "n": 50}
    assert p("/combat start").args == {"op": "start"}
    assert p("/init Gnome Guard 14").args == {"name": "Gnome Guard", "value": 14}
    assert p("/react pip the gnome runs past").args == {
        "pc": "pip",
        "trigger": "the gnome runs past",
    }
    assert p("/rest long").args == {"kind": "long"}
    assert p("/deathsave vex").args == {"pc": "vex"}
    assert p("/status").args == {"pc": None}
    assert p("/segment 2").args == {"n": 2}
    for name in ("next", "scene", "undo", "save-session", "end", "help"):
        assert p(f"/{name}").name == name


def test_display_commands_rejected() -> None:
    with pytest.raises(CommandError, match="terminal"):
        p("/secrets visible")
    with pytest.raises(CommandError, match="terminal"):
        p("/reveal all")


def test_bad_numbers() -> None:
    with pytest.raises(CommandError, match="usage"):
        p("/damage vex lots")
    with pytest.raises(CommandError, match="usage"):
        p("/rest nap")


def test_accept_without_id() -> None:
    assert p("/accept").args == {"id": None, "text": None}
    assert p("/accept Nicely spotted.").args == {"id": None, "text": "Nicely spotted."}


def test_accept_with_hash_id() -> None:
    assert p("/accept #20").args == {"id": 20, "text": None}
    assert p("/accept #20 Good eye.").args == {"id": 20, "text": "Good eye."}


def test_correct_bare_number_is_text() -> None:
    assert p("/correct 3 goblins, not 2").args == {"id": None, "text": "3 goblins, not 2"}
    assert p("/correct #20 The hinges are rusted solid.").args == {
        "id": 20,
        "text": "The hinges are rusted solid.",
    }


def test_correct_requires_text() -> None:
    with pytest.raises(CommandError, match="usage"):
        p("/correct")
    with pytest.raises(CommandError, match="usage"):
        p("/correct #20")


def test_reject_optional_why() -> None:
    assert p("/reject").args == {"id": None, "text": None}
    assert p("/reject Not in this room.").args == {"id": None, "text": "Not in this room."}
    assert p("/reject #7").args == {"id": 7, "text": None}


def test_more_and_stop() -> None:
    assert p("/more").name == "more"
    assert p("/stop").name == "stop"
