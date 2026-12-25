<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import Button from "primevue/button";
import ProgressSpinner from "primevue/progressspinner";
import Message from "primevue/message";
import { useWorkflowStore, type WorkflowTemplate } from "@/stores/workflow";
import TemplateProvenanceToggle from "@/components/TemplateProvenanceToggle.vue";
import TemplatePublicationSummary from "@/components/TemplatePublicationSummary.vue";
import {
  publicationLaunchBlocker,
  templatePublication,
  useTemplateProvenanceFilter,
} from "@/composables/useTemplateProvenanceFilter";
import { useAppConfig } from "@/composables/useAppConfig";
import type {
  CompatibilityStatus,
  DataModality,
  DatasetCompatibilityDecision,
} from "@/stores/workflow-types";

const props = defineProps<{
  starting?: boolean;
  selectedTemplateId?: number | null;
  selectedDatasetId?: string | null;
  requireDatasetSelection?: boolean;
  showHeader?: boolean;
}>();

const emit = defineEmits<{
  select: [template: WorkflowTemplate];
  publicationView: [active: boolean];
}>();

const workflowStore = useWorkflowStore();
const selectedModality = ref<"all" | DataModality>("all");
const { provenance, matches: matchesProvenance, counts: provenanceCounts } = useTemplateProvenanceFilter();
watch(provenance, value => emit("publicationView", value !== "generic"));
const eligibleTemplates = computed(() => workflowStore.availableTemplates.filter(template =>
  !(props.selectedDatasetId && template.template_data?.study_source_required === true) &&
  (selectedModality.value === "all" || templateModalities(template).includes(selectedModality.value)),
));
const provenanceTotals = computed(() => provenanceCounts(eligibleTemplates.value));
// A publication starter brings its own bundled dataset, so it never waits for a dataset choice.
const isPublicationTemplate = (template: WorkflowTemplate) => templatePublication(template) !== null;

const templateStatus = (template: WorkflowTemplate) => template.status;
const { isFeatureEnabled } = useAppConfig();
// Shown only where this site runs governed templates as a guided journey.
const isGuided = (template: WorkflowTemplate) =>
  Boolean(template.template_data?.governed_procedure) && isFeatureEnabled("guidedProcedures");
const GUIDED_TOOLTIP =
  "Run development on the selected data, then choose final held-out evaluation from the saved model.";

const isTemplateDisabled = (template: WorkflowTemplate): boolean =>
  templateStatus(template) !== "ready" ||
  // A publication starter needs its bundled example and runtime on this site.
  (isPublicationTemplate(template) && publicationLaunchBlocker(template) !== null) ||
  (!isPublicationTemplate(template) &&
    ((props.requireDatasetSelection === true && !props.selectedDatasetId) ||
      (!!props.selectedDatasetId && decisionFor(template)?.status !== "compatible")));

const templateStatusLabel = (template: WorkflowTemplate) =>
  ({
    ready: "ready",
    pending_data: "pending data",
    pending_qualification: "pending qualification",
    wip: "work in progress",
  })[template.status];

const modalityMeta: Record<DataModality, { label: string; icon: string; tooltip: string }> = {
  spectra: {
    label: "Spectra",
    icon: "pi-chart-line",
    tooltip: "Spectra: ordered wavelength, wavenumber, Raman-shift, NMR, or m/z axes",
  },
  features: {
    label: "Features",
    icon: "pi-table",
    tooltip: "Feature table: multivariate columns with no ordered spectral axis",
  },
  hsi: {
    label: "HSI",
    icon: "pi-image",
    tooltip: "Hyperspectral image cube: spectral axis plus spatial map",
  },
};

const modalityFilters: Array<{ label: string; value: "all" | DataModality }> = [
  { label: "All", value: "all" },
  { label: "Spectra", value: "spectra" },
  { label: "Features", value: "features" },
  { label: "HSI", value: "hsi" },
];

const templateModalities = (template: WorkflowTemplate): DataModality[] => {
  const modalities = template.data_modalities || template.template_data.data_modalities;
  if (Array.isArray(modalities) && modalities.length) {
    return modalities;
  }
  return ["spectra"];
};

type CompatibilityDisplayGroup =
  | CompatibilityStatus
  | "needs_target"
  | "needs_source"
  | "unavailable";

const compatibilityGroupMeta: Record<CompatibilityDisplayGroup, { label: string; order: number }> =
  {
    compatible: { label: "Available", order: 0 },
    needs_target: { label: "Needs target or class labels", order: 1 },
    needs_source: { label: "Needs another data source", order: 2 },
    needs_input: { label: "Needs input", order: 3 },
    incompatible: { label: "Not compatible", order: 4 },
    pending: { label: "Pending qualification", order: 5 },
    unavailable: { label: "Temporarily unavailable", order: 6 },
  };

const compatibilityDisplayGroup = (
  decision: DatasetCompatibilityDecision | null,
): CompatibilityDisplayGroup | null => {
  if (!decision) return null;
  return decision.display_group;
};

