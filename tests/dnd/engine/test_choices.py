import pytest

from dnd.engine.choices import SimpleOption, SimpleType, pick_simple_option

ACTION = SimpleOption(type="hide", label="Hide", cost="action")
BONUS = SimpleOption(type="hide", label="Hide (bonus action)", cost="bonus_action")


@pytest.mark.parametrize(
    ("offered", "bonus", "expected"),
    [
        ([BONUS, ACTION], None, ACTION),
        ([BONUS], None, BONUS),
        ([ACTION], None, ACTION),
        ([ACTION, BONUS], True, BONUS),
        ([ACTION, BONUS], False, ACTION),
        ([ACTION], True, None),
        ([BONUS], False, None),
        ([], None, None),
    ],
)
def test_pick_simple_option(offered: list[SimpleOption], bonus: bool | None, expected: SimpleOption | None) -> None:
    simple_type: SimpleType = "hide"
    assert pick_simple_option(offered, simple_type, bonus=bonus) == expected
