<template>
  <section class="simplified-dashboard">
    <WorkspacePageHeader
      :title="dashboardTitle"
      :identity="dashboardIdentity"
      :actions="headerActionItems"
    >
      <template v-if="activeDashboardTab !== 'starter'" #primary>
        <Button
          label="New Analysis"
          icon="pi pi-bolt"
          class="p-button-sm"
          @click="startAnalysisFlow"
        />
      </template>
      <template #secondary>
        <ProjectImportAction ref="projectImportAction" />
      </template>
    </WorkspacePageHeader>

    <WorkspaceTabs
      :model-value="activeDashboardTab"
      :tab-ids="['starter', 'projects', 'archive']"
      @update:model-value="selectDashboardTab"
    >
      <TabPanel header="Starter">
        <StarterPanel
          :active-project="projectStore.currentProject"
          :is-local-mode="isLocalMode"
          :starting="isStartingAnalysis"
          @start="startFromGoal"
          @overview="onStarterOverview"
        />
      </TabPanel>
      <TabPanel header="My Project">
        <!-- Primary surface: pick the right project from the user's set.
         Clicking the already-active card jumps into /project; clicking
         an inactive card selects it. One click pattern, two outcomes. -->
        <div class="projects-section">
          <div v-if="projectStore.projects.length" class="filter-strip">
            <InputText v-model="projectFilter" placeholder="Search" class="filter-input" />
          </div>

          <!-- Has projects + matches filter -->
          <WorkspaceState v-if="projectStore.projectListLoading" kind="loading" variant="page" message="Loading projects…" />
          <WorkspaceState v-else-if="projectStore.projectListError" kind="error" variant="page" :message="projectStore.projectListError">
            <Button label="Retry" @click="projectStore.fetchProjects()" />
          </WorkspaceState>
          <div v-else-if="filteredProjects.length" class="projects-grid">
            <article
              v-for="project in filteredProjects"
              :key="project.id"
              class="project-card"
              :class="{ active: project.id === projectStore.currentProjectId }"
            >
              <div class="project-card-head">
                <div class="title-stack">
                  <button
type="button" class="project-open"
                    :aria-label="`${project.id === projectStore.currentProjectId ? 'Open' : 'Select'} project ${project.name}`"
                    @click="selectProject(project)">{{ project.name }}</button>
                  <span v-if="projectKind(project)" class="project-kind">{{ projectKind(project) }}</span>
                </div>
                <div class="card-head-right">
                  <Tag
                    v-if="project.id === projectStore.currentProjectId"
                    value="Open"
                    severity="info"
                  />
                  <button
                    type="button"
                    class="trash-btn"
                    aria-label="Archive project"
                    @click.stop="requestArchive(project)"
                    @keydown.stop
                  >
                    <i class="pi pi-box"></i>
                  </button>
                </div>
              </div>
              <p v-if="project.description" class="project-description">
                {{ project.description }}
              </p>
              <div class="project-metrics" aria-label="Project contents">
                <span><strong>{{ project.experiment_count }}</strong> {{ project.experiment_count === 1 ? "dataset" : "datasets" }}</span>
                <span><strong>{{ project.workflow_count }}</strong> {{ project.workflow_count === 1 ? "workflow" : "workflows" }}</span>
                <span><strong>{{ project.model_count }}</strong> {{ project.model_count === 1 ? "model" : "models" }}</span>
              </div>
              <footer class="project-card-foot">
                <span>Next: {{ projectNextStep(project) }}</span>
                <span class="last-touched" :title="absoluteTimestamp(project.updated_at)">
                  <RelativeTime :value="project.updated_at" />
                </span>
              </footer>
            </article>
          </div>

          <!-- No projects at all -->
          <WorkspaceState v-else-if="!projectStore.projects.length" kind="empty" variant="page" message="No projects yet." />

          <!-- Has projects but none match search -->
          <WorkspaceState v-else kind="empty" variant="page" message="No matches." />
        </div>

      </TabPanel>
      <TabPanel header="Archive">
        <div class="projects-section archived-section">
          <div class="section-header">
          </div>
          <WorkspaceState v-if="projectStore.archiveListLoading" kind="loading" variant="page" message="Loading archived projects…" />
          <WorkspaceState v-else-if="projectStore.archiveListError" kind="error" variant="page" :message="projectStore.archiveListError">
            <Button label="Retry" @click="projectStore.fetchArchivedProjects()" />
          </WorkspaceState>
          <WorkspaceState v-else-if="!projectStore.archivedProjects.length" kind="empty" variant="page" message="No archived projects." />
          <div v-else class="projects-grid">
            <div
              v-for="project in projectStore.archivedProjects"
              :key="project.id"
              class="project-card"
            >
              <div class="project-card-head">
                <div class="title-stack">
                  <strong>{{ project.name }}</strong>
                  <Tag value="Archived" severity="secondary" />
                </div>
              </div>
              <p v-if="project.description" class="project-description">
                {{ project.description }}
              </p>
              <div class="archive-actions">
                <Button
                  label="Restore"
                  icon="pi pi-replay"
                  class="p-button-text p-button-sm"
                  @click="restoreArchived(project)"
                />
                <Button
                  label="Permanently delete"
                  icon="pi pi-trash"
                  severity="danger"
                  class="p-button-text p-button-sm"
                  @click="requestDelete(project)"
                />
              </div>
            </div>
          </div>
        </div>
      </TabPanel>
    </WorkspaceTabs>

    <Dialog :visible="choosingWorkspace" modal header="Choose a workspace" @update:visible="!$event && finishWorkspace(null)">
      <Button v-for="option in availableWorkspaces" :key="option.subscription_id + ':' + option.workspace_id"
        :label="option.label" @click="finishWorkspace(option)" />
    </Dialog>
    <Dialog
      v-model:visible="templateGalleryVisible"
      modal
      header="New Analysis"
      :style="{ width: '880px' }"
      class="new-analysis-dialog"
    >
      <div class="new-analysis">
        <div class="ss-dialog-field">
          <label for="new-analysis-project-name">Project name</label>
          <InputText id="new-analysis-project-name" v-model="newProjectName" maxlength="200" placeholder="Optional" />
        </div>
        <div v-if="!publicationView" class="analysis-dataset-filter ss-dialog-field">
          <label for="analysis-dataset">Dataset</label>
          <Dropdown
            :disabled="isStartingAnalysis"
            inputId="analysis-dataset"
            v-model="selectedDatasetId"
            :options="analysisDatasetOptions"
            option-label="label"
            option-value="value"
            placeholder="Choose dataset"
            class="analysis-dataset-filter__control"
          />
          <div v-if="selectedDatasetNeedsImport" class="dataset-import-notice" role="status">
            <span>Needs file import. Starting creates a project; import the provider file before running.</span>
            <Button
