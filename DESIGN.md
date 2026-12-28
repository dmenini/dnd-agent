---
name: Hearth and Stone
description: A tactical board on a warm hearthstone table, told by a narrator.
colors:
  ground: "#262220"
  bar: "#2c2824"
  table: "#1e1b18"
  table-glow: "#2c2621"
  side: "#2b2723"
  raised: "#36302b"
  well: "#221e1b"
  text: "#ece3d6"
  head: "#f4ece0"
  muted: "#afa496"
  bronze: "#c9a06a"
  ember: "#e08a48"
  ember-deep: "#7a4523"
  ember-fill: "#c9824d"
  verd: "#86b5a9"
  verd-deep: "#3e5f58"
  verd-fill: "#7fa99e"
  mist: "#a99cc8"
  mist-deep: "#4b4463"
  mist-fill: "#9a8dbb"
  foe: "#c2564a"
  foe-deep: "#4a2622"
  foe-ink: "#f6dcd6"
  npc-voice: "#e08f83"
  bone: "#f1e8da"
  danger: "#ec8a72"
  good: "#9cc08a"
  dm-amber: "#e2b07c"
  action: "#97522a"
  action-ink: "#fff6ea"
  board-frame: "#2e2925"
  floor-a: "#756b60"
  floor-b: "#72695e"
  floor-c: "#786e63"
  wall: "#221e1b"
  mortar: "#14110f"
  fog-floor: "#3b3f43"
  fog-wall: "#24272a"
  road: "#6b5b47"
  prop-wood: "#5e4632"
  crate: "#6a5038"
  prop-edge: "#3b2b1f"
  defeat-head: "#f0d6cf"
  parted-rule: "#8d949a"
  primary-hover: "#a65d32"
  primary-pressed: "#844724"
  fx-damage: "#e5483a"
  fx-heal: "#f2d04a"
  fx-neutral: "#d8d0c2"
  fx-fire: "#f08a3c"
  fx-cold: "#7fc4e8"
  fx-lightning: "#f5e66a"
  fx-radiant: "#fff2b0"
  fx-necrotic: "#8a5fb0"
typography:
  display-title:
    fontFamily: "Marcellus, serif"
    fontSize: "28px"
    fontWeight: 400
    lineHeight: 1.1
  numbered-title:
    fontFamily: "Source Serif 4, serif"
    fontSize: "26px"
    fontWeight: 600
    lineHeight: 1.1
  name:
    fontFamily: "Marcellus, serif"
    fontSize: "20px"
    fontWeight: 400
    lineHeight: 1.1
  brand:
    fontFamily: "Marcellus, serif"
    fontSize: "16px"
    fontWeight: 400
  narration:
    fontFamily: "Source Serif 4, serif"
    fontSize: "16px"
    fontWeight: 400
    lineHeight: 1.55
    fontFeature: "tnum"
  body:
    fontFamily: "Source Serif 4, serif"
    fontSize: "14px"
    fontWeight: 400
    lineHeight: 1.45
    fontFeature: "tnum"
  data-strong:
    fontFamily: "Source Serif 4, serif"
    fontSize: "14px"
    fontWeight: 600
    fontFeature: "tnum"
  label:
    fontFamily: "Source Serif 4, serif"
    fontSize: "12px"
    fontWeight: 400
    letterSpacing: "0.12em"
  caption:
    fontFamily: "Source Serif 4, serif"
    fontSize: "12px"
    fontWeight: 400
  mono:
    fontFamily: "ui-monospace, Menlo, monospace"
    fontSize: "12px"
    lineHeight: 1.55
rounded:
  key: "4px"
  board: "6px"
  button: "8px"
  surface: "10px"
  panel: "12px"
  pill: "14px"
  disc: "50%"
spacing:
  hair: "2px"
  xs: "6px"
  sm: "8px"
  md: "12px"
  lg: "16px"
  xl: "24px"
  cell: "66px"
  header: "56px"
  table-column: "1000px"
