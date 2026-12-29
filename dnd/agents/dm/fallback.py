"""Fixed DM text for when there is no LLM or the call failed. The chips carry the real choices."""

from dnd.engine.creation import Step

_PROMPTS = {
    "class": "Which class will your hero be?",
    "abilities": "Assign the scores {values} to your abilities. The recommended array is a good start.",
    "skills": "Pick your skills.",
    "expertise": "Pick the skills you are an expert in.",
    "equipment": "Choose your starting equipment.",
    "cantrips": "Pick your cantrips.",
    "spells": "Pick your spells.",
    "feature": "Choose an option for this class feature.",
    "subclass": "Choose your subclass.",
    "profile": "Tell me your hero's name. A backstory is optional.",
    "review": "Your hero is ready. Confirm to add them to the party.",
}


def fallback_say(step: Step) -> str:
    text = _PROMPTS[step.kind].format(values=", ".join(str(value) for value in step.values))
    if step.kind in ("abilities", "profile", "review") or not step.options:
        return text
    pick = f" (pick {step.count})" if step.count > 1 else ""
    return f"{text}{pick} Options: " + ", ".join(option.label for option in step.options) + "."
