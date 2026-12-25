<template>
  <Dialog
    v-model:visible="visible"
    modal
    :draggable="false"
    :style="{ width: '720px' }"
    header="Analysis Starters"
    class="template-picker-dialog"
  >
    <div v-if="loading" class="tp-status">
      <i class="pi pi-spin pi-spinner"></i> Loading analysis starters...
    </div>
    <div v-else-if="loadError" class="tp-status tp-status-error">
      <i class="pi pi-exclamation-triangle"></i>
      {{ loadError }}
    </div>
    <div v-else-if="templates.length === 0" class="tp-status">
      No analysis starters are available. Reinstall <code>spectra-sherpa</code> to refresh the
      catalog.
    </div>
    <template v-else>
      <div v-if="!hasCurrentData && projectAvailable" class="tp-status tp-status-warning">
        To use your project's data, select or import it in My Dataset.
        <Button
          label="Choose project data"
          class="p-button-sm p-button-text"
          @click="openDatasetReadiness()"
        />
      </div>
      <p v-if="currentPortfolioName" class="tp-portfolio" data-testid="starter-data-portfolio">
        <i class="pi pi-database" aria-hidden="true" />
        Data Portfolio: {{ currentPortfolioName }}
      </p>
      <p v-if="projectDatasetChoiceError" class="tp-status tp-status-warning" role="alert">
        {{ projectDatasetChoiceError }}
      </p>
      <div class="tp-provenance">
        <TemplateProvenanceToggle v-model="provenance" :counts="provenanceTotals" />
      </div>
      <p v-if="provenance !== 'generic' && groupedTemplates.length" class="tp-provenance-note">
        Each publication starter runs on the study's own bundled dataset with "Use Bundled Example".
      </p>
      <div v-if="!groupedTemplates.length" class="tp-status">No analysis starters in this view.</div>
      <div v-for="(group, idx) in groupedTemplates" :key="group.category" class="tp-group">
        <h4 class="tp-group-title">
          {{ group.category }}
          <span class="tp-group-count">({{ group.items.length }})</span>
        </h4>
        <ul class="tp-list">
          <li v-for="tpl in group.items" :key="tpl.id" class="tp-row" :class="{ 'tp-row-unavailable': compactUnavailable(tpl) }">
            <template v-if="compactUnavailable(tpl)">
              <div class="tp-unavailable-summary">
                <span class="tp-unavailable-name">{{ tpl.name }}</span>
                <span class="tp-unavailable-status">Not Available for Current Dataset</span>
                <span class="tp-unavailable-reason">{{ unavailableReason(tpl) }}</span>
              </div>
              <Button v-if="requiresTargetSetup(tpl)" label="Set target in My Dataset"
                class="p-button-sm p-button-text" @click="openDatasetReadiness(tpl)" />
            </template>
            <template v-else>
            <div class="tp-row-main">
              <div class="tp-row-title">
                {{ tpl.name }}
                <span v-if="tpl.slug === preferredTemplateSlug" class="tp-needs-data">Suggested</span>
                <span
                  v-if="appConfig?.features?.guidedProcedures && tpl.template_data.governed_procedure"
                  class="tp-needs-data" title="Run development first. Final evaluation is available from the saved model.">
                  Separate held-out evaluation
                </span>
                <span
                  v-if="!templateRuntimeReady(tpl)"
                  class="tp-needs-data"
                  title="This analysis starter is unavailable in the current server runtime."
                >
                  unavailable
                </span>
                <span
                  v-else-if="!canUseTemplate(tpl)"
                  class="tp-needs-data"
                  title="This analysis starter needs you to bind it to your own data after creation."
                >
                  needs data
                </span>
              </div>
              <p v-if="tpl.description" class="tp-row-description">{{ tpl.description }}</p>
              <TemplatePublicationSummary v-if="templatePublication(tpl)" :publication="templatePublication(tpl)!" />
              <p
                v-if="isPublicationStarter(tpl) && publicationLaunchBlocker(tpl)"
                class="tp-row-requirement"
                data-testid="publication-launch-blocker"
              >
                {{ publicationLaunchBlocker(tpl) }}
              </p>
              <p v-else-if="!hasCurrentData && tpl.example_unavailable_reason" class="tp-row-requirement">
                {{ tpl.example_unavailable_reason }}
              </p>
              <p v-else-if="!hasCurrentData && exampleDataSummary(tpl)" class="tp-row-requirement">
                <i class="pi pi-database" aria-hidden="true" />
                {{ exampleDataSummary(tpl) }}
              </p>
              <p v-if="!usesFixedExample(tpl) && currentSelectionDecisionMessage(tpl)" class="tp-row-requirement">
                <i class="pi pi-info-circle" aria-hidden="true" />
                Current selection: {{ currentSelectionDecisionMessage(tpl) }}
              </p>
              <p v-for="warning in validationWarnings(tpl)" :key="warning" class="tp-row-requirement" role="status">{{ warning }}</p>
              <p v-if="multiSourceBindingSummary(tpl)" class="tp-row-requirement">
                <i class="pi pi-link" aria-hidden="true" />
                {{ multiSourceBindingSummary(tpl) }}
              </p>
              <p v-if="managedCandidateSelectionWarning(tpl)" class="tp-row-requirement">
                <i class="pi pi-exclamation-triangle" aria-hidden="true" />
                {{ managedCandidateSelectionWarning(tpl) }}
              </p>
              <div v-if="crossBlockCandidate(tpl)" class="tp-row-requirement">
                <label>
                  <input v-model="crossBlockRequested" type="checkbox" />
                  Test known specimens across acquisition blocks
                </label>
                <label v-if="crossBlockRequested" class="tp-block-label">
                  Held-out block
                  <input v-model.trim="heldOutBlock" type="text" placeholder="Exact block value" />
                </label>
              </div>
            </div>
            <div class="tp-row-actions">
              <Button
                v-if="(hasCurrentData || projectDatasetChoiceError) && !usesFixedExample(tpl)"
                :label="currentDataButtonLabel(tpl)"
                :icon="currentDataButtonIcon(tpl)"
                icon-pos="right"
                class="p-button-sm"
                :disabled="instantiating !== null || !projectAvailable || !!projectDatasetChoiceError || !canUseCurrentData(tpl) || (crossBlockCandidate(tpl) && crossBlockRequested && !heldOutBlock)"
                :title="currentDataButtonTitle(tpl)"
                @click="onUse(tpl, 'current')"
              />
              <Button
                v-if="(!hasCurrentData || usesFixedExample(tpl)) && supportsExample(tpl) && !(isPublicationStarter(tpl) && publicationLaunchBlocker(tpl))"
                label="Use Bundled Example"
                :icon="instantiating === tpl.id ? 'pi pi-spin pi-spinner' : 'pi pi-box'"
                icon-pos="right"
                class="p-button-sm p-button-outlined"
                :disabled="instantiating !== null || !projectAvailable || !templateRuntimeReady(tpl)"
                :title="exampleButtonTitle(tpl)"
                @click="onUse(tpl, 'example')"
              />
              <Button
                v-if="isPublicationStarter(tpl) && publicationLaunchBlocker(tpl)"
                label="Unavailable"
                icon="pi pi-lock"
                class="p-button-sm"
                disabled
                :title="publicationLaunchBlocker(tpl) || undefined"
              />
              <Button
                v-if="!isPublicationStarter(tpl) && !hasCurrentData && !projectDatasetChoiceError && !supportsExample(tpl)"
                :label="templateRuntimeReady(tpl) ? 'Needs data' : 'Unavailable'"
                icon="pi pi-lock"
                class="p-button-sm"
                disabled
                :title="templateRuntimeMessage(tpl) || 'Select data in My Dataset before using this starter.'"
              />
              <Button
                v-if="requiresTargetSetup(tpl)"
                label="Set target in My Dataset"
                icon="pi pi-arrow-right"
                class="p-button-sm p-button-text tp-readiness-action"
                @click="openDatasetReadiness(tpl)"
              />
            </div>
            </template>
          </li>
        </ul>
        <hr v-if="idx < groupedTemplates.length - 1" class="tp-group-sep" />
      </div>
      <div v-if="!projectAvailable" class="tp-status tp-status-warning">
        <i class="pi pi-info-circle"></i>
        Create or open a project first — analysis starters create workflow sheets inside the active
        project.
      </div>
    </template>

    <template #footer>
      <Button label="Close" icon="pi pi-times" @click="visible = false" autofocus />
    </template>
  </Dialog>
