# Design: `dnd` core and vertical slice (step 1)

Status: draft for review. Items marked **[call]** are proposals made by the designer, not decisions taken with the
project owner. Correct them before planning.

## Intent

The project is a faithful D&D 5e simulator. LLM agents act as the DM and as NPCs. The DM builds characters and worlds
for any universe the players pick, and maps that universe onto 5e rules.

The current code (`agent/`) works, but it does not scale. Content is Python code spread across enums, registries and
builder methods. Rules, LLM calls and UI are tangled through a LangGraph graph with interrupts. Adding a class is
tedious.

Step 1 builds a new core next to the old code and proves it with a thin, playable vertical slice. Later steps add
breadth by importing data, not by writing classes.

## Roadmap (context, not in scope)

1. **Vertical slice** (this document).
2. **SRD import**: other classes, spells, monsters as data.
3. **DM layer**: story mode, reskins (flavor layer), DM content tools, balance checker.
4. **Client polish**: sound, effects, visual style.

Decisions already made for later steps, which step 1 must not block:

- The rules are SRD 5e. Player classes, subclasses and races are SRD only; the DM reskins them (name, description)
  without changing mechanics.
- The DM may invent items, monster abilities and spells from the same building blocks as SRD content. A balance
  checker compares them with SRD tables. All content passes the same schema validation.
- Play is solo or local (hot-seat) for now. Online play may come later.

## Goals

- A new package `dnd/` with a pure rules engine. Nothing in `agent/` is imported.
- Content is data. Adding a weapon, monster, condition or class feature means writing a data file, not Python. Python
  is added only for a new *kind* of building block.
- One modifier pipeline for every derived value and roll.
- The engine decides what is legal. Controllers (human, LLM, scripted) only pick from legal options.
- Deterministic: same seed plus same choices gives the same game.
- A browser client that can play the slice end to end against one LLM NPC.

## Non-goals (step 1)

- Story mode, the DM agent, character creation, the flavor layer, the balance checker.
- Spellcasting. The slice has no casters. **[call]** The schema leaves room for spells (see Content), but no spell
  is implemented in step 1.
- Classes other than Fighter. Monsters other than the slice monsters.
- Sound, animation polish, art.
- Online multiplayer, accounts.
- Porting or deleting `agent/`. It stays untouched as a reference until the slice works.

## Anti-goals

- Rules logic in the client or in prompts. If the LLM or the browser has to know a rule, the design failed.
- One Python class per feature, spell or monster.
- Hidden global state (global registries that tests must reset, global loggers).

## Constraints

- Python 3.13, `uv`, Pydantic v2, mypy strict, ruff with 120 char lines, as in the existing project.
- LLM access through AWS Bedrock with the `anthropic` SDK (already a dependency). No LangGraph in combat.
- Frontend: Vue 3, TypeScript, Vite, Pinia, PixiJS for the map.
- Tests: pytest, plain functions with parametrized fixtures, pytest-mock. No class-based tests.

## Approaches considered

**Engine and client.**

