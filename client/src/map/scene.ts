import type { CreatureView, PartyView } from '../protocol/protocol';

export type Tone = 'ember' | 'verd' | 'bronze';

export interface SceneCell {
  x: number;
  y: number;
  kind: 'floor' | 'wall';
  variant: 0 | 1 | 2;
  fog: boolean;
  shadowTop: boolean;
  shadowLeft: boolean;
}

export interface SceneToken {
  id: string;
  x: number;
  y: number;
  side: 'hero' | 'foe';
  label: string;
  tone: Tone;
  active: boolean;
  down: boolean;
  ghost: boolean;
  unseen: boolean;
  pill: string | null;
}

export interface Scene {
  width: number;
  height: number;
  cells: SceneCell[];
  tokens: SceneToken[];
}

const HEALTH_PILL: Record<CreatureView['health'], string | null> = {
  unhurt: null,
  hurt: 'hurt',
  bloodied: 'bloodied',
  near_death: 'near death',
  down: 'down'
};
const HERO_TONES: Tone[] = ['ember', 'verd'];

function cellKey(x: number, y: number): string {
  return `${x},${y}`;
}

function foeLabel(name: string): string {
  const trailingNumber = /(\d+)\s*$/.exec(name);
  return trailingNumber ? trailingNumber[1]! : name.charAt(0).toUpperCase();
}

/** The cells the party sees. The DM view lists every floor cell in `visible_cells`, so it uses the party's own list. */
function partySight(view: PartyView): Set<string> {
  const cells = view.party_visible_cells ?? view.visible_cells;
  return new Set(cells.map(([x, y]) => cellKey(x, y)));
}

/** The server lists floor cells only, so a wall is lit when a floor cell next to it is seen. */
function touchesSeenFloor(x: number, y: number, seen: Set<string>): boolean {
  for (let offsetY = -1; offsetY <= 1; offsetY += 1) {
    for (let offsetX = -1; offsetX <= 1; offsetX += 1) {
      if (seen.has(cellKey(x + offsetX, y + offsetY))) {
        return true;
      }
    }
  }
  return false;
}

function buildCells(view: PartyView): SceneCell[] {
  const walls = new Set(view.walls.map(([x, y]) => cellKey(x, y)));
  const seen = partySight(view);
  const cells: SceneCell[] = [];
  for (let y = 0; y < view.height; y += 1) {
    for (let x = 0; x < view.width; x += 1) {
      const isWall = walls.has(cellKey(x, y));
      cells.push({
        x,
        y,
        kind: isWall ? 'wall' : 'floor',
        variant: ((x * 7 + y * 13) % 3) as 0 | 1 | 2,
        fog: isWall ? !touchesSeenFloor(x, y, seen) : !seen.has(cellKey(x, y)),
        shadowTop: !isWall && walls.has(cellKey(x, y - 1)),
        shadowLeft: !isWall && walls.has(cellKey(x - 1, y))
      });
    }
  }
  return cells;
}

function buildCreatureTokens(view: PartyView): SceneToken[] {
  const seen = partySight(view);
  const heroIds = view.creatures
    .filter((creature) => creature.party === view.party)
    .map((creature) => creature.id)
    .sort();
  const tokens: SceneToken[] = [];
  for (const creature of view.creatures) {
    const [x, y] = creature.position;
    const isHero = creature.party === view.party;
    if (!isHero && creature.dead) {
      continue;
    }
    tokens.push({
      id: creature.id,
      x,
      y,
      side: isHero ? 'hero' : 'foe',
      label: isHero
        ? creature.name.charAt(0).toUpperCase()
        : foeLabel(creature.name),
      tone: isHero
        ? (HERO_TONES[heroIds.indexOf(creature.id)] ?? 'bronze')
        : 'bronze',
      active: creature.id === view.active_actor,
      down: creature.health === 'down' || creature.dead,
      ghost: false,
      unseen: !isHero && !seen.has(cellKey(x, y)),
      pill: HEALTH_PILL[creature.health]
    });
  }
  return tokens;
}

function buildGhostTokens(
  view: PartyView,
  occupied: Set<string>
): SceneToken[] {
  return view.last_seen
    .filter(({ cell }) => !occupied.has(cellKey(cell[0], cell[1])))
    .map((sighting) => ({
      id: `ghost:${sighting.creature}`,
      x: sighting.cell[0],
      y: sighting.cell[1],
      side: 'foe',
      label: foeLabel(sighting.name),
      tone: 'bronze',
      active: false,
      down: false,
      ghost: true,
      unseen: false,
      pill: `last seen · round ${sighting.round}`
    }));
}

export function buildScene(view: PartyView): Scene {
  const creatureTokens = buildCreatureTokens(view);
  const occupied = new Set(
    creatureTokens.map((token) => cellKey(token.x, token.y))
  );
  return {
    width: view.width,
    height: view.height,
    cells: buildCells(view),
    tokens: [...creatureTokens, ...buildGhostTokens(view, occupied)]
  };
}