label="Data → Import" icon="pi pi-upload" class="p-button-text p-button-sm"
              :disabled="isStartingAnalysis" @click="createAnalysisStarter()" />
          </div>
        </div>
        <article v-if="!publicationView" class="starter-card">
          <div class="starter-card__body">
            <h5>Blank Project</h5>
            <p>Choose data later.</p>
          </div>
          <Button
            label="Start"
            icon="pi pi-arrow-right"
            icon-pos="right"
            class="p-button-outlined"
            :loading="isStartingAnalysis && selectedTemplateId === null"
            :disabled="isStartingAnalysis"
            @click="startBlankProject"
          />
        </article>

        <TemplateGallery
          :selected-template-id="selectedTemplateId"
          :selected-dataset-id="publicationView ? null : selectedDatasetId"
          :starting="isStartingAnalysis"
          @publication-view="publicationView = $event"
          :require-dataset-selection="true"
          :show-header="false"
          @select="startTemplateProject"
        />
      </div>
    </Dialog>

    <Dialog
      v-model:visible="archiveConfirmVisible"
      modal
      header="Archive project"
      :style="{ width: '420px' }"
    >
      <p class="delete-confirm__body">
        Archive <strong>{{ projectToArchive?.name }}</strong
        >? It will leave the active Dashboard. You can restore it from Archive without changing its
        models or evidence.
      </p>
      <template #footer>
        <Button label="Cancel" class="p-button-text" @click="archiveConfirmVisible = false" />
        <Button label="Archive" icon="pi pi-box" :loading="archiving" @click="confirmArchive" />
      </template>
    </Dialog>

    <!-- Irreversible removal is only offered for an archived project. -->
    <Dialog
      v-model:visible="deleteConfirmVisible"
      modal
      header="Permanently delete archived project"
      :style="{ width: '420px' }"
    >
      <p class="delete-confirm__body">
        Permanently remove <strong>{{ projectToDelete?.name }}</strong> from your projects? This
        cannot be undone. When a retained model depends on this project, its model and source
        evidence remain under an internal read-only provenance record; this action does not erase
        them.
      </p>
      <label class="delete-confirm__label" for="confirm-project-name"
        >Type the project name to confirm</label
      >
      <InputText
        id="confirm-project-name"
        v-model="deleteNameDraft"
        class="delete-confirm__input"
      />
      <template #footer>
        <Button label="Cancel" class="p-button-text" @click="deleteConfirmVisible = false" />
        <Button
          label="Permanently delete"
          icon="pi pi-trash"
          severity="danger"
          :disabled="deleteNameDraft !== projectToDelete?.name"
          :loading="deleting"
          @click="confirmDelete"
        />
      </template>
    </Dialog>
  </section>
</template>

