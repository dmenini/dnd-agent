import { Container, Graphics, Text } from 'pixi.js';
import { BOARD_PADDING, boardPixelSize } from './fitScale';
import { CELL_SIZE, colorOf } from './theme';
import type { Scene, SceneCell, SceneToken } from './scene';

const HERO_RADIUS = 24;
const FOE_HALF_SIDE = 20;
const FLOOR_COLORS = ['floor-a', 'floor-b', 'floor-c'] as const;

export function dashedLine(
  graphics: Graphics,
  from: [number, number],
  to: [number, number],
  color: number
): void {
  const dash = 5;
  const gap = 4;
  const length = Math.hypot(to[0] - from[0], to[1] - from[1]);
  const unitX = (to[0] - from[0]) / length;
  const unitY = (to[1] - from[1]) / length;
  for (let offset = 0; offset < length; offset += dash + gap) {
    const end = Math.min(offset + dash, length);
    graphics
      .moveTo(from[0] + unitX * offset, from[1] + unitY * offset)
      .lineTo(from[0] + unitX * end, from[1] + unitY * end);
  }
  graphics.stroke({ width: 2, color });
}

function dashedCircle(graphics: Graphics, radius: number, color: number): void {
  const segments = 16;
  const step = (Math.PI * 2) / segments;
  for (let index = 0; index < segments; index += 1) {
    const start = index * step;
    graphics
      .moveTo(Math.cos(start) * radius, Math.sin(start) * radius)
      .arc(0, 0, radius, start, start + step * 0.6);
  }
  graphics.stroke({ width: 2, color });
}

/** Reeds on concealed floor: a cell share for each reed's left edge and height. */
const REEDS = [
  { left: 0.21, height: 0.3 },
  { left: 0.41, height: 0.42 },
  { left: 0.6, height: 0.33 },
  { left: 0.79, height: 0.39 }
] as const;
const REED_WASH_ALPHA = 0.12;
const REED_STROKE_ALPHA = 0.55;
const REED_FOG_FADE = 0.35;
const REED_STROKE_WIDTH = 2;
const REED_BASE_MARGIN = CELL_SIZE * 0.15;
const REED_STAGGER = CELL_SIZE * 0.05;
const REED_SWAY = CELL_SIZE * 0.045;
const REED_LEAN = CELL_SIZE * 0.09;
const REED_VARIANT_SHIFT = CELL_SIZE * 0.04;

/** Concealed floor: a green wash and a few reed strokes, fainter in the fog. */
function drawReeds(graphics: Graphics, cell: SceneCell): void {
  const fade = cell.fog ? REED_FOG_FADE : 1;
  const reed = colorOf('good');
  graphics.rect(0, 0, CELL_SIZE, CELL_SIZE).fill({
    color: reed,
    alpha: REED_WASH_ALPHA * fade
  });
  const shift = cell.variant * REED_VARIANT_SHIFT;
  REEDS.forEach(({ left, height }, index) => {
    const x = CELL_SIZE * left + shift;
    const base = CELL_SIZE - REED_BASE_MARGIN - (index % 2) * REED_STAGGER;
    graphics
      .moveTo(x, base)
      .quadraticCurveTo(
        x + REED_SWAY,
        base - (CELL_SIZE * height) / 2,
        x + REED_LEAN,
        base - CELL_SIZE * height
      )
      .stroke({
        width: REED_STROKE_WIDTH,
        color: reed,
        alpha: REED_STROKE_ALPHA * fade
      });
  });
}

function drawCell(cell: SceneCell): Graphics {
  const graphics = new Graphics();
  graphics.position.set(cell.x * CELL_SIZE, cell.y * CELL_SIZE);
  if (cell.kind === 'wall') {
    graphics
      .rect(0, 0, CELL_SIZE, CELL_SIZE)
      .fill(colorOf(cell.fog ? 'fog-wall' : 'wall'));
    const mortar = colorOf('mortar');
    // Three brick rows; the joints are staggered by a fraction of the cell.
    const firstRow = CELL_SIZE / 3;
    const secondRow = (CELL_SIZE * 2) / 3;
    const joints = [CELL_SIZE * 0.45, CELL_SIZE * 0.2, CELL_SIZE * 0.7];
    graphics
      .moveTo(0, firstRow)
      .lineTo(CELL_SIZE, firstRow)
      .moveTo(0, secondRow)
      .lineTo(CELL_SIZE, secondRow)
      .moveTo(joints[0]!, 0)
      .lineTo(joints[0]!, firstRow)
      .moveTo(joints[1]!, firstRow)
      .lineTo(joints[1]!, secondRow)
      .moveTo(joints[2]!, secondRow)
      .lineTo(joints[2]!, CELL_SIZE)
      .stroke({ width: 1, color: mortar });
    graphics
      .moveTo(0, 0.5)
      .lineTo(CELL_SIZE, 0.5)
      .stroke({ width: 1, color: colorOf('bone'), alpha: 0.09 });
    return graphics;
  }
  graphics
    .rect(0, 0, CELL_SIZE, CELL_SIZE)
    .fill(colorOf(cell.fog ? 'fog-floor' : FLOOR_COLORS[cell.variant]))
    .stroke({ width: 0.5, color: colorOf('mortar'), alpha: 0.28 });
  if (cell.concealed) {
    drawReeds(graphics, cell);
  }
  if (cell.shadowTop) {
    graphics.rect(0, 0, CELL_SIZE, 10).fill({
      color: colorOf('mortar'),
      alpha: 0.5
    });
  }
  if (cell.shadowLeft) {
    graphics.rect(0, 0, 10, CELL_SIZE).fill({
      color: colorOf('mortar'),
      alpha: 0.45
    });
  }
  return graphics;
}

