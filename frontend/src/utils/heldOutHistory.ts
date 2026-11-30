/** Plain-language label for recorded held-out reuse on a saved run. */
export function heldOutHistoryWarning(history: unknown): string | null {
  if (!history || typeof history !== "object") return null;
  const value = history as Record<string, unknown>;
  const count = (key: string) => (typeof value[key] === "number" ? (value[key] as number) : 0);
  if (value.status === "recycled") {
    const n = count("held_out_previously_developed");
    return `${n} held-out specimen${n === 1 ? " was" : "s were"} used to develop an earlier run in this project. Held-out metrics are optimistic; use an independent set for a final assessment.`;
  }
  if (value.status === "previously_assessed") {
    const runs = count("prior_assessments");
    return `This held-out set was already assessed in ${runs} earlier run${runs === 1 ? "" : "s"}. Treat these results as development evidence unless the model was fixed before the first assessment.`;
  }
  if (value.status === "not_recorded" && value.reason === "specimen_identity_unavailable") {
    return "Held-out reuse could not be checked because the data has no specimen identifiers.";
  }
  return null;
}