</template>

<script setup lang="ts">
import TemplateProvenanceToggle from "@/components/TemplateProvenanceToggle.vue";
import TemplatePublicationSummary from "@/components/TemplatePublicationSummary.vue";
import {
  fetchTemplateCatalog,
  publicationLaunchBlocker,
  templatePublication,
  useTemplateProvenanceFilter,
} from "@/composables/useTemplateProvenanceFilter";
import { computed, ref, watch } from "vue";
import { useRouter } from "vue-router";
import Dialog from "primevue/dialog";
import Button from "primevue/button";
import { useToast } from "primevue/usetoast";
import { api } from "@/api";
import { useWorkbookStore } from "@/stores/workbook";
import { useWorkflowStore } from "@/stores/workflow";
import { useAuthStore } from "@/stores/auth";
import { useScopedRequest } from "@/composables/useScopedRequest";
import { useAppConfig } from "@/composables/useAppConfig";
import { usePrimaryNavigation } from "@/composables/usePrimaryNavigation";
import type { TargetAuthority, TemplateDataBinding, WorkflowNode } from "@/stores/workflow-types";
import type {
  DatasetAnalysisReadiness,
  DatasetAnalysisReadinessDecision,
  ExperimentStage,
} from "@/types";
import { getErrorMessage } from "@/utils/errors";
import {
  bindingForTemplateSource,
  bindingFromSelectionReceipt,
  type DataSelectionReceipt,
} from "@/utils/workflowDataSelection";

interface TemplateNode {
  node_id?: string;
  node_type?: string;
  label?: string;
  parameters?: Record<string, unknown>;
  example_binding?: {
    source?: string;
    dataset_name?: string;
    selected_target?: string;
    target_type?: string;
  };
}

interface TemplateRole {
  role_type?: string;
  node_binding?: string;
  required?: boolean;
  binding_mode?: string;
  target_type?: string | null;
}

interface TemplateOut {
  id: number;
  slug: string;
  name: string;
  description: string;
  example_unavailable_reason?: string | null;
  category: string;
  status: "ready" | "pending_data" | "pending_qualification" | "wip";
  status_detail: string | null;
  runtime_readiness?: {
    ready: boolean;
    blockers: string[];
    remediation: string[];
    unavailable_nodes: Array<{ node_id: string; node_type: string; blockers: string[] }>;
  };
  is_active: boolean;
  template_data: {
    nodes?: TemplateNode[];
    data_roles?: Record<string, TemplateRole>;
    [key: string]: unknown;
  };
}

interface ActiveProjectDataset {
  id: number;
  dataset_view_id: number | null;
  name: string;
  digest: string;
  definition: {
    experiment_id: number;
    stage: ExperimentStage;
    selected_file_ids: number[] | null;
    asset_id: string | null;
    target_authority: TargetAuthority | null;
    group_column: string | null;
  };
}

const visible = defineModel<boolean>("visible", { default: false });
const props = defineProps<{
  dataSelection?: DataSelectionReceipt | null;
  preferredTemplateSlug?: string | null;
}>();
const emit = defineEmits<{ "sheet-opened": [] }>();

const workbookStore = useWorkbookStore();
const workflowStore = useWorkflowStore();
const authStore = useAuthStore();
const toast = useToast();
const router = useRouter();

const templates = ref<TemplateOut[]>([]);
const loading = ref(false);
const loadError = ref<string | null>(null);
const instantiating = ref<number | null>(null);
const selectedExperimentId = ref<number | null>(null);
const effectiveDataSelection = ref<DataSelectionReceipt | null>(props.dataSelection ?? null);
const activeBindingReadiness = ref<DatasetAnalysisReadiness | null>(null);
const activeProjectDataset = ref<ActiveProjectDataset | null>(null);
const projectDatasetChoiceError = ref<string | null>(null);
const crossBlockRequested = ref(false);
const heldOutBlock = ref("");