<script setup lang="ts">
import RelativeTime from "@/components/RelativeTime.vue";
import { computed, onMounted, onBeforeUnmount, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import Button from "primevue/button";
import WorkspaceState from "@/components/workspace/WorkspaceState.vue";
import WorkspacePageHeader from "@/components/workspace/WorkspacePageHeader.vue";
import ProjectImportAction from "@/components/ProjectImportAction.vue";
import WorkspaceTabs from "@/components/workspace/WorkspaceTabs.vue";
import TabPanel from "primevue/tabpanel";
import Dialog from "primevue/dialog";
import InputText from "primevue/inputtext";
import Dropdown from "primevue/dropdown";
import Tag from "primevue/tag";
import { useToast } from "primevue/usetoast";
import { useProjectStore } from "@/stores/project";
import { useWorkflowStore, type WorkflowTemplate } from "@/stores/workflow";
import { useWorkbookStore } from "@/stores/workbook";
import { publicationLaunchBlocker, templatePublication } from "@/composables/useTemplateProvenanceFilter";
import type { ProjectSummary, StarterPlan } from "@/types";
import TemplateGallery from "@/views/workflow-builder/TemplateGallery.vue";
import StarterPanel from "@/views/dashboard/StarterPanel.vue";
import type { StarterOverview, StarterStartRequest } from "@/lib/starterAdapter";
import type { ReferenceDatasetOption } from "@/stores/workflow-types";
import { api } from "@/api";
import { useAppConfig } from "@/composables/useAppConfig";
import { legacyStorageRedirect } from "@/router/storageRedirect";
import { formatTimestamp, parseTimestamp } from "@/utils/format";

const DATA_ENTRY_MODE_KEY = "sherpa:data-entry-mode";
const DATA_ENTRY_PROJECT_KEY = "sherpa:data-entry-project-id";
const DATA_ENTRY_DATASET_KEY = "sherpa:data-entry-dataset-intent";

const router = useRouter();
const route = useRoute();
const DASHBOARD_HASH_TABS: Record<string, string> = { "#starter": "starter", "#archive": "archive" };
const dashboardTabFromHash = () => DASHBOARD_HASH_TABS[route.hash] ?? "projects";
const activeDashboardTab = ref(dashboardTabFromHash());
function selectDashboardTab(tab: string): void {
  activeDashboardTab.value = tab;
  void router.replace({ hash: tab === "projects" ? "" : `#${tab}` });
}
async function syncDashboardRoute(): Promise<void> {
  // Preserve bookmarks without keeping a second Storage surface.
  const destination = legacyStorageRedirect(route);
  if (destination) {
    await router.replace(destination);
    return;
  }
  activeDashboardTab.value = dashboardTabFromHash();
}
watch(
  () => [route.hash, route.query?.tab],
  () => void syncDashboardRoute(),
  { flush: "post", immediate: true },
);
const toast = useToast();
const projectStore = useProjectStore();
const projectImportAction = ref<InstanceType<typeof ProjectImportAction> | null>(null);
const headerActionItems = computed(() => [
  ...(activeDashboardTab.value === "starter" ? [] : [{ label: "New Analysis", icon: "pi pi-bolt", command: startAnalysisFlow }]),
  {
    label: "Import Project",
    icon: "pi pi-upload",
    disabled: projectImportAction.value?.disabled ?? false,
    command: () => projectImportAction.value?.triggerImport(),
  },
  { label: "Project", icon: "pi pi-arrow-right", command: () => router.push("/project") },
]);
const DASHBOARD_TITLES: Record<string, string> = { starter: "Starter", projects: "Projects", archive: "Archive" };
const dashboardTitle = computed(() => DASHBOARD_TITLES[activeDashboardTab.value] ?? "Projects");
const dashboardIdentity = computed(() => {
  const plural = (count: number, noun: string) => `${count} ${noun}${count === 1 ? "" : "s"}`;
  if (activeDashboardTab.value === "starter") {
    const goal = activeGoalProject.value;
    return goal ? `${goal.name} · ${goal.goal_plan?.intent_label ?? ""}`.replace(/ · $/, "") : "Choose a goal to start an analysis";
  }
  if (activeDashboardTab.value === "archive") {
    if (projectStore.archiveListLoading || projectStore.archiveListError) return "";
    return plural(projectStore.archivedProjects.length, "archived project");
  }
  if (projectStore.projectListLoading || projectStore.projectListError) return "";
  const current = projectStore.currentProject;
  return [plural(projectStore.projects.length, "project"), current ? `${current.name} open` : ""].filter(Boolean).join(" · ");
});
/** Technique and sample type read as what the project measures. */
function projectKind(project: ProjectSummary): string {
  return [project.technique, project.sample_type].filter(Boolean).join(" · ");
}
/** The one next step the project's contents call for. */
function projectNextStep(project: ProjectSummary): string {
  if (!project.experiment_count) return "load data";
  if (!project.workflow_count) return "build a workflow";
  if (!project.model_count) return "run the workflow";
  return "apply or report a model";
}
const workflowStore = useWorkflowStore();
const { appMode, siteProfile } = useAppConfig();
interface WorkspaceChoice { subscription_id: number; workspace_id: number | null; label: string }
const availableWorkspaces = ref<WorkspaceChoice[]>([]);
const choosingWorkspace = ref(false);
let chooseWorkspace: ((value: WorkspaceChoice | null) => void) | undefined;
let dashboardMounted = true;

function finishWorkspace(option: WorkspaceChoice | null) {
  choosingWorkspace.value = false;
  chooseWorkspace?.(option);
  chooseWorkspace = undefined;
}
onBeforeUnmount(() => {
  dashboardMounted = false;
  finishWorkspace(null);
});

async function creationDestination() {
  if (appMode.value !== "enterprise" || siteProfile?.value !== "pro") return {};
  const { data } = await api.get<{ options: WorkspaceChoice[] }>("/commercial/projects/options");
  if (!dashboardMounted) return null;
  if (!data.options.length) throw new Error("No workspace is available for project creation.");
  availableWorkspaces.value = data.options;
  const selected = data.options.length === 1 ? data.options[0] : await new Promise<WorkspaceChoice | null>(resolve => {
    chooseWorkspace = resolve;
    choosingWorkspace.value = true;
  });
  return selected ? {
    commercial_subscription_id: selected.subscription_id,
    commercial_workspace_id: selected.workspace_id,
  } : null;
}
const isLocalMode = computed(() => appMode.value === "local");

const templateGalleryVisible = ref(false);
const publicationView = ref(false);
const selectedTemplateId = ref<number | null>(null);
const newProjectName = ref("");
const selectedDatasetId = ref<string | null>(null);
const isStartingAnalysis = ref(false);

const datasetSourceLabel = (source: ReferenceDatasetOption["source"]): string => {
  if (source === "builtin") return "Built-in reference data";
  if (source === "synthetic") return "Spectra Scientific synthetic benchmarks";
  if (source === "sklearn") return "scikit-learn datasets";
  if (source === "eigenvector" || source === "registered") return "User-acquired Eigenvector datasets";
  return "Additional scientific source catalog";
};

const analysisDatasetOptions = computed(() =>
  (workflowStore.compatibilityMatrix?.datasets || []).filter((dataset) =>
    dataset.source !== "synthetic" || !["msc_reference_spectra", "msc_application_spectra"].includes(dataset.name),
  ).map((dataset) => ({
    label: `${dataset.label} · ${datasetSourceLabel(dataset.source)}${dataset.availability === 'exact_user_acquisition_required' ? ' · Needs file import' : ''}`,
    value: dataset.dataset_id || `${dataset.source}:${dataset.name}`,
  })),
);

const selectedDataset = computed<ReferenceDatasetOption | null>(() => {
  const datasetId = selectedDatasetId.value;
  if (!datasetId) return null;
  return (
    (workflowStore.compatibilityMatrix?.datasets || []).find(
      (dataset) => (dataset.dataset_id || `${dataset.source}:${dataset.name}`) === datasetId,
    ) ?? null
  );
});
const selectedDatasetNeedsImport = computed(() =>
  selectedDataset.value?.availability === "exact_user_acquisition_required",
);

const projectFilter = ref("");

const archiveConfirmVisible = ref(false);
const archiving = ref(false);
const projectToArchive = ref<ProjectSummary | null>(null);

// Delete confirmation state — small inline dialog rather than native
// confirm() so the V2 look stays consistent.
const deleteConfirmVisible = ref(false);
const deleting = ref(false);
const projectToDelete = ref<ProjectSummary | null>(null);
const deleteNameDraft = ref("");

// Projects, sorted most-recently-touched first. updated_at is the canonical
// recency field on ProjectSummary, falling back to created_at if missing.
const sortedProjects = computed<ProjectSummary[]>(() => {
  return [...projectStore.projects].sort((a, b) => {
    const ta = parseTimestamp(a.updated_at || a.created_at)?.getTime() ?? 0;
    const tb = parseTimestamp(b.updated_at || b.created_at)?.getTime() ?? 0;
    return tb - ta;
  });
});

const filteredProjects = computed<ProjectSummary[]>(() => {
  const needle = projectFilter.value.trim().toLowerCase();
  if (!needle) return sortedProjects.value;
  return sortedProjects.value.filter((p) => {
    const name = (p.name || "").toLowerCase();
    const desc = (p.description || "").toLowerCase();
    return name.includes(needle) || desc.includes(needle);
  });
});

onMounted(async () => {
  // Make sure the page lands on the project the user was last on, and that
  // we have a fresh project list + templates for the "Start New Analysis"
  // flow. Parallel; failures of one don't block the others.
  await Promise.allSettled([
    projectStore.ensureProjectForBrowserTab(),
    projectStore.fetchProjects(),
    projectStore.fetchArchivedProjects(),
    workflowStore.fetchTemplates(undefined, true),
    workflowStore.fetchCompatibilityMatrix(),
  ]);
});

// The Starter checklist follows the active project once it carries a plan.
const activeGoalProject = computed<ProjectSummary | null>(() => {
  const project = projectStore.currentProject;
  return project?.goal_plan ? project : null;
});

function onStarterOverview(overview: StarterOverview): void {
  // First-time users land on Starter; an explicit hash always wins.
  if (overview.is_first_run && !route.hash) selectDashboardTab("starter");
}

async function startFromGoal(request: StarterStartRequest): Promise<void> {
  const { plan, dataset } = request;
  // A session change after mount clears the catalogs; reload them before
  // resolving the plan rather than reporting its choices as unlisted.
  await Promise.allSettled([
    workflowStore.templates.length ? undefined : workflowStore.fetchTemplates(undefined, true),
    dataset?.kind === "reference" ? workflowStore.fetchCompatibilityMatrix() : undefined,
  ]);
  const template = plan.template_slug
    ? workflowStore.templates.find((candidate) => candidate.slug === plan.template_slug)
    : undefined;
  const reference =
    dataset?.kind === "reference"
      ? (workflowStore.compatibilityMatrix?.datasets || []).find(
          (candidate) => (candidate.dataset_id || `${candidate.source}:${candidate.name}`) === dataset.key,
        ) ?? null
      : null;
  if (dataset?.kind === "reference" && !reference) {
    toast.add({
      severity: "warn",
      summary: "Dataset Unavailable",
      detail: "That dataset is no longer listed. Plan the goal again or choose another dataset.",
      life: 5000,
    });
    return;
  }
  await createAnalysisStarter(template, {
    dataset: reference,
    experimentId: dataset?.kind === "experiment" ? dataset.experiment_id ?? null : null,
    experimentLabel: dataset?.kind === "experiment" ? dataset.label : null,
    goalPlan: plan,
    name: request.name,
  });
}

async function selectProject(project: ProjectSummary): Promise<void> {
  if (project.id === projectStore.currentProjectId) {
    await router.push("/project");
  } else {
    await projectStore.selectProject(project.id);
  }
}

function startAnalysisFlow(): void {
  if (isStartingAnalysis.value) return;
  publicationView.value = false;
  selectedDatasetId.value = null;
  newProjectName.value = "";
  selectedTemplateId.value = null;
  templateGalleryVisible.value = true;
}

function starterProjectName(
  dataset: ReferenceDatasetOption | null,
  template?: WorkflowTemplate,
): string {
  if (!template) {
    return dataset ? `${dataset.label} analysis` : "Blank project";
  }
  return `${dataset?.label ?? "Blank project"} ${template.name}`;
}

interface StarterIntentSource {
  dataset_id: string;
  source: string;
  name: string;
  label: string;
  /** Already in My Dataset, so the Data page opens it instead of importing. */
  imported_experiment_id?: number | null;
}

function referenceIntentSource(dataset: ReferenceDatasetOption): StarterIntentSource {
  return {
    dataset_id: dataset.dataset_id || `${dataset.source}:${dataset.name}`,
    source: dataset.source,
    name: dataset.name,
    label: dataset.label,
  };
}

// The Data page and Workflow builder read this intent: the Data page opens or
// imports the dataset, and the selection it sends to Workflow opens the
// template picker on the starter named here.
function persistAnalysisStarterIntent(
  projectId: number,
  dataset: StarterIntentSource,
  templateSlug: string | null,
): void {
  try {
    window.sessionStorage.setItem(DATA_ENTRY_MODE_KEY, "analysis-starter");
    window.sessionStorage.setItem(DATA_ENTRY_PROJECT_KEY, String(projectId));
    window.sessionStorage.setItem(
      DATA_ENTRY_DATASET_KEY,
      JSON.stringify({
        schema_version: "spectra-analysis-starter-dataset-intent/1",
        project_id: projectId,
        ...dataset,
        imported_experiment_id: dataset.imported_experiment_id ?? null,
        template_slug: templateSlug,
      }),
    );
  } catch {
    // Session storage is an enhancement; project metadata still records the
    // starter intent.
  }
}

interface AnalysisStarterOptions {
  dataset: ReferenceDatasetOption | null;
  experimentId: number | null;
  experimentLabel: string | null;
  goalPlan: StarterPlan;
  name: string;
}

async function createAnalysisStarter(template?: WorkflowTemplate, goalStart?: AnalysisStarterOptions): Promise<void> {
  if (isStartingAnalysis.value) return;
  const dataset = goalStart ? goalStart.dataset : selectedDataset.value;
  const experimentId = goalStart?.experimentId ?? null;
  // A goal without a chosen dataset starts blank; its plan names the starter.
  const blankProject = (!template || !!goalStart) && !dataset;
  if (!dataset && !blankProject && experimentId == null) {
    toast.add({
      severity: "warn",
      summary: "Choose a Dataset",
      detail: "Select the dataset before starting the analysis.",
      life: 3500,
    });
    return;
  }

  selectedTemplateId.value = template?.id ?? null;
  isStartingAnalysis.value = true;
  try {
    const destination = await creationDestination();
    if (!destination) return;
    const project = await projectStore.createProject({
      ...destination,
      name: goalStart?.name || newProjectName.value.trim() || starterProjectName(dataset, template),
      ...(goalStart ? { goal: goalStart.goalPlan.goal, goal_plan: goalStart.goalPlan } : {}),
      description: template ? template.description || null : null,
      technique: dataset?.analysis_profile?.technique ?? dataset?.technique ?? null,
      sample_type: null,
      metadata: dataset
        ? {
            analysis_starter: {
              schema_version: "spectra-analysis-starter-dataset-intent/1",
              dataset_id: dataset.dataset_id || `${dataset.source}:${dataset.name}`,
              source: dataset.source,
              name: dataset.name,
              label: dataset.label,
              template_slug: template?.slug ?? null,
            },
          }
        : undefined,
    });
    if (!project) {
      toast.add({
        severity: "error",
        summary: "Project Not Created",
        detail: projectStore.error || undefined,
        life: 5000,
      });
      return;
    }

    if (!projectStore.ownsSelection(project.id)) return;
    // A goal's plan names its starter even when no template record was
    // resolved here, so prefer the plan's slug for goal starts.
    const templateSlug = (goalStart ? goalStart.goalPlan.template_slug : template?.slug) ?? null;
    if (dataset) {
      persistAnalysisStarterIntent(project.id, referenceIntentSource(dataset), templateSlug);
    } else if (experimentId != null) {
      await projectStore.linkExperiment(project.id, experimentId);
      persistAnalysisStarterIntent(
        project.id,
        {
          dataset_id: `experiment:${experimentId}`,
          source: "experiment",
          name: goalStart?.experimentLabel ?? `Dataset ${experimentId}`,
          label: goalStart?.experimentLabel ?? `Dataset ${experimentId}`,
          imported_experiment_id: experimentId,
        },
        templateSlug,
      );
    } else if (goalStart && isLocalMode.value) {
      persistAnalysisStarterIntent(
        project.id,
        { dataset_id: "upload:own-files", source: "upload", name: "own-files", label: "Your own files" },
        templateSlug,
      );
    }

    if (!projectStore.ownsSelection(project.id)) return;
    const selected = await projectStore.fetchProject(project.id);
    if (!projectStore.ownsSelection(project.id)) return;
    if (selected?.id !== project.id) {
      templateGalleryVisible.value = false;
      throw new Error(projectStore.error || "Could not start the analysis.");
    }

    templateGalleryVisible.value = false;
    toast.add({
      severity: "success",
      summary: "Project ready",
      detail: template
        ? `${project.name} is ready for data import and target selection.`
        : `${project.name} is ready for data import.`,
      life: 3500,
    });
    // A selected reference is part of the starter contract, so land on the
    // import surface where the user can inspect and load it explicitly.
    // The user's own dataset opens in My Dataset, ready to send to Workflow;
    // a local goal without data opens Upload; hosted goals open Import.
    // Other blank projects open the
    // project overview. In every goal path the recorded intent carries the
    // plan's starter template to the Workflow builder.
    if (experimentId != null) {
      await router.push({ path: "/data", query: { tab: "my-dataset" } });
    } else if (dataset) {
      await router.push({ path: "/data", query: { tab: "import" } });
    } else if (goalStart) {
      await router.push({ path: "/data", query: { tab: isLocalMode.value ? "upload" : "import" } });
    } else {
      await router.push("/project");
    }
  } catch (error: unknown) {
    toast.add({
      severity: "error",
      summary: "Analysis Not Started",
      detail: error instanceof Error ? error.message : "Could not start the analysis.",
      life: 6000,
    });
  } finally {
    isStartingAnalysis.value = false;
    selectedTemplateId.value = null;
  }
}

async function startBlankProject(): Promise<void> {
  if (isStartingAnalysis.value) return;
  selectedDatasetId.value = null;
  await createAnalysisStarter();
}

async function startTemplateProject(template: WorkflowTemplate): Promise<void> {
  if (isStartingAnalysis.value) return;
  if (templatePublication(template)) {
    await startPublicationTemplate(template);
    return;
  }
  await createAnalysisStarter(template);
}

// A failed workbook read does not mean the server failed to create the study.
async function archiveEmptyStarter(id: number): Promise<boolean> {
  try {
    const data = await projectStore.readProject(id);
    if (data.id !== id || [data.workflow_count, data.experiment_count, data.script_count,
      data.model_count, data.children_count, data.version_count].some(count => count !== 0)) return false;
    return await projectStore.archiveProject(id);
  } catch {
    return false;
  }
}

// A publication starter runs on the study's own bundled dataset: create the
// project, instantiate the template with its example, and open the workflow.
async function startPublicationTemplate(template: WorkflowTemplate): Promise<void> {
  // Never create a project for a starter this site cannot launch.
  const blocker = publicationLaunchBlocker(template);
  if (blocker) {
    toast.add({ severity: "warn", summary: "Starter Unavailable", detail: blocker, life: 6000 });
    return;
  }
  selectedTemplateId.value = template.id;
  isStartingAnalysis.value = true;
  let createdProjectId: number | null = null;
  try {
    const destination = await creationDestination();
    if (!destination) return;
    const project = await projectStore.createProject({
      ...destination,
      name: newProjectName.value.trim() || template.name,
      description: template.description || null,
      technique: null,
      sample_type: null,
    });
    if (!project) {
      toast.add({
        severity: "error",
        summary: "Project Not Created",
        detail: projectStore.error || undefined,
        life: 5000,
      });
      return;
    }
    // Creation commits selection only while the initiating workspace still owns it.
    if (!projectStore.ownsSelection(project.id)) return;
    createdProjectId = project.id;
    const selected = await projectStore.fetchProject(project.id);
    if (!projectStore.ownsSelection(project.id)) return;
    if (selected?.id !== project.id) {
      templateGalleryVisible.value = false;
      throw new Error(projectStore.error || "Could not start the analysis.");
    }
    const workbookStore = useWorkbookStore();
    await workbookStore.loadSheets(project.id);
    if (!projectStore.ownsSelection(project.id)) return;
    await workbookStore.openTemplateAsSheet(template.id, template.name, {
      launchMode: "example",
      onInstantiated: () => { createdProjectId = null; },
    });
    if (!projectStore.ownsSelection(project.id)) return;
    templateGalleryVisible.value = false;
    toast.add({
      severity: "success",
      summary: "Publication starter ready",
      detail:
        templatePublication(template)?.launch_note ??
        `${template.name} is set up on its bundled dataset. Run it to compare with the paper.`,
      life: 4000,
    });
    await router.push("/workflow");
  } catch (error: unknown) {
    // Do not leave an empty project behind when the starter could not be opened.
    const archived = createdProjectId !== null && (await archiveEmptyStarter(createdProjectId));
    toast.add({
      severity: "error",
      summary: "Analysis Not Started",
      detail:
        (error instanceof Error ? error.message : "Could not start the publication starter.") +
        (archived ? " The empty project was archived." : ""),
      life: 6000,
    });
  } finally {
    isStartingAnalysis.value = false;
    selectedTemplateId.value = null;
  }
}

function requestArchive(project: ProjectSummary): void {
  projectToArchive.value = project;
  archiveConfirmVisible.value = true;
}

async function confirmArchive(): Promise<void> {
  const target = projectToArchive.value;
  if (!target) return;
  archiving.value = true;
  try {
    const ok = await projectStore.archiveProject(target.id);
    toast.add({
      severity: ok ? "info" : "error",
      summary: ok ? `Archived ${target.name}` : "Archive failed",
      detail: ok ? undefined : projectStore.error || undefined,
      life: ok ? 2500 : 4000,
    });
  } finally {
    archiving.value = false;
    archiveConfirmVisible.value = false;
    projectToArchive.value = null;
  }
}

async function restoreArchived(project: ProjectSummary): Promise<void> {
  const ok = await projectStore.restoreProject(project.id);
  toast.add({
    severity: ok ? "info" : "error",
    summary: ok ? `Restored ${project.name}` : "Restore failed",
    detail: ok ? undefined : projectStore.error || undefined,
    life: ok ? 2500 : 4000,
  });
}

function requestDelete(project: ProjectSummary): void {
  projectToDelete.value = project;
  deleteNameDraft.value = "";
  deleteConfirmVisible.value = true;
}

async function confirmDelete(): Promise<void> {
  const target = projectToDelete.value;
  if (!target) return;
  deleting.value = true;
  try {
    const ok = await projectStore.deleteProject(target.id, deleteNameDraft.value);
    if (ok) {
      toast.add({
        severity: "info",
        summary: `Deleted ${target.name}`,
        life: 2500,
      });
    } else {
      toast.add({
        severity: "error",
        summary: "Delete failed",
        detail: projectStore.error || undefined,
        life: 4000,
      });
    }
  } finally {
    deleting.value = false;
    deleteConfirmVisible.value = false;
    projectToDelete.value = null;
    deleteNameDraft.value = "";
  }
}

function absoluteTimestamp(dateStr: string): string {
  return dateStr ? formatTimestamp(dateStr) : "";
}
</script>

<style scoped>
/*
  Zen pass: restrained ornament, generous whitespace, one accent used only
  for active state + focus rings + the single primary CTA. Type scale and
  spacing both step on consistent multiples so the page reads as a single
  rhythm, not a collage of components.
*/

.simplified-dashboard {
  display: flex;
  flex-direction: column;
  padding: 0 1rem;
  color: var(--text-color);
  font-size: 0.9375rem;
  line-height: 1.5;
}

:global(.content:has(.simplified-dashboard)) {
  background: var(--workspace-background);
}

/* Hero -------------------------------------------------------------- */

.hero-section {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 2rem;
  padding: 2.5rem 0 1rem;
  border-bottom: 1px solid var(--surface-border);
}

.hero-content h1 {
  font-size: 1.75rem;
  font-weight: 500;
  line-height: 1.2;
  letter-spacing: 0;
  margin: 0 0 0.5rem 0;
  /* Match `.tab-header h1` so the page title weight + height are
   * identical to every other tab. Hero layout otherwise stays distinct. */
  color: var(--ss-text);
}

.hero-subtitle {
  font-size: 0.9375rem;
  color: var(--text-color-secondary);
  margin: 0;
  max-width: 56ch;
}

.hero-actions {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  flex-shrink: 0;
}

.hero-section :deep(.hero-btn) {
  font-size: 0.9375rem;
  padding: 0.6rem 1.1rem;
  border-radius: 6px;
  box-shadow: none;
}

/* Current Project hairline strip ----------------------------------- */

.current-strip {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 1rem;
  padding: 0.9rem 0;
  border-bottom: 1px solid var(--surface-border);
}

.current-strip__main {
  display: flex;
  flex-direction: column;
  gap: 0.2rem;
  min-width: 0;
}

.current-strip__name {
  font-size: 1.125rem;
  font-weight: 500;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.current-strip__meta {
  display: flex;
  justify-content: flex-end;
  align-items: center;
  gap: 0.5rem;
  flex-shrink: 0;
}

.current-strip__time {
  color: var(--text-color-secondary);
  font-size: 0.875rem;
  font-variant-numeric: tabular-nums;
}

/* Projects section ------------------------------------------------- */

.projects-section {
  display: flex;
  flex-direction: column;
  gap: 1.25rem;
}

.archived-section {
  margin-top: 1.5rem;
  border-top: 1px solid var(--surface-border);
  padding-top: 1.5rem;
}

.archived-section .project-card {
  cursor: default;
}

.archive-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
}

.section-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-end;
  gap: 1rem;
}

