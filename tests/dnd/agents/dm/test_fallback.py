from dnd.agents.dm.fallback import fallback_say
from dnd.content import default_content
from tests.dnd.agents.dm.fake_port import port_at


def test_abilities_prompt_lists_the_values_of_the_step() -> None:
    step = port_at(default_content(), "abilities").step()
    text = fallback_say(step)
    assert all(str(value) in text for value in step.values)
    assert ", ".join(str(value) for value in step.values) in text