const projectAvailable = computed(() => workbookStore.projectId !== null);
const { provenance, matches: matchesProvenance, counts: provenanceCounts } = useTemplateProvenanceFilter();
const eligibleTemplates = computed(() => templates.value.filter(tpl =>
  !hasCurrentData.value || tpl.template_data?.study_source_required !== true,
));
const provenanceTotals = computed(() => provenanceCounts(eligibleTemplates.value));

// "Pretty" category labels — keys match the slugs in the YAML catalog
// (calibration, classification, curve_resolution, etc.).  Anything not
// listed here falls through to a title-cased version of the slug.
const CATEGORY_LABELS: Record<string, string> = {
  calibration: "Calibration",
  classification: "Classification",
  clustering: "Clustering",
  curve_resolution: "Curve Resolution",
  exploratory: "Exploratory Analysis",
  preprocessing: "Preprocessing",
  quality_control: "Quality Control",
  selection_design: "Variable Selection & Design",
  spectroscopy: "Spectroscopy",
};

const labelFor = (category: string): string =>
  CATEGORY_LABELS[category] ?? category.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());

const groupedTemplates = computed(() => {
  const groups = new Map<string, TemplateOut[]>();
  const unavailable: TemplateOut[] = [];
  for (const tpl of eligibleTemplates.value) {
    if (!matchesProvenance(tpl)) continue;
    if (compactUnavailable(tpl)) {
      unavailable.push(tpl);
      continue;
    }
    const arr = groups.get(tpl.category) ?? [];
    arr.push(tpl);
    groups.set(tpl.category, arr);
  }
  const availableGroups = Array.from(groups.entries())
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([category, items]) => ({
      category: labelFor(category),
      items: items.slice().sort((a, b) => a.name.localeCompare(b.name)),
    }));
  if (unavailable.length) {
    availableGroups.push({
      category: "Not Available for Current Dataset",
      items: unavailable.sort((a, b) => a.name.localeCompare(b.name)),
    });
  }
  return availableGroups;
});

// Example selection is template metadata. The persisted DAG receives only an
// exact data.file_load identity after materialization.
// A publication starter re-runs one study on its own bundled dataset, so it is
// offered only as the bundled example, never on whatever data the sheet holds.
const isPublicationStarter = (tpl: TemplateOut): boolean => templatePublication(tpl) !== null;

const usesFixedExample = (tpl: TemplateOut): boolean =>
  isPublicationStarter(tpl) || (tpl.template_data.nodes ?? []).some(n => n.node_type === "selection.anton_publisher_replay");

const supportsExample = (tpl: TemplateOut): boolean => {
  if (tpl.example_unavailable_reason) return false;
  const nodes = tpl.template_data?.nodes ?? [];
  return nodes.some((n) => {
    if (n.node_type !== "data.file_load" && n.node_type !== "selection.anton_publisher_replay") return false;
    return (
      typeof n.example_binding?.source === "string" &&
      typeof n.example_binding.dataset_name === "string"
    );
  });
};

const exampleDataSummary = (tpl: TemplateOut): string | null => {
  const examples = (tpl.template_data?.nodes ?? [])
    .filter((node) => node.node_type === "data.file_load" && node.example_binding?.dataset_name)
    .map(
      (node) =>
        `${node.example_binding?.dataset_name} (${node.example_binding?.source || "bundled"})`,
    );
  const unique = [...new Set(examples)];
  return unique.length
    ? `Example source: ${unique.join(", ")}. The new sheet and report will retain this identity.`
    : null;
};

const parseNumberParam = (value: unknown): number | null => {
  if (typeof value === "number" && Number.isFinite(value)) return value;
  if (typeof value === "string" && value.trim()) {
    const parsed = Number.parseInt(value, 10);
    return Number.isFinite(parsed) ? parsed : null;
  }
  return null;
};

const normalizeStage = (value: unknown): ExperimentStage =>
  typeof value === "string" && value.trim() ? (value as ExperimentStage) : "raw";

const targetAuthorityFromParams = (value: unknown): TargetAuthority | null => {
  if (!value || typeof value !== "object" || Array.isArray(value)) return null;
  const candidate = value as Record<string, unknown>;
  if (
    candidate.schema_version !== "spectrasherpa-target-authority/1" ||
    typeof candidate.column !== "string" ||
    !candidate.column ||
    (candidate.target_type !== "continuous" && candidate.target_type !== "categorical") ||
    (candidate.units !== null && typeof candidate.units !== "string") ||
    typeof candidate.source_digest !== "string" ||
    !/^[0-9a-f]{64}$/.test(candidate.source_digest)
  ) {
    return null;
  }
  return candidate as unknown as TargetAuthority;
};

const isPrimaryDataSourceNode = (node: WorkflowNode): boolean =>
  (node.type === "data.file_load" || node.type === "data.collection_load") &&
  !String(node.id).endsWith("__target_source");

const isTargetDataSourceNode = (node: WorkflowNode): boolean =>
  node.type === "data.file_load" && String(node.id).endsWith("__target_source");

const bindingFromNode = (node: WorkflowNode | undefined): TemplateDataBinding | null => {
  if (!node) return null;
  const params = node.params || {};
  const experimentId = parseNumberParam(params.experiment_id);
  if (experimentId === null) return null;
  if (node.type === "data.collection_load") {
    const fileIds = Array.isArray(params.selected_file_ids)
      ? params.selected_file_ids
          .map(parseNumberParam)
          .filter((value): value is number => value !== null)
      : [];
    if (fileIds.length === 0) return null;
    return {
      source: "experiment",
      experimentId,
      displayName:
        typeof params.group_title === "string" && params.group_title ? params.group_title : null,
      fileIds,
      allFiles: false,
      assetId: typeof params.asset_id === "string" && params.asset_id ? params.asset_id : null,
      datasetViewId: parseNumberParam(params.dataset_view_id),
      // Load nodes persist "" for "no saved definition"; API bindings use null.
      datasetViewSha256: typeof params.dataset_view_sha256 === "string" && params.dataset_view_sha256
        ? params.dataset_view_sha256 : null,
      targetAuthority: targetAuthorityFromParams(params.target_authority),
      groupColumn:
        typeof params.group_column === "string" && params.group_column ? params.group_column : null,
      stage: normalizeStage(params.stage),
    };
  }
  const fileId = parseNumberParam(params.file_id);
  if (fileId === null) return null;
  return {
    source: "experiment",
    experimentId,
    fileId,
    targetAuthority: targetAuthorityFromParams(params.target_authority),
    groupColumn:
      typeof params.group_column === "string" && params.group_column ? params.group_column : null,
    stage: normalizeStage(params.stage),
  };
};

