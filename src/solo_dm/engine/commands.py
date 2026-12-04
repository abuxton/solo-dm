"""Parsing what the DM types into commands. Narration is any line not starting with '/'."""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field

from solo_dm.rules import ABILITIES, SKILLS, normalise_skill


class CommandError(ValueError):
    """Bad DM input; the message is a one-line hint with the valid options."""


@dataclass
class Command:
    name: str
    args: dict = field(default_factory=dict)


USAGE = {
    "to": "/to <pc[,pc]> <text>",
    "check": "/check <skill|ability> [pcs] [dc N] [adv|dis] [private] [req N]",
    "save": "/save <ability> [pcs] [dc N] [adv|dis]",
    "roll": "/roll <expr> [public]",
    "damage": "/damage <pc> <n> [type]",
    "heal": "/heal <pc> <n>",
    "condition": "/condition <pc> add|remove <label>",
    "give": "/give <pc> <item>",
    "take": "/take <pc> <item>",
    "coin": "/coin <pc> <±n><cp|sp|ep|gp|pp>",
    "xp": "/xp <pcs> <n>",
    "combat": "/combat start|end",
    "init": "/init <name> <n>",
    "next": "/next",
    "react": "/react <pc> <trigger>",
    "rest": "/rest short|long",
    "deathsave": "/deathsave <pc>",
    "status": "/status [pc]",
    "segment": "/segment <n>",
    "show": "/show <location, npc or item id>",
    "scene": "/scene",
    "npc": "/npc <id>",
    "item": "/item <id>",
    "accept": "/accept [#id] [reply]",
    "correct": "/correct [#id] <text>",
    "reject": "/reject [#id] [why]",
    "more": "/more",
    "stop": "/stop",
    "undo": "/undo",
    "save-session": "/save-session",
    "end": "/end",
    "help": "/help",
}
DISPLAY_COMMANDS = {"secrets", "reveal"}
COINS = ("cp", "sp", "ep", "gp", "pp")


def _usage(name: str, problem: str = "") -> CommandError:
    return CommandError(f"{problem + '. ' if problem else ''}usage: {USAGE[name]}")