const decisionFor = (template: WorkflowTemplate): DatasetCompatibilityDecision | null => {
  if (!props.selectedDatasetId) return null;
  return workflowStore.compatibilityDecision(props.selectedDatasetId, template.slug);
};

const decisionMessage = (template: WorkflowTemplate): string | null => {
  const decision = decisionFor(template);
  if (!decision || decision.status === "compatible") return null;
  return decision.reasons[0]?.message || "This dataset does not meet the analysis requirements.";
};

const groupedTemplates = computed(() => {
  const groups = new Map<string, WorkflowTemplate[]>();
  const visibleTemplates = eligibleTemplates.value.filter(matchesProvenance);

  for (const template of visibleTemplates) {
    const decision = decisionFor(template);
    const category = compatibilityDisplayGroup(decision) || template.category || "other";
    if (!groups.has(category)) {
      groups.set(category, []);
    }
    groups.get(category)!.push(template);
  }

  return Array.from(groups.entries())
    .sort(([left], [right]) => {
      if (props.selectedDatasetId) {
        return (
          (compatibilityGroupMeta[left as CompatibilityDisplayGroup]?.order ?? 99) -
          (compatibilityGroupMeta[right as CompatibilityDisplayGroup]?.order ?? 99)
        );
      }
      return left.localeCompare(right);
    })
    .map(([category, templates]) => ({
      category,
      label: props.selectedDatasetId
        ? compatibilityGroupMeta[category as CompatibilityDisplayGroup]?.label || category
        : category.replace(/_/g, " ").replace(/\b\w/g, (char) => char.toUpperCase()),
      templates: [...templates].sort((left, right) => left.name.localeCompare(right.name)),
    }));
});

onMounted(async () => {
  // Always re-fetch to pick up backend template updates (e.g. new data_roles).
  // An in-flight template load is reused, but the compatibility matrix is
  // still required: without it every starter reads as unavailable.
  try {
    await Promise.all([
      workflowStore.templatesLoading ? undefined : workflowStore.fetchTemplates(undefined, true),
      workflowStore.fetchCompatibilityMatrix(),
    ]);
  } catch {
    // Store owns the error state shown below.
  }
});
</script>

<template>
  <div class="template-gallery">
    <div v-if="props.showHeader !== false" class="gallery-header">
      <h3>Analysis Starters</h3>
      <p>
        Choose a validated analysis starter instead of rebuilding common chemometric workflows by
        hand.
      </p>
      <div class="modality-filters" aria-label="Filter templates by data shape">
        <Button
          v-for="filter in modalityFilters"
          :key="filter.value"
          :label="filter.label"
          :class="{ active: selectedModality === filter.value }"
          class="p-button-sm p-button-text modality-filter"
          @click="selectedModality = filter.value"
        />
      </div>
    </div>

    <div class="provenance-row">
      <TemplateProvenanceToggle v-model="provenance" :counts="provenanceTotals" />
      <small v-if="provenance !== 'generic'" class="provenance-note">
        Each publication starter runs on the study's own bundled dataset; no dataset choice is needed.
      </small>
    </div>

    <small v-if="props.selectedDatasetId && provenance === 'generic'" class="compatibility-scope-note">
      Catalog matches use the declared reference values, not an imported file. After import, readiness is recalculated
      from the imported data and selected response. Scientific sufficiency is checked when the workflow runs.
    </small>

    <div v-if="workflowStore.templatesLoading" class="gallery-state">
      <ProgressSpinner style="width: 36px; height: 36px" />
      <span>Loading analysis starters...</span>
    </div>

    <Message v-else-if="workflowStore.templatesError" severity="error" :closable="false">
      {{ workflowStore.templatesError }}
    </Message>

    <div v-else-if="!groupedTemplates.length" class="gallery-state empty">
      <i class="pi pi-th-large"></i>
      <span>No analysis starters are available.</span>
    </div>

    <div v-else class="template-groups">
      <section v-for="group in groupedTemplates" :key="group.category" class="template-group">
        <div class="group-header">
          <h4>{{ group.label }}</h4>
          <span>{{ group.templates.length }}</span>
        </div>

        <div class="template-cards">
          <article
            v-for="template in group.templates"
            :key="template.id"
            class="template-card"
            :class="{ selected: props.selectedTemplateId === template.id }"
          >
            <div class="template-card-body">
              <div class="template-card-heading">
                <div class="template-title-row">
                  <h5>{{ template.name }}</h5>
                  <span class="modality-icons" aria-label="Accepted data modalities">
                    <i
                      v-for="modality in templateModalities(template)"
                      :key="modality"
                      class="pi"
                      :class="modalityMeta[modality].icon"
                      :title="modalityMeta[modality].tooltip"
                    />
                  </span>
                </div>
                <span class="template-labels">
                  <span v-if="isGuided(template)" class="template-guided" :title="GUIDED_TOOLTIP">Guided</span>
                  <span class="template-status" :class="templateStatus(template)">
                    {{ templateStatusLabel(template) }}
                  </span>
                </span>
              </div>
              <p>{{ template.description }}</p>
              <TemplatePublicationSummary
                v-if="templatePublication(template)"
                :publication="templatePublication(template)!"
              />
              <p v-if="template.status !== 'ready'" class="template-status-detail">
                {{ template.status_detail }}
              </p>
              <p
                v-else-if="isPublicationTemplate(template) && publicationLaunchBlocker(template)"
                class="template-status-detail"
                data-testid="publication-launch-blocker"
              >
                {{ publicationLaunchBlocker(template) }}
              </p>
              <p v-else-if="!isPublicationTemplate(template) && decisionMessage(template)" class="template-status-detail">
                {{ decisionMessage(template) }}
              </p>
            </div>
            <Button
              label="Start"
              icon="pi pi-arrow-right"
              icon-pos="right"
              class="p-button-outlined"
              :disabled="starting || isTemplateDisabled(template)"
              @click="emit('select', template)"
            />
          </article>
        </div>
      </section>
    </div>
  </div>
