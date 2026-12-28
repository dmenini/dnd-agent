import type { AimOption, Cell } from '../protocol/protocol';

function parseCell(key: string): Cell {
  const [x, y] = key.split(',').map(Number);
  return [x!, y!];
}

function keyOf(cell: Cell): string {
  return `${cell[0]},${cell[1]}`;
}

function aimKeys(option: AimOption): string[] {
  return Object.keys(option.aims).length > 0
    ? Object.keys(option.aims)
    : Object.keys(option.cells);
}

/** Every cell the spell can be aimed at. */
export function legalAimCells(option: AimOption): Cell[] {
  return aimKeys(option).map(parseCell);
}

export function isLegalAim(option: AimOption, at: Cell): boolean {
  const key = keyOf(at);
  return key in option.aims || key in option.cells;
}

/** The cells the spell hits when aimed at `at`: listed cells for cones and cubes, the shared template for spheres and cells. */
export function hitCells(option: AimOption, at: Cell): Cell[] {
  const key = keyOf(at);
  const listed = option.cells[key];
  if (listed !== undefined) {
    return listed;
  }
  const skipped = new Set(option.aims[key] ?? []);
  if (!(key in option.aims)) {
    return [];
  }
  return option.template
    .filter((_, index) => !skipped.has(index))
    .map((offset): Cell => [at[0] + offset[0], at[1] + offset[1]]);
}

/** The cell template offsets that this aim leaves out (blocked by a wall). */
export function blockedCells(option: AimOption, at: Cell): Cell[] {
  const skipped = option.aims[keyOf(at)] ?? [];
  return skipped.map((index): Cell => {
    const offset = option.template[index]!;
    return [at[0] + offset[0], at[1] + offset[1]];
  });
}

/** The neighbour of the caster that points toward `at`, used for the active direction dot. */
export function aimDirection(caster: Cell, at: Cell): Cell {
  return [
    caster[0] + Math.sign(at[0] - caster[0]),
    caster[1] + Math.sign(at[1] - caster[1])
  ];
}
