import type { CreatureView } from '../protocol/protocol';
import { STRINGS } from '../strings';
import type { Chip } from './chips';
import { humanize } from './creatures';

export interface TooltipModel {
  kind: 'Spell' | 'Attack';
  name: string;
  subtitle: string;
  description: string;
  fields: { label: string; value: string }[];
  slotsLeft: { level: number; left: number }[] | null;
  status: 'Preview';
}

const SLOT_RESOURCE = /^spell_slot_(\d+)$/;

function capitalize(text: string): string {
  return text.charAt(0).toUpperCase() + text.slice(1);
}

function signed(value: number): string {
  return value >= 0 ? `+${value}` : String(value);
}

function slotsLeftOf(
  actor: CreatureView | undefined,
  fromLevel: number
): { level: number; left: number }[] {
  return Object.entries(actor?.details?.resources ?? {})
    .map(([name, left]) => ({
      level: Number(SLOT_RESOURCE.exec(name)?.[1] ?? 0),
      left
    }))
    .filter((slot) => slot.level >= Math.max(1, fromLevel))
    .sort((a, b) => a.level - b.level);
}

function spellTooltip(
  chip: Chip,
  actor: CreatureView | undefined
): TooltipModel | null {
  if (chip.intent?.kind !== 'cast') {
    return null;
  }
  const { option } = chip.intent;
  const fields = STRINGS.tooltip.fields;
  const school = capitalize(option.school);
  const list: TooltipModel['fields'] = [
    { label: fields.cost, value: capitalize(option.cost.replace(/_/g, ' ')) },
    {
      label: fields.range,
      value:
        option.range_ft === 0
          ? fields.self
          : STRINGS.tooltip.feet(option.range_ft)
    }
  ];
  if (option.shape !== null && option.size_ft !== null) {
    list.push({
      label: fields.area,
      value: `${STRINGS.tooltip.feet(option.size_ft)} ${option.shape}`
    });
  }
  const counts = Object.values(option.count);
  if (counts.length > 0) {
    const fewest = Math.min(...counts);
    list.push({
      label: fields.targets,
      value:
        option.distinct && fewest > 1
          ? STRINGS.tooltip.targetsUpTo(fewest)
          : STRINGS.tooltip.targetCount(fewest)
    });
  }
  if (option.damage !== null) {
    list.push({ label: fields.damage, value: option.damage });
  }
  if (option.heal !== null) {
    list.push({ label: fields.healing, value: option.heal });
  }
  return {
    kind: 'Spell',
    name: option.name || option.label,
    subtitle:
      option.level === 0
        ? STRINGS.tooltip.cantrip(school)
        : STRINGS.tooltip.levelSchool(
            chip.tag ?? String(option.level),
            school.toLowerCase()
          ),
    description: option.description,
    fields: list,
    slotsLeft: option.level === 0 ? null : slotsLeftOf(actor, option.level),
    status: STRINGS.tooltip.preview
  };
}

function attackTooltip(
  chip: Chip,
  actor: CreatureView | undefined
): TooltipModel | null {
  if (chip.intent?.kind !== 'attack') {
    return null;
  }
  const attackId = chip.intent.option.attack;
  const profile = actor?.details?.attacks.find(
    (attack) => attack.id === attackId
  );
  if (!profile) {
    return null;
  }
  const fields = STRINGS.tooltip.fields;
  const list: TooltipModel['fields'] = [
    {
      label: fields.cost,
      value: capitalize(chip.intent.option.cost.replace(/_/g, ' '))
    },
    { label: fields.toHit, value: signed(profile.to_hit) },
    { label: fields.damage, value: `${profile.damage} ${profile.damage_type}` }
  ];
  list.push(
    profile.kind === 'melee'
      ? { label: fields.reach, value: STRINGS.tooltip.feet(profile.reach_ft) }
      : {
          label: fields.range,
          value: STRINGS.tooltip.feet(profile.normal_range_ft ?? 0)
        }
  );
  return {
    kind: 'Attack',
    name: profile.name,
    subtitle: STRINGS.tooltip.weapon(humanize(profile.kind)),
    description: '',
    fields: list,
    slotsLeft: null,
    status: STRINGS.tooltip.preview
  };
}

/** The detail card for a chip, or null for chips that carry no details such as Dash. */
export function buildTooltip(
  chip: Chip,
  actor: CreatureView | undefined
): TooltipModel | null {
  return spellTooltip(chip, actor) ?? attackTooltip(chip, actor);
}

export const TOOLTIP_WIDTH = 260;
const TOOLTIP_TOP_MARGIN = 64;
const TOOLTIP_BOTTOM_MARGIN = 12;

/** The top edge: the card bottom lines up with the anchor, and the card stays inside the window. */
export function tooltipTop(
  anchorBottom: number,
  height: number,
  windowHeight: number
): number {
  const latest = windowHeight - TOOLTIP_BOTTOM_MARGIN - height;
  return Math.max(TOOLTIP_TOP_MARGIN, Math.min(anchorBottom - height, latest));
}
