"""Dice rolling on Avrae's d20 engine, using Avrae's expression syntax."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import d20


class DiceError(ValueError):
    """Raised for a dice expression d20 cannot parse or evaluate."""


@dataclass(frozen=True)
class RollResult:
    expr: str
    total: int
    text: str
    crit: bool = False


def roll(expr: str) -> RollResult:
    try:
        result = d20.roll(expr)
    except (d20.RollSyntaxError, d20.RollValueError, d20.RollError) as exc:
        raise DiceError(f"cannot roll {expr!r}: {exc}") from exc
    return RollResult(
        expr=expr,
        total=int(result.total),
        text=str(result).replace("`", ""),
        crit=result.crit == d20.CritType.CRIT,
    )


def fmt_mod(n: int) -> str:
    if n == 0:
        return ""
    return f"+{n}" if n > 0 else str(n)


def d20_expr(mod: int, adv: Literal["adv", "dis"] | None = None) -> str:
    dice = {"adv": "2d20kh1", "dis": "2d20kl1"}.get(adv or "", "1d20")
    return f"{dice}{fmt_mod(mod)}"
