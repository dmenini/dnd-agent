"""Campaign models: heroes that keep their state between fights. Pure data, no rules."""

from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from dnd.content import CharacterDef

CAMPAIGN_VERSION = "0.1.0"

Count = Annotated[int, Field(ge=0)]


class HeroProfile(BaseModel):
    """Who a hero is. Lengths are capped because the profile lands in every fight save."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str = Field(max_length=40)
    icon: str = Field(default="", max_length=8)
    backstory: str = Field(default="", max_length=2000)
    personality: str = Field(default="", max_length=500)
    alignment: str = Field(default="", max_length=40)
    summary: str = Field(default="", max_length=300)


class Hero(BaseModel):
    """A hero and what a fight did to them. Stored as deltas, so a level-up keeps the damage and grows the pools."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    definition: CharacterDef
    damage_taken: int = Field(default=0, ge=0)
    spent: dict[str, Count] = Field(default_factory=dict, description="Resource id to amount spent")
    items: dict[str, Count] = Field(description="Consumable id to count; the inventory, not a pool")
    exhaustion: int = Field(default=0, ge=0)
    profile: HeroProfile | None = None

    @classmethod
    def fresh(cls, definition: CharacterDef, profile: HeroProfile | None = None) -> Self:
        return cls(definition=definition, items=dict(definition.items), profile=profile)


class Campaign(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    heroes: tuple[Hero, ...]
    campaign_version: str = CAMPAIGN_VERSION

    @model_validator(mode="after")
    def _heroes_are_unique(self) -> Self:
        if not self.heroes:
            msg = "a campaign needs at least one hero"
            raise ValueError(msg)
        seen: set[str] = set()
        for hero in self.heroes:
            hero_id = hero.definition.id
            if hero_id in seen:
                msg = f"duplicate hero id '{hero_id}'"
                raise ValueError(msg)
            seen.add(hero_id)
        return self

    def hero(self, hero_id: str) -> Hero:
        for hero in self.heroes:
            if hero.definition.id == hero_id:
                return hero
        raise KeyError(hero_id)

    def replace(self, hero: Hero) -> Self:
        """Return a campaign where the hero with the same id is the given model."""
        self.hero(hero.definition.id)
        heroes = tuple(hero if existing.definition.id == hero.definition.id else existing for existing in self.heroes)
        return self.model_copy(update={"heroes": heroes})
