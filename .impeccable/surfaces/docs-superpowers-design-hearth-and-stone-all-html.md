---
version: 1
slug: "docs-superpowers-design-hearth-and-stone-all-html"
primary_target: "docs/superpowers/design/hearth-and-stone/all.html"
related_targets: []
---

# Surface brief: combat screen (browser client)

- **Scope:** the in-encounter screen of the `dnd/` browser client and its states (turn with move preview, unclear
  message, reaction, downed hero, NPC turn, outcome, reconnect, creature card, DM view, menu and settings).
- **Mode:** Experience. The map is the work and leads the eye; the frame recedes. Desktop and laptop, 1280 px and up.
- **Audience and job:** the developer and friends who know 5e, playing hot-seat on one screen; they play turns mainly
  by chat, with clicks and buttons as equal alternatives.
- **Constraints:** see PRODUCT.md. The client shows only `PartyView`; it never derives rules. The DM view is a
  development toggle.
- **Server data assumed (to add in plan 4):** visible turn order, turn economy, option cost, an attack mode
  (advantage or disadvantage) per attack target on `AttackOption`, numbered display names ("Wolf 1"), and for the DM
  view: both views per game, a `debug` flag, `party_visible_cells`, the last NPC plan. Already in the protocol:
  `provokes` (move preview, `MoveOption.tactics`), `reachable`, `last_seen`, health states.
- **Open decisions:** foe silhouettes need authored art (letters for now); map props (a cart, a road) need map content, so the narration names only walls and open ground for now; defeat and disengaged reuse the victory
  panel; text-to-choice and the narrator are server work for plan 4.

## Direction contract

- **THESIS:** A tactical board on a warm hearthstone table, told by a narrator. It refuses the dark-mode game HUD and
  the bordered-card dashboard.
- **OWN-WORLD:** Warm stone and soot ground, flagstone floor, mortared stone walls, cool grey fog. Ember for Aria and
  sage for Bram mark identity, path and turn; rust diamonds mark foes; bone marks selection. Marcellus for names and
  headings, Source Serif 4 for narration and data. One raised surface (the sheet), the rest open on tone.
- **STORY:** The players read whose turn it is from the banner and the hero colour, read the narrator, and answer in
  words or with a click; the map shows what the words mean; the numbers are one step away.
- **FIRST VIEWPORT:** Header with the initiative strip; a turn banner over a 14 x 8 board on the left (1000 px column);
  on the right, a compact hero sheet, the chronicle thread and the composer (numbered suggestions over the chat
  input). The primary action is the chat input, "Aria, what do you do?".
- **FORM:** Seed: none (pinned). Pinned by the user: "I like hearth and stone" (the third of three look directions
  shown in Figma), with the first-surface experience in their words: the eye goes first to "the map and targets"; the
  turn change is a "banner and sheet change"; "The key to the game is immersion", "the player should mainly interact
  via chat", "the narrator lines are not" secondary; "always act unless the action is very confused"; "the click
  should show the card", "a double click attacks directly"; the DM view "can be in the game settings".
- **FINISH:** "unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance"
