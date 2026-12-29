# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

This is a D&D tactical combat simulator featuring AI-powered NPCs. The game uses Claude (via AWS Bedrock) to control NPCs in turn-based combat, with a Textual-based terminal UI. Players create characters, engage in story mode, and fight tactical battles on grid-based maps.

## Development Commands

### Setup
```bash
# Install dependencies using uv
make install

# Clean install (removes .venv and regenerates lock)
make clean-install
```

### Running the Application
```bash
# Export AWS credentials first
export AWS_ACCESS_KEY_ID="..."
export AWS_SECRET_ACCESS_KEY="..."
export AWS_SESSION_TOKEN="..."

# Run the game
make run
```

### Testing
```bash
# Full CI suite (format check + lint + coverage)
make test

# Run all unit tests with coverage report
make test-coverage

# Run tests without coverage
make unit-test

# Run specific test file or test case
make unit-test TEST_TARGET=tests/path/to/test.py::test_name
```

### Code Quality
```bash
# Lint (mypy + ruff check)
make lint

# Check formatting
make test-format

# Auto-format and fix issues
make format
```

## New core: `dnd/` package

`dnd/` is the rewrite of the game core. It sits next to `agent/` and does not import it. The sections after this one
describe the old `agent/` package.

- **Layers:** `dnd/content` (data) → `dnd/engine` (rules) → `dnd/agents` (controllers) → `dnd/server` (sessions).
  A layer never imports a layer to its right, and no layer imports `agent`. `tests/dnd/test_import_boundaries.py`
  checks this.
- **Content is data.** Classes, monsters, items, conditions, maps and encounters are YAML files in
  `dnd/content/data/`, validated by Pydantic schemas in `dnd/content/schema/` (`extra="forbid"`, string IDs).
  `default_content()` loads them into a frozen `ContentDB` with cross-reference checks and a content version.
  Expressions such as `1d8 + str_mod` are parsed with an AST whitelist, never `eval`.
- **The engine is pure.** `new_game(content, encounter, seed)` returns the first `GameState` and its events.
  `apply(state, choice) -> (state, events)` returns a new state and never changes its input. It raises
  `IllegalChoice` for an invalid choice. `state.pending` says which creature must choose next and what it can choose.
- **One modifier pipeline.** Every bonus, advantage or auto-crit comes from content `Rule`s through
  `query()` in `dnd/engine/modifiers.py`. Add new rule effects there, not as special cases in combat code.
- **Determinism.** Dice are seeded per draw. A save is the seed plus the list of choices, and it replays exactly.
  `load_game` refuses a save from another engine or content version.
- **Fog of war.** `party_view(state, party)` is what a controller or client may see: the union of what conscious
  party members see (minus hidden enemies), with enemy stats hidden (`debug=True` shows them). Never give a controller the raw `GameState`.
  When a fight ends with a winner, the view lights the whole board and shows every creature (enemy stats stay hidden).
  `PartyView.last_seen` holds where the party last saw enemies it cannot see now. With no contact for
  `disengage_after_rounds` (default 3) full rounds, the encounter ends as `disengaged`, with no winner.
- **Geometry.** 5 ft squares, Chebyshev distance (not Manhattan), no corner cutting.
- **Spells.** Spells are data in `dnd/content/data/spells.yaml`. A spell shows up as a `CastOption` (a `CastChoice`
  picks slot and targets). Area and cell spells then open a pending step of kind `aim`: its `AimOption` lists compact
  `aims` (spheres and cells: a shared `template` plus, per aim cell, the indexes it does not hit), or `cells` (cones,
  cubes and lines: the cells hit per aim) and `sculpt_max`, and a `cancel` option backs out. The aim answer is an `AimChoice`. Shape geometry is cached on the frozen grid.
- **Triggers.** Triggers (`on:` an event, optional `when`, `effects`) live in content on features and conditions.
  `fire()` in `dnd/engine/triggers.py` runs them from engine hooks; they report through the normal events. Damage
  resistance comes from `Rule.resist` through `query()` and from the monster `resistances` field.
- **Skills and checks.** `roll_check` and `passive_score` in `dnd/engine/checks.py` roll and score ability checks.
  Rules reach them through the `ability_check` query kind and `Rule.skill`.