const currentPrimaryDataBinding = (): TemplateDataBinding | null => {
  if (projectDatasetChoiceError.value) return null;
  const selected = activeProjectDataset.value;
  if (selected) {
    const definition = selected.definition;
    return {
      source: "experiment",
      experimentId: definition.experiment_id,
      displayName: selected.name,
      datasetViewId: selected.dataset_view_id ?? undefined,
      datasetViewSha256: selected.dataset_view_id != null ? selected.digest : undefined,
      fileIds: definition.selected_file_ids,
      allFiles: definition.selected_file_ids === null,
      assetId: definition.asset_id,
      targetAuthority: definition.target_authority,
      groupColumn: definition.group_column,
      stage: definition.stage,
    };
  }
  return bindingFromNode(workflowStore.nodes.find(isPrimaryDataSourceNode));
};

const selectedReceiptBinding = (): TemplateDataBinding | null => {
  return bindingFromSelectionReceipt(effectiveDataSelection.value, selectedExperimentId.value);
};

// Follow starter admission: selectedReceiptBinding() handles an incoming
// selection; currentPrimaryDataBinding() checks activeProjectDataset first,
// falling back to the sheet source only when no project dataset was selected.
// Do not label the modal from a stale sheet when the project choice is in use.
const currentPortfolioName = computed(() => {
  if (loading.value || projectDatasetChoiceError.value) return null;
  const binding = selectedReceiptBinding() ?? currentPrimaryDataBinding();
  return binding ? binding.displayName || "Current source selection" : null;
});

const currentSelectionDecision = (tpl: TemplateOut): DatasetAnalysisReadinessDecision | null => {
  if (
    effectiveDataSelection.value?.analysis_readiness_experiment_id != null &&
    effectiveDataSelection.value.analysis_readiness_experiment_id !== selectedExperimentId.value
  ) {
    return null;
  }
  return (
    (effectiveDataSelection.value?.analysis_readiness ?? activeBindingReadiness.value)?.decisions.find(
      (decision) => decision.template_slug === tpl.slug,
    ) ?? null
  );
};

const validationWarnings = (tpl: TemplateOut): string[] =>
  (currentSelectionDecision(tpl)?.validation_preview?.splits ?? [])
    .flatMap(split => split.component_cv?.status === "unavailable" && split.component_cv.reason
      ? [split.component_cv.reason] : []);
const currentSelectionDecisionMessage = (tpl: TemplateOut): string | null => {
  const decision = currentSelectionDecision(tpl);
  if (decision?.status === "compatible") return null;
  const receiptBinding = selectedReceiptBinding();
  if (receiptBinding && multiSourceReceiptBindings(tpl, receiptBinding, decision)) return null;
  if (
    effectiveDataSelection.value?.datasets.length &&
    effectiveDataSelection.value.analysis_readiness_experiment_id !== selectedExperimentId.value
  ) {
    return "Compatibility has not been evaluated for this dataset. Inspect it in My Dataset before using a starter.";
  }
  if (!decision) {
    return hasCurrentData.value
      ? "Compatibility could not be established for this selection."
      : null;
  }
  const reasons = decision.reasons.map((reason) => reason.message).filter(Boolean);
  const guidance = new Set<string>();
  for (const reason of decision.reasons) {
    if (targetSetupCodes.includes(reason.code)) {
      const role = Object.values(tpl.template_data.data_roles ?? {}).find(
        (role) => role.role_type === "Y_reference" || role.role_type === "class_labels",
      );
      const type = role?.target_type;
      const target = reason.code === "continuous_target_missing" || type === "continuous" ? "a numeric response"
        : reason.code === "categorical_target_missing" || type === "categorical" ? "a class label"
        : type === "ordinal" ? "an ordered target" : "the response column";
      guidance.add(`In My Dataset → Targets, select ${target} for ${currentPortfolioName.value || "this selection"}, then reopen Analysis Starters.`);
    } else {
      const action = inputGuidance[reason.code];
      if (action) guidance.add(action);
    }
  }
  return [...reasons, ...guidance].join(" ") || "This selection is not structurally ready.";
};

// Presentation follows the compatibility decision. These hints never admit a starter.
const targetSetupCodes = ["continuous_target_missing", "categorical_target_missing", "target_missing"];
const inputGuidance: Record<string, string> = {
  data_role_incompatible: "Choose a Data View with the required kind of measurements, or choose a starter compatible with this view.",
  technique_incompatible: "Select data acquired with the required technique, or choose a starter for the current technique.",
  ordered_samples_required: "Supply a recorded acquisition or evolution coordinate for these measurements.",
  additional_data_source_required: "Provide the additional measurements and bind them as a separate workflow input.",
  separate_target_required: "Bind the reference values as a separate target source aligned to the measurements.",
  wavelength_axis_required: "Bind the wavelength coordinates for the selected spectral channels.",
  validation_set_required: "Supply an independent validation dataset and bind it to the validation input.",
  background_spectrum_required: "Supply the matching background measurement and bind it to the background input.",
  sample_metadata_required: "Provide the sample metadata matched to the selected measurements.",
};

const requiresTargetSetup = (tpl: TemplateOut): boolean =>
  (currentSelectionDecision(tpl)?.reason_codes ?? []).some((code) => targetSetupCodes.includes(code));

