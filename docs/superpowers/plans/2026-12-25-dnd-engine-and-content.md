# `dnd` Engine and Content Implementation Plan (plan 1 of 4)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A headless, deterministic 5e rules engine with data-driven content that plays the vertical-slice encounter
(two Fighter 3 Champions vs 2 Wolves and 2 Bandits) end to end with scripted controllers.

**Architecture:** `dnd/content` holds Pydantic schemas, a YAML loader and the slice data. `dnd/engine` is pure:
`new_game()` builds a self-contained `GameState`, and `apply(state, choice)` returns a new state plus typed events and
stops whenever someone must choose (`state.pending`). All derived values go through one modifier pipeline
(`query()`). `dnd/agents` holds the controller protocol, a scripted controller and a basic policy;
`dnd/server/session.py` holds the async run loop (no web code yet).

**Tech Stack:** Python 3.13, Pydantic v2, PyYAML, pytest, pytest-asyncio, pytest-mock. No new dependencies.

**Spec:** `docs/superpowers/specs/2026-12-25-dnd-core-vertical-slice-design.md`

Later plans: 2) NPC LLM controller, 3) FastAPI server + WebSocket protocol, 4) Vue web client.

## Global Constraints

- Python 3.13, `uv`, Pydantic v2, mypy (`disallow_untyped_defs`), ruff `select = ["ALL"]`, 120 char lines.
- `dnd/engine` imports nothing from `dnd.agents`, `dnd.server` or `agent`. `dnd` imports nothing from `agent`.
- Content IDs are strings. No enums for content IDs. No global mutable registries.
- `apply()` never mutates its input state.
- Same seed + same choices ⇒ identical events and state.
- Tests: plain functions, `pytest.mark.parametrize`, pytest-mock. No test classes. Non-secret config as module
  constants. No tests for trivial passthroughs.
