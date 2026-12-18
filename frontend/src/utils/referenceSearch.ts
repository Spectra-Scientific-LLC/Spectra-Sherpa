import type { ReferenceDatasetOption } from "@/stores/workflow-types";

function words(text: string): string[] {
  return text.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [];
}

export function referenceTerms(dataset: ReferenceDatasetOption, extra: string[] = []): string[] {
  return words([
    dataset.label, dataset.name, dataset.provider, dataset.source, dataset.provider_filename,
    dataset.description, dataset.technical_summary, dataset.technique,
    // Provider URLs can contain unrelated substrings, e.g. "melanges" matches "Lange".
    dataset.attribution?.replace(/https?:\/\/\S+/gi, " "),
    ...(dataset.target_fields ?? dataset.analysis_profile?.target_fields ?? []),
    ...(dataset.study_citations ?? []), ...extra,
  ].filter(Boolean).join(" "));
}

export function matchesReference(terms: string[], query: string): boolean {
  return words(query).every(word => terms.some(term => term.includes(word)));
}