const openDatasetReadiness = async (template?: TemplateOut): Promise<void> => {
  const binding = selectedReceiptBinding() ?? currentPrimaryDataBinding();
  // An active sheet source has no data selection; its binding names the experiment.
  const experimentId = binding?.experimentId ?? selectedExperimentId.value;
  if (template && workbookStore.projectId != null && experimentId == null) {
    toast.add({ severity: "warn", summary: "Starter choice not saved", detail: "Choose the starter again after setting the target.", life: 5000 });
  } else if (template && workbookStore.projectId != null) {
    try {
      // Reuse the existing project-scoped Starter handoff. This stores a
      // recommendation only; the returned dataset must be admitted again.
      window.sessionStorage.setItem("sherpa:data-entry-mode", "analysis-starter");
      window.sessionStorage.setItem("sherpa:data-entry-project-id", String(workbookStore.projectId));
      window.sessionStorage.setItem("sherpa:data-entry-dataset-intent", JSON.stringify({
        schema_version: "spectra-analysis-starter-dataset-intent/1",
        project_id: workbookStore.projectId, dataset_id: `experiment:${experimentId}`,
        source: "upload", name: currentPortfolioName.value || "Project data",
        label: currentPortfolioName.value || "Project data", template_slug: template.slug,
        imported_experiment_id: experimentId,
      }));
    } catch {
      toast.add({ severity: "warn", summary: "Starter choice not saved", detail: "Choose the starter again after setting the target.", life: 5000 });
    }
  }
  visible.value = false;
  await router.push({
    path: "/data",
    query: {
      tab: "my-dataset",
      ...(template ? { focus: "target" } : {}),
      ...(template && binding?.datasetViewId != null
        ? { viewId: String(binding.datasetViewId) }
        : template && binding ? {
            targetFiles: binding.fileId != null ? String(binding.fileId) : binding.fileIds?.join(",") ?? "all",
            targetStage: binding.stage ?? "raw",
            ...(binding.assetId ? { targetAsset: binding.assetId } : {}),
          } : {}),
      project_id: String(workbookStore.projectId),
      ...(experimentId == null ? {} : { experiment: String(experimentId) }),
    },
  });
};

const currentTargetDataBinding = (): TemplateDataBinding | null =>
  activeProjectDataset.value || projectDatasetChoiceError.value
    ? null
    : bindingFromNode(workflowStore.nodes.find(isTargetDataSourceNode));

const selectedReceiptDataset = () =>
  effectiveDataSelection.value?.datasets.find(
    (dataset) => dataset.experiment_id === selectedExperimentId.value,
  ) ?? effectiveDataSelection.value?.datasets[0];

const templateSourceNodeIds = (tpl: TemplateOut): string[] => {
  const roles = Object.values(tpl.template_data.data_roles || {});
  const roleNodeIds = Array.from(
    new Set(
      roles
        .filter((role) => role.required !== false && role.node_binding)
        .map((role) => String(role.node_binding)),
    ),
  );
  if (roleNodeIds.length > 0) return roleNodeIds;

  return (tpl.template_data.nodes || [])
    .filter(
      (node) =>
        node.node_type === "data.file_load" &&
        !String(node.node_id || "").endsWith("__target_source"),
    )
    .map((node) => String(node.node_id))
    .filter(Boolean);
};

const separateTargetTypeForNode = (tpl: TemplateOut, nodeId: string): string | null => {
  const targetRole = Object.values(tpl.template_data.data_roles || {}).find(
    (role) =>
      role.required !== false &&
      role.binding_mode === "separate_source" &&
      String(role.node_binding || "") === nodeId,
  );
  return targetRole?.target_type || null;
};

const multiSourceReceiptBindings = (
  tpl: TemplateOut,
  primaryBinding: TemplateDataBinding,
  decision: DatasetAnalysisReadinessDecision | null,
): Record<string, TemplateDataBinding> | null => {
  const sourceNodeIds = templateSourceNodeIds(tpl);
  if (sourceNodeIds.length < 2) return null;
  const selected = selectedReceiptDataset();
  const fileIds = selected?.file_ids;
  if (
    !Array.isArray(fileIds) ||
    fileIds.length !== sourceNodeIds.length ||
    selected?.selected_file_count !== sourceNodeIds.length ||
    primaryBinding.targetAuthority ||
    primaryBinding.groupColumn
  ) {
    return null;
  }
  const reasonCodes = decision?.reason_codes ?? [];
  if (
    decision?.status !== "needs_input" ||
    reasonCodes.length === 0 ||
    reasonCodes.some((code) => code !== "additional_data_source_required")
  ) {
    return null;
  }
  return Object.fromEntries(
    sourceNodeIds.map((nodeId, index) => [
      nodeId,
      {
        ...primaryBinding,
        fileIds: [fileIds[index]],
        allFiles: false,
        targetAuthority: null,
        groupColumn: null,
      },
    ]),
  );
};

const sourceNodeLabel = (tpl: TemplateOut, nodeId: string): string => {
  const node = (tpl.template_data.nodes ?? []).find((candidate) => candidate.node_id === nodeId);
  const label = node?.label;
  return label?.trim() || nodeId;
};

const sourceFileLabel = (path: string | undefined, index: number): string => {
  const normalized = path?.trim();
  return normalized ? normalized.split("/").pop() || normalized : `selected view ${index + 1}`;
};

const multiSourceBindingSummary = (tpl: TemplateOut): string | null => {
  const primaryBinding = selectedReceiptBinding();
  const decision = currentSelectionDecision(tpl);
  if (!primaryBinding || !multiSourceReceiptBindings(tpl, primaryBinding, decision)) return null;
  const selected = selectedReceiptDataset();
  const paths = selected?.file_paths ?? [];
  return `Explicit source mapping: ${templateSourceNodeIds(tpl)
    .map(
      (nodeId, index) =>
        `${sourceFileLabel(paths[index], index)} → ${sourceNodeLabel(tpl, nodeId)}`,
    )
    .join("; ")}.`;
};

const inheritedDataBindingsForTemplate = (
  tpl: TemplateOut,
): Record<string, TemplateDataBinding> | null => {
  const receiptBinding = selectedReceiptBinding();
  const decision = receiptBinding ? currentSelectionDecision(tpl) : null;
  // A My Dataset receipt is an explicit scientific intent. Never silently
  // replace it with a template's bundled example, and never treat missing or
  // stale compatibility evidence as approval.
  if (receiptBinding && decision?.status !== "compatible") {
    return multiSourceReceiptBindings(tpl, receiptBinding, decision);
  }
  const primaryBinding = receiptBinding || currentPrimaryDataBinding();
  if (!primaryBinding) return null;
  if (!receiptBinding && currentSelectionDecision(tpl)?.status !== "compatible") return null;

  const sourceNodeIds = templateSourceNodeIds(tpl);
  if (sourceNodeIds.length !== 1) return null;

  const targetType = separateTargetTypeForNode(tpl, sourceNodeIds[0]);
  const targetBinding = targetType ? currentTargetDataBinding() : null;
  if (targetType && !targetBinding) return null;

  const binding = bindingForTemplateSource(primaryBinding, targetType, targetBinding);
  return binding ? { [sourceNodeIds[0]]: binding } : null;
};

