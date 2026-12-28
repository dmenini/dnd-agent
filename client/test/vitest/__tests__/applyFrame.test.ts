import { Container, Graphics } from 'pixi.js';
import { expect, it } from 'vitest';
import { applyFrame } from '../../../src/map/applyFrame';
import type { Frame } from '../../../src/map/effects/types';
import { renderBoard } from '../../../src/map/renderBoard';
import type { Scene, SceneToken } from '../../../src/map/scene';
import { BOARD_PADDING } from '../../../src/map/fitScale';
import { CELL_SIZE } from '../../../src/map/theme';

function makeToken(id: string, x: number, y: number): SceneToken {
  return {
    id,
    x,
    y,
    side: id.startsWith('h') ? 'hero' : 'foe',
    label: id.toUpperCase(),
    tone: 'ember',
    active: false,
    down: false,
    ghost: false,
    unseen: false,
    pill: null
  };
}

function makeScene(): Scene {
  return {
    width: 4,
    height: 4,
    cells: [],
    tokens: [makeToken('h1', 1, 1), makeToken('f1', 3, 2)]
  } as unknown as Scene;
}

function centre(cell: number): number {
  return cell * CELL_SIZE + CELL_SIZE / 2;
}

function makeHandles() {
  return renderBoard(new Container(), makeScene());
}

function marksOf(effects: Container): Graphics {
  return effects.children.find(
    (child) => child instanceof Graphics
  ) as Graphics;
}

it('renderBoard_returns_a_container_per_token_id', () => {
  const stage = new Container();
  const handles = renderBoard(stage, makeScene());
  expect([...handles.tokens.keys()].sort()).toEqual(['f1', 'h1']);
  const grid = handles.effects.parent as Container;
  expect(grid.position.x).toBe(BOARD_PADDING);
  expect(stage.children).toContain(grid);
  expect(grid.children.at(-1)).toBe(handles.effects);
  expect(handles.tokens.get('h1')!.position.x).toBe(centre(1));
});

it('applyFrame_moves_a_token_to_the_pose_cell_and_resets_tokens_without_a_pose', () => {
  const handles = makeHandles();
  const hero = handles.tokens.get('h1')!;
  const foe = handles.tokens.get('f1')!;
  foe.position.set(5, 5);
  foe.alpha = 0.2;
  applyFrame(handles, {
    poses: { h1: { x: 2.5, y: 0, alpha: 0.4 } },
    marks: []
  });
  expect(hero.position.x).toBe(centre(2.5));
  expect(hero.position.y).toBe(centre(0));
  expect(hero.alpha).toBe(0.4);
  expect(foe.position.x).toBe(centre(3));
  expect(foe.position.y).toBe(centre(2));
  expect(foe.alpha).toBe(1);
});

it('applyFrame_draws_a_ghost_for_a_pose_with_no_token_container', () => {
  const handles = makeHandles();
  const before = handles.effects.children.length;
  const frame: Frame = {
    poses: {
      f9: { x: 0, y: 1, alpha: 0.5, token: makeToken('f9', 0, 1) },
      nobody: { x: 0, y: 0, alpha: 1 }
    },
    marks: []
  };
  applyFrame(handles, frame);
  const ghosts = handles.effects.children.filter(
    (child) => !(child instanceof Graphics)
  );
  expect(handles.effects.children.length).toBe(before + 2);
  expect(ghosts).toHaveLength(1);
  expect(ghosts[0]!.position.x).toBe(centre(0));
  expect(ghosts[0]!.position.y).toBe(centre(1));
  expect(ghosts[0]!.alpha).toBe(0.5);
  applyFrame(handles, frame);
  expect(
    handles.effects.children.filter((child) => !(child instanceof Graphics))
  ).toHaveLength(1);
});

it('applyFrame_removes_the_ghost_when_the_pose_goes', () => {
  const handles = makeHandles();
  applyFrame(handles, {
    poses: { f9: { x: 0, y: 1, alpha: 1, token: makeToken('f9', 0, 1) } },
    marks: []
  });
  const ghost = handles.effects.children.find(
    (child) => !(child instanceof Graphics)
  )!;
  applyFrame(handles, { poses: {}, marks: [] });
  expect(ghost.destroyed).toBe(true);
  expect(
    handles.effects.children.filter((child) => !(child instanceof Graphics))
  ).toHaveLength(0);
});

it('applyFrame_with_null_restores_every_token_and_clears_marks', () => {
  const handles = makeHandles();
  applyFrame(handles, {
    poses: {
      h1: { x: 0, y: 0, alpha: 0.3 },
      f9: { x: 1, y: 1, alpha: 1, token: makeToken('f9', 1, 1) }
    },
    marks: [
      { kind: 'flash', cell: [1, 1], color: 0xff0000, alpha: 0.5 },
      { kind: 'bolt', from: [0, 0], to: [2, 2], color: 0xffff00, alpha: 1 },
      {
        kind: 'trail',
        segments: [
          [
            [0, 0],
            [1, 0]
          ]
        ],
        alpha: 0.3
      }
    ]
  });
  const marks = marksOf(handles.effects);
  expect(marks.context.instructions.length).toBeGreaterThan(0);
  applyFrame(handles, null);
  const hero = handles.tokens.get('h1')!;
  expect(hero.position.x).toBe(centre(1));
  expect(hero.alpha).toBe(1);
  expect(marks.context.instructions).toHaveLength(0);
  expect(handles.effects.children).toEqual([marks]);
});

it('applyFrame_keeps_the_marks_above_the_ghosts', () => {
  const handles = makeHandles();
  applyFrame(handles, {
    poses: { f9: { x: 1, y: 1, alpha: 1, token: makeToken('f9', 1, 1) } },
    marks: [{ kind: 'flash', cell: [1, 1], color: 0xff0000, alpha: 0.5 }]
  });
  const children = handles.effects.children;
  expect(children.length).toBeGreaterThan(1);
  expect(children[children.length - 1]).toBe(marksOf(handles.effects));
});