class _Parser:
    def __init__(self, pc_names: list[str], entry_ids: list[str]) -> None:
        self.pcs = [p.lower() for p in pc_names]
        self.ids = list(entry_ids)

    # -- helpers ------------------------------------------------------------
    def pc(self, token: str) -> str:
        key = token.strip().lower()
        if key not in self.pcs:
            hint = difflib.get_close_matches(key, self.pcs, n=1)
            maybe = f" (did you mean {hint[0]}?)" if hint else ""
            raise CommandError(f"unknown character {token!r}{maybe}; party: {', '.join(self.pcs)}")
        return key

    def pc_list(self, token: str) -> list[str]:
        return [self.pc(t) for t in token.split(",") if t.strip()]

    def is_pc_list(self, token: str) -> bool:
        return all(t.strip().lower() in self.pcs for t in token.split(",") if t.strip())

    @staticmethod
    def int_arg(name: str, token: str) -> int:
        try:
            return int(token)
        except ValueError:
            raise _usage(name, f"{token!r} is not a number") from None

    def entry(self, token: str) -> str:
        if token not in self.ids:
            hint = difflib.get_close_matches(token, self.ids, n=1)
            maybe = f" (did you mean {hint[0]}?)" if hint else ""
            raise CommandError(f"unknown id {token!r}{maybe}; ids: {', '.join(self.ids)}")
        return token

    def skill_prefix(self, tokens: list[str]) -> tuple[str, list[str]]:
        for n in range(min(3, len(tokens)), 0, -1):
            words = " ".join(tokens[:n])
            if words.lower() in ABILITIES:
                return words.lower(), tokens[n:]
            key = normalise_skill(words)
            if key:
                return key, tokens[n:]
        guess = tokens[0] if tokens else ""
        hint = difflib.get_close_matches(guess.lower(), list(SKILLS) + list(ABILITIES), n=1)
        maybe = f" (did you mean {hint[0]}?)" if hint else ""
        raise CommandError(
            f"unknown skill or ability {guess!r}{maybe}; skills: {', '.join(SKILLS)}; "
            f"abilities: {', '.join(ABILITIES)}"
        )

    def roll_options(self, name: str, tokens: list[str], allow_req: bool) -> dict:
        out: dict = {"pcs": None, "dc": None, "adv": None}
        if allow_req:
            out.update(private=False, req=None)
        i = 0
        while i < len(tokens):
            t = tokens[i].lower()
            if t in ("dc", "req") and (t == "dc" or allow_req):
                if i + 1 >= len(tokens):
                    raise _usage(name, f"{t} needs a number")
                out[t] = self.int_arg(name, tokens[i + 1])
                i += 2
                continue
            if t in ("adv", "dis"):
                out["adv"] = t
            elif t == "private" and allow_req:
                out["private"] = True
            else:
                out["pcs"] = (out["pcs"] or []) + self.pc_list(tokens[i])
            i += 1
        return out

    # -- commands ------------------------------------------------------------
    def parse(self, text: str) -> Command:
        text = text.strip()
        if not text.startswith("/"):
            found = []
            for m in re.finditer(r"[A-Za-z][A-Za-z'-]*", text):
                w = m.group(0).lower()
                if w in self.pcs and w not in found:
                    found.append(w)
            return Command("narrate", {"text": text, "addressed": found})

        head, _, rest = text[1:].partition(" ")
        name = head.lower()
        rest = rest.strip()
        tokens = rest.split()
        if name in DISPLAY_COMMANDS:
            raise CommandError(f"/{name} is a display command — handled by the terminal")
        if name not in USAGE:
            hint = difflib.get_close_matches(name, list(USAGE), n=1)
            maybe = f"did you mean /{hint[0]}? " if hint else ""
            raise CommandError(f"unknown command /{name}. {maybe}Type /help for all commands")

        match name:
            case "to":
                if len(tokens) < 2:
                    raise _usage(name)
                return Command(
                    name, {"pcs": self.pc_list(tokens[0]), "text": rest.split(None, 1)[1]}
                )
            case "check":
                if not tokens:
                    raise _usage(name)
                skill, rem = self.skill_prefix(tokens)
                opts = self.roll_options(name, rem, allow_req=True)
                return Command(name, {"skill": skill, **opts})
            case "save":
                if not tokens or tokens[0].lower() not in ABILITIES:
                    raise _usage(name, f"abilities: {', '.join(ABILITIES)}")
                opts = self.roll_options(name, tokens[1:], allow_req=False)
                return Command(name, {"ability": tokens[0].lower(), **opts})
            case "roll":
                if not tokens:
                    raise _usage(name)
                public = tokens[-1].lower() == "public"
                expr = " ".join(tokens[:-1] if public else tokens)
                return Command(name, {"expr": expr, "public": public})
            case "damage" | "heal":
                if len(tokens) < 2:
                    raise _usage(name)
                args = {"pc": self.pc(tokens[0]), "n": self.int_arg(name, tokens[1])}
                if args["n"] <= 0:
                    raise _usage(name, "the amount must be a positive number")
                if name == "damage":
                    args["type"] = " ".join(tokens[2:]) or None
                return Command(name, args)
            case "condition":
                if len(tokens) < 3 or tokens[1].lower() not in ("add", "remove"):
                    raise _usage(name)
                label = " ".join(tokens[2:]).lower()
                return Command(
                    name, {"pc": self.pc(tokens[0]), "op": tokens[1].lower(), "label": label}
                )
            case "give" | "take":
                if len(tokens) < 2:
                    raise _usage(name)
                return Command(name, {"pc": self.pc(tokens[0]), "item": rest.split(None, 1)[1]})
            case "coin":
                m = (
                    re.fullmatch(r"([+-]?\d+)(cp|sp|ep|gp|pp)", tokens[1].lower())
                    if len(tokens) == 2
                    else None
                )
                if not m:
                    raise _usage(name)
                return Command(
                    name, {"pc": self.pc(tokens[0]), "coin": m.group(2), "delta": int(m.group(1))}
                )
            case "xp":
                if len(tokens) != 2:
                    raise _usage(name)
                return Command(
                    name, {"pcs": self.pc_list(tokens[0]), "n": self.int_arg(name, tokens[1])}
                )
            case "combat":
                if tokens not in (["start"], ["end"]):
                    raise _usage(name)
                return Command(name, {"op": tokens[0]})
            case "init":
                if len(tokens) < 2:
                    raise _usage(name)
                return Command(
                    name, {"name": " ".join(tokens[:-1]), "value": self.int_arg(name, tokens[-1])}
                )
            case "react":
                if len(tokens) < 2:
                    raise _usage(name)
                return Command(name, {"pc": self.pc(tokens[0]), "trigger": rest.split(None, 1)[1]})
            case "rest":
                if tokens not in (["short"], ["long"]):
                    raise _usage(name)
                return Command(name, {"kind": tokens[0]})
            case "deathsave":
                if len(tokens) != 1:
                    raise _usage(name)
                return Command(name, {"pc": self.pc(tokens[0])})
            case "status":
                return Command(name, {"pc": self.pc(tokens[0]) if tokens else None})
            case "segment":
                if len(tokens) != 1:
                    raise _usage(name)
                return Command(name, {"n": self.int_arg(name, tokens[0])})
            case "accept" | "correct" | "reject":
                ident = None
                if tokens and re.fullmatch(r"#\d+", tokens[0]):
                    ident = int(tokens[0][1:])
                    tokens = tokens[1:]
                text = " ".join(tokens) if tokens else None
                if name == "correct" and not text:
                    raise _usage(name)
                if text is not None:
                    text = rest.split(None, 1)[1] if ident is not None else rest
                return Command(name, {"id": ident, "text": text})
            case "show" | "npc" | "item":
                if len(tokens) != 1:
                    raise _usage(name)
                return Command(name, {"id": self.entry(tokens[0])})
            case _:
                return Command(name, {})


def parse_dm_input(text: str, pc_names: list[str], entry_ids: list[str]) -> Command:
    return _Parser(pc_names, entry_ids).parse(text)
