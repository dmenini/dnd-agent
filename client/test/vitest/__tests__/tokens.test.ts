import { readdirSync, readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { expect, it } from 'vitest';

function readColorsFromDesignDoc(): Record<string, string> {
  const text = readFileSync(
    resolve(__dirname, '../../../../DESIGN.md'),
    'utf8'
  );
  const block = text.split('\ncolors:\n')[1]?.split(/\n\S/)[0] ?? '';
  const colors: Record<string, string> = {};
  for (const match of block.matchAll(/^\s+([\w-]+): "(#[0-9a-fA-F]{6})"/gm)) {
    colors[match[1]!] = match[2]!.toLowerCase();
  }
  return colors;
}

function readColorsFromTokens(): Record<string, string> {
  const text = readFileSync(
    resolve(__dirname, '../../../src/styles/tokens.css'),
    'utf8'
  );
  const colors: Record<string, string> = {};
  for (const match of text.matchAll(
    /--color-([\w-]+):\s*(#[0-9a-fA-F]{6});/g
  )) {
    colors[match[1]!] = match[2]!.toLowerCase();
  }
  return colors;
}

it('tokens_match_design_md', () => {
  const expected = readColorsFromDesignDoc();
  expect(Object.keys(expected).length).toBeGreaterThan(30);
  expect(readColorsFromTokens()).toEqual(expected);
});

function vueFilesUnder(directory: string): string[] {
  return readdirSync(directory, { withFileTypes: true }).flatMap((entry) => {
    const path = resolve(directory, entry.name);
    if (entry.isDirectory()) {
      return vueFilesUnder(path);
    }
    return entry.name.endsWith('.vue') ? [path] : [];
  });
}

it('components_use_tokens_instead_of_raw_hex_colours', () => {
  const offenders = vueFilesUnder(resolve(__dirname, '../../../src')).filter(
    (path) => /#[0-9a-fA-F]{6}\b/.test(readFileSync(path, 'utf8'))
  );
  expect(offenders).toEqual([]);
});