- **Hide and concealment.** Map cells marked `,` are concealed. `PartyView.concealed` lists them (the whole map, like walls) and the client draws them as reeds. The Hide action (`dnd/engine/stealth.py`) rolls Stealth
  once and adds the `hidden` condition with that total as the DC. The found-check (passive Perception against the DC)
  runs after each choice and at the start of each turn, not per move step. Use `knows` in `dnd/engine/visibility.py`
  for any "can the party see X" logic: it removes hidden creatures for enemy parties.
- **Sneak Attack and Cunning Action.** Sneak Attack is a `made_attack` trigger; see `rogue.yaml`. `FeatureDef.replaces`
  swaps a lower-level feature for a better one, and `FeatureDef.bonus_actions` gives bonus-action simple options.
  A `SimpleChoice` carries `bonus`, as an `AttackChoice` does.
- **Controllers.** `async choose(view, pending) -> Choice`. `run_session` in `dnd/server/session.py` drives a game
  with one controller per actor id.
- **NPC controllers.** `NpcController` plans a turn with one LLM call (Strands, Bedrock Sonnet 5.5) and falls back to
  `BasicPolicy`. `run_session` feeds party-filtered events (`party_events`) to controllers that implement `observe`.
  `make play-npc` runs a live headless encounter.
- **Text resolver.** `dnd/agents/resolver.py` turns typed text into a `Matched` choice, or an `Ask` with a `Question`
  (text plus answer choices). `--npc llm` uses the LLM resolver (Haiku) with the keyword resolver as fallback;
  `--npc basic` uses the keyword resolver only. The resolvers never build a cast or an aim from text: spell text
  and aim steps give an `Ask`.
- **Game server.** `make serve` starts a FastAPI WebSocket server with the defaults (`--npc llm`, which needs AWS
  credentials). For other flags, run `uv run python -m dnd.server.serve --npc basic` (or `--debug-view`, the start
  value of a per-game DM view). Games live in a `GameRegistry` by id and keep running when a client disconnects, so a
  client can reconnect. A client only gets hero-party views and events, never the raw state, except in a saved file.
  The DM view shows all creatures, exact stats and all events. A client switches the view with
  `{"type": "set_view", "debug": true|false}`. Switching on needs `--allow-dm-view` (or `--debug-view`); `make serve`
  passes it. In the DM view the server also sends `npc_plan`. Try it with
  `uv run python -m dnd.server.client` (`--game ID` to rejoin, `--url`, `--seed`, `--dm` for the DM view).
- **Durations.** Conditions end by round or at a `turn_boundary`. Concentration ends on damage, incapacitation, death, a new spell, expiry or when no target is left.
- **Summons.** A `summon` spell effect (`dnd/engine/summons.py`) adds a `Creature` with `summon: SummonInfo`. An
  `own_turn` summon goes into the turn order with `insert_after`; a `commanded` one has no turn, and its owner commands
  it with `SummonMoveChoice`/`SummonAttackChoice`. Its conditions end on the owner's turn boundaries, and its repeat
  saves never roll. A summon that ends gets `gone` and `dead` and is never removed. Its lifetime is a `summoned` marker
  condition. The win check ignores summons, and `run_session` makes their controllers with `controller_for`. Proof
  spells: `spiritual_weapon`, `find_familiar`, `conjure_animals` (encounter `summoner_trial`).
- **Spell effects.** `CastOption.effect` types a spell.
- **Campaign state.** `Hero` and `Campaign` (`dnd/engine/heroes.py`) hold heroes between fights: damage and spent
  resources as deltas, items as counts, and exhaustion. `new_game(..., heroes=, hero_party=)` builds a fight from them
  (`check_heroes` in `dnd/engine/setup.py` rejects unfit heroes, including those at 0 HP), and a save carries them.
  `settle_fight`, `heal_hero` and `rest` (`dnd/engine/campaign.py`) hold the soft-death and rest policy: a dead hero
  returns at 1 HP, and a defeat gives `restart=True` with the campaign unchanged.
