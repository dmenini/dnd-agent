import tokensCss from '../styles/tokens.css?raw';

export const CELL_SIZE = 66;

export function parseTokenColors(css: string): Record<string, number> {
  const colors: Record<string, number> = {};
  for (const match of css.matchAll(/--color-([\w-]+):\s*#([0-9a-fA-F]{6});/g)) {
    colors[match[1]!] = parseInt(match[2]!, 16);
  }
  return colors;
}

export const THEME: Record<string, number> = parseTokenColors(tokensCss);

export function colorOf(name: string): number {
  const color = THEME[name];
  if (color === undefined) {
    throw new Error(`Unknown color token: ${name}`);
  }
  return color;
}
