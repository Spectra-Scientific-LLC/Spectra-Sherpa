export function runIdentityLabel(run: { id: number; name?: string | null; display_name?: string | null }): string {
  return `${run.display_name || run.name || "Saved run"} · Run #${run.id}`;
}