const { appConfig } = useAppConfig();
const { items: navigationItems } = usePrimaryNavigation();
const canOptimize = computed(() =>
  appConfig.value?.features.managedCampaigns === true
  && navigationItems.value.some(item => item.label === "Optimize"),
);
const managedCandidateSelectionWarning = (tpl: TemplateOut): string | null => {
  if (!tpl.template_data.canonical_project) return null;
  const bindings = inheritedDataBindingsForTemplate(tpl);
  if (!bindings) return null;
  const collectionSelected = Object.values(bindings).some(
    (binding) => binding.allFiles || (binding.fileIds?.length ?? 0) > 1,
  );
  return collectionSelected
    ? canOptimize.value
      ? "This selection starts an analysis workflow. After a successful run, choose Optimize; its exact data and fold-safe recipe will be checked there. No companion workflow is required."
      : "This selection starts an analysis workflow. Save successful runs and compare them manually in Runs using the same data and evaluation protocol. No companion workflow is required."
    : null;
};

const hasCurrentData = computed(
  () => Boolean(effectiveDataSelection.value?.datasets.length) || currentPrimaryDataBinding() !== null,
);

const templateRuntimeReady = (tpl: TemplateOut): boolean => tpl.runtime_readiness?.ready !== false;

const templateRuntimeMessage = (tpl: TemplateOut): string | null => {
  if (templateRuntimeReady(tpl)) return null;
  const operations = (tpl.runtime_readiness?.unavailable_nodes ?? [])
    .map((node) => node.node_type)
    .filter(Boolean);
  const operationText = operations.length ? ` Required operation: ${operations.join(", ")}.` : "";
  return `This analysis is unavailable in the current server runtime.${operationText}`;
};

const canUseCurrentData = (tpl: TemplateOut): boolean =>
  !projectDatasetChoiceError.value && templateRuntimeReady(tpl) && !!inheritedDataBindingsForTemplate(tpl);

const crossBlockCandidate = (tpl: TemplateOut): boolean => {
  const binding = selectedReceiptBinding() ?? currentPrimaryDataBinding();
  return !!binding?.groupColumn
    && !["specimen_id", "subject_id", "patient_id"].includes(binding.groupColumn)
    && (tpl.template_data.nodes ?? []).some((node) => node.node_type === "data.train_test_split")
    && (tpl.template_data.nodes ?? []).some((node) => node.node_type?.startsWith("classification."));
};

const canUseTemplate = (tpl: TemplateOut): boolean =>
  canUseCurrentData(tpl) || (templateRuntimeReady(tpl) && supportsExample(tpl));

const currentDataButtonLabel = (tpl: TemplateOut): string => {
  if (instantiating.value === tpl.id) return "Creating…";
  if (projectDatasetChoiceError.value) return "Project Dataset Unavailable";
  if (!templateRuntimeReady(tpl)) return "Unavailable";
  if (inheritedDataBindingsForTemplate(tpl)) {
    return activeProjectDataset.value
      ? "Use Project Dataset"
      : effectiveDataSelection.value
        ? "Use Current Data"
        : "Use Sheet Data";
  }
  return "Not Available for Current Dataset";
};

// Publication starters run on their own bundled study data, so the sheet's
// current selection never makes them unavailable.
const compactUnavailable = (tpl: TemplateOut): boolean =>
  !isPublicationStarter(tpl) &&
  (hasCurrentData.value || !!projectDatasetChoiceError.value) &&
  !canUseCurrentData(tpl);

const unavailableReason = (tpl: TemplateOut): string => {
  const decision = currentSelectionDecisionMessage(tpl);
  return [projectDatasetChoiceError.value, templateRuntimeMessage(tpl),
    decision ? `Current selection: ${decision}` : null,
  ].filter(Boolean).join(" ") || currentDataButtonTitle(tpl);
};

const currentDataButtonIcon = (tpl: TemplateOut): string => {
  if (projectDatasetChoiceError.value) return "pi pi-lock";
  if (!templateRuntimeReady(tpl)) return "pi pi-lock";
  if (inheritedDataBindingsForTemplate(tpl)) {
    return instantiating.value === tpl.id ? "pi pi-spin pi-spinner" : "pi pi-link";
  }
  return "pi pi-lock";
};

const currentDataButtonTitle = (tpl: TemplateOut): string => {
  if (projectDatasetChoiceError.value) return projectDatasetChoiceError.value;
  const runtimeMessage = templateRuntimeMessage(tpl);
  if (runtimeMessage) return runtimeMessage;
  if (inheritedDataBindingsForTemplate(tpl)) {
    return activeProjectDataset.value
      ? `Create a new workflow sheet using the active project dataset: ${activeProjectDataset.value.name}.`
      : effectiveDataSelection.value
        ? "Create a new workflow sheet using the selection from My Dataset."
        : "Create a new workflow sheet using the active sheet's Data Source.";
  }
  const decisionMessage = currentSelectionDecisionMessage(tpl);
  if (decisionMessage) {
    return decisionMessage;
  }
  return "This analysis starter needs compatible current data before it can be created from this selection.";
};

const exampleButtonTitle = (tpl: TemplateOut): string =>
  templateRuntimeMessage(tpl) ??
  `${exampleDataSummary(tpl) ?? "Use this starter's bundled example."} This creates a separate sheet and does not use the project's current dataset.`;

