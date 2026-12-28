import { Container, Graphics, Text } from 'pixi.js';
import type { Cell } from '../protocol/protocol';
import { BOARD_PADDING } from './fitScale';
import type { Overlay } from './overlay';
import { dashedLine } from './renderBoard';
import { CELL_SIZE, colorOf } from './theme';

const OVERLAY_LABEL = 'overlay';
const RETICLE_RADIUS = 31;
const RETICLE_ALPHA = { idle: 0.4, hover: 0.75, selected: 1 } as const;
const RETICLE_WIDTH = { idle: 2, hover: 2, selected: 3 } as const;

function center(cell: Cell): [number, number] {
  return [
    cell[0] * CELL_SIZE + CELL_SIZE / 2,
    cell[1] * CELL_SIZE + CELL_SIZE / 2
  ];
}

function sameCell(first: Cell, second: Cell): boolean {
  return first[0] === second[0] && first[1] === second[1];
}

function drawReach(graphics: Graphics, overlay: Overlay): void {
  const tone = colorOf(overlay.tone);
  for (const [x, y] of overlay.reachCells) {
    graphics
      .rect(x * CELL_SIZE, y * CELL_SIZE, CELL_SIZE, CELL_SIZE)
      .fill({ color: tone, alpha: 0.14 });
  }
  for (const edge of overlay.reachEdges) {
    graphics
      .moveTo(edge.x1 * CELL_SIZE, edge.y1 * CELL_SIZE)
      .lineTo(edge.x2 * CELL_SIZE, edge.y2 * CELL_SIZE);
  }
  graphics.stroke({ width: 2, color: tone, alpha: 0.9 });
}

function drawHover(graphics: Graphics, overlay: Overlay): void {
  const cell = overlay.hoverCell;
  if (cell === null) {
    return;
  }
  const inReach = overlay.reachCells.some((reach) => sameCell(reach, cell));
  graphics
    .rect(
      cell[0] * CELL_SIZE + 2,
      cell[1] * CELL_SIZE + 2,
      CELL_SIZE - 4,
      CELL_SIZE - 4
    )
    .stroke({ width: 2, color: colorOf('bone'), alpha: inReach ? 0.95 : 0.3 });
}

function drawRoute(graphics: Graphics, overlay: Overlay): void {
  const route = overlay.route;
  const tone = colorOf(overlay.tone);
  for (const waypoint of overlay.waypoints) {
    const [x, y] = center(waypoint);
    graphics.circle(x, y, 11).stroke({ width: 3, color: tone });
  }
  if (route === null) {
    return;
  }
  for (const step of route.path.slice(0, -1)) {
    const [x, y] = center(step);
    graphics.circle(x, y, 5).fill(tone);
  }
  const [destinationX, destinationY] = center(route.destination);
  graphics
    .circle(destinationX, destinationY, 17)
    .stroke({ width: 3, color: colorOf('bone') });
  for (const provoke of route.provokes) {
    const creature = center(provoke.creatureCell);
    const marker = center(provoke.markerCell);
    dashedLine(graphics, creature, marker, colorOf('foe'));
    graphics
      .circle(marker[0], marker[1], 8)
      .fill(colorOf('ground'))
      .stroke({ width: 3, color: colorOf('foe') });
  }
}

function drawReticles(graphics: Graphics, overlay: Overlay): void {
  for (const reticle of overlay.reticles) {
    const [x, y] = center(reticle.cell);
    graphics.circle(x, y, RETICLE_RADIUS).stroke({
      width: RETICLE_WIDTH[reticle.state],
      color: colorOf(reticle.friendly ? overlay.tone : 'bone'),
      alpha: RETICLE_ALPHA[reticle.state]
    });
  }
}

function drawDarts(
  layer: Container,
  graphics: Graphics,
  overlay: Overlay
): void {
  for (const dart of overlay.darts) {
    const reticle = overlay.reticles.find((item) => item.id === dart.id);
    if (!reticle) {
      continue;
    }
    const x = reticle.cell[0] * CELL_SIZE + 12;
    const y = reticle.cell[1] * CELL_SIZE + 12;
    graphics
      .circle(x, y, 10)
      .fill(colorOf('bone'))
      .stroke({ width: 2, color: colorOf('table') });
    const badge = new Text({
      text: String(dart.count),
      style: {
        fontFamily: 'Source Serif 4',
        fontSize: 13,
        fontWeight: '600',
        fill: colorOf('table')
      }
    });
    badge.anchor.set(0.5);
    badge.position.set(x, y);
    layer.addChild(badge);
  }
}