- **Creation.** `ClassDef.creation` holds the picks per class (skills, packages, spells, recommended scores). `dnd/engine/creation.py` is a pure step machine: `current_step`, `answer`, `back` and `finish` turn legal answers into a `Hero` with a `HeroProfile`. `level` is a draft parameter, so level-up can reuse the steps. The step machine supports levels 1 to 3 until the class data grows (the class slot tables stop at level 3); a spell slot row is read at the exact level, so a level without a row has no leveled spells.
- **DM agent.** `dnd/agents/dm/` holds one Strands agent per session (Sonnet 5.5) with skills (a prompt plus a tool set; `creation` is the first), tools over a port (`answer_step`, `go_back`, `confirm_hero`, `load_events` and more; they return text and never raise), an append-only event log read by `load_events`, and a Strands `context_manager` (`Offload.summarize` with Haiku 5.5, at 70% of the context window) instead of a history cap. `CreationSession` (`dnd/server/creation.py`) runs the step machine and the agent behind the `creation_*` WebSocket messages; `CampaignRegistry` keeps campaigns by id (1 to 4 heroes, `campaign_save` and `campaign_load` use the `Campaign` JSON). With no LLM, or after a `DmError`, the session answers with fixed text and the chips. `try_fight` (dev only, needs `--allow-dm-view`) starts `wolf_ambush` with a campaign's heroes. The terminal client has `--create`.
- **Client.** `client/` is a Vue 3 browser client. `/` is the game screen and `/debug` is the raw debug page. Fixed UI text lives in `client/src/strings.ts`. For demos and tests, `/?encounter=briar_hollow&seed=3` starts that encounter; the fixed encounters are demo data, and the DM layer will generate real ones. `client/src/protocol/protocol.ts` is generated from the server
  protocol schema: run `make client-types` after you change a protocol model. Only this target regenerates it.
  `make client-test` and the pytest guard fail when `schema.json` or `protocol.ts` is stale.
  The chat input sends `{"type": "say", "text": ...}`. The server logs the line, resolves it in the background and
  sends live `entry` and `chat_status` messages. A line typed with no open hero prompt is logged as `ignored`. A
  `QuestionCard` shows a resolver question as chips; only the question of the open prompt can be answered.
  A chip carries an intent, and the target is a follow-up step (tray and map reticles). Area and cell spells open the
  server's `aim` step, answered with an `AimChoice`: a click pins, a second click or Enter casts, and right-click
  toggles Sculpt Spells. The chip tooltip shows on hover and on focus. Ally spells (heal, buff, cure) put reticles on
  party members and the caster in the hero tone; `distinct` spells pick up to `count` targets, and a cure spell asks for a condition when the
  target bears several.

## Architecture

### Game Flow
The game orchestrates three main phases managed by `GameBackend`:
1. **Character Creation** - AI-driven conversational character builder using LangGraph
2. **Story Mode** - DM-style narrative interactions (planned)
3. **Combat** - Turn-based tactical combat with AI-controlled NPCs

### Combat System Architecture

Combat is implemented as a LangGraph state machine (`agent/ai/combat_graph.py`) with five phases per turn:

```
START → DECIDE → VERIFY → EXECUTE → END
          ↑         ↓
          └─────────┘ (retry on invalid action)
```

**Nodes** (`agent/nodes/`):
- `StartCombatNode` - Initializes turn, updates visibility, checks win conditions
- `DecisionNode` - LLM decides NPC actions; human input for player turns
- `RulesVerifierNode` - Validates action legality (range, resources, targeting)
- `ActionProcessorNode` - Executes validated actions, applies effects
- `EndCombatNode` - Cleans up turn state, advances to next actor

**State Management** (`agent/models/state.py`):
- `State` - Central Pydantic model holding all game state (characters, map, turn order, visibility, etc.)
- Passed through the entire graph and mutated by nodes
- Tracks verification results, retries, current decision, and action

### Character System

**Core Classes** (`agent/character/`):
- `Character` - Main entity with attributes, HP, position, job, equipment, effects
- `Party` - Groups characters (player party vs enemy party)
- `CharacterBuilder` - Constructs characters with proper validation

**Jobs** (`agent/jobs/`):
- Base class defines features, proficiencies, equipment, and resources
- Current implementations: `Fighter`, `Wizard`, `Cleric`, `Rogue`, `Barbarian`
- Each job defines available features (attacks, spells, class abilities)

**Attributes & Abilities** (`agent/character/`):
- Standard D&D ability scores (STR, DEX, CON, INT, WIS, CHA)
- Proficiency system for skills, saves, weapons, armor
- Modifiers computed from abilities and proficiency

### Action System

**Action Registry** (`agent/actions/registry.py`):
- Maps `FeatureId` enums to action classes
- Registered at startup in `agent/registration.py`

**Action Types** (`agent/actions/`):
- `common/` - Base actions (attacks, movement, spells, evocations)
- `jobs/` - Job-specific abilities (Rage, Second Wind, Arcane Recovery, etc.)
- All actions inherit from `Action` base class which defines execution contract