.section-header h2 {
  font-size: 1.25rem;
  font-weight: 500;
  margin: 0;
  color: var(--text-color);
}

.muted-count {
  color: var(--text-color-secondary);
  font-size: 0.8125rem;
}

.filter-strip {
  display: flex;
}

.filter-input {
  width: 100%;
  max-width: 320px;
  background: transparent;
  border: 1px solid var(--surface-border);
  border-radius: 6px;
  padding: 0.5rem 0.75rem;
  font-size: 0.875rem;
  box-shadow: none;
}

.filter-input:focus {
  border-color: var(--primary-color);
  box-shadow: none;
  outline: none;
}

.projects-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(100%, 20rem), 1fr));
  gap: 1rem;
}

.project-card {
  min-width: 0;
  position: relative;
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
  padding: 1.1rem 1.25rem;
  background: var(--surface-card);
  border: 1px solid var(--surface-border);
  border-radius: 12px;
  cursor: pointer;
  transition: border-color 0.15s ease;
  user-select: none;
}

.project-card:hover {
  border-color: var(--text-color-secondary);
}

.project-open { padding: 0; border: 0; background: none; color: var(--text-color);
  font: inherit; font-weight: 500; text-align: left; cursor: pointer; }
.project-open::after { content: ''; position: absolute; inset: 0; }
.trash-btn { position: relative; z-index: 1; }
.project-open:focus-visible, .trash-btn:focus-visible {
  outline: 2px solid var(--primary-color); outline-offset: 3px;
}

