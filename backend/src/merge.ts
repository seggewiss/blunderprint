// How a pushed row is merged into the row the backend has (docs/sync.md): per column, the value with the highest
// (stamp, device) wins. That is a join, so every device ends with the same row whatever order changes arrive in.
// The cases in test/merge-cases.json pin this down for the Worker and for the Python stand-in alike.

export type Rank = [number, string];

export interface Stored {
  d: Record<string, unknown>;
  s: Record<string, Rank>;
}

export interface Change {
  d: Record<string, unknown>;
  s?: Record<string, number>;
}

export function newer(a: Rank, b: Rank): boolean {
  return a[0] !== b[0] ? a[0] > b[0] : a[1] > b[1];
}

export function merge(before: Stored | null, change: Change, device: string): { after: Stored; changed: boolean } {
  const d: Record<string, unknown> = { ...(before?.d ?? {}) };
  const s: Record<string, Rank> = { ...(before?.s ?? {}) };
  let changed = before === null;
  for (const [col, value] of Object.entries(change.d)) {
    const rank: Rank = [Number(change.s?.[col] ?? 0), device];
    const old = s[col];
    if (old === undefined || newer(rank, old)) {
      d[col] = value;
      s[col] = rank;
      changed = true;
    }
  }
  return { after: { d, s }, changed };
}

/** The newest stamp in a change, for the backend's hybrid clock. */
export function newest(change: Change): number {
  return Math.max(0, ...Object.values(change.s ?? {}).map(Number));
}