**Action Base** (`agent/actions/base.py`):
- Defines action interface: `execute()`, resource checks, targeting validation
- Handles resolution of attacks, damage, healing, and effect application

### Effects System (`agent/effects/`)

Three types of effects modify character behavior:
- **Status Effects** - Temporary conditions (Blessed, Raging, Prone, etc.)
- **Trait Effects** - Passive abilities from race/class (Darkvision, Pack Tactics)
- **Evocations** - Summoned entities (e.g., Spirit Sword for Bladesinger)

Effects use hooks to modify rolls, damage, and available actions.

### Equipment System (`agent/equipment/`)

- **Slots** - HEAD, CHEST, HANDS, FEET, MAIN_HAND, OFF_HAND
- **Equipment Types** - Weapons (melee/ranged), Armor (light/medium/heavy), Consumables
- **Inventory** - Manages equipped items and available actions from equipment

### Map & Positioning (`agent/models/`)

- `GameMap` - Grid-based tactical map with walls and line-of-sight
- `Position` - x/y coordinates with direction facing
- Manhattan distance for movement and range calculations
- Visibility system accounts for walls, stealth, and perception

### AI Integration (`agent/ai/`)

**LLM Backend** (`backend.py`):
- Uses AWS Bedrock (Claude 3.7 Sonnet by default, configurable in `config.yaml`)
- Creates LLM instances via `create_llm()` in `components.py`

**Character Creation Agent** (`ai/character_creation/`):
- Conversational agent for building characters
- Uses LangGraph tools to collect character details
- Maintains creation state for save/resume

**NPC Decision Making**:
- LLM receives character sheet, visible enemies, map state, and action history
- System prompt (`config.yaml` → `prompts.npc`) defines tactical priorities
- Outputs structured decision with action type, target, and narrative description

### UI Layer (`agent/ui/`)

Built with Textual (Python TUI framework):
- `GameUI` - Main application orchestrating panels
- `MapPanel` - Grid visualization with characters and effects
- `CharacterPanel` - Displays actor's character sheet
- `LogPanel` - Scrolling combat log
- `widgets/` - Reusable components (action modal, character sheet, etc.)

### Configuration (`agent/config.yaml`)

- LLM model selection and temperature
- System prompts for NPC, DM, and map generation
- Retry limits, history size, simulation mode
- Character creation settings

## Key Design Patterns

1. **Registry Pattern** - Actions registered by feature ID for dynamic lookup
2. **State Machine** - LangGraph manages combat flow with clear phase transitions
3. **Builder Pattern** - Character construction with validation
4. **Resolver Pattern** - `character/resolvers/` handle complex stat calculations (equipment bonuses, spell effects, etc.)
5. **Effect Hooks** - Effects can modify behavior at various points (before roll, on hit, etc.)

## Important Technical Details

- **Python 3.13** required
- **uv** for dependency management (not pip)
- Uses Pydantic v2 for all models (strict validation)
- Async/await for UI and LLM calls
- Type hints enforced via mypy (strict mode)
- Ruff for linting/formatting (120 char line length)
- State is deeply copied when needed to avoid mutation bugs

## Testing

Tests use pytest with these fixtures:
- Character and party fixtures in `tests/conftest.py`
- Mock LLM responses for AI node testing
- Snapshot testing for complex state validation

When writing tests:
- Use `pytest-mock` for mocking AWS/LLM calls
- Prefer integration tests for graph flows
- Unit test individual nodes, actions, and resolvers

## Common Gotchas

- Always register new actions in `agent/registration.py` or they won't be available
- AWS credentials must be exported before running (Bedrock requirement)
- The map coordinate system has origin at top-left, y increases downward
- LangGraph state must be JSON-serializable (no complex objects in State that aren't Pydantic)
- The combat graph uses memory checkpointing - thread_id must be consistent for turn history

## Git Commit Guidelines

- **Keep commits concise** - One line only, no body or bullet points
- **Use conventional commit format** - `type: short description` (e.g., `fix: attack roll calculation`, `refactor: extract RollService`)
- **Common types**: `feat`, `fix`, `refactor`, `test`, `docs`, `chore`
- **Never add co-author lines** - Keep commits clean and simple
- **Examples of good commits**:
  - `refactor: extract RollService and add deterministic testing`
  - `fix: evocation spell category`
  - `test: add character creation agent tests`