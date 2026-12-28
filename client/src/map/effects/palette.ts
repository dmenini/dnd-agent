import { colorOf } from '../theme';

export const HEAL_COLOR = colorOf('fx-heal');
export const DAMAGE_BLINK_COLOR = colorOf('fx-damage');
export const NEUTRAL_COLOR = colorOf('fx-neutral');

const DAMAGE_COLORS: Record<string, number> = {
  fire: colorOf('fx-fire'),
  cold: colorOf('fx-cold'),
  lightning: colorOf('fx-lightning'),
  radiant: colorOf('fx-radiant'),
  necrotic: colorOf('fx-necrotic')
};

/** The spell colour for a damage type. Types without their own colour use the damage red. */
export function damageColor(damageType: string): number {
  return DAMAGE_COLORS[damageType] ?? DAMAGE_BLINK_COLOR;
}