/* Active state: a single 3px accent stripe at the leading edge, no fill. */
.project-card.active {
  border-color: var(--surface-border);
}

.project-card.active::before {
  content: "";
  position: absolute;
  left: 0;
  top: 0.5rem;
  bottom: 0.5rem;
  width: 3px;
  background: var(--primary-color);
  border-radius: 0 2px 2px 0;
}

.project-card-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 0.75rem;
}

.title-stack {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 0.2rem;
  min-width: 0;
}
.project-kind { font-size: 0.8rem; color: var(--text-color-secondary); }
/* The next step and last change close each card, so the card reads top to bottom. */
.project-card-foot {
  margin-top: auto;
  display: flex;
  justify-content: space-between;
  gap: 0.5rem;
  padding-top: 0.6rem;
  border-top: 1px solid var(--surface-border);
  font-size: 0.8rem;
  color: var(--text-color-secondary);
}

.title-stack .project-open {
  max-width: 100%;
  font-size: 1rem;
  font-weight: 500;
  white-space: normal;
  overflow-wrap: anywhere;
}

/* Quieter "Active" tag — the stripe carries most of the signal. */
.title-stack :deep(.p-tag) {
  background: transparent;
  border: 1px solid color-mix(in srgb, var(--primary-color) 35%, transparent);
  color: var(--primary-color);
  font-size: 0.6875rem;
  font-weight: 500;
  padding: 0.05rem 0.4rem;
}

