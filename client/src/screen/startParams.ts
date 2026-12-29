export interface StartParams {
  encounter: string | undefined;
  seed: number | undefined;
}

/**
 * The encounter and seed named in the page URL (`?encounter=briar_hollow&seed=3`).
 * For demos and tests only: a real encounter comes from the DM layer.
 */
export function startParamsFrom(search: string): StartParams {
  const query = new URLSearchParams(search);
  const encounter = query.get('encounter') || undefined;
  const seedText = query.get('seed') ?? '';
  const seed = /^\d+$/.test(seedText) ? Number(seedText) : undefined;
  return {
    encounter,
    seed: seed !== undefined && Number.isSafeInteger(seed) ? seed : undefined
  };
}