components:
  turn-banner-ember:
    backgroundColor: "#2c2622"
    textColor: "{colors.head}"
    typography: "{typography.display-title}"
    rounded: "{rounded.surface}"
    padding: "10px 16px"
    height: "73px"
  turn-banner-verd:
    backgroundColor: "#262826"
    textColor: "{colors.head}"
    rounded: "{rounded.surface}"
    height: "73px"
  turn-banner-foe:
    backgroundColor: "#2a2321"
    textColor: "{colors.head}"
    rounded: "{rounded.surface}"
    height: "73px"
  sheet-strip:
    backgroundColor: "{colors.raised}"
    textColor: "{colors.text}"
    rounded: "{rounded.surface}"
    padding: "14px 16px"
  button-primary:
    backgroundColor: "{colors.action}"
    textColor: "{colors.action-ink}"
    typography: "{typography.body}"
    rounded: "{rounded.button}"
    padding: "8px 16px"
  button-quiet:
    backgroundColor: "transparent"
    textColor: "{colors.text}"
    rounded: "{rounded.button}"
    padding: "8px 16px"
  suggestion-chip:
    backgroundColor: "#312c28"
    textColor: "{colors.text}"
    typography: "{typography.body}"
    rounded: "{rounded.button}"
    padding: "4px 9px"
  chat-input:
    backgroundColor: "#1f1c19"
    textColor: "{colors.muted}"
    typography: "{typography.narration}"
    rounded: "{rounded.surface}"
    height: "52px"
    padding: "0 8px 0 16px"
  creature-card:
    backgroundColor: "{colors.raised}"
    textColor: "{colors.text}"
    rounded: "{rounded.surface}"
    padding: "14px 16px"
    width: "300px"
  move-popover:
    backgroundColor: "#3a332d"
    textColor: "{colors.head}"
    rounded: "{rounded.button}"
    padding: "8px 12px"
  menu:
    backgroundColor: "{colors.raised}"
    textColor: "{colors.head}"
    rounded: "{rounded.surface}"
    padding: "8px"
    width: "320px"
  end-panel:
    backgroundColor: "{colors.raised}"
    textColor: "{colors.head}"
    rounded: "{rounded.panel}"
    padding: "28px 32px"
    width: "520px"
  hero-token:
    textColor: "{colors.head}"
    rounded: "{rounded.disc}"
    size: "48px"
  foe-token:
    backgroundColor: "{colors.foe-deep}"
    textColor: "{colors.foe-ink}"
    rounded: "{rounded.board}"
    size: "40px"
---

# Design System: Hearth and Stone

## Overview

**Creative North Star: "The Hearthstone Table"**

A tactical board laid on a warm stone table by firelight, and a narrator who tells what happens on it. The map is the work and leads the eye; the frame recedes into soot and warm stone. Hero colour says whose turn it is, the chronicle tells the story, and the numbers sit one step below the prose, always readable.

The world refuses the dark-mode game HUD (neon, glow, chrome bevels) and the bordered-card dashboard. Surfaces sit open on tone; exactly one surface per column is raised. Fantasy comes from material (flagstone, mortar, hearth light, medallions) and from type, never from ornament.

These comps are the source for a Vue 3 + PixiJS client. They are built to import into Figma, which shapes the construction rules below.

**Key Characteristics:**
- Warm soot ground, flagstone board, cool grey fog.
- Ember is Aria, verd (sage) is Bram, rust diamonds are foes, bone is selection.
- Marcellus for names and headings, Source Serif 4 for narration, data and every numeral.
- One raised surface per column; the rest is tone on tone.
- Chat first: the composer input is the primary action.

## Colors

A warm, low-key stone palette with two hero hues, one foe hue and one neutral highlight; every hue carries meaning.