.last-touched {
  color: var(--text-color-secondary);
  font-size: 0.8125rem;
  flex-shrink: 0;
  font-variant-numeric: tabular-nums;
}

.project-description {
  color: var(--text-color-secondary);
  margin: 0;
  font-size: 0.875rem;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  overflow-wrap: anywhere;
}

/* Metrics: text, separated by a thin middle-dot. No pills. */
.project-metrics {
  display: flex;
  flex-wrap: wrap;
  gap: 0;
  font-size: 0.8125rem;
  color: var(--text-color-secondary);
  margin-top: 0.25rem;
}

.project-metrics span {
  display: inline-flex;
  align-items: baseline;
  gap: 0.25rem;
}

.project-metrics span + span::before {
  content: "·";
  margin: 0 0.6rem;
  color: var(--surface-border);
}

.project-metrics strong {
  color: var(--text-color);
  font-weight: 500;
}

/* Empty / no-match state */

/* Shared bits */

.eyebrow {
  display: block;
  color: var(--text-color-secondary);
  font-size: 0.6875rem;
  font-weight: 600;
  letter-spacing: 0.06em;
  text-transform: uppercase;
}

/* New Analysis dialog ---------------------------------------------- */

.new-analysis {
  display: flex;
  flex-direction: column;
  gap: 1.25rem;
  /* Breathing room above the first content row so the dialog header's
     bottom border doesn't visually clip the starter card. */
  padding-top: 0.5rem;
}