- Grid: 5 ft squares; every step (orthogonal or diagonal) costs 5 ft; distance in feet = 5 × Chebyshev distance.
- Commits: one-line conventional messages, no body, no trailer (user's global rule).
- Variable names spell out intent (no `cfg`-style abbreviations).

## Review Focus

1. **Moving through a wall corner diagonally** — expect the step to be illegal (no corner cutting). Test in Task 4.
2. **Choice that is not among the pending options** (wrong actor, out-of-range target, unreachable cell, spent
   resource) — expect `IllegalChoice` and the input state unchanged. Tests in Tasks 7 and 10.
3. **Opportunity attack drops the mover to 0 HP mid-path** — expect movement to stop where the mover fell, and the
   turn to continue correctly (unconscious PC turn ends). Test in Task 8.
4. **Encounter ends mid-turn** (last enemy dies from an attack) — expect `pending is None`, `outcome` set,
   `EncounterEnded` emitted once, and any further `apply` raising `IllegalChoice`. Test in Task 9.
5. **Loading a save from another content version** — expect `IncompatibleSave` with both versions in the message.
   Test in Task 12.

---

## File Structure

```
dnd/
  __init__.py
  content/
    __init__.py            # re-exports load_content, default_content, ContentDB, ContentError
    schema/
      __init__.py
      common.py            # Ability, DamageType, Expr, Cell
      predicates.py        # Predicate union
      rules.py             # Rule, QueryKind
      effects.py           # Effect union, ActionDef, AttackDef
      items.py             # WeaponDef, ArmorDef, ConsumableDef
      conditions.py        # ConditionDef
      creatures.py         # ClassDef, SubclassDef, FeatureDef, ResourceDef, CharacterDef, MonsterDef
      encounters.py        # MapDef, EncounterDef, PartyDef, MemberDef
    db.py                  # ContentDB, ContentError, validation of cross-references, version hash
    loader.py              # load_content(directory), default_content()
    data/
      weapons.yaml armor.yaml consumables.yaml conditions.yaml monsters.yaml
      classes/fighter.yaml characters.yaml maps.yaml encounters.yaml
  engine/
    __init__.py            # re-exports public API: new_game, apply, preview_move, party_view, save_game, load_game
    dice.py                # Dice (seeded, forced rolls), RollResult, D20Result
    expressions.py         # evaluate()
    geometry.py            # GridMap, distance_ft, line_of_sight, find_path
    state.py               # Creature, GameState, ActiveCondition, TurnBudget, DeathSaves, Outcome, MoveInProgress
    choices.py             # Option union, Choice union, PendingChoice, IllegalChoice
    events.py              # Event union, Contribution
    predicates.py          # evaluate_predicate()
    modifiers.py           # Query, QueryResult, query()
    stats.py               # armor_class(), attack_profiles(), AttackProfile, ability_mod(), saving_throw()
    setup.py               # new_game()
    options.py             # turn_options(), reaction options
    movement.py            # preview_move(), movement execution, opportunity-attack triggers
    combat.py              # resolve_attack(), apply_effects(), damage, healing, dropping to 0, death saves
    turns.py               # start_turn(), end_turn(), advance, encounter end check
    apply.py               # apply()
    view.py                # party_view(), PartyView, CreatureView, HealthState
    saves.py               # SaveFile, save_game(), load_game(), IncompatibleSave, ENGINE_VERSION
  agents/
    __init__.py
    base.py                # Controller protocol
    scripted.py            # ScriptedController, ScriptExhausted
    policy.py              # BasicPolicy
  server/
    __init__.py
    session.py             # run_session()
tests/dnd/
  __init__.py
  conftest.py              # content fixture, arena() helper
  content/ engine/ agents/ server/   (test files listed per task)
  test_import_boundaries.py
```

---

### Task 1: Scaffold, dice and import boundaries

**Files:**
- Create: `dnd/__init__.py`, `dnd/engine/__init__.py`, `dnd/engine/dice.py`, `dnd/content/__init__.py`,
  `dnd/agents/__init__.py`, `dnd/server/__init__.py`, `tests/dnd/__init__.py`, `tests/dnd/engine/__init__.py`
- Create: `tests/dnd/engine/test_dice.py`, `tests/dnd/test_import_boundaries.py`
- Modify: `Makefile` (line 1: `PACKAGE_NAME=agent dnd`)

**Interfaces:**
- Produces:
  - `class Dice(BaseModel)`: fields `seed: int`, `counter: int = 0`, `forced: list[int] = []`.
    Methods (mutate `self`):
    - `die(sides: int) -> int` — if `forced` is non-empty, pop the first value (raise `ValueError` if it is
      `> sides` or `< 1`); else `random.Random(f"{seed}:{counter}").randint(1, sides)`. Always increments `counter`.
    - `roll(expression: str, *, crit: bool = False) -> RollResult` — expression `NdM`, `NdM+K`, `NdM-K` or an
      integer. `crit=True` doubles N.
    - `d20(mode: RollMode) -> D20Result` — rolls 2 dice for advantage/disadvantage, 1 otherwise.
  - `RollMode = Literal["normal", "advantage", "disadvantage"]`
  - `class RollResult(BaseModel)`: `expression: str`, `dice: list[int]`, `bonus: int`, `total: int`
  - `class D20Result(BaseModel)`: `mode: RollMode`, `rolls: list[int]`, `kept: int`

- [ ] **Step 1: Write the failing tests**

```python
# tests/dnd/engine/test_dice.py
def test_same_seed_same_sequence():
    first, second = Dice(seed=7), Dice(seed=7)
    assert [first.die(20) for _ in range(50)] == [second.die(20) for _ in range(50)]

def test_counter_advances_per_die():
    dice = Dice(seed=1)
    dice.roll("3d6")
    assert dice.counter == 3

def test_forced_values_are_used_first():
    dice = Dice(seed=1, forced=[20, 1])
    assert [dice.die(20), dice.die(20)] == [20, 1]
    assert dice.forced == []

def test_forced_value_above_sides_raises():
    with pytest.raises(ValueError):
        Dice(seed=1, forced=[7]).die(6)

@pytest.mark.parametrize(("expression", "forced", "total"), [("2d4+2", [1, 3], 6), ("1d8-1", [5], 4), ("3", [], 3)])
def test_roll_totals(expression, forced, total):
    assert Dice(seed=0, forced=forced).roll(expression).total == total

def test_crit_doubles_dice_not_bonus():
    result = Dice(seed=0, forced=[1, 2, 3, 4]).roll("2d6+3", crit=True)
    assert result.dice == [1, 2, 3, 4] and result.total == 13

@pytest.mark.parametrize(("mode", "forced", "kept"), [("normal", [9], 9), ("advantage", [4, 15], 15), ("disadvantage", [4, 15], 4)])
def test_d20_modes(mode, forced, kept):
    assert Dice(seed=0, forced=forced).d20(mode).kept == kept
```

```python
# tests/dnd/test_import_boundaries.py
# Parse every .py under dnd/ with ast; collect imported module names.
@pytest.mark.parametrize(("package", "forbidden"), [
    ("dnd/engine", ("dnd.agents", "dnd.server", "agent")),
    ("dnd/content", ("dnd.engine", "dnd.agents", "dnd.server", "agent")),
    ("dnd/agents", ("dnd.server", "agent")),
])
def test_package_does_not_import(package, forbidden): ...
# assert no import name equals or starts with f"{name}." for any forbidden name
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest tests/dnd -v`
Expected: FAIL (`ModuleNotFoundError: dnd.engine.dice`)

- [ ] **Step 3: Implement `dnd/engine/dice.py` and the empty package `__init__.py` files; update `Makefile`**

- [ ] **Step 4: Run tests and lint**

Run: `uv run pytest tests/dnd -v && make lint && make test-format`
Expected: PASS, no lint or format errors

- [ ] **Step 5: Commit**

```bash
git add dnd tests/dnd Makefile
git commit -m "feat: scaffold dnd package with seeded dice"
```

---

### Task 2: Expressions

**Files:**
- Create: `dnd/content/expressions.py` (grammar check, no dice), `dnd/engine/expressions.py` (evaluation),
  `tests/dnd/engine/test_expressions.py`

**Interfaces:**
- Consumes: `Dice` (Task 1)
- Produces:
  - `class Evaluated(BaseModel)`: `total: int`, `dice: list[int]`
  - `evaluate(expression: int | str, variables: Mapping[str, int], dice: Dice | None = None, *, crit: bool = False) -> Evaluated`
  - `VARIABLE_NAMES = ("level", "proficiency_bonus", "str_mod", "dex_mod", "con_mod", "int_mod", "wis_mod", "cha_mod")`
  - `class ExpressionError(ValueError)`

Grammar: integers, `NdM` dice terms, the variable names above, `+ - * //`, unary minus, parentheses, `min(a, b)`,
`max(a, b)`. Approach: replace each `NdM` token (regex `\b(\d+)d(\d+)\b`) with the rolled sum (dice count doubled
when `crit`), then evaluate with `ast` allowing only those node types. Anything else raises `ExpressionError`.
Dice terms without a `Dice` raise `ExpressionError`. Unknown variable names raise `ExpressionError` naming the
variable. `validate_expression(expression: int | str) -> None` lives in `dnd/content/expressions.py` (with
`ExpressionError` and `VARIABLE_NAMES`) and checks syntax and names without rolling; the content schema uses it, and
`dnd/engine/expressions.py` imports it, so `dnd.content` never imports `dnd.engine`.

- [ ] **Step 1: Write the failing tests**

```python
VARIABLES = {"level": 3, "proficiency_bonus": 2, "str_mod": 3, "dex_mod": 1, "con_mod": 2, "int_mod": -1, "wis_mod": 1, "cha_mod": 0}

@pytest.mark.parametrize(("expression", "total"), [(5, 5), ("level * 5", 15), ("str_mod + proficiency_bonus", 5), ("max(1, int_mod)", 1), ("-int_mod", 1), ("(level + 1) // 2", 2)])
def test_evaluates_without_dice(expression, total): ...

def test_dice_terms_use_dice():
    result = evaluate("1d10 + level", VARIABLES, Dice(seed=0, forced=[4]))
    assert result.total == 7 and result.dice == [4]

def test_crit_doubles_dice_terms():
    assert evaluate("1d8 + str_mod", VARIABLES, Dice(seed=0, forced=[2, 5]), crit=True).total == 10

@pytest.mark.parametrize("expression", ["__import__('os')", "level.real", "unknown_var + 1", "1d6", "[1]", "level if 1 else 2"])
def test_rejects_unsafe_or_invalid(expression):
    with pytest.raises(ExpressionError):
        evaluate(expression, VARIABLES)  # "1d6" fails because no Dice given

@pytest.mark.parametrize(("expression", "valid"), [("2d4 + 2", True), ("level * 5", True), ("foo", False), ("1 +", False)])
def test_validate_expression(expression, valid): ...
```

- [ ] **Step 2: Run** `uv run pytest tests/dnd/engine/test_expressions.py -v` — Expected: FAIL (import error)
- [ ] **Step 3: Implement `dnd/engine/expressions.py`**
- [ ] **Step 4: Run** the same command — Expected: PASS
- [ ] **Step 5: Commit** `git commit -m "feat: add safe expression evaluator"`

---

### Task 3: Content schema, loader and slice data

**Files:**
- Create: everything else under `dnd/content/` from the File Structure, `tests/dnd/content/__init__.py`,
  `tests/dnd/content/test_loader.py`, `tests/dnd/content/test_schema.py`, `tests/dnd/conftest.py`

**Interfaces:**
- Consumes: `validate_expression` from `dnd/content/expressions.py` (Task 2).
- Produces (all Pydantic, all fields with `Field(description=...)`, `model_config = ConfigDict(extra="forbid")`):

`schema/common.py`
- `Ability = Literal["str", "dex", "con", "int", "wis", "cha"]`
- `DamageType = Literal["acid", "bludgeoning", "cold", "fire", "force", "lightning", "necrotic", "piercing", "poison", "psychic", "radiant", "slashing", "thunder"]`
- `Expr = int | str` (validated with `validate_expression`)
- `Cell = tuple[int, int]` (x, y; origin top-left, y grows down)

`schema/predicates.py` — discriminated union on `type`:
- `WearingArmor{type: "wearing_armor"}` — wearing non-shield armor
- `WieldingShield{type: "wielding_shield"}`
- `AttackIsMelee{type: "attack_is_melee"}`, `AttackIsRanged{type: "attack_is_ranged"}`
- `WieldingOneHandedMeleeOnly{type: "wielding_one_handed_melee_only"}` — exactly one weapon in hand, it is melee and
  not two-handed (a shield is allowed)
- `SelfHasCondition{type: "self_has_condition", condition: str}`, `TargetHasCondition{type: "target_has_condition", condition: str}`
- `AllyAdjacentToTarget{type: "ally_adjacent_to_target"}` — an ally of the actor, not incapacitated, within 5 ft of target
- `TargetWithin{type: "target_within", feet: int}` — distance actor↔target ≤ feet
- `AllOf{type: "all", of: list[Predicate]}`, `AnyOf{type: "any", of: list[Predicate]}`, `Not{type: "not", of: Predicate}`

`schema/rules.py`
- `QueryKind = Literal["armor_class", "attack_roll", "damage_roll", "crit_threshold", "saving_throw", "speed"]`
- `Rule`: `affects: QueryKind`, `scope: Literal["self", "incoming"] = "self"`, `when: Predicate | None = None`,
  `ability: Ability | None = None` (only for `saving_throw`: restricts to that ability), `add: Expr | None = None`,
  `advantage: bool = False`, `disadvantage: bool = False`, `set: int | None = None`, `auto_fail: bool = False`,
  `auto_crit: bool = False`
  - `scope="self"`: applies to queries where the owner is the actor. `scope="incoming"`: applies where the owner is
    the target. Predicates always evaluate against the query's actor and target.

`schema/effects.py` — `Effect` discriminated union on `type`:
- `DamageEffect{type: "damage", amount: Expr, damage_type: DamageType}`
- `HealEffect{type: "heal", amount: Expr}`
- `ApplyConditionEffect{type: "apply_condition", condition: str, expires: Literal["start_of_turn", "never"] = "never"}`
- `GrantActionEffect{type: "grant_action"}`
- `SaveEffect{type: "save", ability: Ability, dc: Expr, on_failure: list[Effect], on_success: list[Effect] = []}`
- `ActionDef`: `id`, `name`, `description`, `cost: Literal["action", "bonus_action", "reaction", "free"]`,
  `uses: str | None = None` (resource id), `target: Literal["self", "self_or_adjacent"]`,
  `effects: list[Effect]`
- `AttackDef` (monster natural/fixed attacks): `id`, `name`, `kind: Literal["melee", "ranged"]`, `to_hit: int`,
  `reach_ft: int = 5`, `normal_range_ft: int | None = None`, `long_range_ft: int | None = None`, `damage: Expr`,
  `damage_type: DamageType`, `on_hit: list[Effect] = []`. Validator: ranged requires both ranges.

`schema/items.py`
- `WeaponDef`: `id`, `name`, `category: Literal["simple", "martial"]`, `kind: Literal["melee", "ranged"]`,
  `damage: str`, `damage_type`, `versatile_damage: str | None = None`,
  `properties: list[Literal["ammunition", "finesse", "heavy", "light", "loading", "reach", "two_handed", "versatile"]] = []`,
  `normal_range_ft: int | None = None`, `long_range_ft: int | None = None`
- `ArmorDef`: `id`, `name`, `category: Literal["light", "medium", "heavy", "shield"]`, `base_ac: int`,
  `dex_cap: int | None` (light: None = no cap, medium: 2, heavy: 0, shield: ignored)
- `ConsumableDef`: `id`, `name`, `description`, `use: ActionDef`

`schema/conditions.py`
- `ConditionDef`: `id`, `name`, `description`, `incapacitated: bool = False`, `rules: list[Rule] = []`,
  `also_apply: list[str] = []` (e.g. unconscious also applies prone)

`schema/creatures.py`
- `ResourceDef`: `id`, `max: Expr`, `recharge: Literal["short_rest", "long_rest"]`
- `FeatureDef`: `id`, `name`, `description`, `level: int = 1`, `rules: list[Rule] = []`, `actions: list[ActionDef] = []`,
  `resources: list[ResourceDef] = []`, `options: list[FeatureDef] = []` (a choice, e.g. fighting style)
- `ClassDef`: `id`, `name`, `hit_die: int`, `saves: list[Ability]`,
  `armor_proficiencies: list[Literal["light", "medium", "heavy", "shield"]]`,
  `weapon_proficiencies: list[Literal["simple", "martial"]]`, `features: list[FeatureDef]`, `subclass_level: int`
- `SubclassDef`: `id`, `class_id: str`, `name`, `features: list[FeatureDef]`
- `CharacterDef`: `id`, `name`, `class_id`, `subclass_id: str | None`, `level: int` (1–20),
  `abilities: dict[Ability, int]` (all six required), `armor: str | None`, `shield: str | None`,
  `weapons: list[str]`, `items: dict[str, int] = {}`, `choices: dict[str, str] = {}` (feature id → option id),
  `speed_ft: int = 30`
- `MonsterDef`: `id`, `name`, `ac: int`, `hp: int`, `speed_ft: int`, `abilities: dict[Ability, int]`,
  `proficiency_bonus: int`, `saves: list[Ability] = []`, `resistances/immunities/vulnerabilities: list[DamageType] = []`,
  `traits: list[FeatureDef] = []`, `attacks: list[AttackDef]`

`schema/encounters.py`
- `MapDef`: `id`, `rows: list[str]` (`#` wall, `.` floor; all rows same length)
- `MemberDef`: `id` (instance id, unique in encounter), `kind: Literal["character", "monster"]`, `ref: str`, `at: Cell`
- `PartyDef`: `id`, `name`, `members: list[MemberDef]`
- `EncounterDef`: `id`, `map: str`, `parties: list[PartyDef]` (exactly 2)

`db.py`
- `class ContentError(ValueError)`
- `class ContentDB(BaseModel)`: dict fields keyed by id: `weapons`, `armor`, `consumables`, `conditions`, `monsters`,
  `classes`, `subclasses`, `characters`, `maps`, `encounters`; `version: str`.
  - `validate_references() -> None` — raises `ContentError` listing every problem as `"<collection>.<id>: <field path>: unknown <kind> '<ref>'"`.
    Checks: character class/subclass/armor/shield/weapons/items/choices (choice keys must be features with options,
    values must be option ids); subclass class_id; condition ids in predicates, effects and `also_apply`; encounter
    map and member refs; member `at` is a floor cell inside the map and not shared; encounter member ids unique.
  - `extend(**collections: Mapping[str, BaseModel]) -> ContentDB` — returns a new DB with entries added/replaced,
    re-validated, version recomputed. Used by tests.
- `version` = first 12 hex chars of sha256 over the canonical JSON dump of all collections (sorted keys).

`loader.py`
- `load_content(directory: Path) -> ContentDB` — reads each YAML file; a file is a list of entries; the collection is
  chosen by file name (`weapons.yaml` → weapons, …; `classes/*.yaml` hold `{class: ClassDef, subclasses: [SubclassDef]}`).
  Pydantic errors are re-raised as `ContentError` prefixed with the file name. Duplicate ids raise `ContentError`.
- `default_content() -> ContentDB` — loads `dnd/content/data`, cached with `functools.cache`.

**Slice data (exact values, SRD 5.1):**

- weapons: `longsword` martial melee 1d8 slashing, versatile 1d10; `shortsword` martial melee 1d6 piercing, finesse,
  light; `scimitar` martial melee 1d6 slashing, finesse, light; `longbow` martial ranged 1d8 piercing, 150/600,
  ammunition, heavy, two_handed; `light_crossbow` simple ranged 1d8 piercing, 80/320, ammunition, loading, two_handed.
- armor: `leather` light 11; `chain_mail` heavy 16 dex_cap 0; `shield` shield 2.
- consumables: `potion_of_healing` — use: cost action, target self_or_adjacent, effects `[heal "2d4+2"]`.
- conditions:
  - `prone`: rules: self attack_roll disadvantage; incoming attack_roll advantage when target_within 5; incoming
    attack_roll disadvantage when not target_within 5.
  - `dodging`: rules: incoming attack_roll disadvantage; self saving_throw ability dex advantage.
  - `unconscious`: incapacitated; also_apply `[prone]`; rules: self speed set 0; self saving_throw ability str
    auto_fail; self saving_throw ability dex auto_fail; incoming attack_roll advantage; incoming attack_roll auto_crit
    when target_within 5.
- classes/fighter.yaml: class `fighter`, hit_die 10, saves `[str, con]`, armor `[light, medium, heavy, shield]`,
  weapons `[simple, martial]`, subclass_level 3. Features:
  - `fighting_style` (level 1) with options: `defense` (armor_class add 1 when wearing_armor), `archery`
    (attack_roll add 2 when attack_is_ranged), `dueling` (damage_roll add 2 when all [attack_is_melee,
    wielding_one_handed_melee_only]).
  - `second_wind` (level 1): resource `second_wind` max 1 short_rest; action cost bonus_action, uses second_wind,
    target self, effects `[heal "1d10 + level"]`.
  - `action_surge` (level 2): resource `action_surge` max 1 short_rest; action cost free, uses action_surge, target
    self, effects `[grant_action]`.
  - Subclass `champion`: feature `improved_critical` (level 3): crit_threshold set 19.
- monsters:
  - `wolf`: AC 13, HP 11, speed 40, STR 12 DEX 15 CON 12 INT 3 WIS 12 CHA 6, proficiency 2; trait `pack_tactics`
    (attack_roll advantage when ally_adjacent_to_target); attack `bite`: melee, to_hit 4, reach 5, damage "2d4+2"
    piercing, on_hit `[save str dc 11 on_failure [apply_condition prone]]`.
  - `bandit`: AC 12, HP 11, speed 30, STR 11 DEX 12 CON 12 INT 10 WIS 10 CHA 10, proficiency 2; attacks `scimitar`
    melee +3 "1d6+1" slashing; `light_crossbow` ranged +3 80/320 "1d8+1" piercing.
- characters (both fighter / champion, level 3):
  - `aria`: STR 16 DEX 12 CON 14 INT 8 WIS 12 CHA 10; armor chain_mail; shield shield; weapons `[longsword]`;
    choices `{fighting_style: defense}`.
  - `bram`: STR 12 DEX 16 CON 14 INT 10 WIS 12 CHA 8; armor leather; weapons `[longbow, shortsword]`;
    items `{potion_of_healing: 1}`; choices `{fighting_style: archery}`.
- maps: `crossroads`:

```
################
#..............#
#..#...........#
#..#......##...#
#..............#
#.....##.......#
#..............#
#..........#...#
#..............#
################
```

- encounters: `wolf_ambush`, map crossroads; party `heroes` ("Heroes"): aria character at (2,4), bram character at
  (1,6); party `raiders` ("Raiders"): wolf_1 wolf (12,2), wolf_2 wolf (13,7), bandit_1 bandit (14,4),
  bandit_2 bandit (13,5).

`tests/dnd/conftest.py`
- fixture `content() -> ContentDB` returning `default_content()`.
- (Task 5 adds the `arena` helper.)

- [ ] **Step 1: Write the failing tests**

```python
# tests/dnd/content/test_loader.py
def test_default_content_loads_slice(content):
    assert {"aria", "bram"} <= content.characters.keys()
    assert {"wolf", "bandit"} <= content.monsters.keys()
    assert content.encounters["wolf_ambush"].map == "crossroads"
    assert len(content.version) == 12

def test_version_changes_with_content(content):
    changed = content.extend(weapons={"club": WeaponDef(id="club", name="Club", category="simple", kind="melee", damage="1d4", damage_type="bludgeoning")})
    assert changed.version != content.version

@pytest.mark.parametrize(("yaml_text", "message_part"), [
    ("- id: x\n  name: X\n  category: simple\n  kind: melee\n  damage: 1d4\n  damage_type: wet\n", "weapons.yaml"),
    ("- id: x\n  name: X\n  category: simple\n  kind: melee\n  damage: 1d4\n  damage_type: fire\n- id: x\n  name: Y\n  category: simple\n  kind: melee\n  damage: 1d4\n  damage_type: fire\n", "duplicate id 'x'"),
])
def test_invalid_files_raise_content_error(tmp_path, yaml_text, message_part):
    (tmp_path / "weapons.yaml").write_text(yaml_text)
    with pytest.raises(ContentError, match=message_part):
        load_content(tmp_path)
```

```python
# tests/dnd/content/test_schema.py
@pytest.mark.parametrize(("change", "message_part"), [
    (lambda c: c.characters["aria"].model_copy(update={"weapons": ["laser"]}), "characters.aria: weapons.0: unknown weapon 'laser'"),
    (lambda c: c.characters["aria"].model_copy(update={"choices": {"fighting_style": "kung_fu"}}), "unknown option 'kung_fu'"),
])
def test_unknown_references_are_reported(content, change, message_part):
    with pytest.raises(ContentError, match=re.escape(message_part)):
        content.extend(characters={"aria": change(content)})

def test_member_on_wall_is_rejected(content): ...   # member at (0,0) → ContentError mentioning "not a floor cell"
def test_unknown_condition_in_predicate_is_rejected(content): ...
def test_ranged_attack_requires_ranges(): ...       # AttackDef(kind="ranged", no ranges) → ValidationError
def test_invalid_expression_is_rejected(): ...      # HealEffect(amount="foo") → ValidationError
```

- [ ] **Step 2: Run** `uv run pytest tests/dnd/content -v` — Expected: FAIL (import errors)
- [ ] **Step 3: Implement schema modules, `db.py`, `loader.py`, `dnd/content/__init__.py` re-exports and write the YAML data files with the values above**
- [ ] **Step 4: Run** `uv run pytest tests/dnd -v && make lint` — Expected: PASS
- [ ] **Step 5: Commit** `git commit -m "feat: add content schema, loader and slice data"`

---

### Task 4: Geometry

**Files:**
- Create: `dnd/engine/geometry.py`, `tests/dnd/engine/test_geometry.py`

**Interfaces:**
- Produces:
  - `class GridMap(BaseModel)`: `width: int`, `height: int`, `walls: set[Cell]`; `@classmethod from_rows(rows: list[str]) -> GridMap`;
    `is_floor(cell: Cell) -> bool` (inside and not wall)
  - `distance_ft(a: Cell, b: Cell) -> int` — `5 * max(|dx|, |dy|)`
  - `NEIGHBOR_ORDER = ((0, -1), (1, -1), (1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1))` (N, NE, E, SE, S, SW, W, NW)
  - `line_of_sight(grid: GridMap, a: Cell, b: Cell) -> bool` — Bresenham from a to b; visible if no cell strictly
    between a and b is a wall, checked in both directions (a→b or b→a clear counts as visible, so LOS is symmetric).
  - `class StepCost(Protocol)`: `__call__(from_cell: Cell, to_cell: Cell) -> tuple[int, int] | None` — returns
    `(provocations, feet)` for one step, or None if the step is forbidden.
  - `find_path(grid: GridMap, start: Cell, goal: Cell, step_cost: StepCost) -> tuple[list[Cell], int, int] | None` —
    Dijkstra minimising `(provocations, feet)` lexicographically; neighbours expanded in `NEIGHBOR_ORDER`; returns
    `(path excluding start, provocations, feet)` or None. Diagonal steps are forbidden if either orthogonal neighbour
    is a wall (no corner cutting) — enforced inside `find_path`, before calling `step_cost`.
  - `reachable_cells(grid, start, budget_ft, step_cost) -> dict[Cell, int]` — min feet to each cell within budget
    (ignoring provocations), excluding start.

- [ ] **Step 1: Write the failing tests**

```python
ROWS = ["#####", "#...#", "#.#.#", "#...#", "#####"]
FLAT = lambda a, b: (0, 5)

@pytest.mark.parametrize(("a", "b", "feet"), [((1, 1), (1, 1), 0), ((1, 1), (3, 3), 10), ((0, 0), (4, 1), 20)])
def test_distance_ft(a, b, feet): ...

@pytest.mark.parametrize(("a", "b", "visible"), [((1, 1), (3, 1), True), ((1, 2), (3, 2), False), ((1, 1), (3, 3), False)])
def test_line_of_sight(a, b, visible): ...

def test_line_of_sight_is_symmetric(): ...  # for all floor cell pairs in ROWS, los(a,b) == los(b,a)

def test_no_corner_cutting():
    grid = GridMap.from_rows(["####", "#..#", "#.##", "####"])
    path, _, feet = find_path(grid, (1, 2), (2, 1), FLAT)
    assert path == [(1, 1), (2, 1)] and feet == 10

def test_path_prefers_fewer_provocations():
    grid = GridMap.from_rows(["#####", "#...#", "#...#", "#####"])
    cost = lambda a, b: (1 if b == (2, 1) else 0, 5)
    path, provocations, _ = find_path(grid, (1, 1), (3, 1), cost)
    assert provocations == 0 and (2, 1) not in path

def test_unreachable_goal_returns_none(): ...
def test_reachable_cells_respects_budget(): ...   # budget 5 from (1,1) in ROWS → {(2,1),(1,2)}; (2,2) is wall
```

- [ ] **Step 2: Run** `uv run pytest tests/dnd/engine/test_geometry.py -v` — Expected: FAIL
- [ ] **Step 3: Implement `dnd/engine/geometry.py`**
- [ ] **Step 4: Run** — Expected: PASS
- [ ] **Step 5: Commit** `git commit -m "feat: add grid geometry and pathfinding"`

---

### Task 5: State, choices, events and `new_game`

**Files:**
- Create: `dnd/engine/state.py`, `dnd/engine/choices.py`, `dnd/engine/events.py`, `dnd/engine/stats.py` (only
  `ability_mod`, `proficiency_bonus` in this task), `dnd/engine/setup.py`, `tests/dnd/engine/test_setup.py`
- Modify: `tests/dnd/conftest.py` (add `arena`)

**Interfaces:**
- Consumes: ContentDB and schema (Task 3), Dice (Task 1), GridMap (Task 4)
- Produces:

`state.py`
- `ActiveCondition`: `condition: str`, `source: str`, `expires: Literal["start_of_turn", "never"]`
- `TurnBudget`: `actions: int = 1`, `bonus_actions: int = 1`, `reaction_available: bool = True`,
  `movement_left_ft: int = 0`, `disengaged: bool = False`
- `DeathSaves`: `successes: int = 0`, `failures: int = 0`, `stable: bool = False`
- `Creature`: `id`, `name`, `party`, `kind: Literal["character", "monster"]`, `ref`, `level: int` (monsters: 0),
  `abilities: dict[Ability, int]`, `proficiency_bonus: int`, `saves: list[Ability]`, `max_hp`, `hp`, `speed_ft`,
  `position: Cell`, `base_ac: int | None` (monsters), `armor: ArmorDef | None`, `shield: ArmorDef | None`,
  `weapons: list[WeaponDef]`, `weapon_proficiencies`, `armor_proficiencies`, `attacks: list[AttackDef]` (monsters),
  `rules: list[SourcedRule]`, `actions: list[ActionDef]`, `resources: dict[str, int]`, `items: dict[str, int]`,
  `resistances/immunities/vulnerabilities: list[DamageType]`, `conditions: list[ActiveCondition] = []`,
  `budget: TurnBudget = TurnBudget()`, `death_saves: DeathSaves = DeathSaves()`, `dead: bool = False`
  - properties `is_conscious` (not dead, hp > 0), `is_alive` (not dead)
- `SourcedRule`: `source: str` (feature/trait/item id), `rule: Rule`
- `MoveInProgress`: `actor: str`, `remaining: list[Cell]`, `cost_per_step: list[int]`
- `Outcome`: `winner: str`, `round: int`
- `GameState`: `encounter: str`, `content_version: str`, `seed: int`, `dice: Dice`, `grid: GridMap`, `round: int`,
  `turn_order: list[str]`, `turn_index: int`, `creatures: dict[str, Creature]`, `parties: dict[str, str]` (id → name),
  `conditions: dict[str, ConditionDef]`, `consumables: dict[str, ConsumableDef]`, `pending: PendingChoice | None`,
  `move_in_progress: MoveInProgress | None = None`, `outcome: Outcome | None = None`, `history: list[Choice] = []`
  - property `current_actor -> Creature`

`choices.py` — options carry `label: str`; discriminated on `type`:
- Options: `MoveOption{type: "move", reachable: dict[str, int]}` (key `"x,y"` → feet; string keys keep JSON simple),
  `AttackOption{type: "attack", attack: str, targets: list[str]}`, `UseOption{type: "use", action: str, targets: list[str]}`,
  `SimpleOption{type: Literal["dash", "disengage", "dodge", "stand_up", "end_turn", "decline"]}`,
  `OpportunityAttackOption{type: "opportunity_attack", attack: str, target: str}`
- Choices: `MoveChoice{type: "move", to: Cell, via: list[Cell] = []}`, `AttackChoice{type: "attack", attack: str, target: str}`,
  `UseChoice{type: "use", action: str, target: str}`, `SimpleChoice{type: Literal[...same as SimpleOption]}`,
  `OpportunityAttackChoice{type: "opportunity_attack", attack: str, target: str}`
- `Choice` = the union; `Option` = the union
- `PendingChoice`: `actor: str`, `kind: Literal["turn", "reaction"]`, `options: list[Option]`
- `class IllegalChoice(ValueError)`

`events.py` — each event a model with `type: Literal[...]`; `Event` = discriminated union:
- `Contribution`: `source: str`, `kind: Literal["add", "advantage", "disadvantage", "set", "auto_fail", "auto_crit"]`,
  `value: int | None = None`, `dice: list[int] = []`
- `InitiativeRolled{order: list[InitiativeEntry(actor, roll, total)]}`, `TurnStarted{actor, round}`,
  `Moved{actor, path: list[Cell], feet: int}`, `ActionTaken{actor, action: str}`,
  `AttackRolled{actor, target, attack, d20: D20Result, contributions, total, target_ac, hit, crit}`,
  `SavingThrowRolled{actor, ability, dc, d20: D20Result, contributions, total, success}`,
  `DamageDealt{target, source, amount, damage_type, dice, contributions, adjustment: Literal["none", "resisted", "vulnerable", "immune"]}`,
  `Healed{target, source, amount, dice}`, `ConditionAdded{target, condition}`, `ConditionRemoved{target, condition}`,
  `ResourceSpent{actor, resource, remaining}`, `ReactionOffered{actor, trigger: Literal["opportunity_attack"], against: str}`,
  `CreatureDowned{target, dead: bool}`,
  `DeathSaveRolled{actor, roll, successes, failures, outcome: Literal["continue", "stable", "dead", "revived"]}`,
  `TurnEnded{actor}`, `EncounterEnded{winner, round}`

`stats.py` (this task)
- `ability_mod(score: int) -> int` — `(score - 10) // 2`
- `proficiency_bonus(level: int) -> int` — `2 + (level - 1) // 4`

`setup.py`
- `new_game(content: ContentDB, encounter: EncounterDef | str, seed: int, *, forced_rolls: Sequence[int] = ()) -> tuple[GameState, list[Event]]`
  - Builds creatures from member defs. Characters: rules/actions/resources from class features with `level ≤ level`,
    subclass features likewise, and the chosen option of each feature with options (option's rules/actions/resources).
    Resource `max` evaluated with the character's variables. HP: `hit_die + con_mod` at level 1, plus
    `(hit_die // 2 + 1 + con_mod)` per level after. Aria and Bram ⇒ 28. Item use actions come from consumables.
  - Monsters: traits' rules, attacks, `base_ac`, fixed hp.
  - `conditions` and `consumables` copied in full from content.
  - Initiative: in encounter member order, roll `d20 + dex_mod`; sort by total desc, then dex score desc, then member
    order. Emit `InitiativeRolled`. Round 1, then `start_turn` of the first actor (Task 7 provides `start_turn`;
    in this task set `pending` to a placeholder turn `PendingChoice` with only `end_turn` and the `TurnStarted` event;
    Task 7 replaces this with the real call).

`tests/dnd/conftest.py`
- `arena(content: ContentDB, rows: list[str], members: list[tuple[str, str, str, str, Cell]], seed: int = 1, forced_rolls: Sequence[int] = ()) -> tuple[GameState, list[Event]]`
  — tuple is `(party_id, member_id, kind, ref, at)`; builds a MapDef `"arena"` and an EncounterDef `"arena"` via
  `content.extend`, then calls `new_game`. Party names equal party ids.

- [ ] **Step 1: Write the failing tests**

```python
def test_slice_characters_are_built(content):
    state, _ = new_game(content, "wolf_ambush", seed=1)
    aria, bram = state.creatures["aria"], state.creatures["bram"]
    assert (aria.max_hp, bram.max_hp) == (28, 28)
    assert aria.proficiency_bonus == 2
    assert {r.source for r in aria.rules} == {"defense", "improved_critical"}
    assert {a.id for a in aria.actions} == {"second_wind", "action_surge"}
    assert aria.resources == {"second_wind": 1, "action_surge": 1}
    assert "potion_of_healing" in {a.id for a in bram.actions}

def test_level_gates_features(content):
    level_one = content.characters["aria"].model_copy(update={"level": 1})
    state, _ = new_game(content.extend(characters={"aria": level_one}), "wolf_ambush", seed=1)
    assert {a.id for a in state.creatures["aria"].actions} == {"second_wind"}
    assert state.creatures["aria"].max_hp == 12

def test_initiative_order_and_event(content):
    # 6 members in order aria, bram, wolf_1, wolf_2, bandit_1, bandit_2; forced d20s:
    state, events = new_game(content, "wolf_ambush", seed=1, forced_rolls=[10, 10, 2, 15, 9, 1])
    assert state.turn_order == ["wolf_2", "bram", "aria", "bandit_1", "wolf_1", "bandit_2"]
    assert isinstance(events[0], InitiativeRolled)
    assert state.round == 1 and state.pending.actor == "wolf_2"

def test_same_seed_same_game(content):
    assert new_game(content, "wolf_ambush", seed=5) == new_game(content, "wolf_ambush", seed=5)
```

(Totals for the initiative test: aria 10+1=11, bram 10+3=13, wolf_1 2+2=4, wolf_2 15+2=17, bandit_1 9+1=10,
bandit_2 1+1=2.)

- [ ] **Step 2: Run** `uv run pytest tests/dnd/engine/test_setup.py -v` — Expected: FAIL
- [ ] **Step 3: Implement the four modules and the `arena` helper**
- [ ] **Step 4: Run** — Expected: PASS
- [ ] **Step 5: Commit** `git commit -m "feat: add engine state and game setup"`

---

### Task 6: Predicates, modifier pipeline and derived stats

**Files:**
- Create: `dnd/engine/predicates.py`, `dnd/engine/modifiers.py`, `tests/dnd/engine/test_modifiers.py`,
  `tests/dnd/engine/test_stats.py`
- Modify: `dnd/engine/stats.py`

**Interfaces:**
- Consumes: state (Task 5), geometry (Task 4), expressions (Task 2)
- Produces:
  - `evaluate_predicate(state: GameState, predicate: Predicate, actor: Creature, target: Creature | None, attack: AttackProfile | None) -> bool`
    — predicates needing a target or attack return False when it is None.
  - `variables_for(creature: Creature) -> dict[str, int]` (in `stats.py`) — the `VARIABLE_NAMES` values.
  - `class Query(BaseModel)`: `kind: QueryKind`, `actor: str`, `target: str | None = None`,
    `attack: AttackProfile | None = None`, `ability: Ability | None = None`
  - `class QueryResult(BaseModel)`: `contributions: list[Contribution]`, `add: int`, `mode: RollMode`,
    `set_value: int | None`, `auto_fail: bool`, `auto_crit: bool`
  - `query(state: GameState, request: Query) -> QueryResult` — collects `self` rules of the actor and `incoming`
    rules of the target. A creature's rules = its `rules` plus the rules of each active condition (and conditions in
    `also_apply`, recursively, each once). Filter by `affects == kind` and, for `saving_throw`, matching `ability`
    when the rule sets one. Evaluate `when`. `add` expressions are evaluated with the rule owner's variables and
    `state.dice` (dice rolls happen here, in rule order: owner order actor then target, then rule list order).
    Advantage and disadvantage cancel to `normal` if both are present (any count). `set_value`: highest `set`.
  - `stats.py`:
    - `class AttackProfile(BaseModel)`: `id`, `name`, `kind`, `to_hit: int`, `to_hit_parts: list[Contribution]`,
      `reach_ft`, `normal_range_ft`, `long_range_ft`, `damage: str`, `damage_type`, `on_hit: list[Effect]`,
      `weapon: WeaponDef | None`
    - `attack_profiles(creature: Creature) -> list[AttackProfile]` — monsters: from `attacks`, `to_hit` as given
      (one part `"stat_block"`). Characters: one per weapon; ability = STR for melee, DEX for ranged, the higher for
      finesse; `to_hit` = ability mod + proficiency (if category proficient); damage = weapon damage + `" + <mod>"`,
      where a versatile weapon uses `versatile_damage` only if no shield is worn and it is the only weapon carried;
      `reach_ft` 10 if `reach` else 5; profile id = weapon id.
    - `armor_class(state: GameState, creature: Creature) -> tuple[int, list[Contribution]]` — monster: `base_ac`;
      no armor: 10 + DEX mod; armor: `base_ac + min(dex_mod, dex_cap)` (no cap if None); shield +2; then `query`
      `armor_class` `add` contributions; `set` overrides the total.
    - `speed_ft(state, creature) -> int` — `speed_ft` then `query` speed (`set` wins, else add).
    - `crit_threshold(state, creature) -> int` — 20, or lowest `set` from `crit_threshold` query.

- [ ] **Step 1: Write the failing tests**

```python
# test_stats.py
@pytest.mark.parametrize(("member", "ac"), [("aria", 19), ("bram", 14), ("wolf_1", 13), ("bandit_1", 12)])
def test_armor_class_of_slice_creatures(content, member, ac): ...

def test_attack_profiles_of_bram(content):
    longbow, shortsword = attack_profiles(new_game(content, "wolf_ambush", seed=1)[0].creatures["bram"])
    assert (longbow.to_hit, longbow.damage, longbow.normal_range_ft) == (5, "1d8 + 3", 150)
    assert (shortsword.to_hit, shortsword.damage) == (5, "1d6 + 3")

def test_aria_uses_one_handed_longsword_with_shield(content): ...   # damage "1d8 + 3"
def test_crit_threshold_champion_is_19(content): ...
```

```python
# test_modifiers.py
def test_archery_adds_two_to_ranged_attack_only(content): ...   # bram longbow: add == 2; shortsword: add == 0
def test_pack_tactics_needs_adjacent_ally(content):              # arena: wolf_1 adjacent to aria, wolf_2 adjacent or not
    ...
@pytest.mark.parametrize(("attacker_at", "mode"), [((2, 1), "advantage"), ((5, 1), "disadvantage")])
def test_prone_target_by_distance(content, attacker_at, mode): ... # add ActiveCondition prone to target at (1,1)
def test_advantage_and_disadvantage_cancel(content): ...        # prone attacker attacking prone target within 5 ft → normal
def test_unconscious_applies_prone_rules_once(content): ...      # unconscious target, attacker adjacent: mode advantage, auto_crit True, exactly one prone contribution
def test_unconscious_auto_fails_dex_save(content): ...
def test_dodging_gives_dex_save_advantage_only(content): ...     # dex → advantage; str → normal
```

- [ ] **Step 2: Run** `uv run pytest tests/dnd/engine/test_stats.py tests/dnd/engine/test_modifiers.py -v` — Expected: FAIL
- [ ] **Step 3: Implement**
- [ ] **Step 4: Run** — Expected: PASS
- [ ] **Step 5: Commit** `git commit -m "feat: add modifier pipeline and derived stats"`

---

### Task 7: Turn flow, options and simple actions

**Files:**
- Create: `dnd/engine/turns.py`, `dnd/engine/options.py`, `dnd/engine/apply.py`, `tests/dnd/engine/test_turns.py`
- Modify: `dnd/engine/setup.py` (call `start_turn`), `dnd/engine/__init__.py` (export `new_game`, `apply`)

**Interfaces:**
- Consumes: everything above
- Produces:
  - `apply(state: GameState, choice: Choice) -> tuple[GameState, list[Event]]` — deep-copies `state`; raises
    `IllegalChoice` (from the original, untouched state) if `state.pending` is None or the choice does not match a
    pending option; appends the choice to `history`; dispatches; then runs automatic steps until a choice is needed
    or the encounter ends.
  - `start_turn(state: GameState, events: list[Event]) -> None` (mutates working copy): emit `TurnStarted`; remove the
    actor's conditions with `expires == "start_of_turn"` (emit `ConditionRemoved`); reset budget: `actions=1`,
    `bonus_actions=1`, `reaction_available=True`, `movement_left_ft = speed_ft(...)`, `disengaged=False`. Dead or
    stable creatures: skip straight to `end_turn`. (Unconscious death-save handling arrives in Task 9.) Otherwise set
    `pending = PendingChoice(actor, "turn", turn_options(state, actor))`.
  - `end_turn(state, events) -> None`: emit `TurnEnded`; advance `turn_index` (wrap ⇒ `round += 1`); `start_turn`.
  - `turn_options(state, actor: Creature) -> list[Option]` — this task: `move` (if `reachable` non-empty), `dash`
    and `disengage` and `dodge` (if `actions ≥ 1`), `stand_up` (if prone and `movement_left_ft ≥ speed // 2`),
    `end_turn` (always). Incapacitated actors only get `end_turn`. Labels e.g. `"Dash"`, `"Move (up to 30 ft)"`.
  - Simple actions: `dash` → actions −1, `movement_left_ft += speed_ft`; `disengage` → actions −1, `disengaged=True`;
    `dodge` → actions −1, add `dodging` (`expires="start_of_turn"`); `stand_up` → movement −`speed // 2`, remove
    prone; each emits `ActionTaken` (+ condition events).
  - Move in this task: `MoveChoice` validated with `preview_move` (Task 8 adds opportunity attacks); emits `Moved`;
    spends feet. Step cost: 5 ft per step, 10 ft when the mover is prone; cells holding a creature of another party
    (alive) are forbidden; cells holding an ally may be passed but not ended in; dead creatures do not block.
  - `preview_move(state: GameState, actor_id: str, to: Cell, via: Sequence[Cell] = ()) -> MovePreview` in
    `dnd/engine/movement.py` — `MovePreview(path: list[Cell], feet: int, provokes: list[str])`; finds the path leg by
    leg through `via` then `to` with `find_path`; raises `IllegalChoice` if unreachable, over budget or ending on an
    occupied cell. (`provokes` is always `[]` until Task 8.)

- [ ] **Step 1: Write the failing tests**

```python
ROWS = ["########", "#......#", "#......#", "#......#", "########"]
DUEL = [("a", "hero", "character", "aria", (1, 1)), ("b", "wolf", "monster", "wolf", (6, 3))]

def test_apply_does_not_mutate_input(content):
    state, _ = arena(content, ROWS, DUEL, forced_rolls=[20, 1])
    before = state.model_dump()
    apply(state, SimpleChoice(type="dash"))
    assert state.model_dump() == before

@pytest.mark.parametrize("choice", [SimpleChoice(type="decline"), MoveChoice(to=(0, 0)), MoveChoice(to=(6, 3)), AttackChoice(attack="longsword", target="wolf")])
def test_illegal_choices_raise(content, choice): ...  # hero acts first; each raises IllegalChoice and input is unchanged

def test_end_turn_advances_and_wraps_round(content):  # hero first (forced 20 vs 1), two end_turns → round 2, hero again
    ...
def test_dash_doubles_movement_and_spends_action(content): ...   # movement_left 60, no dash/dodge/disengage option left
def test_dodge_expires_at_start_of_own_turn(content): ...
def test_prone_movement_and_stand_up(content): ...               # prone: 2 steps cost 20 ft; stand_up costs 15 and removes prone
def test_move_through_ally_but_not_enemy(content): ...
def test_cannot_end_on_ally(content): ...
def test_preview_move_with_waypoint(content): ...                # via forces a detour; feet reflects detour
```

- [ ] **Step 2: Run** `uv run pytest tests/dnd/engine/test_turns.py -v` — Expected: FAIL
- [ ] **Step 3: Implement**
- [ ] **Step 4: Run** `uv run pytest tests/dnd -v` — Expected: PASS (Task 5 tests still pass with the real `start_turn`)
- [ ] **Step 5: Commit** `git commit -m "feat: add turn flow and simple actions"`

---

### Task 8: Attacks, effects and opportunity attacks

**Files:**
- Create: `dnd/engine/combat.py`, `tests/dnd/engine/test_attacks.py`, `tests/dnd/engine/test_opportunity_attacks.py`
- Modify: `dnd/engine/options.py`, `dnd/engine/apply.py`, `dnd/engine/movement.py`

**Interfaces:**
- Produces:
  - Attack options: one `AttackOption` per attack profile with at least one valid target, if `actions ≥ 1` and not
    incapacitated. Valid target: alive, other party. Melee: `distance_ft ≤ reach_ft`. Ranged: line of sight and
    `distance_ft ≤ long_range_ft`. Label `"Attack with Longsword"`.
  - `resolve_attack(state, attacker: Creature, target: Creature, profile: AttackProfile, events) -> None`:
    1. `query(attack_roll)`; extra disadvantage contributions added by the engine with source ids `"long_range"`
       (ranged, distance > normal range) and `"hostile_adjacent"` (ranged, any conscious creature of another party
       within 5 ft of the attacker); recompute mode with cancellation.
    2. `d20` with the mode. Crit if `kept ≥ crit_threshold` or (hit and `auto_crit`). Natural 1: miss. Natural 20 or
       `kept ≥ crit_threshold`: hit. Else hit if `kept + to_hit + add ≥ AC`. Emit `AttackRolled`.
    3. On hit: damage = `evaluate(profile.damage, ..., crit)` + `query(damage_roll).add`; then target adjustments
       (immune ⇒ 0, resistant ⇒ `// 2`, vulnerable ⇒ ×2). Emit `DamageDealt`. Apply `on_hit` effects.
    4. Call `take_damage(state, target, amount, crit, events)` (Task 10 completes the 0-HP rules; in this task: hp
       floors at 0, monsters at 0 become dead + `CreatureDowned(dead=True)`).
  - `apply_effects(state, source: Creature, target: Creature, effects: list[Effect], origin: str, events) -> None` —
    handles all five effect types. `SaveEffect`: `saving_throw(...)` then the branch. `GrantActionEffect`:
    `budget.actions += 1`.
  - `saving_throw(state, creature, ability: Ability, dc: int, events) -> bool` (in `stats.py` or `combat.py`):
    `d20 + ability_mod + (proficiency if ability in saves) + query(saving_throw, ability).add`; `auto_fail` ⇒ fail
    without rolling... **still roll** (keeps RNG order uniform) but report `success=False`. Emit `SavingThrowRolled`.
  - Apply `AttackChoice`: `actions −= 1`, `resolve_attack`.
  - Opportunity attacks in movement: a step from cell A to cell B provokes creature X if X is alive, conscious, not
    incapacitated, of another party, has `reaction_available`, has a melee attack profile, A is within X's reach and
    B is not, and the mover has not disengaged. `StepCost` returns `provocations = 1` for such steps (feeds
    `find_path`). `preview_move.provokes` lists provoking creature ids in path order.
  - Executing a move: walk the path step by step. Before a provoking step, set
    `move_in_progress = MoveInProgress(actor, remaining, ...)`, emit `ReactionOffered`, set
    `pending = PendingChoice(X, "reaction", [OpportunityAttackOption(attack=<first melee profile>, target=mover, label=...), SimpleOption(type="decline")])`.
    The mover is still in cell A when the attack resolves. After the reaction (`reaction_available=False` on use):
    if the mover is no longer conscious, clear `move_in_progress` and stop; else continue walking (later provoking
    steps can offer further reactions). When the path is done, emit one `Moved` per uninterrupted segment and return
    to the mover's turn options. Movement feet are spent per step actually taken.

- [ ] **Step 1: Write the failing tests**

```python
# test_attacks.py — use arena + forced_rolls; initiative rolls first, then attack d20, then damage dice
@pytest.mark.parametrize(("d20", "hit", "crit"), [(1, False, False), (7, False, False), (8, True, False), (19, True, True), (20, True, True)])
def test_aria_attack_outcomes_vs_wolf(content, d20, hit, crit): ...   # aria +5 vs AC 13: 7 → 12 miss, 8 → 13 hit; champion crits on 19
def test_crit_doubles_damage_dice(content): ...                          # forced d8s [4, 6] + 3 → 13
def test_ranged_long_range_has_disadvantage(content): ...                # contribution source "long_range"
def test_ranged_with_adjacent_enemy_has_disadvantage(content): ...       # "hostile_adjacent"
def test_no_line_of_sight_no_ranged_target(content): ...
@pytest.mark.parametrize(("field", "amount"), [("resistances", 3), ("vulnerabilities", 14), ("immunities", 0)])
def test_damage_adjustments(content, field, amount): ...                 # custom monster via content.extend; base damage 7
def test_wolf_bite_knocks_prone_on_failed_save(content): ...
def test_wolf_bite_no_prone_on_successful_save(content): ...
def test_monster_at_zero_hp_dies(content): ...
```

```python
# test_opportunity_attacks.py
def test_leaving_reach_offers_reaction(content): ...      # pending.kind == "reaction", actor == enemy, mover still at A
def test_disengage_prevents_reaction(content): ...
def test_reaction_used_once_per_round(content): ...
def test_decline_continues_movement(content): ...
def test_preview_move_lists_provokers_and_path_avoids_them(content): ...
def test_opportunity_attack_drop_stops_movement(content):
    # Review Focus 3: mover with 1 hp, bandit OA hits → movement stops in cell A, remaining path discarded,
    # monster mover dies / PC mover falls (after Task 9: PC turn ends automatically)
    ...
```

- [ ] **Step 2: Run** `uv run pytest tests/dnd/engine/test_attacks.py tests/dnd/engine/test_opportunity_attacks.py -v` — Expected: FAIL
- [ ] **Step 3: Implement**
- [ ] **Step 4: Run** `uv run pytest tests/dnd -v` — Expected: PASS
- [ ] **Step 5: Commit** `git commit -m "feat: add attacks, effects and opportunity attacks"`

---

### Task 9: Dropping to 0 HP, death saves, healing and encounter end

**Files:**
- Create: `tests/dnd/engine/test_dying.py`, `tests/dnd/engine/test_encounter_end.py`
- Modify: `dnd/engine/combat.py`, `dnd/engine/turns.py`, `dnd/engine/apply.py`

**Interfaces:**
- Produces:
  - `take_damage(state, target, amount, crit: bool, events) -> None`:
    - Target above 0: `hp -= amount`. If it reaches 0: excess = `amount - previous_hp`. Monster ⇒ dead.
      Character ⇒ dead if excess ≥ `max_hp`, else add `unconscious` (source `"dying"`, emit `ConditionAdded` for
      unconscious and prone), reset death saves. Emit `CreatureDowned`.
    - Character already at 0 and not dead: failures += 2 if crit else 1; 3+ ⇒ dead (`CreatureDowned(dead=True)`).
  - `heal(state, target, amount, events)`: dead ⇒ no effect; `hp = min(max_hp, hp + amount)`; if it was 0: remove
    `unconscious` (prone stays), reset death saves. Emit `Healed`.
  - Death saves in `start_turn`: a character at 0 HP, not dead and not stable rolls `d20`: 1 ⇒ failures += 2;
    2–9 ⇒ +1; 10–19 ⇒ successes +1; 20 ⇒ hp 1, unconscious removed, outcome `"revived"`, and the turn continues
    normally. 3 successes ⇒ `stable=True`; 3 failures ⇒ dead. Emit `DeathSaveRolled`; unless revived, `end_turn`
    automatically.
  - Use actions (`UseChoice`): `UseOption` per creature action/consumable that has budget for its cost (`free`
    always), `resources[uses] ≥ 1`, and for consumables `items[id] ≥ 1`. Targets: `self` ⇒ `[actor]`;
    `self_or_adjacent` ⇒ actor + alive creatures within 5 ft (any party). Applying spends the cost, the resource
    (`ResourceSpent`) or one item, emits `ActionTaken`, then `apply_effects`. (Fighter's Second Wind and Action Surge
    are exercised in Task 10.)
  - Encounter end: after every automatic step, if a party has no conscious member, set
    `outcome = Outcome(winner=<other party>, round)`, emit `EncounterEnded` once, set `pending = None`, stop.
  - `apply` on a state with `outcome` set raises `IllegalChoice("encounter is over")`.

- [ ] **Step 1: Write the failing tests**

```python
# test_dying.py
def test_character_at_zero_falls_unconscious_and_prone(content): ...
def test_massive_damage_kills_outright(content): ...
@pytest.mark.parametrize(("forced", "successes", "failures", "outcome"), [([10], 1, 0, "continue"), ([5], 0, 1, "continue"), ([1], 0, 2, "continue"), ([20], 0, 0, "revived")])
def test_death_save_results(content, forced, successes, failures, outcome): ...
def test_three_successes_stabilise_and_stop_rolling(content): ...
def test_damage_while_down_adds_failures_crit_adds_two(content): ...
def test_potion_wakes_unconscious_ally(content): ...    # bram gives potion to adjacent downed aria; aria hp > 0, still prone; items empty
def test_potion_not_offered_to_distant_ally(content): ...
def test_cannot_heal_dead(content): ...
```

```python
# test_encounter_end.py
def test_killing_last_enemy_ends_encounter(content):
    # Review Focus 4
    state, events = ...  # aria kills the only wolf with a forced crit
    assert state.pending is None and state.outcome.winner == "hero"
    assert sum(isinstance(e, EncounterEnded) for e in events) == 1
    with pytest.raises(IllegalChoice):
        apply(state, SimpleChoice(type="end_turn"))

def test_all_heroes_unconscious_is_a_loss(content): ...
```

- [ ] **Step 2: Run** `uv run pytest tests/dnd/engine/test_dying.py tests/dnd/engine/test_encounter_end.py -v` — Expected: FAIL
- [ ] **Step 3: Implement**
- [ ] **Step 4: Run** `uv run pytest tests/dnd -v` — Expected: PASS (re-enable the PC part of `test_opportunity_attack_drop_stops_movement`)
- [ ] **Step 5: Commit** `git commit -m "feat: add dying, death saves, healing and encounter end"`

---

### Task 10: Fighter features end to end

**Files:**
- Create: `tests/dnd/engine/test_fighter.py`

No new engine code is expected; this task proves the data-driven features through `apply`. Fix gaps found.

- [ ] **Step 1: Write the failing tests**

```python
def test_second_wind_heals_and_spends_bonus_action(content): ...   # forced d10 = 6 → +9 (level 3); resource 0; no second option
def test_second_wind_not_offered_when_spent(content): ...
def test_action_surge_grants_second_attack(content): ...           # attack, use action_surge (free), attack again; third not offered
def test_defense_style_only_with_armor(content): ...               # aria with armor=None, shield=None: AC 11 (10 + DEX 1), no "defense" contribution
@pytest.mark.parametrize(("weapons", "add"), [(["longsword"], 2), (["longsword", "shortsword"], 0)])
def test_dueling_adds_two_to_one_handed_melee(content, weapons, add): ...  # aria with choices {fighting_style: dueling}, shield kept
def test_spent_second_wind_choice_is_illegal(content): ...         # Review Focus 2: UseChoice second_wind after use → IllegalChoice, state unchanged
def test_improved_critical_on_19(content): ...
```

- [ ] **Step 2: Run** `uv run pytest tests/dnd/engine/test_fighter.py -v` — Expected: FAIL or PASS; any failure is a real gap
- [ ] **Step 3: Fix gaps in engine code (not in tests)**
- [ ] **Step 4: Run** `uv run pytest tests/dnd -v` — Expected: PASS
- [ ] **Step 5: Commit** `git commit -m "test: cover fighter features end to end"`

---

### Task 11: Party view

**Files:**
- Create: `dnd/engine/view.py`, `tests/dnd/engine/test_view.py`
- Modify: `dnd/engine/__init__.py` (export `party_view`, `PartyView`)

**Interfaces:**
- Produces:
  - `HealthState = Literal["unhurt", "hurt", "bloodied", "near_death", "down"]`
  - `health_state(hp: int, max_hp: int, *, dead: bool) -> HealthState` — dead or 0 ⇒ down; hp == max ⇒ unhurt;
    `hp * 4 ≤ max_hp` ⇒ near_death; `hp * 2 ≤ max_hp` ⇒ bloodied; else hurt.
  - `CreatureView`: `id`, `name`, `party`, `kind`, `position`, `conditions: list[str]`, `health: HealthState`,
    `dead: bool`, and `details: CreatureDetails | None`
  - `CreatureDetails`: `hp`, `max_hp`, `ac`, `abilities`, `speed_ft`, `resources`, `items`, `death_saves`,
    `attacks: list[AttackProfile]`, `actions: list[ActionDef]`
  - `PartyView`: `party: str`, `round: int`, `active_actor: str | None`, `width`, `height`, `walls: list[Cell]`,
    `visible_cells: list[Cell]`, `creatures: list[CreatureView]`, `pending: PendingChoice | None` (only when the
    pending actor is in this party, else None), `outcome: Outcome | None`
  - `party_view(state: GameState, party: str, *, debug: bool = False) -> PartyView` — visible cells = union of cells
    in line of sight of each conscious member (whole map, all walls known). Own party: all members, with `details`.
    Other parties: only creatures standing in a visible cell, `details=None` unless `debug`. `debug=True`: every
    creature, every cell visible, details for all.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.parametrize(("hp", "max_hp", "dead", "health"), [(28, 28, False, "unhurt"), (20, 28, False, "hurt"), (14, 28, False, "bloodied"), (7, 28, False, "near_death"), (0, 28, False, "down"), (5, 28, True, "down")])
def test_health_state(hp, max_hp, dead, health): ...

def test_enemy_behind_wall_is_hidden(content): ...
def test_fog_is_union_of_conscious_members(content): ...          # second member sees the enemy → visible
def test_unconscious_member_does_not_see(content): ...
def test_enemy_details_hidden_unless_debug(content): ...
def test_pending_only_for_own_party(content): ...
```

- [ ] **Step 2: Run** `uv run pytest tests/dnd/engine/test_view.py -v` — Expected: FAIL
- [ ] **Step 3: Implement**
- [ ] **Step 4: Run** — Expected: PASS
- [ ] **Step 5: Commit** `git commit -m "feat: add shared party view with hidden enemy stats"`

---

### Task 12: Saves, controllers, session loop and the full slice encounter

**Files:**
- Create: `dnd/engine/saves.py`, `dnd/agents/base.py`, `dnd/agents/scripted.py`, `dnd/agents/policy.py`,
  `dnd/server/session.py`
- Create: `tests/dnd/engine/test_saves.py`, `tests/dnd/agents/__init__.py`, `tests/dnd/agents/test_policy.py`,
  `tests/dnd/server/__init__.py`, `tests/dnd/server/test_session.py`
- Modify: `dnd/engine/__init__.py` (export `save_game`, `load_game`, `SaveFile`, `IncompatibleSave`, `preview_move`)

**Interfaces:**
- Produces:
  - `saves.py`: `ENGINE_VERSION = "0.1.0"`; `SaveFile(BaseModel)`: `engine_version`, `content_version`, `encounter`,
    `seed`, `choices: list[Choice]`; `save_game(state: GameState) -> SaveFile`;
    `load_game(save: SaveFile, content: ContentDB) -> GameState` — raises `IncompatibleSave` (a `ValueError`) with
    message `"save is for engine <a>/content <b>, running engine <c>/content <d>"` if either version differs; else
    `new_game` + `apply` each choice. Saves only cover encounters that exist in content by id.
  - `agents/base.py`: `class Controller(Protocol): async def choose(self, view: PartyView, pending: PendingChoice) -> Choice: ...`
  - `agents/scripted.py`: `ScriptedController(choices: Sequence[Choice])` — returns them in order;
    `ScriptExhausted(RuntimeError)` when empty.
  - `agents/policy.py`: `BasicPolicy` (stateless, deterministic, uses only the view and pending):
    - reaction pending ⇒ take the opportunity attack.
    - turn pending: 1) first `AttackOption` (option order) ⇒ target the nearest visible target (ties: lowest id);
      2) else, if a `MoveOption` exists and some reachable cell is strictly closer to the nearest visible enemy than
      the current cell ⇒ move to the reachable cell minimising (distance to that enemy, feet, y, x);
      3) else `end_turn`.
  - `server/session.py`:
    `async def run_session(state: GameState, controllers: Mapping[str, Controller], emit: Callable[[list[Event]], Awaitable[None]], *, debug_view: bool = False) -> GameState`
    — the loop from the spec; controllers keyed by **actor id**; the view passed is
    `party_view(state, actor.party, debug=debug_view)`; returns the final state.

- [ ] **Step 1: Write the failing tests**

```python
# test_saves.py
def test_save_and_load_round_trip(content): ...        # play some choices, save, load → equal state model_dump
def test_save_survives_json(content): ...              # SaveFile.model_validate_json(save.model_dump_json()) loads equal
@pytest.mark.parametrize("field", ["engine_version", "content_version"])
def test_incompatible_save_is_refused(content, field):
    # Review Focus 5
    save = save_game(new_game(content, "wolf_ambush", seed=3)[0]).model_copy(update={field: "other"})
    with pytest.raises(IncompatibleSave, match="other"):
        load_game(save, content)
```

```python
# test_policy.py
async def test_policy_attacks_nearest(content): ...
async def test_policy_moves_toward_enemy(content): ...
async def test_policy_ends_turn_when_nothing_to_do(content): ...
async def test_policy_takes_opportunity_attack(content): ...
```

```python
# test_session.py
async def test_full_slice_encounter_finishes_deterministically(content):
    async def play(seed: int) -> tuple[GameState, list[Event]]:
        state, events = new_game(content, "wolf_ambush", seed=seed)
        policy = BasicPolicy()
        log = list(events)
        async def emit(batch): log.extend(batch)
        final = await run_session(state, {cid: policy for cid in state.creatures}, emit)
        return final, log
    first, second = await play(11), await play(11)
    assert first[0].outcome is not None
    assert first[1] == second[1]

async def test_replay_of_session_matches(content): ...  # load_game(save_game(final)) == final

async def test_scripted_controller_drives_session(content): ...  # human actors scripted, others BasicPolicy
```

(Async tests use `@pytest.mark.asyncio`, as in `tests/ui/test_character_panel.py`.)

- [ ] **Step 2: Run** `uv run pytest tests/dnd/engine/test_saves.py tests/dnd/agents tests/dnd/server -v` — Expected: FAIL
- [ ] **Step 3: Implement**
- [ ] **Step 4: Run the full suite and CI checks**

Run: `make test`
Expected: format check, lint (mypy + ruff on `agent dnd tests`) and all tests (old and new) PASS

- [ ] **Step 5: Commit** `git commit -m "feat: add saves, controllers and session loop"`

---

## Spec coverage notes

- Spec items for later plans: NPC LLM controller (plan 2), WebSocket protocol, FastAPI, `--debug-view` flag,
  TS type generation, `uv run dnd` (plan 3), web client and screen layout (plan 4).
- `PartyView.debug` implements the data side of `--debug-view`; the flag itself is plan 3.
- Hot-seat: controllers keyed by actor id (Task 12) already allow two human controllers on one socket.
- Ammunition tracking, loading, short rests: not required by the slice; not implemented.
- Triggered rules (`on:`): deferred to step 2 per spec.
