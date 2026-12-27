# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

The developer and friends who know D&D 5e rules. They play hot-seat on one desktop or laptop: two humans share one
screen and each controls one hero of the party. They fight tactical encounters against NPCs that an LLM controls.

## Product Purpose

A tactical D&D 5e (SRD) combat game in the browser. The `dnd/` engine decides every rule; the browser client only
shows what the party can see and sends the choices that the engine offers. Success: a full encounter is played to a
win, a loss or a disengage, and it feels like sitting at a fantasy table, not like operating a tool.

## Positioning

The NPCs are LLM controllers that plan each turn with one call and can speak in character. The engine is
deterministic: a save is a seed plus the list of choices, and it replays exactly.

## Operating Context

- One browser tab on a desktop or laptop, mouse and keyboard, 1280 px wide or more. Hover and shift-click are allowed.
- Hot-seat: the screen must make clear whose turn it is, and switch the sheet to the active hero.
- Sessions last a full encounter.
- Immersion is the key to the game. The player mainly interacts by chat: a typed message can do anything a click on the
  map or a button can do. Clicks and buttons stay as equal alternatives.
- Narrator lines are primary content. Mechanical log details (roll breakdowns) are secondary, but stay available.

## Capabilities and Constraints

- Stack: Vue 3, TypeScript, Vite, Pinia, PixiJS for the map. The client talks to the FastAPI WebSocket server in
  `dnd/server` (`dnd/server/protocol.py`).
- The client gets only the party view (`PartyView`): fog of war, enemy health as a state (`unhurt`, `hurt`,
  `bloodied`, `near_death`, `down`), never enemy HP, AC or stats. `last_seen` gives where the party last saw enemies.
- No rules logic in the client. Options come from the server with a `label`; the client shows them as choices.
- Map: a 2D grid of 5 ft squares, walls as cells, Chebyshev distance. Moves have a destination and waypoints, with a
  server path preview that lists the creatures a move provokes.
- Prompts are either a turn or a reaction (opportunity attack, which can be declined).
- Encounters end as victory, defeat or `disengaged`. Heroes at 0 HP roll death saves.
- Later steps add a DM layer (story mode, narration, reskinned content) and SRD spells, classes and monsters. The
  design must leave room for them.

## Brand Commitments

Fantasy yet elegant, warm, not overwhelming. The frame, the sheet and the log carry the fantasy feel; the map stays a
clean 2D tactical grid whose details match the theme. Genre references: dark heavy fantasy RPGs; do not copy any
existing game's UI or art.

## Evidence on Hand

- Content: `dnd/content/data/` (heroes Aria and Bram, Fighter 3 Champion; Wolf, Bandit; map `crossroads`; encounter
  `wolf_ambush`).
- Look exploration in Figma (file `0D19IUamFPd1VJrEmCgWnk`); the user picked the "Hearth and stone" direction.
- No art assets, portraits or icons exist yet.

## Product Principles

- The engine is the rulebook: the client shows choices, it never decides them.
- Show the numbers behind every roll; trust the players to read them.
- Fog of war is real: never show what the party cannot see.
- The table feel comes from warmth and restraint, not ornament.
- Immersion first: the story is told, the numbers are one step away.