.analysis-dataset-filter {
  padding: 0.9rem 1rem;
  border: 1px solid var(--surface-border);
  border-radius: 10px;
  background: color-mix(in srgb, var(--primary-color) 4%, var(--surface-card));
}

.analysis-dataset-filter label {
  font-weight: 600;
}

.analysis-dataset-filter small {
  color: var(--text-color-secondary);
}

.analysis-dataset-filter__control {
  width: 100%;
}
.dataset-import-notice { display: flex; align-items: center; flex-wrap: wrap; gap: 0.5rem; }

/* Blank Project starter — same visual language as TemplateGallery's
   template cards (border, radius, surface, internal layout), but laid
   out as a single horizontal strip so it reads as the first option. */
.starter-card {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 1rem;
  padding: 1rem 1.25rem;
  border: 1px solid var(--surface-border);
  border-radius: 12px;
  background: var(--surface-card);
}

.starter-card__body {
  display: flex;
  flex-direction: column;
  gap: 0.2rem;
  min-width: 0;
}

.starter-card__body h5 {
  margin: 0;
  font-size: 1rem;
  font-weight: 500;
}

.starter-card__body p {
  margin: 0;
  color: var(--text-color-secondary);
  font-size: 0.9375rem;
  line-height: 1.5;
}

.delete-confirm__body {
  margin: 0;
  font-size: 0.9375rem;
  color: var(--text-color);
  line-height: 1.5;
}

