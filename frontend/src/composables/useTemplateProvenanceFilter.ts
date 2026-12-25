import { computed, ref } from "vue";

/** How a starter relates to the literature: a generic method, or a re-run of a published study. */
export type TemplateProvenance = "generic" | "reproduced" | "partly_reproduced" | "not_reproduced";

export interface TemplatePublicationComparison {
  metric: string;
  paper: string;
  sherpa: string;
}

export interface TemplatePublication {
  status: "reproduced" | "partly_reproduced" | "not_reproduced";
  citation: string;
  doi: string;
  dataset_id: string;
  protocol: string;
  result: string;
  comparisons: TemplatePublicationComparison[];
  reason?: string | null;
  /** What the launched worksheet shows when running it is not the paper comparison. */
  launch_note?: string | null;
}

interface TemplateLike {
  template_data?: unknown;
}

export const publicationLabels: Record<TemplatePublication["status"], string> = {
  reproduced: "Agrees with the reported result",
  partly_reproduced: "Partially reproduced",
  not_reproduced: "Comparison differs",
};

export const TEMPLATE_PROVENANCE_OPTIONS: ReadonlyArray<{
  value: TemplateProvenance;
  label: string;
  description: string;
}> = [
  { value: "generic", label: "Generic", description: "Method starters for your own data" },
  {
    value: "reproduced",
    label: publicationLabels.reproduced,
    description: "The compared values match the paper at its printed precision",
  },
  {
    value: "partly_reproduced",
    label: publicationLabels.partly_reproduced,
    description: "Some values differ from the paper or remain untested. Each card says why",
  },
  {
    value: "not_reproduced",
    label: publicationLabels.not_reproduced,
    description: "See how the bundled analysis differs in data, method, or result",
  },
];

function isComparison(value: unknown): value is TemplatePublicationComparison {
  if (!value || typeof value !== "object") return false;
  const row = value as Record<string, unknown>;
  return typeof row.metric === "string" && typeof row.paper === "string" && typeof row.sherpa === "string";
}

/** The validated publication block of a template, or null for a generic starter. */
export function templatePublication(template: TemplateLike): TemplatePublication | null {
  const data = template.template_data;
  if (!data || typeof data !== "object") return null;
  const raw = (data as Record<string, unknown>).publication;
  if (!raw || typeof raw !== "object") return null;
  const block = raw as Record<string, unknown>;
  if (block.status !== "reproduced" && block.status !== "partly_reproduced" && block.status !== "not_reproduced") return null;
  const text = (key: string) => (typeof block[key] === "string" ? (block[key] as string) : "");
  const comparisons = Array.isArray(block.comparisons) ? block.comparisons.filter(isComparison) : [];
  return {
    status: block.status,
    citation: text("citation"),
    doi: text("doi"),
    dataset_id: text("dataset_id"),
    protocol: text("protocol"),
    result: text("result"),
    comparisons,
    reason: typeof block.reason === "string" ? block.reason : null,
    launch_note: typeof block.launch_note === "string" ? block.launch_note : null,
  };
}

export function templateProvenance(template: TemplateLike): TemplateProvenance {
  return templatePublication(template)?.status ?? "generic";
}

export function doiUrl(doi: string): string {
  return `https://doi.org/${doi}`;
}

/** One toggle state shared by a picker: Generic by default, so existing users see no change. */
export function useTemplateProvenanceFilter() {
  const provenance = ref<TemplateProvenance>("generic");
  const matches = (template: TemplateLike) => templateProvenance(template) === provenance.value;
  const counts = (templates: ReadonlyArray<TemplateLike>) =>
    templates.reduce<Record<TemplateProvenance, number>>(
      (totals, template) => {
        totals[templateProvenance(template)] += 1;
        return totals;
      },
      { generic: 0, reproduced: 0, partly_reproduced: 0, not_reproduced: 0 },
    );
  const isPublicationView = computed(() => provenance.value !== "generic");
  return { provenance, matches, counts, isPublicationView, options: TEMPLATE_PROVENANCE_OPTIONS };
}

/** Upper bound accepted by GET /workflow-templates; the shipped catalog stays below it. */
export const TEMPLATE_CATALOG_LIMIT = 200;

interface LaunchableTemplate {
  example_unavailable_reason?: string | null;
  runtime_readiness?: { ready?: boolean } | null;
}

/** Why a publication starter cannot be launched on this site, or null when it can. */
export function publicationLaunchBlocker(template: LaunchableTemplate): string | null {
  if (template.example_unavailable_reason) return template.example_unavailable_reason;
  if (template.runtime_readiness?.ready === false) {
    return "This analysis is unavailable in the current server runtime.";
  }
  return null;
}

interface TemplateCatalogPage<T> {
  templates: T[];
  total?: number;
}

/** Read the whole template catalog page by page until the API's total is reached. */
export async function fetchTemplateCatalog<T>(
  getPage: (params: { limit: number; offset: number }) => Promise<{ data: TemplateCatalogPage<T> }>,
): Promise<{ templates: T[]; total: number }> {
  const templates: T[] = [];
  let total = Number.POSITIVE_INFINITY;
  while (templates.length < total) {
    const { data } = await getPage({ limit: TEMPLATE_CATALOG_LIMIT, offset: templates.length });
    templates.push(...data.templates);
    total = typeof data.total === "number" ? data.total : templates.length;
    if (data.templates.length === 0) break;
  }
  return { templates, total: templates.length };
}
