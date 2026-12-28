import { Container, Graphics } from 'pixi.js';
import type { Cell, Frame, Mark } from './effects/types';
import { baseOf, drawToken, type BoardHandles } from './renderBoard';
import { CELL_SIZE } from './theme';

interface EffectLayer {
  marks: Graphics;
  ghosts: Map<string, Container>;
}

const layers = new WeakMap<Container, EffectLayer>();

function layerOf(effects: Container): EffectLayer {
  let layer = layers.get(effects);
  if (!layer || layer.marks.destroyed) {
    layer = { marks: new Graphics(), ghosts: new Map() };
    effects.addChild(layer.marks);
    layers.set(effects, layer);
  }
  return layer;
}

function centreOf(cell: number): number {
  return cell * CELL_SIZE + CELL_SIZE / 2;
}

function drawMark(graphics: Graphics, mark: Mark): void {
  if (mark.kind === 'trail') {
    mark.segments.forEach((segment) =>
      segment.forEach(([x, y]: Cell) =>
        graphics
          .rect(x * CELL_SIZE, y * CELL_SIZE, CELL_SIZE, CELL_SIZE)
          .fill({ color: 0xffffff, alpha: mark.alpha })
      )
    );
  } else if (mark.kind === 'flash') {
    graphics
      .rect(
        mark.cell[0] * CELL_SIZE,
        mark.cell[1] * CELL_SIZE,
        CELL_SIZE,
        CELL_SIZE
      )
      .fill({ color: mark.color, alpha: mark.alpha });
  } else {
    graphics
      .moveTo(centreOf(mark.from[0]), centreOf(mark.from[1]))
      .lineTo(centreOf(mark.to[0]), centreOf(mark.to[1]))
      .stroke({ width: 4, color: mark.color, alpha: mark.alpha });
  }
}

/** Poses tokens and marks from one effect frame. `null` restores the plain board. Never rebuilds tokens. */
export function applyFrame(handles: BoardHandles, frame: Frame | null): void {
  const poses = frame?.poses ?? {};
  const layer = layerOf(handles.effects);
  handles.tokens.forEach((container, id) => {
    const pose = poses[id];
    if (pose) {
      container.position.set(centreOf(pose.x), centreOf(pose.y));
      container.alpha = pose.alpha;
    } else {
      const base = baseOf(container);
      container.position.set(base.x, base.y);
      container.alpha = base.alpha;
    }
  });
  layer.ghosts.forEach((ghost, id) => {
    const pose = poses[id];
    if (!pose?.token || handles.tokens.has(id)) {
      ghost.destroy({ children: true });
      layer.ghosts.delete(id);
    }
  });
  Object.entries(poses).forEach(([id, pose]) => {
    if (handles.tokens.has(id) || !pose.token) {
      return;
    }
    let ghost = layer.ghosts.get(id);
    if (!ghost) {
      ghost = drawToken(pose.token);
      layer.ghosts.set(id, ghost);
      handles.effects.addChild(ghost);
    }
    ghost.position.set(centreOf(pose.x), centreOf(pose.y));
    ghost.alpha = pose.alpha;
  });
  // Re-adding moves the marks above any ghost added this call.
  handles.effects.addChild(layer.marks);
  layer.marks.clear();
  frame?.marks.forEach((mark) => drawMark(layer.marks, mark));
}