function drawCellEdge(
  graphics: Graphics,
  cell: Cell,
  color: number,
  dashed: boolean
): void {
  const left = cell[0] * CELL_SIZE + 1;
  const top = cell[1] * CELL_SIZE + 1;
  const side = CELL_SIZE - 2;
  if (!dashed) {
    graphics.rect(left, top, side, side).stroke({ width: 2, color });
    return;
  }
  const corners: [number, number][] = [
    [left, top],
    [left + side, top],
    [left + side, top + side],
    [left, top + side],
    [left, top]
  ];
  for (let index = 0; index < 4; index += 1) {
    dashedLine(graphics, corners[index]!, corners[index + 1]!, color);
  }
}

function drawAim(graphics: Graphics, overlay: Overlay): void {
  const aim = overlay.aim;
  if (aim === null) {
    return;
  }
  const tone = colorOf(overlay.tone);
  for (const [x, y] of aim.legal) {
    graphics
      .rect(x * CELL_SIZE, y * CELL_SIZE, CELL_SIZE, CELL_SIZE)
      .fill({ color: tone, alpha: 0.16 });
  }
  for (const [x, y] of aim.hits) {
    graphics
      .rect(x * CELL_SIZE, y * CELL_SIZE, CELL_SIZE, CELL_SIZE)
      .fill({ color: tone, alpha: 0.3 });
  }
  for (const cell of aim.hits) {
    drawCellEdge(graphics, cell, tone, false);
  }
  for (const cell of aim.blocked) {
    drawCellEdge(graphics, cell, tone, true);
  }
  if (aim.ghost !== null) {
    const [x, y] = center(aim.ghost);
    graphics
      .circle(x, y, 24)
      .fill({ color: tone, alpha: 0.3 })
      .stroke({ width: 3, color: tone, alpha: 0.7 });
  }
  for (const direction of aim.directions) {
    const [x, y] = center(direction.cell);
    graphics
      .circle(x, y, direction.active ? 8 : 5)
      .fill({ color: direction.active ? colorOf('bone') : tone, alpha: 0.9 });
  }
  for (const creature of aim.hitCreatures) {
    const [x, y] = center(creature.cell);
    graphics
      .circle(x, y, RETICLE_RADIUS)
      .stroke({ width: 3, color: colorOf('danger') });
  }
  if (aim.pinned !== null) {
    const [x, y] = center(aim.pinned);
    graphics.circle(x, y, 17).stroke({ width: 3, color: colorOf('bone') });
  }
  for (const entry of aim.protect) {
    const [x, y] = center(entry.cell);
    graphics
      .circle(x + 21, y - 21, 10)
      .fill({ color: entry.on ? colorOf('bone') : colorOf('ground'), alpha: 1 })
      .stroke({ width: 3, color: entry.on ? tone : colorOf('bone') });
    if (entry.on) {
      graphics
        .circle(x, y, RETICLE_RADIUS)
        .stroke({ width: 3, color: colorOf('mist') });
      graphics
        .moveTo(x + 17, y - 21)
        .lineTo(x + 20, y - 17)
        .lineTo(x + 26, y - 25)
        .stroke({ width: 2, color: colorOf('table') });
    }
  }
}

function drawAfterCast(graphics: Graphics, overlay: Overlay): void {
  const tone = colorOf(overlay.tone);
  for (const cell of overlay.afterCast) {
    graphics
      .rect(cell[0] * CELL_SIZE, cell[1] * CELL_SIZE, CELL_SIZE, CELL_SIZE)
      .fill({ color: tone, alpha: 0.08 });
    drawCellEdge(graphics, cell, tone, false);
  }
}

function drawFocus(graphics: Graphics, overlay: Overlay): void {
  if (overlay.focus === null) {
    return;
  }
  const left = overlay.focus[0] * CELL_SIZE + 3;
  const top = overlay.focus[1] * CELL_SIZE + 3;
  const side = CELL_SIZE - 6;
  graphics
    .rect(left, top, side, side)
    .stroke({ width: 6, color: colorOf('table') });
  graphics
    .rect(left, top, side, side)
    .stroke({ width: 3, color: colorOf('bronze') });
}

/** Replaces the overlay layer on the stage: reach, hover, route, reticles, then the focus square. */
export function renderOverlay(stage: Container, overlay: Overlay): void {
  stage.children
    .filter((child) => child.label === OVERLAY_LABEL)
    .forEach((child) => child.destroy({ children: true }));
  const layer = new Container({ label: OVERLAY_LABEL });
  layer.position.set(BOARD_PADDING, BOARD_PADDING);
  layer.eventMode = 'none';
  const graphics = new Graphics();
  drawReach(graphics, overlay);
  drawHover(graphics, overlay);
  drawRoute(graphics, overlay);
  drawReticles(graphics, overlay);
  drawAim(graphics, overlay);
  drawAfterCast(graphics, overlay);
  drawFocus(graphics, overlay);
  layer.addChild(graphics);
  drawDarts(layer, graphics, overlay);
  stage.addChild(layer);
}