const pickerIdentity = () => [
  visible.value, workbookStore.projectId, workbookStore.activeSheet?.workflowId,
  authStore.user?.id, authStore.sessionRevision, JSON.stringify(props.dataSelection ?? null),
];
const templateRequests = useScopedRequest(pickerIdentity);
// Accepted template writes own their lifetime; only UI effects lose ownership
// on close/account/project changes. The write itself activates a new sheet.
const launchRequests = useScopedRequest(
  () => [visible.value, workbookStore.projectId, authStore.user?.id,
    authStore.sessionRevision, JSON.stringify(props.dataSelection ?? null)],
  () => { instantiating.value = null; },
  { abortOnInvalidate: false },
);
const loadTemplates = async () => {
  const ticket = templateRequests.begin();
  const projectId = workbookStore.projectId;
  loading.value = true;
  loadError.value = null;
  try {
    const receipt = props.dataSelection ?? null;
    effectiveDataSelection.value = receipt;
    const profile = receipt?.analysis_readiness?.profile;
    activeBindingReadiness.value = null;
    activeProjectDataset.value = null;
    projectDatasetChoiceError.value = null;
    const [templateResponse, choiceResult] = await Promise.all([
      fetchTemplateCatalog((page) =>
        api.get<{ templates: TemplateOut[]; total: number }>("/workflow-templates", {
          signal: ticket.signal,
          params: page,
        }),
      ).then((catalog) => ({ data: catalog })),
      !receipt && projectId != null
        ? api.get<{ dataset: ActiveProjectDataset | null }>(
            `/projects/${projectId}/choices/current-dataset`, { signal: ticket.signal },
          )
            .then((response) => ({ dataset: response.data.dataset, failed: false }))
            .catch(() => ({ dataset: null, failed: true }))
        : Promise.resolve({ dataset: null, failed: false }),
    ]);
    if (!ticket.isCurrent()) return;
    if (choiceResult.failed) {
      projectDatasetChoiceError.value =
        "Project dataset selection could not be verified. Select data in My Dataset, then reopen Analysis Starters.";
    }
    activeProjectDataset.value = choiceResult.dataset;
    const activeBinding = projectDatasetChoiceError.value ? null : selectedReceiptBinding() ?? currentPrimaryDataBinding();
    const [readinessResponse, activeReadinessResponse] = await Promise.all([
      profile
        ? api
            .post<DatasetAnalysisReadiness>("/workflow-templates/compatibility-preview", {
              analysis_profile: profile,
            }, { signal: ticket.signal })
            .catch(() => undefined)
        : Promise.resolve(null),
      activeBinding && projectId != null
        ? api.post<DatasetAnalysisReadiness & { binding: {
              target_authority: TargetAuthority | null; group_column: string | null;
            } }>("/workflow-templates/binding-compatibility-preview", {
              project_id: projectId,
              use_saved_analysis_selection: activeProjectDataset.value !== null,
              ...(crossBlockRequested.value ? { validation_goal: "known_specimen_cross_block", held_out_groups: heldOutBlock.value ? [heldOutBlock.value] : [] } : {}),
              binding: {
                source: activeBinding.source ?? "experiment",
                experiment_id: activeBinding.experimentId,
                display_name: activeBinding.displayName ?? null,
                file_id: activeBinding.fileId ?? null,
                file_ids: activeBinding.fileIds ?? null,
                asset_id: activeBinding.assetId ?? null,
                dataset_view_id: activeBinding.datasetViewId ?? null,
                dataset_view_sha256: activeBinding.datasetViewSha256 ?? null,
                all_files: activeBinding.allFiles ?? false,
                stage: activeBinding.stage ?? "raw",
                target_authority: activeBinding.targetAuthority ?? null,
                group_column: activeBinding.groupColumn ?? null,
              },
            }, { signal: ticket.signal })
            .catch(() => undefined)
        : Promise.resolve(null),
    ]);
    if (!ticket.isCurrent()) return;
    templates.value = templateResponse.data.templates;
    if (receipt && profile) {
      effectiveDataSelection.value = {
        ...receipt,
        analysis_readiness:
          activeBinding && projectId != null
            ? activeReadinessResponse?.data ?? null
            : readinessResponse?.data ?? null,
      };
    }
    if (!receipt && activeBinding) {
      activeBindingReadiness.value = activeReadinessResponse?.data ?? null;
      selectedExperimentId.value = activeBinding.experimentId;
      if (activeProjectDataset.value) {
        const admitted = activeReadinessResponse?.data?.binding;
        if (!admitted) {
          projectDatasetChoiceError.value =
            "Saved dataset could not be verified. Open My Dataset and review the selection.";
          activeBindingReadiness.value = null;
        } else {
          activeProjectDataset.value = {
            ...activeProjectDataset.value,
            definition: { ...activeProjectDataset.value.definition,
              target_authority: admitted.target_authority, group_column: admitted.group_column },
          };
        }
      }
    }
  } catch (err) {
    if (!ticket.isCurrent()) return;
    loadError.value = getErrorMessage(err, "Failed to load analysis starters.");
    templates.value = [];
  } finally {
    if (ticket.isCurrent()) loading.value = false;
  }
};

watch([crossBlockRequested, heldOutBlock], () => {
  if (visible.value && (!crossBlockRequested.value || heldOutBlock.value)) void loadTemplates();
});
watch(pickerIdentity, (current, previous) => {
  if (current.length === previous.length
    && current.every((value, index) => Object.is(value, previous[index]))) return;
  if (visible.value) {
    crossBlockRequested.value = false;
    heldOutBlock.value = "";
    selectedExperimentId.value = props.dataSelection?.datasets[0]?.experiment_id ?? null;
    void loadTemplates();
  } else {
    templateRequests.invalidate();
    loading.value = false;
    effectiveDataSelection.value = null;
    activeBindingReadiness.value = null;
    activeProjectDataset.value = null;
    projectDatasetChoiceError.value = null;
  }
}, { flush: "sync" });

