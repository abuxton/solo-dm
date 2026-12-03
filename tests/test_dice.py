import pytest

from solo_dm.dice import DiceError, RollResult, d20_expr, fmt_mod, roll


def test_fmt_mod() -> None:
    assert fmt_mod(0) == ""
    assert fmt_mod(3) == "+3"
    assert fmt_mod(-1) == "-1"


def test_d20_expr() -> None:
    assert d20_expr(5) == "1d20+5"
    assert d20_expr(5, "adv") == "2d20kh1+5"
    assert d20_expr(-1, "dis") == "2d20kl1-1"
    assert d20_expr(0) == "1d20"


def test_roll_bounds() -> None:
    for _ in range(1000):
        r = roll("1d20+5")
        assert isinstance(r, RollResult)
        assert 6 <= r.total <= 25
        assert r.expr == "1d20+5"


def test_roll_text_is_plain() -> None:
    r = roll("1d20+5")
    assert "`" not in r.text
    assert r.text.endswith(f"= {r.total}")


def test_roll_bad_expr_raises() -> None:
    with pytest.raises(DiceError):
        roll("1d20+")
    with pytest.raises(DiceError):
        roll("fireball")


def test_roll_reports_natural_20_as_crit() -> None:
    seen = {roll("1d20+5").crit for _ in range(2000)}
    assert seen == {True, False}
    hits = [roll("1d20") for _ in range(2000)]
    assert all(r.crit == (r.total == 20) for r in hits)