.delete-confirm__label {
  display: block;
  margin: 1rem 0 0.4rem;
  font-size: 0.875rem;
  font-weight: 600;
}

.delete-confirm__input {
  width: 100%;
}

/* Trash button on each project card. Hidden until the card is hovered
   or the trash button itself receives keyboard focus — keeps the grid
   visually quiet but still discoverable. */
.card-head-right {
  display: flex;
  align-items: center;
  gap: 0.6rem;
  flex-shrink: 0;
}

.trash-btn {
  background: transparent;
  border: none;
  padding: 0.25rem 0.4rem;
  color: var(--text-color-secondary);
  cursor: pointer;
  border-radius: 4px;
  transition:
    color 0.15s ease,
    background 0.15s ease;
  font: inherit;
  line-height: 1;
}

.trash-btn:hover {
  color: var(--primary-color);
  background: color-mix(in srgb, var(--primary-color) 10%, transparent);
}

.trash-btn:focus-visible {
  outline: 1px solid var(--primary-color);
  outline-offset: 2px;
}

.trash-btn i {
  font-size: 0.875rem;
}

@media (max-width: 600px) {
  .starter-card {
    flex-direction: column;
    align-items: flex-start;
    gap: 0.75rem;
  }
}

/* Responsive */

@media (max-width: 1100px) {
  .projects-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}

@media (max-width: 900px) {
  .hero-section {
    flex-direction: column;
    align-items: flex-start;
    gap: 1.5rem;
    padding-top: 1.5rem;
  }
  .hero-actions {
    width: 100%;
  }
  .hero-actions > * {
    flex: 1;
  }
  .current-strip {
    flex-direction: column;
    align-items: flex-start;
    gap: 0.5rem;
  }
}
</style>