const onUse = async (tpl: TemplateOut, launchMode: "current" | "example") => {
  if (!projectAvailable.value || !visible.value || instantiating.value !== null) return;
  const launch = launchRequests.begin();
  const preflight = templateRequests.capture();
  const projectId = workbookStore.projectId;
  const chosen = activeProjectDataset.value;
  if (launchMode === "current" && activeProjectDataset.value && !props.dataSelection) {
    try {
      const latest = await api.get<{ dataset: ActiveProjectDataset | null }>(
        `/projects/${projectId}/choices/current-dataset`, { signal: launch.signal },
      );
      if (!launch.isCurrent() || !preflight.isCurrent()) return;
      if (
        latest.data.dataset?.id !== chosen?.id ||
        latest.data.dataset?.digest !== chosen?.digest
      ) {
        throw new Error("Project dataset changed. Reopen Analysis Starters to use the new selection.");
      }
    } catch (err) {
      if (!launch.isCurrent() || !preflight.isCurrent()) return;
      toast.add({
        severity: "warn",
        summary: "Project dataset needs review",
        detail: getErrorMessage(err, "Reopen Analysis Starters to verify the current dataset."),
        life: 6000,
      });
      return;
    }
  }
  const inheritedBindings = launchMode === "current" ? inheritedDataBindingsForTemplate(tpl) : null;
  if (launchMode === "current" && !inheritedBindings) {
    toast.add({
      severity: "warn",
      summary: "Current data not ready",
      detail:
        currentSelectionDecisionMessage(tpl) ??
        "Compatibility could not be established for this selection.",
      life: 5000,
    });
    return;
  }
  if (launchMode === "example" && !supportsExample(tpl)) {
    toast.add({
      severity: "info",
      summary: "Data binding required",
      detail: "This analysis starter needs your data to be bound before creation.",
      life: 3000,
    });
    return;
  }
  instantiating.value = tpl.id;
  try {
    const workflowName = `${tpl.name}`;
    const sheet = await workbookStore.openTemplateAsSheet(
      tpl.id,
      workflowName,
      launchMode === "current" && inheritedBindings
        ? {
            launchMode: "user",
            dataBindings: inheritedBindings,
            ...(crossBlockCandidate(tpl) && crossBlockRequested.value
              ? { validationGoal: "known_specimen_cross_block" as const, heldOutGroups: [heldOutBlock.value] }
              : {}),
          }
        : { launchMode: "example" },
    );
    if (!launch.isCurrent()) return;
    if (sheet.workflowId != null && workbookStore.activeSheet?.workflowId !== sheet.workflowId) return;
    emit("sheet-opened");
    const managedWarning = managedCandidateSelectionWarning(tpl);
    toast.add({
      severity: managedWarning ? "info" : "success",
      summary: "Analysis started",
      detail:
        managedWarning ??
        (inheritedBindings
          ? `"${sheet.name}" is now active and linked to the current Data Source.`
          : `"${sheet.name}" is now active with ${sheet.primaryDataSourceName || "the bundled example source"}; it is separate from current project data.`),
      life: managedWarning ? 8000 : 2500,
    });
    visible.value = false;
  } catch (err) {
    if (!launch.isCurrent()) return;
    const message = getErrorMessage(err, "Could not start analysis.");
    toast.add({
      severity: "error",
      summary: "Could not start analysis",
      detail: message,
      life: 4000,
    });
  } finally {
    if (launch.isCurrent()) instantiating.value = null;
  }
};
</script>

<style scoped>
.tp-block-label { display: flex; align-items: center; gap: .75rem; margin-top: 6px; }
.tp-block-label input { min-width: 8rem; padding: 4px 6px; border: 1px solid var(--ss-border-strong); border-radius: 4px; }
.tp-row-unavailable { padding: 8px 0; }
.tp-unavailable-summary { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 12px; width: 100%; min-width: 0; }
.tp-unavailable-name { flex: 1; }
.tp-unavailable-status { font-size: 0.7rem; color: var(--ss-text-muted); }
.tp-unavailable-reason { flex-basis: 100%; font-size: 0.8125rem; line-height: 1.4; color: var(--ss-text-secondary); }

.tp-status {
  padding: 20px 8px;
  text-align: center;
  color: var(--ss-text-muted);
  font-size: 0.9rem;
}

.tp-status-error {
  color: var(--ss-danger);
}

.tp-status-warning {
  margin-top: 16px;
  color: var(--ss-warning);
  background: var(--ss-warning-surface);
  border: 1px solid var(--ss-warning-surface);
  border-radius: 6px;
  padding: 10px 12px;
  text-align: left;
}

.tp-portfolio {
  margin: 0 0 12px;
  color: var(--ss-text-body);
  font-size: 0.875rem;
  overflow-wrap: anywhere;
}

.tp-tagline {
  margin: 0 0 12px;
  color: var(--ss-text-body);
  font-size: 0.9rem;
}

.tp-group {
  margin-bottom: 4px;
}

.tp-provenance {
  margin-bottom: 0.5rem;
}

.tp-provenance-note {
  margin: 0 0 0.5rem;
  color: var(--text-color-secondary);
  font-size: 0.85rem;
}

.tp-group-title {
  font-size: 0.85rem;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  color: var(--ss-text-muted);
  margin: 12px 0 6px;
}

.tp-group-count {
  font-weight: 400;
  color: var(--ss-text-muted);
  margin-left: 4px;
}

.tp-list {
  list-style: none;
  margin: 0;
  padding: 0;
  max-height: none;
}

.tp-row {
  display: flex;
  align-items: center;
  gap: 16px;
  padding: 10px 4px;
  border-bottom: 1px solid var(--ss-surface-subtle);
}

.tp-row:last-child {
  border-bottom: none;
}

.tp-row-main {
  flex: 1;
  min-width: 0;
}

.tp-row-actions {
  display: flex;
  flex-direction: column;
  align-items: stretch;
  gap: 0.35rem;
  min-width: 10.75rem;
}

.tp-row-title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 0.92rem;
  font-weight: 500;
  color: var(--ss-text-strong);
}

.tp-needs-data {
  font-size: 0.7rem;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.03em;
  background: var(--ss-warning-surface);
  color: var(--ss-warning);
  padding: 1px 6px;
  border-radius: 3px;
}

.tp-row-description {
  margin: 4px 0 0;
  font-size: 0.82rem;
  color: var(--ss-text-body);
  line-height: 1.4;
}

.tp-row-requirement {
  margin: 5px 0 0;
  color: var(--ss-warning);
  font-size: 0.78rem;
  line-height: 1.35;
}

.tp-row-requirement i {
  margin-right: 0.3rem;
}

.tp-group-sep {
  border: none;
  border-top: 1px solid var(--ss-border);
  margin: 12px 0 0;
}
</style>