### Identity
- **Ember** (#e08a48): Aria. Her token ring, and in her turn the path steps, destination ring, reach edge (`rgba(224,138,72,.75)`) and reach tint (`rgba(224,138,72,.16)`), banner wash (`.16` over #2c2622), name in the chronicle, and the active composer border (`rgba(224,138,72,.55)`). HP fill #c9824d.
- **Mist** (#a99cc8): Wren, the third hero. Ring, banner wash (`.16` over #28262b), name, party dot, and in her turn the path, reach edge (`rgba(169,156,200,.8)`) and reach tint (`rgba(169,156,200,.18)`). It also marks spells: areas, reticles and slot diamonds. HP fill #9a8dbb.
- **Verd** (#86b5a9): Bram. Ring, banner wash (`.16` over #262826), name, party dot, and in his turn the path, reach edge (`rgba(134,181,169,.8)`) and reach tint (`rgba(134,181,169,.18)`). HP fill #7fa99e.
- **Foe Rust** (#c2564a): foe diamond border over #4a2622, foe path steps, NPC banner wash (`.13` over #2a2321). NPC speaker names use #e08f83.
- **Bone** (#f1e8da): selection only. The target reticle, the selected-foe ring, the answer chips under a narrator question, the DM fog edge. Hover is a weaker bone (a `.75` square edge, a `.45` creature ring): a preview of choosing.

### Signal
- **Danger** (#ec8a72): provoke line and marker, provoked-foe ring, failed death saves, the "provokes" warning.
- **Good** (#9cc08a): succeeded death saves only.
- **Bronze** (#c9a06a): the AC shield outline, the reconnect pill dot, and the keyboard focus ring.
- **DM Amber** (#e2b07c): DM-only material (DM pill, debug headings, NPC plan label). Never in the player view.
- **Action** (#97522a, ink #fff6ea): the one filled button colour (Send, primary buttons, switch on).

### Neutral
- **Ground** (#262220), **Bar** (#2c2824), **Table** (#1e1b18 with a hearth glow, radial #2c2621 at 42% 55%), **Side** (#2b2723), **Raised** (#36302b), **Well** (#221e1b, recessed tracks and tabs).
- **Text** (#ece3d6), **Head** (#f4ece0), **Muted** (#afa496). Narration ink is #efe4d3.
- **Line** (`rgba(236,227,214,.10)`): every hairline divider.

### Map materials
- **Floor**: flagstones in three near tones (#756b60, #72695e, #786e63), each cell with a 0.5px inset joint (`rgba(0,0,0,.28)`) and on one in three cells a single flag seam (1px, `rgba(0,0,0,.22)`).
- **Wall**: #221e1b with two mortar courses at 22px and 44px and staggered joints (#14110f), a top highlight and bottom shade inset. Walls cast a soft shadow onto the floor cell below and to the right (`inset 0 10px 10px -6px rgba(0,0,0,.5)`, `inset 10px 0 10px -6px rgba(0,0,0,.45)`).
- **Fog**: cool grey, never black (floor #3b3f43, wall #24272a). Seams and courses stay visible under fog.
- **Road**: packed earth (#6b5b47) with two cart ruts (2px, `rgba(30,22,15,.28)`) along its direction; both pairs where roads cross. Under fog #383b3e.
- **Props**: obstacles that block like walls but read as objects on the floor: a cart (#5e4632 bed with plank lines, two wheels, a shaft) over two cells, a crate (44px, #6a5038, 2px #3b2b1f edge). They cast `0 5px 8px rgba(0,0,0,.45)`. Under fog they take a `rgba(48,52,56,.78)` veil.

### Named Rules
**The Colour Is a Person Rule.** Ember and verd belong to the heroes and rust to the foes. A hue never appears decoratively; if it shows, it names who.

**The Bone Means Chosen Rule.** Bone marks what the player is picking or has picked, and nothing else.

## Typography

**Display Font:** Marcellus 400 (serif fallback). Carved, Roman, inscriptional; it gives names and headings the table feel.
**Body Font:** Source Serif 4, variable 200 to 900 (serif fallback), with tabular numerals on the whole screen. **Mono:** ui-monospace, Menlo, only in the DM debug tab and DM ids.

### Hierarchy
- **Display title** (Marcellus 400, 28px, 1.1): banner titles without digits ("Aria, your turn"), end-panel heading.
- **Numbered title** (Source Serif 4 600, 26px, 1.1): banner titles that contain a digit ("Wolf 1 is acting").
- **Name** (Marcellus 400, 20px, 1.1): hero name on the sheet. Creature card names use Source Serif 4 600 at 18px.
- **Brand** (Marcellus 400, 16px, muted): encounter name in the header.
- **Narration** (Source Serif 4 400, 16px, 1.55): narrator lines, player and NPC speech (NPC in italic), input placeholder, popover headline.
- **Body** (14px, 1.45): sheet facts, chips, buttons, card rows, menu items.
- **Data strong** (600): HP values, AC, initiative names, chronicle speaker names, token and medallion labels.
- **Caption** (12px, muted): roll lines, hints, health pills, kbd keys, card sub-lines.
- **Label** (12px, uppercase, 0.12em tracking): the round marker and round dividers, menu group heads. DM headings use 0.08em in DM amber.

Scale: 12 / 14 / 16 / 20 / 28, with 26 for numbered titles and 18 for card names. Medallion labels inside 20 to 24px diamonds drop to 11px.

### Named Rules
**The Marcellus Has No One Rule.** Marcellus draws "1" like "I". Any name, label or title that contains a digit (Wolf 1, W1, B2, 19 AC, HP 5 / 11) is set in Source Serif 4 at 600. Marcellus is only for digit-free words.

**The Story Is Big Rule.** Narration is 16px, mechanics are 12px under it. Never invert that.

## Layout

A fixed 1440 x 900 desktop frame (target 1280px and up).
- **Header** (56px, bar tone, 24px side padding): brand left (300px), initiative strip centred, network pill, DM pill and Menu right (300px). The initiative strip is a row of medallion plus name entries (padding 4px 10px 4px 4px, radius 18px); the current entry gets a `rgba(236,227,214,.08)` wash.
- **Table column** (1000px, padding 16px 24px 14px): the turn banner on top, then the board centred, then a one-line hint (12px, muted).
- **Board**: 14 x 8 cells of 66px (924 x 528) inside a 12px frame (#2e2925, radius 6px).
- **Side column** (fills the rest, 1px line on its left): sheet strip (16px inset), the chronicle thread (padding 16px 24px 12px, 14px gap, bottom-anchored, with a 56px top fade from side tone to transparent), and the composer (top line; numbered suggestion chips in rows over a 52px chat input).
- **Rhythm**: 6 / 8 / 12 / 16 / 24px. Chips and pills gap 6px, rows 12px, panels inset 16px.

### Named Rules
**The Figma Import Rule.** These comps must import into Figma cleanly. Board cells and overlays use absolute positions; do not use CSS grid, masks or repeating gradients (the thread fade is a gradient div, not a mask). z-order follows DOM order: cells, then path, provoke line, tokens, pills, reticles, popover, card, end panel. The import drops inset box-shadows without an offset, so draw hover and focus squares as bordered boxes.

## Elevation & Depth

Mostly flat tone on tone. Shadow is reserved for things that sit on the table or float above it.

**Shadow Vocabulary**
- Board: `inset 0 1px 0 rgba(255,240,220,.07), 0 10px 28px rgba(0,0,0,.45)`.
- Sheet strip (the one raised surface): `0 4px 12px rgba(0,0,0,.28)`.
- Token: `0 3px 8px rgba(0,0,0,.5)`.
- Popover: `0 8px 22px rgba(0,0,0,.45)`. Creature card: `0 12px 30px rgba(0,0,0,.55)`. Menu: `0 14px 36px rgba(0,0,0,.6)`. End panel: `0 18px 48px rgba(0,0,0,.6)`.
- Wall cast shadow onto floor: see Map materials.

### Named Rules
**The One Raised Surface Rule.** In the side column only the sheet strip is raised. The chronicle and composer sit open on the side tone. Floating layers (popover, card, menu, end panel) are raised because they float, not because they are sections.

## Shapes

Soft but solid corners: 4px keys, 6px board frame and debug blocks, 8px buttons and chips, 10px banner, sheet, card, menu and input, 12px end panel, 14px pills. Borders are 1px hairlines in `rgba(236,227,214,.18 to .25)`; dashed strokes mark absence or a passing threat (ghost, unseen, down, spent economy, fog edge, provoke line).

**Token language.** Heroes are discs (48px on the board, 44px portrait, 40px banner, 26px medallion) with a 3px identity ring (2px in medallions) over a radial stone fill (#4a413a to #2a2420). Foes are rotated diamonds (40px on the board, 30px banner, 20 to 24px medallion, radius 6px) with a 3px rust border over a radial fill (#6a3530 to #3e201c) and an upright creature glyph (wolf head, hooded bandit; 24px on the board, 18px banner, 12 to 15px medallion) in #f6dcd6. On the board an 18px bone badge with the number sits at the top right (ghost: fog fill, muted ring). The AC mark is a shield (44 x 48px, 1.5px bronze, radius 6px 6px 22px 22px).

## Components

**Turn banner.** The turn signal. Fixed 73px tall, radius 10px, padding 10px 16px. Washed in the actor's tone (ember, verd, mist, foe; plain #2a2622 when the fight is over). Lead medallion, title (display or numbered title), muted subline, economy pills (14px, 1px border, radius 14px; spent ones dashed, struck through, muted), then End turn with its kbd key. An NPC turn shows three fading muted dots.

**Sheet strip.** The active hero, one step from the numbers. Portrait disc, name, class line, AC shield; an 8px HP track (#221e1b) filled in hero tone with "22 / 28 HP"; attack and resource facts; conditions as 12px tags; a party row per other hero (dot, name, HP, health word, or six death-save dots: 3 good, 3 danger).

**Chronicle.** Message kinds: round divider (label with hairlines both sides); narration (16px, #efe4d3) with a chevron roll line (12px muted) and an optional opened breakdown; player line (speaker in hero tone, 600); NPC line (speaker #e08f83, italic speech); narrator question with numbered bone answer chips (`rgba(241,232,218,.45)` border, `.06` fill); system note (#3b2f26, radius 8px); typing line with a 2px caret.

**Composer.** Numbered suggestion chips (kbd number, label, 12px muted cost; "More" last), dimmed to .45 when it is not the party's turn. The chat input: 52px, #1f1c19, ember border when it is your turn, a neutral border and Action-off Send (#3d3731) when disabled. Send is the Action fill with an Enter key.

**Board overlays.** Path steps (14px ember dots, 2px table-tone halo), destination ring (34px, 3px ember), foe path (12px rust diamonds), provoke line (2px dashed danger) with a ringed marker, reticle (60px, four 3px bone corners, numbered 20px bone badge; the reticle of an ally or the caster in an ally spell takes the hero tone instead of bone), health pills (12px on `rgba(24,21,19,.92)`, radius 9px).

**Token states.** Hover: a `.45` bone outer ring and a name pill. Active: 4px ring plus a 3px table-tone gap and 5px hero-tone outer ring. NPC acting: the same in rust. Selected: bone outer ring. Provoked: danger border and outer ring. Ghost (last seen): transparent, 2px dashed #b3a897. Unseen (DM only): 55% opacity, dashed. Down: #3a3532 fill, dashed ring, "dying" pill.

**Move popover.** #3a332d, 1px `rgba(224,138,72,.55)`, radius 8px: distance in 600, warning in danger, consequence in muted, then a 12px hint line with 3px dot separators.

**Creature card.** One click opens it (300px, raised, 1px `rgba(241,232,218,.18)`). Player variant: medallion, name, sub-line, Esc key, rows (label muted, value head), a full-width primary attack button with an attack-mode tag, and a double-click hint. DM variant adds the id in mono, an HP / AC / Speed line, a three-by-two ability block and the NPC plan under a hairline.

**Menu.** 320px dropdown under the Menu button (which takes the raised fill while open): items, a label group head, settings rows with a 36 x 20 switch (off: well track, muted knob; on: Action track, ink knob), a quiet "Leave the table".

**DM view.** DM pill in the header, Chronicle / Debug tabs (well track, raised active tab), debug rows with mono values, DM-amber heads, mono blocks on well, and a dashed bone fog edge with a tag on the board.

**End panel.** Centred 520px raised panel over the dimmed board (38% opacity): a 56 x 2px rule, display heading, sub-line, 16px narration, facts row, primary and quiet buttons. One panel, three outcomes, told apart by the rule colour: Victory (bronze), Defeat (rust; heading #f0d6cf; primary "Try the fight again"), The fight breaks off (fog grey #8d949a; "no winner"). The engine has no defeat result: Defeat is a victory whose winner is the foe party.

**Interaction states.** Hover is a little lighter (chips #3a342f, buttons `.06` bone fill, borders to `.38`; primary #a65d32). Keyboard focus is always `0 0 0 2px <ground>, 0 0 0 4px` bronze. Pressed sinks 1px and darkens (primary #844724). Disabled fades to 45%. On the map: hover a square in reach shows a bone edge and the cost, out of reach a faint edge and "Out of reach", keyboard focus a bronze square that arrow keys move. The chat input is focused at the start of each turn.

## Do's and Don'ts

### Do:
- **Do** set every name or title that contains a digit in Source Serif 4 600.
- **Do** keep fog cool grey (#3b3f43 floor, #24272a wall) and keep seams visible under it.
- **Do** carry turn identity in the banner wash, the token ring, the path and the composer border, all in the same hero hue.
- **Do** reserve dashed strokes for last seen, unseen, down, spent economy, the fog edge and the provoke line.
- **Do** keep the banner at 73px in every state so the board never shifts.
- **Do** build board overlays with absolute positions in DOM z-order.

### Don't:
- **Don't** set digits in Marcellus.
- **Don't** use ember, verd or rust as decoration; each names a side.
- **Don't** use bone for anything but selection and answer choice.
- **Don't** raise the chronicle or composer onto cards; only the sheet is raised in the side column.
- **Don't** show DM amber, exact enemy HP or unseen creatures outside the DM view.
- **Don't** use CSS grid, masks or repeating gradients in the comps.
- **Don't** add neon glow, chrome bevels or bordered dashboard cards.