- A. Python core + Godot client. Strong game feel, weaker text UI, must ship Python beside the engine.
- B. Full rewrite in Godot (C#). One language, but rewrites all rules and tests and loses the Python LLM tools.
- C. Python core + browser client. **Picked.** The game is text-focused (map is a basic grid, sheet always visible,
  log, text input). Web tools are best at that. The Python process is the app and serves the client. Online play
  later is a deployment change. The protocol does not block a Godot client later.

**Migration.**

- New core next to the old one. **Picked.** Changes to state, events and action selection touch every module, so
  in-place refactoring would fight the old structure. Old code stays as a reference.
- Refactor in place. Safer, but slower and constrained by the old design.

## Architecture

```
dnd/
  engine/     pure rules: state, apply(), legal options, modifiers, dice. No I/O, no LLM.
  content/    schema (Pydantic) + loader + data files (YAML)
  agents/     controllers: NPC (LLM), later DM
  server/     session loop, WebSocket, serves built web client
web/          Vue 3 + TS client
tests/dnd/    tests for the new package
```

Import rule: `engine` imports only `content` schema types. `agents` and `server` import `engine`. Nothing imports
`server`. Enforce with a test or an import-linter contract. **[call]**

### Engine contract

```python
def new_game(encounter: Encounter, content: ContentDB, seed: int) -> tuple[GameState, list[Event]]
def apply(state: GameState, choice: Choice) -> tuple[GameState, list[Event]]
```

- `apply` never mutates its input: it deep-copies the state, works on the copy and returns it. **[call]** (Revised
  from `frozen=True` models, which made nested updates verbose.) This removes the shared-state bugs of the old code;
  performance is not a concern at this scale. A test checks that the input is unchanged after `apply`.
- `GameState` is self-contained: it carries copies of the content it needs at runtime (condition definitions,
  creature rules, attacks, actions), so `apply` takes no `ContentDB`.
- `state.pending: PendingChoice | None` says who must choose next and lists the legal options. `None` means the
  encounter is over (`state.outcome` holds the result).
- `apply` runs until the next choice is needed: through the rest of the turn, into reactions, into the next actor's
  turn. A choice not in `state.pending.options` raises `IllegalChoice`; the engine never half-applies.
- Dice: the RNG state lives in `GameState` (seed + counter), so `apply` is a pure function. **[call]**

### Pending choices

| kind         | when                                   | options                                        |
|--------------|----------------------------------------|------------------------------------------------|
| `turn`       | actor's turn, any time before ending   | move to cell, use action X on target Y, end turn |
| `reaction`   | a trigger fires (e.g. creature leaves reach) | use reaction X, or decline              |

One option is a structured object, e.g. `{"action": "attack", "item": "longsword", "target": "goblin_1"}` or
`{"action": "move", "to": [4,4], "via": []}`. Movement options list reachable cells (with cost), not every path.
Decided: the chooser gives a destination and optional waypoints (`via`). The engine computes the path through the
waypoints that provokes the fewest opportunity attacks (ties: shortest, then a fixed order for determinism), and
emits opportunity-attack reactions along it. In the client, click sets the destination and shift-click adds a
waypoint; the client previews the path and the creatures it would provoke before confirming. The engine exposes a
pure `preview_move(state, actor, to, via)` for that preview.

Each option carries a short human-readable `label`, used by the UI and in the LLM prompt.

### Events

Every state change emits a typed event: `turn_started`, `moved`, `attack_rolled`, `damage_dealt`, `condition_added`,
`condition_removed`, `resource_spent`, `reaction_offered`, `creature_downed`, `death_save_rolled`, `turn_ended`,
`encounter_ended`. Each event carries the numbers behind it (rolls, modifiers with sources), so the log can show
"17 (d20 12 + STR 3 + prof 2)".

Events are the only thing the client animates and logs. Narration (LLM text) is a separate message type, not an
engine event.

### Modifier pipeline

One mechanism replaces `TraitBuilder`, `EFFECT_REGISTRY` and ad hoc event hooks. Inspired by Foundry VTT's rule
elements.

- Code asks a query: `query(state, Query(kind="attack_bonus", actor=a, target=t, item=i))`.
- The engine collects all active **rules** on the actor (from class features, items, conditions) and, where relevant,
  on the target. Each rule says which query kinds it affects, an optional predicate, and what it contributes.
- Contributions: flat bonus, dice bonus, advantage, disadvantage, set value, immunity/resistance/vulnerability,
  auto-fail, auto-crit, grant action/option.
- The result keeps every contribution with its source, for the event log.

Rules are data, for example:

```yaml
- id: fighting_style_defense
  rules:
    - affects: armor_class
      when: { wearing_armor: true }
      add: 1
```

Predicates are a small closed vocabulary (e.g. `wearing_armor`, `target_has_condition`, `attack_is_melee`,
`within_distance`), combined with `all`/`any`/`not`. **[call]** Not free-form expressions, because the DM will
produce these later and they must be validated and balance-checked. Dice/value expressions may reference a fixed
set of variables (`level`, ability modifiers, `proficiency_bonus`); reuse the safe evaluator idea from
`agent/actions/expressions.py`.

Triggered effects (e.g. "at the start of your turn, take 1d4 damage") use the same rule format with
`on: turn_start | turn_end | hit | damaged | ...` instead of `affects:`.
Deferred to step 2: no slice content needs triggered rules, so step 1 does not implement them.

### Content

- Files: YAML in `dnd/content/data/`, one file per entity type (`weapons.yaml`, `armor.yaml`, `conditions.yaml`,
  `monsters.yaml`, `classes/fighter.yaml`, ...). **[call]** YAML because it is hand-written in step 1; step 2's SRD
  importer may write JSON into the same schema.
- One schema per entity type, Pydantic, with field descriptions (they become the DM's tool schema in step 3).
- Every entity has a string `id`. No enums for content IDs. Cross-references are validated at load time (unknown
  `id` fails loading with file and path in the message).
- `ContentDB` is a loaded, immutable object passed into the engine. No global registry.
- Actions use the same building blocks as today's `ComposableAction`: resolution (attack roll, saving throw, auto),
  effects (damage, healing, apply/remove condition), costs (action, bonus action, reaction, movement, limited
  uses). Spell slots exist in the schema as a cost type but are unused in step 1.

### Controllers and the session loop

```python
class Controller(Protocol):
    async def choose(self, view: ActorView, pending: PendingChoice) -> Choice: ...

async def run(state, controllers, emit):
    while state.pending:
        choice = await controllers[state.pending.actor].choose(view_for(state, state.pending.actor), state.pending)
        state, events = engine.apply(state, choice)
        await emit(events)
```

- `HumanController`: awaits a future that the WebSocket message completes. Replaces `interrupt()`.
- `NpcController`: decided, **one LLM call per turn**. At the start of its turn the NPC gets its view and a compact
  summary of options (targets in reach or range, a few candidate positions per target, available actions and bonus
  actions), not every grid cell. It returns a short plan via tool use, for example
  `[{move_to: target aria, position: flank}, {attack: aria, with: scimitar}, {end_turn}]`, plus one narration
  string. The controller keeps the plan and maps each step to a legal option as `choose` is called. If a step has no
  legal match (target died, a reaction knocked it prone), it re-plans once with the current view; if that fails, it
  falls back to a scripted policy (attack nearest, else move toward nearest, else end turn). Reactions use the
  scripted policy too (take an opportunity attack if one is offered). **[call]** for the reaction policy.
- `ScriptedController`: replays a fixed list of choices. Used by tests and by replay.
- Decided: **fog of war is shared per party.** A party's view is the union of what its conscious members see (line of
  sight). `PartyView` replaces a per-actor view: full sheets of the party's own members, visible creatures of other
  parties, the map with explored and visible cells. NPCs get their party's view the same way. Computed in the engine.
- Decided: **enemy stats are hidden.** For creatures of another party the view shows name, position, conditions and a
  health state (`unhurt`, `hurt`, `bloodied` at half HP or less, `near_death` at a quarter or less, `down`), not exact
  HP, AC or stats. **[call]** for the thresholds. A server debug flag (`--debug-view`) sends the full state instead;
  filtering happens on the server, never in the client.
- Save file: engine version + content version + encounter + seed + list of choices. Loading replays them. **[call]**
  If a version does not match, loading refuses with a clear error. Save compatibility across versions is a non-goal
  for step 1. Determinism must hold within one version: every RNG draw happens in a fixed order, and tests check
  replay equality. **[call]**
- Decided: **hot-seat party of 2.** Each player character maps to a `HumanController` on the same socket. The UI shows
  whose turn it is and switches the sheet to the active character. The protocol tags each `prompt` with the actor
  id, so later each human can be on their own socket without engine changes.

### Protocol (WebSocket, JSON)

Server → client:

- `snapshot`: the party view (or full state with `--debug-view`), on connect and on request.
- `events`: list of engine events from one `apply`.
- `prompt`: the pending choice for a human-controlled actor (options with labels).
- `narration`: text from an agent, may stream in chunks (`id`, `delta`, `done`).
- `error`: e.g. illegal choice.

Client → server:

- `choose`: `{option_index}` or the option object.
- `say`: free text. In step 1 it is only logged; the DM uses it in step 3. **[call]**
- `new_game`, `load`, `save`.

Message types are defined once as Pydantic models; generate TypeScript types from their JSON schema
(e.g. `json-schema-to-typescript`). **[call]**

Server: FastAPI (or Starlette) with one WebSocket endpoint, serving the built `web/` as static files.
`uv run dnd` starts it and opens the browser. **[call]**

## Vertical slice scope

Rules the engine must implement in step 1:

- Grid in 5 ft squares. **[call]** Diagonal movement costs 5 ft (5e default rule), distance by Chebyshev metric.
  This changes the old code (Manhattan distance, metres).
- Walls block movement and line of sight. Creatures block movement of enemies.
- Initiative (DEX check), turn order, rounds.
- Action economy: action, bonus action, reaction, movement. Actions: Attack, Dash, Disengage, Dodge, end turn.
- Attack rolls: proficiency, ability modifier, advantage/disadvantage, crits on natural 20, auto-miss on natural 1.
- Melee and ranged weapons, reach, long range with disadvantage, ranged attack in melee with disadvantage.
- Opportunity attacks as reactions.
- Damage types, resistance/vulnerability/immunity.
- Conditions needed by the slice: prone, dodging (as an effect), unconscious.
- Dropping to 0 HP: monsters die; player characters fall unconscious and make death saves; healing wakes them.
- Fighter levels 1–3, Champion subclass **[call]** (simplest SRD subclass): Fighting Style (Defense, Dueling,
  Archery as options), Second Wind, Action Surge, Improved Critical.
- Monsters: Wolf and Bandit from the SRD **[call]**. Wolf has Pack Tactics (ally-adjacency predicate) and a bite
  that knocks prone on a failed STR save, which exercise the modifier pipeline, saving throws and forced conditions.
  Bandit is a plain melee/ranged humanoid. Goblin is left out because Nimble Escape needs Hide, and stealth is
  out of scope for step 1.
- Items: Potion of Healing (action to drink or to give to an adjacent creature), so healing can wake an
  unconscious character. **[call]**
- Party: two pre-built Fighter 3 Champions with different fighting styles (e.g. Defense with longsword and shield,
  Archery with longbow). **[call]** for the builds.
- Encounter: about 2 Wolves and 2 Bandits, tuned to medium difficulty for the party. **[call]**
- One hand-made map. No character creation.

Client in step 1:

- Map panel: grid, walls, tokens, shared fog of war, highlight reachable cells and valid targets, click to move,
  shift-click for waypoints, path preview with provoked creatures, click a target to attack.
- Character sheet panel: always visible, shows the active party member (or a clicked creature, with hidden stats for
  enemies); buttons for the current options.
- Log panel: events as readable lines with roll breakdowns; narration lines.
- Text input: sends `say`.
- Screen layout:

```
┌──────────────────────────────┬─────────────────────┐
│                              │ Aria — Fighter 3    │
│         grid map             │ HP 24/28  AC 18     │
│                              │ [Attack] [Dash] ... │
│                              ├─────────────────────┤
├──────────────────────────────┤ log                 │
│ > text input                 │                     │
└──────────────────────────────┴─────────────────────┘
```

## Done when

- One or two humans play the 2-Fighter party hot-seat in the browser against Wolves and Bandits (LLM NPCs), to a win
  or a loss. An NPC turn takes one LLM call in the normal case.
- The same encounter runs headless with `ScriptedController`s in tests, deterministic from a seed.
- Save and load work by replay.
- Adding a new monster with existing building blocks needs only a YAML entry.
- `make test` passes for the new package (format, lint, mypy strict, tests).

## Left to the builder

- Internal module layout inside each subpackage.
- Exact event and query field names.
- Pathfinding algorithm.
- Frontend component structure and styling (keep it plain).
- Which existing tests to port as scenarios.