function drawPill(text: string): Container {
  const label = new Text({
    text,
    style: {
      fontFamily: 'Source Serif 4',
      fontSize: 12,
      fill: colorOf('text')
    }
  });
  label.anchor.set(0.5);
  const width = label.width + 14;
  const background = new Graphics()
    .roundRect(-width / 2, -9, width, 18, 9)
    .fill({ color: colorOf('ground'), alpha: 0.92 });
  const pill = new Container();
  pill.addChild(background, label);
  return pill;
}

function drawHero(token: SceneToken): Container {
  const toneColor = colorOf(token.tone);
  const disc = new Graphics();
  if (token.active) {
    disc.circle(0, 0, HERO_RADIUS + 1.5).stroke({
      width: 3,
      color: colorOf('table')
    });
    disc.circle(0, 0, HERO_RADIUS + 4).stroke({ width: 2, color: toneColor });
  }
  disc.circle(0, 0, HERO_RADIUS).fill({
    color: colorOf(token.down ? 'well' : 'raised'),
    alpha: token.down ? 0.9 : 1
  });
  if (token.down) {
    dashedCircle(disc, HERO_RADIUS, colorOf('muted'));
  } else {
    disc.circle(0, 0, HERO_RADIUS).stroke({
      width: token.active ? 4 : 3,
      color: toneColor
    });
  }
  const initial = new Text({
    text: token.label,
    style: {
      fontFamily: 'Source Serif 4',
      fontWeight: '600',
      fontSize: 20,
      fill: colorOf(token.down ? 'muted' : 'head')
    }
  });
  initial.anchor.set(0.5);
  const container = new Container();
  container.addChild(disc, initial);
  return container;
}

function drawFoe(token: SceneToken): Container {
  const body = new Graphics();
  body.rotation = Math.PI / 4;
  if (token.ghost) {
    const corners: [number, number][] = [
      [-FOE_HALF_SIDE, -FOE_HALF_SIDE],
      [FOE_HALF_SIDE, -FOE_HALF_SIDE],
      [FOE_HALF_SIDE, FOE_HALF_SIDE],
      [-FOE_HALF_SIDE, FOE_HALF_SIDE]
    ];
    corners.forEach((corner, index) => {
      dashedLine(
        body,
        corner,
        corners[(index + 1) % 4]!,
        colorOf('parted-rule')
      );
    });
  } else {
    const side = FOE_HALF_SIDE * 2;
    if (token.active) {
      body
        .roundRect(
          -FOE_HALF_SIDE - 1.5,
          -FOE_HALF_SIDE - 1.5,
          side + 3,
          side + 3,
          6
        )
        .stroke({ width: 3, color: colorOf('table') });
      body
        .roundRect(
          -FOE_HALF_SIDE - 4,
          -FOE_HALF_SIDE - 4,
          side + 8,
          side + 8,
          8
        )
        .stroke({ width: 2, color: colorOf('foe') });
    }
    body
      .roundRect(-FOE_HALF_SIDE, -FOE_HALF_SIDE, side, side, 6)
      .fill(colorOf('foe-deep'))
      .stroke({ width: 3, color: colorOf('foe') });
  }
  const number = new Text({
    text: token.label,
    style: {
      fontFamily: 'Source Serif 4',
      fontWeight: '600',
      fontSize: 16,
      fill: colorOf(token.ghost ? 'muted' : 'foe-ink')
    }
  });
  number.anchor.set(0.5);
  const container = new Container();
  container.addChild(body, number);
  container.alpha = token.unseen ? 0.55 : 1;
  return container;
}

export function drawToken(token: SceneToken): Container {
  const container = new Container();
  container.position.set(
    token.x * CELL_SIZE + CELL_SIZE / 2,
    token.y * CELL_SIZE + CELL_SIZE / 2
  );
  container.addChild(token.side === 'hero' ? drawHero(token) : drawFoe(token));
  if (token.pill !== null) {
    const pill = drawPill(token.pill);
    pill.position.set(0, 30);
    container.addChild(pill);
  }
  return container;
}

export interface BoardHandles {
  tokens: Map<string, Container>;
  effects: Container;
}

interface TokenBase {
  x: number;
  y: number;
  alpha: number;
}

const tokenBases = new WeakMap<Container, TokenBase>();

/** The cell position and alpha a token container returns to when no effect moves it. */
export function baseOf(container: Container): TokenBase {
  return (
    tokenBases.get(container) ?? {
      x: container.position.x,
      y: container.position.y,
      alpha: 1
    }
  );
}

/**
 * Clears the stage and draws the scene: frame, then cells, then tokens, then an
 * empty effects layer. Returns the handles an effect player animates.
 */
export function renderBoard(stage: Container, scene: Scene): BoardHandles {
  stage.removeChildren().forEach((child) => child.destroy({ children: true }));
  const size = boardPixelSize(scene.width, scene.height);
  const frame = new Graphics()
    .roundRect(0, 0, size.width, size.height, 6)
    .fill(colorOf('board-frame'));
  const grid = new Container();
  grid.position.set(BOARD_PADDING, BOARD_PADDING);
  scene.cells.forEach((cell) => grid.addChild(drawCell(cell)));
  const tokens = new Map<string, Container>();
  scene.tokens.forEach((token) => {
    const container = drawToken(token);
    tokenBases.set(container, {
      x: container.position.x,
      y: container.position.y,
      alpha: container.alpha
    });
    tokens.set(token.id, container);
    grid.addChild(container);
  });
  const effects = new Container();
  grid.addChild(effects);
  stage.addChild(frame, grid);
  return { tokens, effects };
}
