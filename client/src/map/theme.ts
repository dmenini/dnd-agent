import tokensCss from '../styles/tokens.css?raw';

export const CELL_SIZE = 66;

export function parseTokenColors(css: string): Record<string, number> {
  const colors: Record<string, number> = {};
  for (const match of css.matchAll(/--color-([\w-]+):\s*#([0-9a-fA-F]{6});/g)) {
    colors[match[1]!] = parseInt(match[2]!, 16);
  }
  return colors;
}

/** Pixel lengths of the `--breakpoint-*` tokens, by name without the prefix. */
export function parseTokenLengths(css: string): Record<string, number> {
  const lengths: Record<string, number> = {};
  for (const match of css.matchAll(/--breakpoint-([\w-]+):\s*(\d+)px;/g)) {
    lengths[match[1]!] = Number(match[2]);
  }
  return lengths;
}

export const THEME: Record<string, number> = parseTokenColors(tokensCss);
export const BREAKPOINTS: Record<string, number> = parseTokenLengths(tokensCss);

export function colorOf(name: string): number {
  const color = THEME[name];
  if (color === undefined) {
    throw new Error(`Unknown color token: ${name}`);
  }
  return color;
}