</template>

<style scoped>
.template-gallery {
  display: flex;
  flex-direction: column;
  gap: 1.25rem;
}

.gallery-header h3 {
  margin: 0 0 0.35rem;
  font-size: 1.2rem;
}

.gallery-header p {
  margin: 0;
  color: var(--text-color-secondary);
  line-height: 1.5;
}

.provenance-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.5rem 0.75rem;
  margin-bottom: 0.75rem;
}

.provenance-note {
  color: var(--text-color-secondary);
}

.modality-filters {
  display: flex;
  flex-wrap: wrap;
  gap: 0.35rem;
  margin-top: 0.85rem;
}

.modality-filter {
  color: var(--text-color-secondary);
}

.modality-filter.active {
  background: color-mix(in srgb, var(--primary-color) 9%, transparent);
  color: var(--primary-color);
}

.gallery-state {
  display: flex;
  align-items: center;
  gap: 0.75rem;
  min-height: 120px;
  justify-content: center;
  color: var(--text-color-secondary);
}

.gallery-state.empty {
  flex-direction: column;
}

.template-status-detail {
  color: var(--ss-warning);
  font-size: 0.82rem;
}

.template-groups {
  display: flex;
  flex-direction: column;
  gap: 1.25rem;
}

.template-group {
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
}

.group-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.group-header h4 {
  margin: 0;
  font-size: 1rem;
}

.group-header span {
  color: var(--text-color-secondary);
  font-size: 0.9rem;
}

.template-cards {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
  gap: 0.9rem;
}

.template-card {
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 1rem;
  padding: 1rem;
  border: 1px solid var(--surface-border);
  border-radius: 12px;
  background: var(--surface-card);
  transition:
    border-color 120ms ease,
    box-shadow 120ms ease,
    background-color 120ms ease,
    transform 120ms ease;
}

.template-card:hover {
  border-color: color-mix(in srgb, var(--primary-color) 28%, var(--surface-border));
  transform: translateY(-1px);
}

.template-card.selected {
  border-color: color-mix(in srgb, var(--primary-color) 65%, var(--surface-border));
  box-shadow:
    0 0 0 3px color-mix(in srgb, var(--primary-color) 20%, transparent),
    0 10px 24px color-mix(in srgb, var(--ss-shadow-color) 8%, transparent);
  background: color-mix(in srgb, var(--primary-color) 5%, var(--surface-card));
}

.template-card-body h5 {
  margin: 0;
  font-size: 1rem;
}

.template-title-row {
  overflow-wrap: anywhere;
  align-items: center;
  display: flex;
  gap: 0.5rem;
  min-width: 0;
}

.modality-icons {
  align-items: center;
  color: var(--text-color-secondary);
  display: inline-flex;
  gap: 0.35rem;
  white-space: nowrap;
}

.modality-icons i {
  font-size: 0.88rem;
}

.template-card-heading {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 0.75rem;
  margin-bottom: 0.45rem;
}

.template-labels {
  display: inline-flex;
  gap: 0.375rem;
  align-items: center;
  flex-shrink: 0;
}

.template-guided {
  border: 1px solid var(--ss-action, var(--primary-color));
  border-radius: 999px;
  color: var(--ss-action, var(--primary-color));
  font-size: 0.72rem;
  font-weight: 600;
  padding: 0.1rem 0.5rem;
}

.template-status {
  display: inline-flex;
  align-items: center;
  padding: 0.12rem 0.48rem;
  border-radius: 999px;
  font-size: 0.72rem;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.04em;
}

.template-status.ready {
  background: color-mix(in srgb, var(--ss-success) 15%, var(--ss-surface));
  color: var(--ss-success-strong);
}

.template-status.wip {
  background: color-mix(in srgb, var(--ss-warning) 18%, var(--ss-surface));
  color: var(--ss-warning-strong);
}

.template-card-body p {
  margin: 0;
  color: var(--text-color-secondary);
  line-height: 1.5;
}
</style>
