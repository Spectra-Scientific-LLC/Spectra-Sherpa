<template>
  <section class="models-content">
    <WorkspacePageHeader :title="runsTitle" :role="inspectedHeader?.role" :identity="runsIdentity" :actions="headerActionItems" />
    <WorkspaceState v-if="compareError" kind="error" :message="compareError" />

    <WorkspaceState v-if="!projectStore.currentProjectId" kind="empty" variant="page" message="No project selected.">
      <Button
        label="Go to Dashboard"
        icon="pi pi-arrow-right"
        iconPos="right"
        class="p-button-text p-button-sm"
        @click="router.push('/dashboard')"
      />
    </WorkspaceState>

    <template v-else>
      <WorkspaceTabs v-model="activeTabId" :tab-ids="MODEL_SUBSCOPES">
        <TabPanel header="History">
          <WorkspaceState v-if="runsStore.loadError" kind="error" :message="runsStore.loadError">
            <Button label="Retry" @click="refreshRuns" />
          </WorkspaceState>
          <WorkspaceState
            v-if="runsStore.runsLoading && runsStore.runs.length === 0"
            kind="loading"
            variant="page"
            message="Loading runs…"
          />

          <WorkspaceState
            v-else-if="runsStore.runs.length === 0 && runKindFilter === 'all' && runOffset === 0"
            kind="empty"
            variant="page"
            icon="pi pi-bookmark"
            message="No saved runs yet."
          />

          <div v-else class="run-history-panel">
            <div class="run-history-toolbar">
              <div class="run-kind-filter">
                <label for="run-kind-filter">Kind</label>
                <Dropdown
                  id="run-kind-filter"
                  v-model="runKindFilter"
                  :options="runKindOptions"
                  optionLabel="label"
                  optionValue="value"
                  class="run-kind-dropdown"
                />
              </div>
              <Button v-if="usedModelFilter" label="Clear model filter" icon="pi pi-times" text @click="clearModelFilter" />
            </div>

            <DataTable
              v-model:selection="selectedRows"
              :value="historyRows"
              dataKey="id"
              stripedRows
              size="small"
              :loading="runsStore.runsLoading"
              :sortField="runSortField"
              :sortOrder="runSortOrder === 'asc' ? 1 : -1"
              class="runs-table"
              paginator
              lazy
              :rows="50"
              :first="runOffset"
              :totalRecords="runsStore.total"
              @page="changeRunPage"
              @sort="changeRunSort"
            >
              <template #empty>
                <div class="object-empty">No runs match this filter.</div>
              </template>
              <Column selectionMode="multiple" headerStyle="width: 3rem" :pt="{ rowCheckbox: runSelectionAccessibility }" />

              <Column field="name" header="Run" sortable style="min-width: 220px">
                <template #body="{ data }">
                  <div class="run-name-cell" :class="{ 'lineage-child': useHistoryLineage && visibleHistoryParents.has(data.id) }">
                    <Button :label="runIdentityLabel(data)" class="p-button-link p-button-sm" @click="inspectRun(data.id)" />
                    <RetainedRunMapLink :run-id="data.id" :project-id="projectStore.currentProjectId" />
                    <Tag
v-if="data.developmentLeader" severity="info"
                      :value="`Lowest RMSECV · ${data.developmentLeader.target}`"
                      :title="`RMSECV ${data.developmentLeader.rmsecv.toFixed(3)} ${data.developmentLeader.units} across ${data.developmentLeader.compared_runs} comparable runs`" />
                    <small v-if="historyParent(data) != null">
                      {{ data.lineage?.is_held_out_evaluation ? 'Development' : 'Fitted' }}
                      · <button type="button" class="lineage-link" @click="inspectRun(historyParent(data)!)">Run #{{ historyParent(data) }}</button>
                    </small>
                  </div>
                </template>
              </Column>

              <Column field="status" header="Status" sortable style="width: 100px">
                <template #body="{ data }">
                  <Tag
                    :severity="statusSeverity(data.status)"
                    :value="data.status"
                    class="status-tag"
                  />
                </template>
              </Column>

              <Column field="run_kind" header="Role" sortable style="width: 140px">
                <template #body="{ data }">
                  <Tag
                    :value="formatRunKind(data.run_kind, data.lineage)"
                    severity="secondary"
                    class="kind-tag"
                  />
                </template>
              </Column>

              <Column header="Produces" style="width: 105px">
                <template #body="{ data }">
                  <Tag
                    v-if="data.run_kind === 'training' && (data.produced_artifact_uids?.length || 0) > 0"
                    :value="`${data.produced_artifact_uids.length} ${data.produced_artifact_uids.length === 1 ? 'model' : 'models'}`"
                    severity="success"
                    class="artifact-produced-tag"
                  />
                  <span v-else class="muted-dash">—</span>
                </template>
              </Column>

              <Column field="executed_at" header="Executed" sortable style="width: 150px">
                <template #body="{ data }">
                  <span class="timestamp" :title="data.executed_at">
                    <RelativeTime :value="data.executed_at" />
                  </span>
                </template>
              </Column>

              <Column header="Labels" style="width: 180px">
                <template #body="{ data }">
                  <LabelChips
                    :modelValue="data.labels || []"
                    @update:model-value="(labels: string[]) => handleUpdateLabels(data.id, labels)"
                  />
                </template>
              </Column>

              <Column v-if="runsStore.runs.some(run => run.attempted_artifact_uids?.length)" header="Uses" style="min-width: 100px">
                <template #body="{ data }">
                  <span v-if="data.attempted_artifact_uids?.length">{{ data.attempted_artifact_uids.length }} {{ data.attempted_artifact_uids.length === 1 ? 'model' : 'models' }}</span>
                  <span v-else class="muted-dash">—</span>
                </template>
              </Column>

              <Column header="More" style="width: 60px">
                <template #body="{ data }">
                  <RowActions
:subject="runIdentityLabel(data)" :actions="[
                    { label: 'Delete run', icon: 'pi pi-trash', danger: true, command: () => confirmDelete(data) },
                  ]" />
                </template>
              </Column>
            </DataTable>
          </div>
        </TabPanel>

        <TabPanel header="Inspect">
          <RunDetailContent v-if="activeTab === TAB_INSPECT && route.params?.runId" ref="inspectContent" menu-only @renamed="refreshRuns" />
          <section v-if="inspectedIdentity && route.query.view === 'provenance'" class="run-identifiers" aria-label="Identifiers">
            <h2>Identifiers</h2>
            <dl>
              <dt>Run</dt><dd>{{ inspectedIdentity.runId }}</dd>
              <dt>Workflow SHA-256</dt><dd>{{ inspectedIdentity.workflowSha || 'Not recorded' }}</dd>
              <dt>Build SHA-1</dt><dd>{{ inspectedIdentity.buildSha || 'Not recorded' }}</dd>
            </dl>
            <Button
label="Copy run identity" icon="pi pi-copy" outlined
              :disabled="!inspectedIdentity.workflowSha && !inspectedIdentity.buildSha" @click="copyRunIdentity" />
          </section>
          <WorkspaceState v-if="latestInspectionLoading && !route.params?.runId" kind="loading" variant="page" message="Opening the latest run…" />
          <WorkspaceState v-else-if="!route.params?.runId" :kind="latestInspectionError ? 'error' : 'empty'" variant="page" :message="latestInspectionError || 'Choose a run in History.'">
            <Button label="Open History" icon="pi pi-arrow-left" class="p-button-text" @click="activeTabId = 'run_history'" />
          </WorkspaceState>
        </TabPanel>
        <TabPanel header="Compare">
          <WorkspaceState v-if="runsStore.comparisonLoading" kind="loading" variant="page" message="Reading retained runs and checking comparable samples, validation roles and units…" />
          <EvidenceComparisonView v-else-if="typeof route.query.evidence === 'string' && projectStore.currentProjectId" :project-id="projectStore.currentProjectId" :encoded-references="route.query.evidence" />
          <ComparisonPanel
            v-else-if="runsStore.comparison"
            :runs="runsStore.comparison.runs"
            :metric-keys="runsStore.comparison.metric_keys"
            :diff="runsStore.comparison.diff"
            :rankable-metrics="runsStore.comparison.rankable_metric_keys"
            :scientific-comparison="runsStore.comparison.scientific_comparison"
            @back="changeComparedRuns" :show-toolbar="false"
          />
          <section v-else class="compare-picker" aria-label="Choose runs to compare">
            <WorkspaceState v-if="runsStore.compareCandidatesError && !runsStore.compareCandidates.length" kind="error" :message="runsStore.compareCandidatesError">
              <Button label="Retry" class="p-button-text p-button-sm" @click="loadCompareCandidates()" />
            </WorkspaceState>
            <WorkspaceState v-else-if="runsStore.compareCandidatesTotal === null" kind="loading" message="Loading the project's runs…" />
            <WorkspaceState v-else-if="!runsStore.compareCandidates.length" kind="empty" variant="page" message="No saved runs in this project yet." />
            <template v-else>
              <p>Choose 2–10 saved runs.</p>
              <ul>
                <li v-for="run in runsStore.compareCandidates" :key="run.id">
                  <label>
                    <input type="checkbox" :aria-label="`Select ${runIdentityLabel(run)}`" :checked="runsStore.selectedRunIds.has(run.id)" @change="runsStore.toggleRunSelection(run.id)" />
                    <span>{{ runIdentityLabel(run) }}</span>
                    <small>{{ formatRunKind(run.run_kind, run.lineage) }} · <RelativeTime :value="run.executed_at" /></small>
                  </label>
                </li>
              </ul>
              <p v-if="runsStore.compareCandidatesError" role="alert">{{ runsStore.compareCandidatesError }}</p>
              <Button
v-if="runsStore.compareCandidates.length < runsStore.compareCandidatesTotal"
                :label="`Load older runs (${runsStore.compareCandidates.length} of ${runsStore.compareCandidatesTotal} shown)`"
                class="p-button-text p-button-sm" :loading="runsStore.compareCandidatesLoading" @click="loadCompareCandidates(true)" />
            </template>
          </section>
        </TabPanel>

        <TabPanel header="Models">
          <WorkspaceState v-if="loading" kind="loading" message="Loading models…" />
          <WorkspaceState v-if="error" kind="error" :message="error"><Button label="Retry" @click="loadModels" /></WorkspaceState>
          <Panel v-model:collapsed="localModelsCollapsed" header="Local Model History" toggleable class="model-section">
          <div class="artifact-toolbar">
            <InputText
              v-model="artifactSearch"
              placeholder="Search models"
              class="artifact-search"
            />
            <span class="artifact-count">
              {{ selectedArtifactUidList.length }} selected
            </span>
            <Button icon="pi pi-chevron-left" class="p-button-text p-button-sm" aria-label="Previous models" :disabled="modelOffset === 0 || loading" @click="changeModelPage(-50)" />
            <Button icon="pi pi-chevron-right" class="p-button-text p-button-sm" aria-label="Next models" :disabled="!moreModels || loading" @click="changeModelPage(50)" />
            <Button
              v-if="!isDemoMode || privatePredictionAllowed"
              :label="isLocalApplication ? 'Make Application' : 'Review for promotion'"
              icon="pi pi-check"
              class="p-button-text p-button-sm"
              :disabled="selectedArtifactUidList.length === 0 || makingApplication"
              @click="markSelectedDeployReady"
            />
          </div>

          <div v-if="filteredModels.length" class="object-list">
            <div
              v-for="model in filteredModels"
              :key="model.artifact_uid"
              class="object-row"
              :class="{ active: selectedModel?.artifact_uid === model.artifact_uid }"
              @click="toggleSelect(model)"
            >
              <input
                type="checkbox"
                class="artifact-checkbox"
                :checked="selectedArtifactUids.has(model.artifact_uid)"
                :aria-label="`Select ${model.display_name || model.name}`"
                @click.stop="toggleArtifactSelection(model.artifact_uid)"
                @keydown.stop
              />
              <span class="dot ready"></span>
              <div class="object-row__main">
                <Button :label="model.display_name || model.name" class="p-button-link p-button-sm" @click.stop="toggleSelect(model)" />
                <small>{{ modelSubtitle(model) }}</small>
              </div>
              <span class="object-row__time" :title="absoluteTimestamp(model.updated_at)">
                <RelativeTime :value="model.updated_at" />
              </span>
            </div>
          </div>

          <p v-else-if="!loading && !error" class="object-empty">No saved models match this project/search.</p>

          <!-- Selected model detail panel — appears inline under the
               list once a row is clicked. Same vocabulary as Data's
               inspect view: small dl of stats. -->
          <section v-if="selectedModel" id="selected-model-detail" class="detail-section" aria-label="Selected model" tabindex="-1">
            <header class="detail-head">
              <div class="detail-title">
                <span class="eyebrow">Selected model</span>
                <div class="artifact-name-edit">
                  <InputText v-model="selectedModelNameDraft" class="artifact-name-input" aria-label="Model name" :disabled="isDemoMode" />
                  <Button
                    v-if="!isDemoMode"
                    label="Rename"
                    class="p-button-sm p-button-text"
                    :disabled="!selectedModelNameDraft.trim()"
                    @click="renameSelectedModel"
                  />
                </div>
              </div>
              <div class="detail-actions">
                <ContextualActions v-if="activeTab === TAB_MODELS && selectedModelActionContext" :context="selectedModelActionContext" />
                <Button
                  v-if="!isDemoMode || privatePredictionAllowed"
                  :label="selectedModel.is_deploy_ready ? 'Withdraw deploy-ready' : isLocalApplication ? 'Make Application' : 'Review for promotion'"
                  :icon="selectedModel.is_deploy_ready ? 'pi pi-check' : 'pi pi-circle'"
                  class="p-button-sm p-button-text"
                  :disabled="makingApplication"
                  @click="toggleSelectedDeployReady"
                />
                <Button
                  v-if="selectedModel.is_deploy_ready && selectedModel.workflow_version_id && !selectedModelActionContext"
                  label="Open Deploy"
                  icon="pi pi-external-link"
                  class="p-button-sm p-button-text"
                  @click="openSelectedModelDeploy()"
                />
              </div>
            </header>

            <dl class="detail-grid" aria-label="Summary">
              <div>
                <dt>Type</dt>
                <dd>{{ selectedModel.model_type }}</dd>
              </div>
              <div>
                <dt>Features</dt>
                <dd>{{ selectedModel.n_features }}</dd>
              </div>
              <div>
                <dt>Components</dt>
                <dd>{{ selectedModel.n_components ?? "—" }}</dd>
              </div>
              <div>
                <dt>Created</dt>
                <dd><RelativeTime :value="selectedModel.created_at" /></dd>
              </div>
              <div>
                <dt>Updated</dt>
                <dd><RelativeTime :value="selectedModel.updated_at" /></dd>
              </div>
            </dl>
            <section class="model-lineage" aria-label="Model lineage">
              <h3>Lineage</h3>
              <dl class="detail-grid">
                <div>
                  <dt>Fitted</dt>
                  <dd>
                    <Button
v-if="selectedModel.source_run_id != null" class="p-button-link p-button-sm" label="Open source run"
                      @click="inspectRun(selectedModel.source_run_id)" />
                    <span v-else>Source run not recorded</span>
                  </dd>
                </div>
                <div>
                  <dt>Held-out</dt>
                  <dd v-if="artifactRunLineage?.is_held_out_evaluation">
                    <Button
class="p-button-link p-button-sm" :label="`Run #${selectedModel.source_run_id}`"
                      @click="inspectRun(selectedModel.source_run_id!)" />
                  </dd>
                  <dd v-else-if="artifactRunLineage?.held_out_run_ids?.length">
                    <Button
v-for="id in artifactRunLineage.held_out_run_ids" :key="id" class="p-button-link p-button-sm"
                      :label="`Run #${id}`" @click="inspectRun(id)" />
                  </dd>
                  <dd v-else>—</dd>
                </div>
                <div>
                  <dt>Applied</dt>
                  <dd><Button label="Application runs" class="p-button-link p-button-sm" @click="showModelApplications(selectedModel.artifact_uid)" /></dd>
                </div>
              </dl>
            </section>

            <details class="run-identifiers">
              <summary>Provenance</summary>
              <dl class="detail-grid">
                <div>
                  <dt>Source run</dt><dd>{{ selectedModel.source_run_id ?? "—" }}</dd>
                  <RetainedRunMapLink :run-id="selectedModel.source_run_id" :project-id="projectStore.currentProjectId" />
                </div>
                <div><dt>Source workflow</dt><dd>{{ selectedModel.workflow_id ?? "—" }}</dd></div>
                <div><dt>Source node</dt><dd>{{ selectedModel.node_id ?? "—" }}</dd></div>
              </dl>
              <Button label="Copy metadata" class="p-button-text p-button-sm" @click="copySelectedModel" />
            </details>

            <div v-if="selectedModelMetricRows.length" class="detail-metrics" role="group" aria-label="Performance">
              <span class="detail-subhead">Performance</span>
              <div class="detail-metrics__chips">
                <span
                  v-for="row in selectedModelMetricRows"
                  :key="row.key"
                  class="metric-chip"
                >
                  <span class="metric-chip__label">{{ row.label }}</span>
                  <span class="metric-chip__value" :title="row.exact === undefined ? undefined : String(row.exact)">{{ row.value }}</span>
                </span>
              </div>
            </div>
            <ReferenceQualityCard
              v-if="['pls', 'plsda'].includes(selectedModel.model_type)"
              :evidence="selectedReferenceEvidence"
              :calibration-rows="selectedReferenceFitRows"
              :unavailable-reason="selectedReferenceError"
            />
            <section v-if="artifactComponentSummary" aria-label="Saved model component evidence">
              <ModelSummaryCard
:summary="artifactComponentSummary" :can-edit-selection="Boolean(selectedModel.workflow_id)" evidence-subset
                @edit-selection="openSelectedModelWorkflow" />
              <p class="detail-note">Component evidence comes from the source run.</p>
            </section>
            <p v-else-if="artifactComponentMessage" class="detail-note" role="note">{{ artifactComponentMessage }}</p>

            <SavedModelDiagnostics
              v-if="projectStore.currentProjectId && selectedModel.node_id && ['pca', 'pls'].includes(selectedModel.model_type)"
              :artifact-uid="selectedModel.artifact_uid"
              :project-id="projectStore.currentProjectId"
              :workflow-id="selectedModel.workflow_id"
              :node-id="selectedModel.node_id"
              @open-workflow="openSelectedModelWorkflow"
            />
            <SavedPlsdaDiagnostics
              v-if="projectStore.currentProjectId && selectedModel.node_id && selectedModel.model_type === 'plsda'"
              :artifact-uid="selectedModel.artifact_uid"
              :project-id="projectStore.currentProjectId"
              :workflow-id="selectedModel.workflow_id"
              :node-id="selectedModel.node_id"
              @open-workflow="openSelectedModelWorkflow"
            />

            <SavedModelQualification
              v-if="projectStore.currentProjectId && selectedModel.model_type === 'pls'"
              show-validity
              :key="selectedModel.artifact_uid"
              :artifact-uid="selectedModel.artifact_uid"
              :project-id="projectStore.currentProjectId"
              :workflow-id="selectedModel.workflow_id"
              :run-id="selectedModel.source_run_id"
              @changed="modelOverviewRevision++"
            />
            <MethodHelp v-else topic="qualification" label="Model qualification" />
          </section>
          </Panel>
          <Panel header="Saved Models" toggleable collapsed class="model-section">
            <SavedModelProjectTable
              v-if="projectStore.currentProjectId"
              :project-id="projectStore.currentProjectId"
              :refresh-key="modelOverviewRevision"
              @select="selectOverviewModel"
            />
          </Panel>
          <QualificationApplications
            class="model-section"
            v-if="projectStore.currentProjectId"
            :project-id="projectStore.currentProjectId"
            :review-workflow-id="Number(route.query.review_workflow) || undefined"
          />
        </TabPanel>

        <TabPanel header="Batch">
          <BatchRunTab
            :artifacts="models"
            @completed="handleBatchCompleted"
            @compare="compareBatchRuns"
          />
        </TabPanel>
      </WorkspaceTabs>
    </template>

    <ModelPromotionReview
      v-if="!isLocalApplication && promotionQueue.length"
      :key="promotionQueue[0]"
      :artifact-uid="promotionQueue[0]"
      :project-id="projectStore.currentProjectId"
      @close="promotionQueue = []"
      @confirmed="promotionConfirmed"
    />
    <Dialog
      v-model:visible="showSaveDialog"
      header="Save Execution Run"
      :modal="true"
      :style="{ width: '450px' }"
    >
      <div class="save-form">
        <div class="form-field">
          <label for="run-name">Run Name</label>
          <InputText
            id="run-name"
            v-model="saveRunName"
            placeholder="e.g. Baseline - SNV + 3 comp"
            class="w-full"
          />
        </div>
        <div class="form-field">
          <label for="run-notes">Notes (optional)</label>
          <Textarea
            id="run-notes"
            v-model="saveRunNotes"
            rows="3"
            placeholder="Describe what changed or why this run matters."
            class="w-full"
          />
        </div>
      </div>
      <template #footer>
        <Button
          label="Cancel"
          class="p-button-text"
          @click="showSaveDialog = false"
        />
        <Button
          label="Save Run"
          icon="pi pi-check"
          :loading="saving"
          :disabled="!saveRunName.trim()"
          @click="handleSaveRun"
        />
      </template>
    </Dialog>

  </section>
</template>

<script setup lang="ts">
import { navigationTab } from "@/router/legacyRoutes";
import MethodHelp from "@/components/MethodHelp.vue";
import RelativeTime from "@/components/RelativeTime.vue";
import { formatMetricValue } from "@/utils/format";
import { readRememberedTab, writeRememberedTab } from "@/utils/rememberedTab";
import { metricDisplayName } from "@/utils/metricNames";
import QualificationApplications from "../deploy/QualificationApplications.vue";
import { regressionMetricPresentation, regressionMetricQualification } from "@/utils/regressionMetricPresentation";
/* eslint-disable @typescript-eslint/no-explicit-any -- run history payloads contain flexible backend metric snapshots. */
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useWorkspaceNavigation } from "@/composables/useWorkspaceNavigation";
import { useRoute, useRouter } from "vue-router";
import Button from "primevue/button";
import Column from "primevue/column";
import DataTable from "primevue/datatable";
import Dialog from "primevue/dialog";
import Dropdown from "primevue/dropdown";
import InputText from "primevue/inputtext";
import Panel from "primevue/panel";
import TabPanel from "primevue/tabpanel";
import WorkspaceTabs from "@/components/workspace/WorkspaceTabs.vue";
import Tag from "primevue/tag";
import Textarea from "primevue/textarea";
import { useToast } from "primevue/usetoast";
import api from "@/api/client";
import LabelChips from "@/components/LabelChips.vue";
import WorkspaceState from "@/components/workspace/WorkspaceState.vue";
import ContextualActions from "@/components/ContextualActions.vue";
import type { HostActionContext } from "@/extension-contract/v1";
import WorkspacePageHeader from "@/components/workspace/WorkspacePageHeader.vue";
import RowActions from "@/components/RowActions.vue";
import { navigationRegistry } from "@/navigation/workspace";
import type { NavPrimaryAction } from "@/extension-contract/navigation-v1";
import { focusSection } from "@/lib/sherpaAttention";
import { useAdvisorStore } from "@/stores/advisor";
import { useProjectStore } from "@/stores/project";
import { useRunsStore } from "@/stores/runs";
import type { RunSortField, RunSortOrder } from "@/stores/runs";
import { useWorkflowStore } from "@/stores/workflow";
import { getErrorMessage } from "@/utils/errors";
import { downloadJson } from "@/utils/download";
import BatchRunTab from "@/views/experiments/BatchRunTab.vue";
import RetainedRunMapLink from "@/components/results/RetainedRunMapLink.vue";
import RunDetailContent from "./RunDetailContent.vue";
import ModelSummaryCard from "@/components/ModelSummaryCard.vue";
import SavedModelDiagnostics from "@/components/SavedModelDiagnostics.vue";
import SavedPlsdaDiagnostics from "@/components/SavedPlsdaDiagnostics.vue";
import ModelPromotionReview from "@/components/ModelPromotionReview.vue";
import SavedModelProjectTable from "@/components/SavedModelProjectTable.vue";
import SavedModelQualification from "@/components/SavedModelQualification.vue";
import ReferenceQualityCard from "@/components/ReferenceQualityCard.vue";
import { buildModelSummary, type ModelSummary as ScientificModelSummary } from "@/utils/modelSummary";
import { readReferenceEvidence } from "@/utils/referenceQuality";
import EvidenceComparisonView from "@/components/EvidenceComparisonView.vue";
import ComparisonPanel from "@/views/experiments/ComparisonPanel.vue";
import type { ExecutionRunSummary, ReferenceValueEvidence, RunLineage, RunListItem } from "@/types";
import { runIdentityLabel } from "@/utils/runIdentityLabel";
import { useAuthStore } from "@/stores/auth";
import { useDemoMode } from "@/composables/useDemoMode";
import { useAppConfig } from "@/composables/useAppConfig";
import { useScopedRequest } from "@/composables/useScopedRequest";
import { confirmAction } from "@/composables/useConfirmAction";

interface ModelSummary {
  artifact_uid: string;
  name: string;
  display_name?: string | null;
  model_type: string;
  n_features: number;
  n_components: number | null;
  project_id: number | null;
  workflow_id: number | null;
  workflow_version_id?: number | null;
  source_run_id?: number | null;
  training_dataset_id?: number | null;
  node_id?: string | null;
  metrics?: Record<string, unknown> | null;
  is_deploy_ready?: boolean;
  tags?: string[];
  created_at: string;
  updated_at: string;
}

const router = useRouter();
const route = useRoute();
const toast = useToast();
const authStore = useAuthStore();
const projectStore = useProjectStore();
const runsStore = useRunsStore();
const compareError = ref("");
const workflowStore = useWorkflowStore();
const advisorStore = useAdvisorStore();
const { isDemoMode } = useDemoMode();
const { appMode, siteProfile } = useAppConfig();
const isLocalApplication = computed(() => appMode?.value === "local");
const isHostedPro = computed(() => appMode?.value === "enterprise" && siteProfile?.value === "pro");
const privatePredictionAllowed = ref(false);
watch(
  () => [authStore.user?.id, projectStore.currentProjectId],
  async (_, __, onCleanup) => {
    privatePredictionAllowed.value = false;
    const controller = new AbortController();
    onCleanup(() => controller.abort());
    try {
      const { data } = await api.get('/deploy/capabilities', { signal: controller.signal });
      if (!controller.signal.aborted) privatePredictionAllowed.value = data.privateBatchUpload === true;
    } catch { /* A missing capability keeps model mutation closed in demo. */ }
  },
  { immediate: true },
);
const inspectContent = ref<InstanceType<typeof RunDetailContent> | null>(null);
const inspectedIdentity = computed(() => {
  const identity = inspectContent.value?.retainedIdentity;
  return activeTab.value === TAB_INSPECT && identity
    && identity.runId === Number(route.params.runId)
    && identity.projectId === projectStore.currentProjectId
    && (route.query.project == null || Number(route.query.project) === projectStore.currentProjectId)
    ? identity : null;
});
async function copyRunIdentity() {
  const identity = inspectedIdentity.value;
  if (!identity || (!identity.workflowSha && !identity.buildSha)) return;
  try {
    await navigator.clipboard.writeText([
      `Run #${identity.runId}`,
      `Workflow SHA-256: ${identity.workflowSha || 'Not recorded'}`,
      `Build SHA-1: ${identity.buildSha || 'Not recorded'}`,
    ].join('\n'));
    if (inspectedIdentity.value === identity) toast.add({ severity: 'success', summary: 'Run identity copied', life: 2500 });
  } catch {
    if (inspectedIdentity.value === identity) toast.add({ severity: 'error', summary: 'Copy failed', life: 2500 });
  }
}
const inspectedHeader = computed(() => inspectedIdentity.value ? inspectContent.value?.retainedHeader : undefined);
const headerActionItems = computed(() => [
  ...(activeTab.value === TAB_INSPECT ? inspectContent.value?.headerActions || [] : []),
  ...(activeTab.value === TAB_RUN_HISTORY && runsStore.selectedCount ? [{
    label: "Download selected runs", icon: "pi pi-download",
    loading: projectStore.currentProjectId != null && projectStore.exportingProjectIds.includes(projectStore.currentProjectId),
    command: downloadProjectWithRuns,
  }] : []),
  ...(activeTab.value === TAB_COMPARE && runsStore.comparison ? [{
    label: "Change runs", icon: "pi pi-pencil", command: changeComparedRuns,
  }] : []),
  ...(activeTab.value === TAB_RUN_HISTORY ? [{
    label: "Export history", icon: "pi pi-download",
    disabled: runsStore.runs.length === 0, command: exportRunHistory,
  }] : []),
]);

const models = ref<ModelSummary[]>([]);
const modelOverviewRevision = ref(0);
const selectedModel = ref<ModelSummary | null>(null);
const selectedModelActionContext = computed<HostActionContext | null>(() => {
  const model = selectedModel.value;
  const projectId = projectStore.currentProjectId;
  if (!model?.source_run_id || projectId == null) return null;
  return { surface: "model", projectId, runId: model.source_run_id, artifactUid: model.artifact_uid };
});
const localModelsCollapsed = ref(false);
const selectedReferenceEvidence = ref<ReferenceValueEvidence | null>(null);
const selectedReferenceFitRows = ref<number | null>(null);
const selectedReferenceError = ref<string | null>(null);
let referenceEvidenceRequest = 0;
watch(
  () => [selectedModel.value?.artifact_uid, projectStore.currentProjectId] as const,
  async () => {
    const request = ++referenceEvidenceRequest;
    selectedReferenceEvidence.value = null;
    selectedReferenceFitRows.value = null;
    selectedReferenceError.value = null;
    const uid = selectedModel.value?.artifact_uid;
    const projectId = projectStore.currentProjectId;
    if (!uid || !projectId || !['pls', 'plsda'].includes(selectedModel.value?.model_type ?? '')) return;
    try {
      const { data } = await api.get<{ manifest: Record<string, unknown> }>(
        `/models/${encodeURIComponent(uid)}/inspect`,
      );
      if (request !== referenceEvidenceRequest || projectId !== projectStore.currentProjectId) return;
      selectedReferenceEvidence.value = readReferenceEvidence(data.manifest.reference_value_evidence);
      const context = data.manifest.reference_fit_context;
      const rows = context && typeof context === 'object' && !Array.isArray(context)
        ? (context as Record<string, unknown>).calibration_rows : null;
      selectedReferenceFitRows.value = typeof rows === 'number' && Number.isSafeInteger(rows) && rows >= 0 ? rows : null;
    } catch {
      if (request === referenceEvidenceRequest) selectedReferenceError.value = 'Saved model reference evidence could not be verified.';
    }
  },
  { immediate: true },
);
const artifactRunLineage = ref<RunLineage | null>(null);
const artifactComponentSummary = ref<ScientificModelSummary | null>(null);
const artifactComponentMessage = ref("");
let artifactEvidenceRequest = 0;
watch(
  () => [selectedModel.value?.artifact_uid, selectedModel.value?.source_run_id, selectedModel.value?.node_id,
    projectStore.currentProjectId] as const,
  async () => {
    const request = ++artifactEvidenceRequest;
    artifactRunLineage.value = null;
    artifactComponentSummary.value = null;
    artifactComponentMessage.value = "";
    const model = selectedModel.value;
    const projectId = projectStore.currentProjectId;
    if (!model || !projectId || !model.source_run_id || !model.node_id) return;
    try {
      const run = await api.get<{ lineage?: RunLineage | null; evidence: { outputs: Record<string, Record<string, { state?: string; storage?: string }>> } }>(
        `/runs/${model.source_run_id}/evidence`, { params: { project_id: projectId } },
      );
      if (request !== artifactEvidenceRequest) return;
      artifactRunLineage.value = run.data.lineage ?? null;
      const entry = run.data.evidence.outputs[model.node_id]?.component_curve;
      if (entry?.state !== "exact" || !entry.storage) {
        artifactComponentMessage.value = "This model predates retained component-selection evidence; inspect or rerun its source workflow.";
        return;
      }
      const curvePort = "component_curve";
      const response = await api.get<{ value: unknown }>(
        `/runs/${model.source_run_id}/outputs/${encodeURIComponent(model.node_id)}/${curvePort}`,
        { params: { project_id: projectId } },
      );
      if (request !== artifactEvidenceRequest) return;
      const value = response.data.value;
      const schema = typeof value === "object" && value != null && "schema_version" in value
        ? (value as { schema_version: unknown }).schema_version : null;
      const nodeType = schema === "spectrasherpa-pls-component-curve/1" ? "model.fitted_pls"
        : schema === "spectrasherpa-pca-component-curve/1" ? "model.pca"
        : schema === "spectrasherpa-plsda-component-curve/1" ? "classification.plsda" : null;
      if (!nodeType) throw new Error("Unsupported component evidence schema");
      const built = buildModelSummary(
        { nodes: [{ node_id: model.node_id, node_type: nodeType, parameters: {} }], edges: [] }, null,
        [{ source: { nodeId: model.node_id, port: "component_curve", kind: "component_selection" }, value }],
      );
      if (!built.componentSelection && !built.pcaComponentSelection && !built.plsdaComponentSelection) {
        throw new Error("Retained component evidence is malformed");
      }
      artifactComponentSummary.value = built;
    } catch {
      if (request === artifactEvidenceRequest) artifactComponentMessage.value = "Component evidence could not be read from the source run.";
    }
  },
  { immediate: true },
);
function openSelectedModelWorkflow() {
  if (!selectedModel.value?.workflow_id || !projectStore.currentProjectId) return;
  void router.push({ path: "/workflow", query: {
    project_id: projectStore.currentProjectId, workflow_id: selectedModel.value.workflow_id,
  } });
}
async function openSelectedModelDeploy(signal?: AbortSignal): Promise<void> {
  const model = selectedModel.value;
  const projectId = projectStore.currentProjectId;
  const actor = authStore.user?.id;
  const revision = authStore.sessionRevision;
  if (!model?.is_deploy_ready || !model.workflow_version_id || projectId == null || signal?.aborted) return;
  let applicationHandle: string | undefined;
  if (!isHostedPro.value) {
    try {
      const { data } = await api.get<Array<{ handle?: string; model_artifact_uid?: string }>>(
        "/deploy/applications",
        { params: { project_id: projectId }, signal },
      );
      applicationHandle = data.find((item) => item.model_artifact_uid === model.artifact_uid)?.handle;
    } catch {
      // Older Workbenches do not expose the release registry; Deploy resolves
      // the legacy artifact query during the rolling-upgrade window.
    }
  }
  if (signal?.aborted || selectedModel.value !== model || projectStore.currentProjectId !== projectId
    || authStore.user?.id !== actor || authStore.sessionRevision !== revision) return;
  await router.push({
    path: "/deploy",
    query: {
      artifact: model.artifact_uid,
      ...(applicationHandle ? { application: applicationHandle } : {}),
      project: projectId,
    },
  });
}
const selectedModelNameDraft = ref("");
const selectedArtifactUids = ref<Set<string>>(new Set());
const artifactSearch = ref("");
const runKindFilter = ref("all");
let restoringRunList = true;
const loading = ref(false);
const error = ref<string | null>(null);
const showSaveDialog = ref(false);
const saveDialogRunId = ref<number | null>(null);
const saveRunName = ref("");
const saveRunNotes = ref("");
const saving = ref(false);
let artifactSearchTimer: ReturnType<typeof window.setTimeout> | null = null;

const TAB_RUN_HISTORY = 0;
const TAB_INSPECT = 1;
const TAB_COMPARE = 2;
const TAB_MODELS = 3;
const TAB_BATCH = 4;
const RUNS_ACTIVE_TAB_PREFIX = "spectra_sherpa_runs_active_tab_v4";
const MODEL_SUBSCOPES = ["run_history", "inspect", "compare", "models", "batch"] as const;
const MODEL_SUBSCOPE_TITLES: Record<(typeof MODEL_SUBSCOPES)[number], string> = {
  run_history: "History",
  inspect: "Inspect",
  compare: "Compare",
  models: "Models",
  batch: "Batch",
};
const activeTab = ref(TAB_RUN_HISTORY);
const inspectedRunId = ref<string | null>(null);
const activeTabId = computed({
  get: () => MODEL_SUBSCOPES[activeTab.value] ?? "run_history",
  set: (id: string) => {
    const index = MODEL_SUBSCOPES.indexOf(id as typeof MODEL_SUBSCOPES[number]);
    if (index < 0) return;
    activeTab.value = index;
    const query = { ...route.query };
    delete query.tab;
    query.section = id;
    delete query.run;
    delete query.node;
    delete query.view;
    delete query.presentation;
    delete query.output;
    if (id !== "models") delete query.artifact;
    if (id === "inspect" && !inspectedRunId.value) {
      void openLatestInspection(query);
      return;
    }
    void router.push({ path: id === 'inspect' && inspectedRunId.value ? `/runs/${inspectedRunId.value}` : '/runs', query });
  },
});
const runOffset = ref(0);
const runSortField = ref<RunSortField>("executed_at");
const runSortOrder = ref<RunSortOrder>("desc");
const usedModelFilter = ref<string | undefined>();
const modelOffset = ref(0);
const moreModels = ref(false);
let modelsRequest = 0;
let overviewSelectionRequest = 0;

function runsActiveTabStorageKey(): string {
  return `${RUNS_ACTIVE_TAB_PREFIX}_${authStore.user?.id ?? "local"}_${
    projectStore.currentProjectId ?? "no-project"
  }`;
}

// A link's ?tab= or run is applied afterwards (applyRunDeepLink) and wins.
// Inspect needs a chosen run, so it is never reopened from memory.
function restoreActiveRunsTab(): void {
  const remembered = readRememberedTab(runsActiveTabStorageKey(), MODEL_SUBSCOPES, (id) => id !== "inspect");
  activeTab.value = remembered ? MODEL_SUBSCOPES.indexOf(remembered) : TAB_RUN_HISTORY;
}

function persistActiveRunsTab(): void {
  const id = MODEL_SUBSCOPES[activeTab.value];
  // Inspect is never restored, so it must not overwrite the tab Back returns to.
  if (id && id !== "inspect") writeRememberedTab(runsActiveTabStorageKey(), id);
}

const activeProjectName = computed(() => projectStore.currentProject?.name ?? "—");

function runSelectionAccessibility(options: { parent?: { props?: { value?: RunListItem } } }) {
  const run = options.parent?.props?.value;
  return { input: { "aria-label": run
    ? `Select ${runIdentityLabel(run)}`
    : "Select run" } };
}

const selectedRows = computed({
  get: () => runsStore.runs.filter((run) => runsStore.selectedRunIds.has(run.id)),
  set: (rows: RunListItem[]) => {
    runsStore.selectedRunIds = new Set(rows.map((run) => run.id));
  },
});

const canSaveRun = computed(
  () => workflowStore.workflowId != null && workflowStore.lastExecutionResults != null &&
    workflowStore.restoredRunId != null && !workflowStore.isExecuting &&
    !workflowStore.isWorkflowStale && !workflowStore.restoredDefinitionUnverified,
);

const selectedArtifactUidList = computed(() => [...selectedArtifactUids.value]);
const makingApplication = ref(false);
const runDeletionScope = useScopedRequest(() => [
  authStore.user?.id, authStore.sessionRevision, projectStore.currentProjectId, route.fullPath,
]);
const applicationActions = useScopedRequest(
  () => [authStore.user?.id, authStore.sessionRevision, projectStore.currentProjectId, appMode?.value,
    selectedModel.value?.artifact_uid, selectedArtifactUidList.value.join("|")],
  () => { makingApplication.value = false; },
  { abortOnInvalidate: false },
);

const runKindOptions = [
  { label: "All", value: "all" },
  { label: "Development", value: "development" },
  { label: "Held-out evaluation", value: "held_out_evaluation" },
  { label: "Batch inference", value: "batch_inference" },
  { label: "Data", value: "data" },
  { label: "Other", value: "other" },
];

const filteredRuns = computed(() => {
  if (runKindFilter.value === "all") return runsStore.runs;
  return runsStore.runs.filter(run => {
    if (runKindFilter.value === "development") return run.run_kind === "training" && !run.lineage?.is_held_out_evaluation;
    if (runKindFilter.value === "held_out_evaluation") return run.lineage?.is_held_out_evaluation;
    return run.run_kind === runKindFilter.value;
  });
});
const useHistoryLineage = computed(() => runSortField.value === "executed_at" && runSortOrder.value === "desc");
function historyParent(run: RunListItem): number | null {
  return run.lineage?.development_run_id ?? run.lineage?.application_of_run_id ?? null;
}

const visibleHistoryParents = computed(() => {
  const visibleIds = new Set(filteredRuns.value.map(run => run.id));
  const parents = new Map<number, number>();
  for (const run of filteredRuns.value) {
    const parent = historyParent(run);
    if (parent != null && parent < run.id && visibleIds.has(parent)) parents.set(run.id, parent);
  }
  return parents;
});
const historyRows = computed(() => {
  const rows = filteredRuns.value;
  const parents = visibleHistoryParents.value;
  if (!useHistoryLineage.value || !parents.size) return rows;

  const children = new Map<number, RunListItem[]>();
  for (const run of rows) {
    const parent = parents.get(run.id);
    if (parent != null) children.set(parent, [...(children.get(parent) ?? []), run]);
  }
  function withChildren(run: RunListItem): RunListItem[] {
    return [run, ...(children.get(run.id) ?? []).flatMap(withChildren)];
  }
  return rows.filter(run => !parents.has(run.id)).flatMap(withChildren);
});

const filteredModels = computed(() => {
  return models.value;
});

const runsTitle = computed(() => {
  if (activeTab.value === TAB_INSPECT) return inspectedHeader.value?.title || "Inspect run";
  if (activeTab.value === TAB_COMPARE) return "Compare runs";
  if (activeTab.value === TAB_MODELS) return "Models";
  if (activeTab.value === TAB_BATCH) return "Batch runs";
  return "Runs";
});

const runsIdentity = computed(() => {
  if (activeTab.value === TAB_INSPECT) return inspectedHeader.value?.identity;
  if (activeTab.value === TAB_RUN_HISTORY && !runsStore.runsLoading) {
    const total = runsStore.total;
    const projectTotal = runsStore.projectTotal;
    if ((runKindFilter.value !== "all" || usedModelFilter.value) && projectTotal != null) {
      return `${total} of ${projectTotal} runs`;
    }
    return `${total} saved run${total === 1 ? "" : "s"}`;
  }
  if (activeTab.value === TAB_COMPARE && runsStore.comparison) {
    return `${runsStore.comparison.runs.length} runs`;
  }
  return undefined;
});

const compareActions: NavPrimaryAction[] = ["run_history", "compare"].map(section => ({
  id: `runs.${section}.compare`,
  scope: { pageId: "runs", sectionId: `runs.${section}` },
  label: "Compare runs",
  accelerator: "CmdOrCtrl+Enter",
  available: ({ projectId }) => projectId != null && (
    section === "run_history" || (!runsStore.comparison && !route.query.evidence)
  ),
  disabled: () => runsStore.selectedCount < 2 || runsStore.selectedCount > 10 || runsStore.comparisonLoading,
  execute: (_, signal) => handleCompareRuns(signal),
}));
const modelApplyAction: NavPrimaryAction = {
  id: "runs.models.apply", scope: { pageId: "runs", sectionId: "runs.models" },
  label: "Apply model",
  accelerator: "CmdOrCtrl+Enter",
  available: ({ projectId, artifactUid }) => projectId != null && artifactUid != null
    && artifactUid === selectedModel.value?.artifact_uid
    && Boolean(selectedModel.value.is_deploy_ready && selectedModel.value.workflow_version_id),
  execute: (_, signal) => openSelectedModelDeploy(signal),
};
if (useWorkspaceNavigation()) {
  onBeforeUnmount(navigationRegistry.register("host", { primaryActions: [...compareActions, modelApplyAction] }));
}

function changeComparedRuns(): void {
  runsStore.comparison = null;
  clearRouteQueryParam("evidence");
}

// Surface every numeric metric we got from the backend in the detail panel —
// the subtitle only shows the headline one, but the detail view is where the
// user goes when they want to actually compare two artifacts.
const selectedModelMetricRows = computed(() => {
  const metrics = selectedModel.value?.metrics ?? null;
  if (!metrics) return [] as { key: string; label: string; value: string; exact?: number }[];
  const rows: { key: string; label: string; value: string; exact?: number }[] = [];
  // Stable order: priority list first, then any other numeric keys.
  const seen = new Set<string>();
  for (const { key } of METRIC_PRIORITY) {
    const value = metrics[key];
    if (typeof value === "number" && Number.isFinite(value)) {
      rows.push({ key, label: metricDisplayName(key), value: formatMetric(value), exact: value });
      seen.add(key);
    }
  }
  for (const [key, value] of Object.entries(metrics)) {
    if (seen.has(key)) continue;
    if (typeof value === "number" && Number.isFinite(value)) {
      rows.push({ key, label: metricDisplayName(key), value: formatMetric(value), exact: value });
    }
  }
  return rows;
});

// Inspecting a provenance link never changes checkbox selection.
const latestInspectionLoading = ref(false);
const latestInspectionError = ref<string | null>(null);
const latestInspectionScope = useScopedRequest(
  () => [authStore.user?.id, authStore.sessionRevision, projectStore.currentProjectId, activeTab.value, route.fullPath],
  () => { latestInspectionLoading.value = false; latestInspectionError.value = null; },
);
async function openLatestInspection(
  query: typeof route.query = { ...route.query, section: "inspect" },
  replace = false,
): Promise<void> {
  const projectId = projectStore.currentProjectId;
  if (projectId == null || route.params?.runId || inspectedRunId.value) return;
  const request = latestInspectionScope.begin();
  latestInspectionLoading.value = true;
  latestInspectionError.value = null;
  try {
    const { data } = await api.get<{ runs: Array<{ id: number }> }>("/runs", {
      signal: request.signal,
      params: { project_id: projectId, offset: 0, limit: 1, sort_by: "executed_at", sort_order: "desc" },
    });
    if (!request.isCurrent()) return;
    const id = data.runs[0]?.id;
    if (id == null && replace) return;
    if (id != null) inspectedRunId.value = String(id);
    const destination = { path: id == null ? "/runs" : `/runs/${id}`, query: { ...query, tab: undefined, section: "inspect" } };
    await (replace ? router.replace(destination) : router.push(destination));
  } catch {
    if (request.isCurrent()) latestInspectionError.value = "The latest run could not be loaded. Open History to retry.";
  } finally {
    if (request.isCurrent()) latestInspectionLoading.value = false;
  }
}

async function applyArtifactDeepLink(): Promise<void> {
  ++overviewSelectionRequest;
  const target = route.query.artifact;
  const uid = typeof target === "string" && target.length > 0 ? target : null;
  if (!uid) return;
  activeTab.value = TAB_MODELS;
  persistActiveRunsTab();
  await selectOverviewModel(uid);
}

function clearRouteQueryParam(name: string): void {
  if (!(name in route.query)) return;
  const query = { ...route.query };
  delete query[name];
  void router.replace({ query });
}

function applyRunDeepLink(): void {
  if (route.params?.runId) {
    inspectedRunId.value = String(route.params.runId);
    activeTab.value = TAB_INSPECT;
    return;
  }
  const linkedTab = MODEL_SUBSCOPES.indexOf(navigationTab(route.query) as typeof MODEL_SUBSCOPES[number]);
  if (linkedTab >= 0) activeTab.value = linkedTab;
  // Back from a run lands on a run-free address, which cannot show Inspect
  // content. Return to the workspace tab instead of an empty Inspect page.
  else if (activeTab.value === TAB_INSPECT) restoreActiveRunsTab();
  const target = route.query.run;
  const raw = typeof target === "string" && target.length > 0 ? Number.parseInt(target, 10) : NaN;
  if (!Number.isFinite(raw)) {
    if (linkedTab === TAB_INSPECT && projectContextReady && !restoringRunList) {
      if (inspectedRunId.value) {
        void router.replace({ path: `/runs/${inspectedRunId.value}`, query: route.query });
      } else {
        void openLatestInspection(route.query, true);
      }
    }
    return;
  }
  activeTab.value = TAB_RUN_HISTORY;
  runKindFilter.value = "all";
  void inspectRun(raw);
  persistActiveRunsTab();
}

let projectContextReady = false;
onMounted(async () => {
  const linkedProjectId = Number(route.query.project);
  if (Number.isSafeInteger(linkedProjectId) && linkedProjectId > 0
    && linkedProjectId !== projectStore.currentProjectId) {
    await projectStore.selectProject(linkedProjectId);
  } else {
    await projectStore.ensureProjectForBrowserTab();
  }
  projectContextReady = true;
  restoreActiveRunsTab();
  if (navigationTab(route.query) === "models" || navigationTab(route.query) === "artifacts") activeTab.value = TAB_MODELS;
  if (navigationTab(route.query) === "compare") activeTab.value = TAB_COMPARE;
  if (navigationTab(route.query) === "batch") activeTab.value = TAB_BATCH;
  if (navigationTab(route.query) === "run_history") activeTab.value = TAB_RUN_HISTORY;
  const kind = route.query.kind === "training" ? "development" : String(route.query.kind || "all");
  if (runKindOptions.some(option => option.value === kind)) runKindFilter.value = kind;
  const offset = Number(route.query.offset);
  if (Number.isSafeInteger(offset) && offset >= 0) runOffset.value = offset;
  const sortBy = String(route.query.sort_by || "executed_at");
  if (["name", "status", "run_kind", "executed_at"].includes(sortBy)) {
    runSortField.value = sortBy as RunSortField;
  }
  const sortOrder = String(route.query.sort_order || "desc");
  if (sortOrder === "asc" || sortOrder === "desc") runSortOrder.value = sortOrder;
  await Promise.all([loadModels(), refreshRuns()]);
  restoringRunList = false;
  applyArtifactDeepLink();
  applyRunDeepLink();
  void syncAdvisorForModelsTab();
});

watch(
  () => [route.query.artifact, route.query.run, navigationTab(route.query), route.params?.runId] as const,
  () => {
    applyArtifactDeepLink();
    applyRunDeepLink();
  },
);

watch(
  () => projectStore.currentProjectId,
  async (projectId, previousProjectId) => {
    ++overviewSelectionRequest;
    inspectedRunId.value = null;
    selectedModel.value = null;
    models.value = [];
    artifactSearch.value = "";
    runOffset.value = 0;
    usedModelFilter.value = undefined;
    modelOffset.value = 0;
    runsStore.resetProjectScope();
    restoreActiveRunsTab();
    runsStore.clearSelection();
    selectedArtifactUids.value = new Set();
    if (projectContextReady && projectId != null && previousProjectId != null) {
      // A deep link belongs to the old project. Keep the new scope on reload,
      // without carrying a run/artifact/evidence identity into another project.
      if (activeTab.value === TAB_INSPECT) activeTab.value = TAB_RUN_HISTORY;
      await router.replace({
        path: "/runs",
        query: { project: String(projectId), section: MODEL_SUBSCOPES[activeTab.value] ?? "run_history" },
      });
    }
    await Promise.all([loadModels(), refreshRuns()]);
    applyArtifactDeepLink();
    applyRunDeepLink();
    void syncAdvisorForModelsTab();
  },
);

watch(artifactSearch, () => {
  ++modelsRequest;
  selectedArtifactUids.value = new Set();
  modelOffset.value = 0;
  if (artifactSearchTimer != null) {
    window.clearTimeout(artifactSearchTimer);
  }
  artifactSearchTimer = window.setTimeout(() => {
    void loadModels();
  }, 250);
});

watch(activeTab, () => {
  focusSection(activeTabId.value);
  persistActiveRunsTab();
  // Inspecting one run is a detour from History/Compare: keep their selection
  // and comparison so Back returns the user to the same place.
  if (![TAB_COMPARE, TAB_RUN_HISTORY, TAB_INSPECT].includes(activeTab.value)) runsStore.clearSelection();
  if (activeTab.value !== TAB_MODELS) selectedArtifactUids.value = new Set();
  void syncAdvisorForModelsTab();
});

watch(runKindFilter, () => {
  if (restoringRunList) return;
  runOffset.value = 0;
  void refreshRuns();
});

watch(
  () => workflowStore.workflowId,
  async (workflowId) => {
    if (workflowId) {
      runsStore.clearSelection();
      await refreshRuns();
    }
  },
);

watch(showSaveDialog, (visible) => {
  if (visible) {
    saveDialogRunId.value = workflowStore.restoredRunId;
    const base = workflowStore.workflowName || "Workflow";
    const count = runsStore.runs.length + 1;
    saveRunName.value = `${base} - Run ${count}`;
    saveRunNotes.value = "";
  }
});

const promptedResultRef = ref<unknown>(workflowStore.lastExecutionResults);
watch(
  () => workflowStore.lastExecutionResults,
  (result) => {
    if (result && result !== promptedResultRef.value && canSaveRun.value) {
      promptedResultRef.value = result;
      showSaveDialog.value = true;
    }
  },
);

async function loadModels(): Promise<void> {
  const request = ++modelsRequest;
  loading.value = true;
  error.value = null;
  try {
    const projectId = projectStore.currentProjectId;
    if (projectId == null) {
      models.value = [];
      selectedModel.value = null;
      return;
    }
    const response = await api.get<ModelSummary[]>("/models", {
      params: {
        limit: 51,
        offset: modelOffset.value,
        project_id: projectId,
        q: artifactSearch.value.trim() || undefined,
      },
    });
    if (request !== modelsRequest) return;
    // Sort by most-recently-updated so the list reads like an activity log.
    moreModels.value = response.data.length > 50;
    models.value = response.data.slice(0, 50);
    modelOverviewRevision.value += 1;
    const isSearching = artifactSearch.value.trim().length > 0;
    if (
      !isSearching &&
      selectedModel.value &&
      !models.value.some((model) => model.artifact_uid === selectedModel.value?.artifact_uid)
    ) {
      selectedModel.value = null;
    }
    if (!isSearching) {
      const available = new Set(models.value.map((model) => model.artifact_uid));
      selectedArtifactUids.value = new Set([...selectedArtifactUids.value].filter((uid) => available.has(uid)));
    }
  } catch (err) {
    if (request !== modelsRequest) return;
    error.value = getErrorMessage(err, "Failed to load models.");
    models.value = [];
    selectedModel.value = null;
    selectedArtifactUids.value = new Set();
  } finally {
    if (request === modelsRequest) loading.value = false;
  }
}

async function syncAdvisorForModelsTab(): Promise<void> {
  // The inspector supplies the retained execution-run resource, not a generic tab scope.
  if (activeTab.value === TAB_INSPECT) return;
  const projectId = projectStore.currentProjectId;
  if (projectId == null) return;
  const subscopeKey = MODEL_SUBSCOPES[activeTab.value] ?? "run_history";
  try {
    await advisorStore.switchScope({
      projectId,
      tabKey: "models",
      subscopeKey,
      title: MODEL_SUBSCOPE_TITLES[subscopeKey],
    });
  } catch (err) {
    console.warn("[models] switchScope failed", err);
  }
}

async function refreshRuns(): Promise<void> {
  const projectId = projectStore.currentProjectId;
  if (projectId == null) {
    runsStore.runs = [];
    runsStore.clearSelection();
    return;
  }
  await runsStore.fetchProjectRuns(
    projectId,
    runOffset.value,
    runKindFilter.value,
    usedModelFilter.value,
    runSortField.value,
    runSortOrder.value,
  );
}

function changeRunPage(event: { first: number }): void {
  runOffset.value = event.first;
  void refreshRuns();
}

function changeRunSort(event: { sortField?: string | ((item: unknown) => string); sortOrder?: number | null }): void {
  if (typeof event.sortField !== "string" || !["name", "status", "run_kind", "executed_at"].includes(event.sortField))
    return;
  runSortField.value = event.sortField as RunSortField;
  runSortOrder.value = event.sortOrder === 1 ? "asc" : "desc";
  runOffset.value = 0;
  void refreshRuns();
}

function showModelApplications(uid: string): void {
  usedModelFilter.value = uid;
  runKindFilter.value = "batch_inference";
  runOffset.value = 0;
  activeTab.value = TAB_RUN_HISTORY;
  void refreshRuns();
}

function clearModelFilter(): void {
  usedModelFilter.value = undefined;
  runOffset.value = 0;
  void refreshRuns();
}

function changeModelPage(delta: number): void {
  modelOffset.value = Math.max(0, modelOffset.value + delta);
  selectedArtifactUids.value = new Set();
  selectedModel.value = null;
  void loadModels();
}

async function inspectRun(id: number): Promise<void> {
  const projectId = projectStore.currentProjectId;
  if (projectId == null) return;
  const query = { ...route.query };
  Object.assign(query, {
    project: String(projectId),
    offset: String(runOffset.value),
    kind: runKindFilter.value,
    sort_by: runSortField.value,
    sort_order: runSortOrder.value,
    section: "inspect",
  });
  delete query.tab;
  delete query.run;
  delete query.node;
  query.view = "summary";
  delete query.presentation;
  delete query.output;
  inspectedRunId.value = String(id);
  activeTab.value = TAB_INSPECT;
  await router.push({ path: `/runs/${id}`, query });
}

onBeforeUnmount(() => {
  ++modelsRequest;
  if (artifactSearchTimer != null) window.clearTimeout(artifactSearchTimer);
  runsStore.clearSelection();
});



async function handleSaveRun(): Promise<void> {
  if (!canSaveRun.value || !workflowStore.workflowId || !workflowStore.restoredRunId || saveDialogRunId.value !== workflowStore.restoredRunId) {
    toast.add({severity:"error", summary:"Run identity unavailable", detail:"The displayed run changed or is unavailable. Reopen Save Run for the current completed execution.", life:5000});
    return;
  }

  saving.value = true;
  try {
    const results = workflowStore.lastExecutionResults as Record<string, unknown>;
    const diagnostics = workflowStore.lastExecutionDiagnostics as Record<string, Record<string, unknown>>;
    const nodeStatuses: Record<string, string> = {};

    for (const node of workflowStore.nodes) {
      const state = workflowStore.getNodeExecutionState(node.id);
      if (state) {
        nodeStatuses[node.id] = state.status;
      }
    }

    const hasError = Object.values(nodeStatuses).some((status) => status === "error");
    const allCompleted = Object.values(nodeStatuses).every((status) => status === "completed");
    const status = hasError ? "error" : allCompleted ? "completed" : "partial";

    await runsStore.saveRun(workflowStore.workflowId, {
      run_id: workflowStore.restoredRunId,
      name: saveRunName.value.trim(),
      notes: saveRunNotes.value.trim() || undefined,
      status,
      results_summary: extractMetrics(results),
      diagnostics: Object.keys(diagnostics).length > 0 ? diagnostics : undefined,
      node_statuses: nodeStatuses,
      integrity_hash: workflowStore.workflowHash || undefined,
      executed_at: new Date().toISOString(),
      produced_artifact_uids: extractModelIds(results),
    });
    await loadModels();

    showSaveDialog.value = false;
    toast.add({
      severity: "success",
      summary: "Run saved",
      detail: `"${saveRunName.value}" was added to History.`,
      life: 3000,
    });
  } catch (err: any) {
    toast.add({
      severity: "error",
      summary: "Save failed",
      detail: err?.message || "Could not save run.",
      life: 5000,
    });
  } finally {
    saving.value = false;
  }
}

function extractModelIds(results: Record<string, unknown>): string[] {
  const ids = new Set<string>();
  for (const value of Object.values(results)) {
    collectModelIds(value, ids);
  }
  return [...ids];
}

function collectModelIds(value: unknown, ids: Set<string>): void {
  if (!value || typeof value !== "object") return;
  if (Array.isArray(value)) {
    for (const item of value) collectModelIds(item, ids);
    return;
  }
  const record = value as Record<string, unknown>;
  for (const key of ["model_id", "artifact_uid"]) {
    const candidate = record[key];
    if (typeof candidate === "string" && candidate) ids.add(candidate);
  }
  for (const child of Object.values(record)) {
    if (child && typeof child === "object") collectModelIds(child, ids);
  }
}

async function downloadProjectWithRuns(): Promise<void> {
  const projectId = projectStore.currentProjectId;
  if (projectId == null || !runsStore.selectedCount) return;
  await projectStore.exportProject(projectId, [...runsStore.selectedRunIds]);
  if (projectStore.currentProjectId === projectId && projectStore.error) {
    toast.add({ severity: "error", summary: "Could not download the selected runs", detail: projectStore.error, life: 4000 });
  }
}

async function handleCompareRuns(signal?: AbortSignal): Promise<void> {
  const projectId = projectStore.currentProjectId;
  if (projectId == null || runsStore.selectedCount < 2 || runsStore.selectedCount > 10 || signal?.aborted) return;
  compareError.value = "";
  const origin = route.fullPath;
  try {
    await runsStore.compareProjectRuns(projectId, [...runsStore.selectedRunIds]);
    if (!signal?.aborted && projectStore.currentProjectId === projectId && route.fullPath === origin && runsStore.comparison) {
      const query = { ...route.query };
      query.section = 'compare';
      delete query.tab;
      delete query.evidence;
      await router.push({ path: "/runs", query });
      activeTab.value = TAB_COMPARE;
    }
  } catch (err: unknown) {
    if (signal?.aborted || projectStore.currentProjectId !== projectId || route.fullPath !== origin) return;
    compareError.value = getErrorMessage(err, "Could not compare runs.");
  }
}
watch([() => route.fullPath, () => projectStore.currentProjectId], () => { compareError.value = ""; });


async function handleUpdateLabels(runId: number, labels: string[]): Promise<void> {
  try {
    await runsStore.updateLabels(runId, labels);
  } catch (err: any) {
    toast.add({
      severity: "error",
      summary: "Update failed",
      detail: err?.message || "Could not update labels.",
      life: 3000,
    });
  }
}

async function confirmDelete(run: RunListItem): Promise<void> {
  const projectId = projectStore.currentProjectId;
  if (projectId == null || (run.project_id != null && run.project_id !== projectId)) return;
  const owner = runDeletionScope.capture();
  const accepted = await confirmAction({
    title: "Delete run",
    message: `Delete “${runIdentityLabel(run)}”? Unreferenced outputs can be reclaimed after 24 hours.`,
    acceptLabel: "Delete",
    destructive: true,
  }, { signal: owner.signal });
  if (!accepted || !owner.isCurrent()) return;
  try {
    await runsStore.deleteProjectRun(projectId, run.id);
    if (owner.isCurrent()) toast.add({ severity: "info", summary: "Run deleted", life: 2000 });
  } catch (error) {
    if (owner.isCurrent()) toast.add({ severity: "error", summary: "Delete failed", detail: getErrorMessage(error), life: 5000 });
  }
}

async function copySelectedModel(): Promise<void> {
  if (!selectedModel.value) return;
  try {
    await navigator.clipboard.writeText(JSON.stringify(selectedModel.value, null, 2));
    toast.add({ severity: "success", summary: "Model metadata copied", life: 2500 });
  } catch {
    toast.add({ severity: "warn", summary: "Copy unavailable", detail: "Your browser did not allow clipboard access.", life: 3500 });
  }
}

function exportRunHistory(): void {
  const projectSlug = safeFilename(activeProjectName.value || "project");
  downloadJson(runsStore.runs, `${projectSlug}-run-history.json`);
}

function toggleSelect(model: ModelSummary): void {
  ++overviewSelectionRequest;
  if (selectedModel.value?.artifact_uid === model.artifact_uid) {
    selectedModel.value = null;
    selectedModelNameDraft.value = "";
  } else {
    selectedModel.value = model;
    selectedModelNameDraft.value = model.display_name || model.name;
  }
}

async function selectOverviewModel(uid: string): Promise<void> {
  const request = ++overviewSelectionRequest;
  const projectId = projectStore.currentProjectId;
  selectedModel.value = null;
  selectedModelNameDraft.value = '';
  if (projectId == null) return;
  const model = models.value.find(item => item.artifact_uid === uid);
  if (model) {
    localModelsCollapsed.value = false;
    selectedModel.value = model;
    selectedModelNameDraft.value = model.display_name || model.name;
    await nextTick();
    if (request === overviewSelectionRequest && projectId === projectStore.currentProjectId) focusSelectedModelDetail();
    return;
  }
  try {
    const response = await api.get<ModelSummary>(`/models/${encodeURIComponent(uid)}`);
    if (request !== overviewSelectionRequest || projectId !== projectStore.currentProjectId) return;
    if (response.data.project_id !== projectId || response.data.artifact_uid !== uid) throw new Error('Model identity changed');
    localModelsCollapsed.value = false;
    selectedModel.value = response.data;
    selectedModelNameDraft.value = response.data.display_name || response.data.name;
    await nextTick();
    if (request === overviewSelectionRequest && projectId === projectStore.currentProjectId) focusSelectedModelDetail();
  } catch {
    if (request !== overviewSelectionRequest || projectId !== projectStore.currentProjectId) return;
    toast.add({severity: 'error', summary: 'Model unavailable', detail: 'The selected model could not be verified.', life: 5000});
  }
}

function focusSelectedModelDetail(): void {
  const detail = document.getElementById('selected-model-detail');
  detail?.scrollIntoView?.({block: 'start'});
  detail?.focus();
}

function toggleArtifactSelection(uid: string): void {
  const next = new Set(selectedArtifactUids.value);
  if (next.has(uid)) {
    next.delete(uid);
  } else {
    next.add(uid);
  }
  selectedArtifactUids.value = next;
}

async function handleBatchCompleted(run: ExecutionRunSummary): Promise<void> {
  activeTab.value = TAB_RUN_HISTORY;
  runOffset.value = 0;
  await refreshRuns();
  await inspectRun(run.id);
}

async function compareBatchRuns(runIds: number[]): Promise<void> {
  runsStore.selectedRunIds = new Set(runIds);
  await handleCompareRuns();
}

async function patchModel(uid: string, payload: Record<string, unknown>): Promise<ModelSummary | null> {
  try {
    const response = await api.patch<ModelSummary>(`/models/${uid}`, payload);
    const idx = models.value.findIndex((model) => model.artifact_uid === uid);
    if (idx !== -1) models.value[idx] = { ...models.value[idx], ...response.data };
    if (selectedModel.value?.artifact_uid === uid) {
      selectedModel.value = { ...selectedModel.value, ...response.data };
      selectedModelNameDraft.value = selectedModel.value.display_name || selectedModel.value.name;
    }
    return response.data;
  } catch (err) {
    toast.add({
      severity: "error",
      summary: "Model update failed",
      detail: getErrorMessage(err, "Could not update model metadata."),
      life: 5000,
    });
    return null;
  }
}

async function renameSelectedModel(): Promise<void> {
  if (!selectedModel.value) return;
  await patchModel(selectedModel.value.artifact_uid, {
    display_name: selectedModelNameDraft.value.trim(),
  });
}

const promotionQueue = ref<string[]>([]);
async function toggleSelectedDeployReady(): Promise<void> {
  if (!selectedModel.value) return;
  if (selectedModel.value.is_deploy_ready) {
    await patchModel(selectedModel.value.artifact_uid, { is_deploy_ready: false });
  } else if (isLocalApplication.value) {
    await makeLocalApplications([selectedModel.value.artifact_uid]);
  } else {
    promotionQueue.value = [selectedModel.value.artifact_uid];
  }
}
async function markSelectedDeployReady(): Promise<void> {
  if (isLocalApplication.value) await makeLocalApplications([...selectedArtifactUidList.value]);
  else promotionQueue.value = [...selectedArtifactUidList.value];
}
async function makeLocalApplications(uids: string[]): Promise<void> {
  const projectId = projectStore.currentProjectId;
  if (!isLocalApplication.value || makingApplication.value || projectId == null || !uids.length) return;
  const ticket = applicationActions.begin();
  makingApplication.value = true;
  try {
    for (const uid of uids) {
      if (!ticket.isCurrent()) return;
      const { data } = await api.patch<ModelSummary>(`/models/${uid}`, { is_deploy_ready: true });
      if (!ticket.isCurrent()) return;
      if (data.artifact_uid !== uid || data.project_id !== projectId || !data.is_deploy_ready)
        throw new Error("The application response does not match the selected model.");
      const index = models.value.findIndex(model => model.artifact_uid === uid);
      if (index !== -1) models.value[index] = { ...models.value[index], ...data };
      if (selectedModel.value?.artifact_uid === uid) selectedModel.value = { ...selectedModel.value, ...data };
    }
    const { data } = await api.get<Array<{ handle: string; model_artifact_uid?: string; workflow_id: number }>>(
      "/deploy/applications", { params: { project_id: projectId }, signal: ticket.signal });
    if (!ticket.isCurrent()) return;
    const requestedModel = uids.length === 1
      ? models.value.find(model => model.artifact_uid === uids[0])
        ?? (selectedModel.value?.artifact_uid === uids[0] ? selectedModel.value : undefined)
      : undefined;
    const application = uids.length === 1 ? data.find(item => item.model_artifact_uid === uids[0]
      && item.workflow_id === requestedModel?.workflow_id) : undefined;
    if (uids.length === 1 && !application?.handle) throw new Error("The selected application is not available in Deploy.");
    await router.push({ path: "/deploy", query: { project: projectId,
      ...(application ? { artifact: uids[0], application: application.handle } : {}) } });
  } catch (err) {
    if (ticket.isCurrent()) toast.add({ severity: "error", summary: "Application unavailable",
      detail: getErrorMessage(err, "The fitted application could not be opened."), life: 5000 });
  } finally { if (ticket.isCurrent()) makingApplication.value = false; }
}
async function promotionConfirmed(): Promise<void> {
  promotionQueue.value = promotionQueue.value.slice(1);
  await loadModels();
  modelOverviewRevision.value++;
}

function loadCompareCandidates(more = false): void {
  const projectId = projectStore.currentProjectId;
  if (projectId != null) void runsStore.fetchCompareCandidates(projectId, more);
}
// Refresh saved runs each time the picker opens or changes projects.
watch(
  [() => activeTab.value === TAB_COMPARE && !runsStore.comparison && typeof route.query.evidence !== "string",
    () => projectStore.currentProjectId],
  ([picking]) => {
    if (picking) loadCompareCandidates();
  },
  { immediate: true },
);

function modelSubtitle(model: ModelSummary): string {
  const parts: string[] = [model.model_type, `${model.n_features} feat`];
  if (model.n_components != null) {
    const pca = model.model_type === "pca";
    const pls = ["pls", "plsda"].includes(model.model_type);
    const unit = pca ? (model.n_components === 1 ? "PC" : "PCs") : pls ? "LV" : "components";
    parts.push(`${model.n_components} ${unit}`);
  }
  const metric = modelMetricSummary(model.metrics ?? null);
  if (metric) parts.push(metric);
  return parts.join(" · ");
}

// Pick the most informative headline metric. Order matters — classification
// CV scores beat raw accuracy, and CV/test regression scores beat training
// scores. Anything not in this list is hidden from the subtitle (it remains
// available in the detail panel).
const METRIC_PRIORITY: Array<{ key: string; label: string }> = [
  { key: "cv_balanced_accuracy", label: "Balanced accuracy (CV)" },
  { key: "cv_accuracy", label: "Accuracy (CV)" },
  { key: "cv_f1_macro", label: "Macro F1 (CV)" },
  { key: "cv_sensitivity_macro", label: "Sensitivity (CV)" },
  { key: "cv_specificity_macro", label: "Specificity (CV)" },
  { key: "f1_macro", label: "Macro F1" },
  { key: "balanced_accuracy", label: "Balanced accuracy" },
  { key: "accuracy_test", label: "Accuracy (test)" },
  { key: "accuracy", label: "Accuracy" },
  { key: "train_balanced_accuracy", label: "Balanced accuracy (training)" },
  { key: "f1", label: "Macro F1" },
  { key: "r2_cv", label: "Q²" },
  { key: "r2_test", label: "R² (test)" },
  { key: "r2", label: "R²" },
  { key: "rmsecv", label: "RMSECV" },
  { key: "rmse_test", label: "RMSEP" },
  { key: "rmse", label: "RMSE" },
  { key: "mae", label: "MAE" },
];

function modelMetricSummary(
  metrics: Record<string, unknown> | null,
): string | null {
  if (!metrics) return null;
  const qualification = regressionMetricQualification(metrics);
  if (qualification) return qualification;
  metrics = regressionMetricPresentation(metrics);
  const canonical =
    flattenClassificationMetricsContract(metrics.classification_metrics) ??
    flattenClassificationMetricsContract(metrics.metrics) ??
    flattenClassificationMetricsContract(metrics);
  const mergedMetrics = canonical ? { ...metrics, ...canonical } : metrics;
  for (const { key, label } of METRIC_PRIORITY) {
    const value = mergedMetrics[key];
    if (typeof value === "number" && Number.isFinite(value)) {
      return `${label} ${formatMetric(value)}`;
    }
  }
  return null;
}

const formatMetric = formatMetricValue;

function absoluteTimestamp(dateStr: string): string {
  if (!dateStr) return "";
  try {
    return new Date(dateStr).toLocaleString();
  } catch {
    return dateStr;
  }
}

const METRIC_KEYS = [
  "r2",
  "r2_cv",
  "r2_test",
  "rmsecv",
  "rmse",
  "rmse_test",
  "mse",
  "mae",
  "accuracy",
  "test_accuracy",
  "train_accuracy",
  "cv_accuracy",
  "cv_balanced_accuracy",
  "cv_f1_macro",
  "cv_precision_macro",
  "cv_recall_macro",
  "cv_sensitivity_macro",
  "cv_specificity_macro",
  "balanced_accuracy",
  "accuracy_test",
  "test_balanced_accuracy",
  "test_f1_macro",
  "test_precision_macro",
  "test_recall_macro",
  "test_sensitivity_macro",
  "test_specificity_macro",
  "train_balanced_accuracy",
  "train_f1_macro",
  "train_precision_macro",
  "train_recall_macro",
  "train_sensitivity_macro",
  "train_specificity_macro",
  "f1",
  "f1_macro",
  "f1_score",
  "precision",
  "precision_macro",
  "recall",
  "recall_macro",
  "sensitivity_macro",
  "specificity_macro",
  "q2",
  "best_rmsecv",
  "global_rmsecv",
  "mean_n_selected",
  "selection_stability",
  "n_selected",
  "best_interval",
  "n_iterations_run",
  "n_components",
  "explained_variance",
  "explained_variance_ratio",
  "cumulative_variance",
  "reconstruction_error",
  "hotelling_t2",
  "q_residuals",
  "n_outliers",
  "n_clusters",
  "best_k",
  "inertia",
  "silhouette_score",
];

const METRIC_KEY_SET = new Set(METRIC_KEYS);
const METRIC_NESTED_KEYS = new Set(["default", "diagnostics", "meta", "metadata", "metrics", "quality_summary"]);
const CLASSIFICATION_METRIC_NAMES = [
  "accuracy",
  "balanced_accuracy",
  "f1_macro",
  "precision_macro",
  "recall_macro",
  "sensitivity_macro",
  "specificity_macro",
];
const AMBIGUOUS_CLASSIFICATION_KEYS = new Set([
  "accuracy",
  "balanced_accuracy",
  "f1",
  "f1_macro",
  "f1_score",
  "precision",
  "precision_macro",
  "recall",
  "recall_macro",
  "sensitivity_macro",
  "specificity_macro",
]);
const STRUCTURAL_RESULT_KEYS = new Set([
  "X",
  "X_cal",
  "X_test",
  "X_train",
  "cal_indices",
  "test_indices",
  "train_indices",
  "y",
  "y_cal",
  "y_pred",
  "y_test",
  "y_train",
]);

function flattenClassificationMetricsContract(value: unknown): Record<string, number> | null {
  if (!value || typeof value !== "object" || Array.isArray(value)) return null;
  const record = value as Record<string, unknown>;
  if (record.task_type !== "classification" || !record.splits || typeof record.splits !== "object") return null;

  const out: Record<string, number> = {};
  const splits = record.splits as Record<string, unknown>;
  for (const [split, rawMetrics] of Object.entries(splits)) {
    if (!rawMetrics || typeof rawMetrics !== "object" || Array.isArray(rawMetrics)) continue;
    const metrics = rawMetrics as Record<string, unknown>;
    for (const name of CLASSIFICATION_METRIC_NAMES) {
      const candidate = metrics[name];
      if (typeof candidate === "number" && Number.isFinite(candidate)) {
        out[`${split}_${name}`] = candidate;
      }
    }
  }
  const nClasses = record.n_classes;
  if (typeof nClasses === "number" && Number.isFinite(nClasses)) out.n_classes = nClasses;
  return Object.keys(out).length > 0 ? out : null;
}

function collectMetricScalars(
  value: unknown,
  out: Record<string, number>,
  depth = 0,
): void {
  if (depth > 5 || !value || typeof value !== "object" || Array.isArray(value)) return;
  const record = regressionMetricPresentation(value as Record<string, unknown>);
  const canonical = flattenClassificationMetricsContract(record);
  if (canonical) {
    for (const [key, candidate] of Object.entries(canonical)) out[key] ??= candidate;
    return;
  }
  let hasCanonicalChild = false;
  for (const childKey of ["metrics", "classification_metrics"]) {
    const childMetrics = flattenClassificationMetricsContract(record[childKey]);
    if (childMetrics) {
      for (const [key, candidate] of Object.entries(childMetrics)) out[key] ??= candidate;
      hasCanonicalChild = true;
    }
  }
  for (const [key, candidate] of Object.entries(record)) {
    if (hasCanonicalChild && AMBIGUOUS_CLASSIFICATION_KEYS.has(key)) continue;
    if (METRIC_KEY_SET.has(key) && typeof candidate === "number" && Number.isFinite(candidate)) {
      out[key] ??= candidate;
    }
  }
  for (const key of METRIC_NESTED_KEYS) {
    collectMetricScalars(record[key], out, depth + 1);
  }
}

function collectMetricValues(
  value: unknown,
  out: Record<string, number | number[]>,
  depth = 0,
): void {
  if (depth > 5 || !value || typeof value !== "object" || Array.isArray(value)) return;
  const record = regressionMetricPresentation(value as Record<string, unknown>);
  const canonical = flattenClassificationMetricsContract(record);
  if (canonical) {
    for (const [key, candidate] of Object.entries(canonical)) out[key] ??= candidate;
    return;
  }
  let hasCanonicalChild = false;
  for (const childKey of ["metrics", "classification_metrics"]) {
    const childMetrics = flattenClassificationMetricsContract(record[childKey]);
    if (childMetrics) {
      for (const [key, candidate] of Object.entries(childMetrics)) out[key] ??= candidate;
      hasCanonicalChild = true;
    }
  }
  for (const [key, candidate] of Object.entries(record)) {
    if (hasCanonicalChild && AMBIGUOUS_CLASSIFICATION_KEYS.has(key)) continue;
    if (!METRIC_KEY_SET.has(key) || key in out) continue;
    if (typeof candidate === "number" && Number.isFinite(candidate)) {
      out[key] = candidate;
    } else if (
      Array.isArray(candidate) &&
      candidate.length > 0 &&
      candidate.every((item) => typeof item === "number" && Number.isFinite(item))
    ) {
      out[key] = candidate as number[];
    }
  }
  for (const key of METRIC_NESTED_KEYS) {
    collectMetricValues(record[key], out, depth + 1);
  }
}

type MetricCategory =
  | "classification"
  | "regression"
  | "selection"
  | "clustering"
  | "decomposition"
  | "data";

const RUN_HISTORY_METRIC_ORDER: Record<MetricCategory, Array<{ key: string; label: string }>> = {
  classification: [
    { key: "cv_balanced_accuracy", label: "CV bal acc" },
    { key: "test_accuracy", label: "Test acc" },
    { key: "accuracy_test", label: "Test acc" },
    { key: "test_balanced_accuracy", label: "Test bal acc" },
    { key: "cv_accuracy", label: "CV acc" },
    { key: "balanced_accuracy", label: "Bal acc" },
    { key: "accuracy", label: "Acc" },
    { key: "train_accuracy", label: "Train acc" },
    { key: "train_balanced_accuracy", label: "Train bal acc" },
    { key: "cv_f1_macro", label: "CV F1" },
    { key: "cv_precision_macro", label: "CV precision" },
    { key: "cv_recall_macro", label: "CV recall" },
    { key: "cv_sensitivity_macro", label: "CV sensitivity" },
    { key: "cv_specificity_macro", label: "CV specificity" },
    { key: "train_f1_macro", label: "Train F1" },
    { key: "train_precision_macro", label: "Train precision" },
    { key: "train_recall_macro", label: "Train recall" },
    { key: "train_sensitivity_macro", label: "Train sensitivity" },
    { key: "train_specificity_macro", label: "Train specificity" },
    { key: "f1_macro", label: "F1" },
    { key: "f1", label: "F1" },
    { key: "best_k", label: "Best k" },
  ],
  regression: [
    { key: "r2_cv", label: "R2CV" },
    { key: "q2", label: "Q2" },
    { key: "r2_test", label: "Test R2" },
    { key: "r2", label: "R2" },
    { key: "rmsecv", label: "RMSECV" },
    { key: "rmse_test", label: "Test RMSE" },
    { key: "rmse", label: "RMSE" },
    { key: "mae", label: "MAE" },
  ],
  selection: [
    { key: "n_selected", label: "Selected" },
    { key: "mean_n_selected", label: "Mean selected" },
    { key: "best_rmsecv", label: "Best RMSECV" },
    { key: "global_rmsecv", label: "Global RMSECV" },
    { key: "selection_stability", label: "Stability" },
    { key: "best_interval", label: "Best interval" },
  ],
  clustering: [
    { key: "silhouette_score", label: "Silhouette" },
    { key: "n_clusters", label: "Clusters" },
    { key: "inertia", label: "Inertia" },
  ],
  decomposition: [
    { key: "cumulative_variance", label: "Variance captured" },
    { key: "explained_variance_ratio", label: "Variance captured" },
    { key: "reconstruction_error", label: "Recon err" },
    { key: "n_outliers", label: "Outliers" },
    { key: "n_components", label: "Components" },
  ],
  data: [],
};

const RUN_HISTORY_CATEGORY_PRIORITY: MetricCategory[] = [
  "classification",
  "regression",
  "selection",
  "clustering",
  "decomposition",
  "data",
];

function inferMetricCategory(
  nodeId: string,
  metrics: Record<string, unknown>,
  values: Record<string, number | number[]>,
): MetricCategory {
  const hint = [
    nodeId,
    metrics.type,
    metrics.output_type,
    metrics.model_type,
    metrics.task_type,
  ]
    .filter((value) => typeof value === "string")
    .join(" ")
    .toLowerCase();
  const hasAny = (keys: string[]) => keys.some((key) => key in values);

  if (
    /classification|classifier|plsda|simca|knn|lda|qda|logistic/.test(hint) ||
    hasAny(["cv_accuracy", "train_accuracy", "accuracy", "balanced_accuracy", "f1", "f1_macro", "cv_f1_macro"])
  ) {
    return "classification";
  }
  if (
    /selection|cars|ipls|interval|variable/.test(hint) ||
    hasAny(["n_selected", "best_rmsecv", "mean_n_selected", "selection_stability", "best_interval"])
  ) {
    return "selection";
  }
  if (/cluster|hca|kmeans/.test(hint) || hasAny(["silhouette_score", "n_clusters", "inertia"])) {
    return "clustering";
  }
  if (
    /regression|calibration|pls|pcr|svr|linear/.test(hint) ||
    hasAny(["r2_cv", "r2_test", "r2", "rmsecv", "rmse", "q2", "mae"])
  ) {
    return "regression";
  }
  if (
    /pca|mcr|als|nmf|ica|efa|decomposition|scores|loadings/.test(hint) ||
    hasAny(["explained_variance_ratio", "explained_variance", "reconstruction_error", "n_outliers"])
  ) {
    return "decomposition";
  }
  return "data";
}

function metricCategoryRank(category: MetricCategory): number {
  const idx = RUN_HISTORY_CATEGORY_PRIORITY.indexOf(category);
  return idx === -1 ? RUN_HISTORY_CATEGORY_PRIORITY.length : idx;
}

function orderedMetricEntriesForRunHistory(
  nodeId: string,
  metrics: Record<string, unknown>,
): Array<[string, string, number | number[]]> {
  const values: Record<string, number | number[]> = {};
  collectMetricValues(metrics, values);
  const category = inferMetricCategory(nodeId, metrics, values);
  const seen = new Set<string>();
  const entries: Array<[string, string, number | number[]]> = [];
  for (const { key, label } of RUN_HISTORY_METRIC_ORDER[category]) {
    if (
      category === "decomposition" &&
      key === "explained_variance_ratio" &&
      "cumulative_variance" in values
    ) {
      continue;
    }
    if (key in values) {
      entries.push([key, label, values[key]]);
      seen.add(key);
    }
  }
  for (const { key, label } of METRIC_PRIORITY) {
    if (!seen.has(key) && key in values) {
      entries.push([key, label, values[key]]);
      seen.add(key);
    }
  }
  for (const [key, value] of Object.entries(values)) {
    if (!seen.has(key)) entries.push([key, key, value]);
  }
  return entries;
}

function extractMetrics(
  results: Record<string, unknown>,
): Record<string, Record<string, unknown>> {
  const summary: Record<string, Record<string, unknown>> = {};
  for (const [nodeId, result] of Object.entries(results)) {
    if (!result || typeof result !== "object") continue;
    const r = result as Record<string, unknown>;
    const rawPrimary =
      r.default && typeof r.default === "object"
        ? (r.default as Record<string, unknown>)
        : r;
    const primary = regressionMetricPresentation(rawPrimary);
    const metrics: Record<string, unknown> = {};
    if (primary.metric_summary_scope) metrics.metric_summary_scope = primary.metric_summary_scope;

    for (const key of METRIC_KEYS) {
      if (key in primary) metrics[key] = primary[key];
    }
    collectMetricScalars(primary, metrics as Record<string, number>);
    if ("shape" in primary) metrics.output_shape = primary.shape;
    if ("type" in primary) metrics.output_type = primary.type;
    for (const [key, value] of Object.entries(r)) {
      if (STRUCTURAL_RESULT_KEYS.has(key)) {
        metrics[key] = compactResultStructure(value);
      }
    }

    if (Object.keys(metrics).length > 0) {
      summary[nodeId] = metrics;
    }
  }
  return summary;
}

function compactResultStructure(value: unknown): Record<string, unknown> {
  if (Array.isArray(value)) {
    if (value.length > 0 && Array.isArray(value[0])) {
      return { shape: [value.length, value[0].length] };
    }
    return { length: value.length, n_samples: value.length };
  }
  if (value && typeof value === "object") {
    const record = value as Record<string, unknown>;
    const compact: Record<string, unknown> = {};
    for (const key of ["type", "title", "units", "n_samples", "n_features", "shape"]) {
      if (key in record) compact[key] = record[key];
    }
    if (Array.isArray(record.data)) {
      const data = record.data;
      compact.shape = data.length > 0 && Array.isArray(data[0])
        ? [data.length, data[0].length]
        : [data.length];
      compact.n_samples ??= data.length;
      if (data.length > 0 && Array.isArray(data[0])) compact.n_features ??= data[0].length;
    }
    return compact;
  }
  return { value };
}

function statusSeverity(status: string): "success" | "danger" | "warning" | "info" {
  if (status === "completed") return "success";
  if (status === "error") return "danger";
  if (status === "partial") return "warning";
  return "info";
}

function formatRunKind(kind: string | null | undefined, lineage?: RunLineage): string {
  if (lineage?.is_held_out_evaluation) return "Held-out evaluation";
  switch (kind) {
    case "training":
      return "Development";
    case "batch_inference":
      return "Batch";
    case "data":
      return "Data";
    case "other":
      return "Other";
    default:
      return "Other";
  }
}

function hasInvalidModelNumber(model: ModelSummary): boolean {
  if (!Number.isFinite(model.n_features)) return true;
  if (model.n_components != null && !Number.isFinite(model.n_components)) return true;
  return containsInvalidNumber(model.metrics);
}

function containsInvalidNumber(value: unknown): boolean {
  if (typeof value === "number") return !Number.isFinite(value);
  if (Array.isArray(value)) return value.some((item) => containsInvalidNumber(item));
  if (value && typeof value === "object") {
    return Object.values(value as Record<string, unknown>).some((item) => containsInvalidNumber(item));
  }
  return false;
}

function formatMetricsPreview(
  summary: Record<string, Record<string, unknown>>,
): string {
  const qualifications = Object.values(summary).filter(value => value && typeof value === "object").map(regressionMetricQualification).filter(Boolean);
  const candidates: Array<{
    rank: number;
    nodeIndex: number;
    metricIndex: number;
    key: string;
    label: string;
    value: number | number[];
  }> = [];
  Object.entries(summary).forEach(([nodeId, metrics], nodeIndex) => {
    if (typeof metrics !== "object" || !metrics) return;
    const values: Record<string, number | number[]> = {};
    collectMetricValues(metrics, values);
    const category = inferMetricCategory(nodeId, metrics, values);
    if (category === "data") return;
    orderedMetricEntriesForRunHistory(nodeId, metrics).forEach(([key, label, value], metricIndex) => {
      candidates.push({
        rank: metricCategoryRank(category),
        nodeIndex,
        metricIndex,
        key,
        label,
        value,
      });
    });
  });
  const parts = candidates
    .sort((a, b) => (
      a.rank - b.rank ||
      a.nodeIndex - b.nodeIndex ||
      a.metricIndex - b.metricIndex
    ))
    .slice(0, 3)
    .map(({ key, label, value }) => `${label}=${formatRunHistoryMetricValue(key, value)}`);
  if (qualifications.length) parts.push(qualifications[0] as string);
  return parts.length > 0 ? parts.join(", ") : "—";
}

function formatRunHistoryMetricValue(key: string, value: number | number[]): string {
  if (Array.isArray(value)) {
    if (key === "explained_variance_ratio") {
      const total = value.reduce((sum, item) => sum + item, 0);
      return `${(total * 100).toFixed(1)}%`;
    }
    if (key === "cumulative_variance") {
      return value.length ? `${(value[value.length - 1] * 100).toFixed(1)}%` : "—";
    }
    return value.length ? formatMetric(value[0]) : "—";
  }
  // Same rounding as the artifact detail panel; counts stay whole.
  return Number.isInteger(value) ? String(value) : formatMetricValue(value);
}

function safeFilename(value: string): string {
  return value
    .trim()
    .replace(/[^A-Za-z0-9._-]+/g, "-")
    .replace(/-+/g, "-")
    .replace(/^-|-$/g, "")
    .slice(0, 80) || "runs";
}
</script>

<style scoped>
.run-identity-build {
  display: inline-flex;
  align-items: center;
  gap: 0.25rem;
}
/*
  Canonical Zen vocabulary — same tokens as ProjectContent: 0.9375rem base,
  1.75rem h1 / 1.5rem h2 at weight 500, 1080px max-width, hairline section
  dividers, single primary accent for the selected/ready state, middle-dot
  separators inside the row's small line.
*/

.models-content {
  display: flex;
  flex-direction: column;
  padding: 0 1rem;
  color: var(--text-color);
  font-size: 0.9375rem;
  line-height: 1.5;
}

:global(.content:has(.models-content)) {
  background: var(--workspace-background);
}

/* Header ----------------------------------------------------------- */

.header-actions {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  flex-wrap: wrap;
  justify-content: flex-end;
}

/* Empty / loading state ------------------------------------------ */

.model-section + .model-section {
  margin-top: 1rem;
}

/* Context strip ---------------------------------------------------- */
/* Two-cell strip — Project on the left, active-subtab summary on the
   right. Same vocabulary as DataContent's context strip. */
.context-strip {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  gap: 0;
  padding-bottom: 0.75rem;
  border-bottom: 1px solid var(--surface-border);
}

.context-item {
  appearance: none;
  background: transparent;
  border: none;
  border-right: 1px solid var(--surface-border);
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 0.15rem;
  min-width: 0;
  padding: 0.25rem 1rem 0.25rem 0;
  color: inherit;
  text-align: left;
  cursor: pointer;
  transition: color 0.15s ease;
}

.context-item:last-child {
  border-right: none;
  padding-left: 1rem;
  padding-right: 0;
}

.context-item.active-context {
  cursor: default;
}

.context-item:not(.active-context):hover strong {
  color: var(--primary-color);
}

.context-item:focus-visible {
  outline: 1px solid var(--primary-color);
  outline-offset: 2px;
}

.context-item strong {
  color: var(--text-color);
  font-size: 1rem;
  font-weight: 500;
  line-height: 1.25;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  max-width: 100%;
  transition: color 0.15s ease;
}

.context-item small {
  color: var(--text-color-secondary);
  font-size: 0.8125rem;
  line-height: 1.35;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  max-width: 100%;
}

.context-label {
  color: var(--text-color-secondary);
  font-size: 0.6875rem;
  font-weight: 600;
  letter-spacing: 0.06em;
  text-transform: uppercase;
}


.compare-workspace {
  display: flex;
  flex-direction: column;
  gap: 1rem;
}

.compare-controls {
  align-items: end;
  border-bottom: 1px solid var(--surface-border);
  display: grid;
  gap: 0.75rem;
  grid-template-columns: minmax(220px, 1fr) 150px 140px auto;
  padding-bottom: 1rem;
}

.compare-field {
  display: flex;
  flex-direction: column;
  gap: 0.35rem;
  min-width: 0;
}

.compare-field label {
  color: var(--text-color-secondary);
  font-size: 0.75rem;
  font-weight: 600;
  letter-spacing: 0.04em;
  text-transform: uppercase;
}

.compare-select {
  width: 100%;
}

.compare-error {
  color: var(--ss-danger);
  font-size: 0.875rem;
  margin: 0;
}

.compare-results {
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
  padding-bottom: 0.75rem;
}

.result-summary {
  display: flex;
  flex-direction: column;
  gap: 0.2rem;
}

.result-summary strong {
  color: var(--text-color);
  font-size: 0.9375rem;
  font-weight: 600;
}

.result-summary span {
  color: var(--text-color-secondary);
  font-size: 0.875rem;
}

/* Compare grid: tabular layout sharing the row vocabulary with the
   list — selected row gets a primary leading stripe. */
.compare-grid {
  display: flex;
  flex-direction: column;
  font-size: 0.875rem;
}

.compare-row {
  display: grid;
  grid-template-columns: minmax(0, 2fr) minmax(0, 1fr) minmax(0, 0.8fr) minmax(0, 1fr) minmax(0, 1fr) minmax(0, 1fr);
  gap: 0.75rem;
  padding: 0.6rem 0;
  border-bottom: 1px solid var(--surface-border);
  cursor: pointer;
  transition: color 0.15s ease;
}

.compare-row--result {
  grid-template-columns: minmax(0, 2fr) minmax(0, 1fr) minmax(0, 0.8fr) minmax(0, 1fr) minmax(0, 1.6fr);
}

.compare-row:last-child {
  border-bottom: none;
}

.compare-row:not(.compare-row--head):hover {
  color: var(--primary-color);
}

.compare-row:focus-visible {
  outline: 1px solid var(--primary-color);
  outline-offset: 2px;
}

.compare-row--head {
  cursor: default;
  color: var(--text-color-secondary);
  font-size: 0.6875rem;
  font-weight: 600;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  border-bottom-color: var(--surface-border);
}

.compare-row.active {
  color: var(--primary-color);
}

.compare-row span,
.compare-row strong {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.compare-row strong {
  font-weight: 500;
}

/* Run history ----------------------------------------------------- */

.runs-table {
  font-size: 0.85rem;
}

.run-history-panel {
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
}

.run-history-toolbar {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 1rem;
  padding-bottom: 0.25rem;
}

.run-kind-filter {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
}

.run-kind-filter label,
.run-history-count {
  color: var(--text-color-secondary);
  font-size: 0.8125rem;
}

.run-kind-dropdown {
  min-width: 11rem;
}

.run-name-cell {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 0.4rem;
}
.lineage-link { border: 0; background: transparent; color: var(--primary-color); cursor: pointer; padding: 0; text-decoration: underline; }
.run-name-cell.lineage-child { padding-inline-start: 1rem; border-inline-start: 2px solid var(--surface-border); }

.run-name-cell small {
  color: var(--text-color-secondary);
  white-space: nowrap;
}

.run-name {
  font-weight: 500;
}

.run-notes-hint {
  color: var(--text-color-secondary);
  font-size: 0.75rem;
}

.status-tag,
.kind-tag,
.artifact-produced-tag {
  font-size: 0.68rem;
  text-transform: uppercase;
}

.muted-dash {
  color: var(--text-color-secondary);
}

.timestamp {
  color: var(--text-color-secondary);
  font-size: 0.8rem;
}

.metrics-preview {
  color: var(--text-color-secondary);
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, "Liberation Mono", monospace;
  font-size: 0.8rem;
}

.save-form {
  display: flex;
  flex-direction: column;
  gap: 1rem;
}

.form-field {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
}

.form-field label {
  color: var(--text-color-secondary);
  font-size: 0.82rem;
  font-weight: 500;
}

.w-full {
  width: 100%;
}

/* Deploy readiness ----------------------------------------------- */

.deploy-grid {
  display: flex;
  flex-direction: column;
  gap: 1.5rem;
}

.deploy-subtitle {
  color: var(--text-color-secondary);
  font-size: 0.875rem;
  margin: 0.25rem 0 0;
}

.readiness-list {
  display: flex;
  flex-direction: column;
}

.readiness-row {
  display: flex;
  align-items: center;
  gap: 0.75rem;
  padding: 0.75rem 0;
  border-bottom: 1px solid var(--surface-border);
}

.readiness-row:last-child {
  border-bottom: none;
}

.readiness-row__main {
  display: flex;
  flex-direction: column;
  gap: 0.1rem;
}

.readiness-row__main strong {
  font-size: 0.9375rem;
  font-weight: 500;
}

.readiness-row__main small {
  color: var(--text-color-secondary);
  font-size: 0.8125rem;
}

/* Object list (the models) --------------------------------------- */

.object-section {
  display: flex;
  flex-direction: column;
  padding-bottom: 1.5rem;
  border-bottom: 1px solid var(--surface-border);
}

.object-section__head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 0.5rem;
}

.object-section__title {
  display: flex;
  align-items: baseline;
  gap: 0.5rem;
}

.object-section__count {
  color: var(--text-color-secondary);
  font-size: 0.8125rem;
  font-variant-numeric: tabular-nums;
}

.object-list {
  display: flex;
  flex-direction: column;
}

.artifact-toolbar {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  flex-wrap: wrap;
  margin-bottom: 0.75rem;
}

.artifact-search {
  width: min(320px, 100%);
}

.artifact-count {
  color: var(--text-color-secondary);
  font-size: 0.875rem;
  margin-right: auto;
}

.object-row {
  position: relative;
  display: flex;
  align-items: center;
  gap: 0.75rem;
  padding: 0.75rem 0;
  border-bottom: 1px solid var(--surface-border);
  cursor: pointer;
  user-select: none;
  transition: color 0.15s ease;
}

.artifact-checkbox {
  width: 1rem;
  height: 1rem;
  accent-color: var(--primary-color);
}

.object-row:last-child {
  border-bottom: none;
}

.object-row:hover {
  color: var(--primary-color);
}

.object-row:focus-visible {
  outline: 1px solid var(--primary-color);
  outline-offset: 2px;
}

/* Selected: leading-edge accent stripe — same vocabulary as the
   active project card on the Dashboard. */
.object-row.active::before {
  content: "";
  position: absolute;
  left: -0.5rem;
  top: 0.5rem;
  bottom: 0.5rem;
  width: 3px;
  background: var(--primary-color);
  border-radius: 0 2px 2px 0;
}

.object-row__main {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 0.1rem;
  min-width: 0;
  flex: 1;
}

.object-row__main small {
  color: var(--text-color-secondary);
  font-size: 0.8125rem;
  max-width: 100%;
  overflow-wrap: anywhere;
}

.object-row__main :deep(.p-button) {
  max-width: 100%;
  overflow-wrap: anywhere;
  text-align: left;
}

.object-row__time {
  color: var(--text-color-secondary);
  font-size: 0.8125rem;
  font-variant-numeric: tabular-nums;
  flex-shrink: 0;
}

.artifact-name-edit {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  flex-wrap: wrap;
}

.artifact-name-input {
  min-width: min(360px, 100%);
}

.dot {
  display: inline-block;
  width: 8px;
  height: 8px;
  border: 1.5px solid var(--text-color-secondary);
  border-radius: 50%;
  flex-shrink: 0;
  opacity: 0.55;
}

.dot.ready {
  background: var(--primary-color);
  border-color: var(--primary-color);
  opacity: 1;
}

.object-empty {
  color: var(--text-color-secondary);
  font-size: 0.875rem;
  margin: 0.5rem 0 0;
}

/* Selected model detail ------------------------------------------ */

.detail-section {
  display: flex;
  flex-direction: column;
  gap: 1.25rem;
  margin-top: 1rem;
  padding-top: 1.25rem;
  border-top: 1px solid var(--surface-border);
}

.detail-head {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  justify-content: space-between;
  gap: 0.75rem 1.5rem;
}

.detail-title {
  display: flex;
  flex-direction: column;
  gap: 0.375rem;
  flex: 1 1 22rem;
  min-width: 0;
}

.detail-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
}

.detail-subhead {
  font-size: 0.6875rem;
  font-weight: 600;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: var(--text-color-secondary);
}

.detail-note {
  margin: 0;
  color: var(--text-color-secondary);
  font-size: 0.875rem;
  line-height: 1.5;
}

.detail-metrics {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
}

.detail-metrics__chips {
  display: flex;
  flex-wrap: wrap;
  gap: 0.375rem;
}

.detail-qualification {
  border-top: 1px solid var(--surface-border);
  padding-top: 1rem;
}

.detail-qualification > summary {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 0.25rem 0.75rem;
  cursor: pointer;
}

.detail-name {
  font-size: 1.5rem;
  font-weight: 500;
  margin: 0;
  letter-spacing: 0;
}

.detail-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
  gap: 0.75rem 1.5rem;
  margin: 0;
}

.detail-grid > div {
  display: flex;
  flex-direction: column;
  gap: 0.15rem;
}

.detail-grid dt {
  font-size: 0.6875rem;
  font-weight: 600;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: var(--text-color-secondary);
}

.detail-grid dd {
  margin: 0;
  font-size: 0.9375rem;
  color: var(--text-color);
  font-weight: 500;
}

.metric-chip {
  display: inline-flex;
  align-items: baseline;
  gap: 0.375rem;
  padding: 0.125rem 0.5rem;
  border: 1px solid var(--surface-border);
  border-radius: 4px;
  font-size: 0.8125rem;
}

.metric-chip__label {
  color: var(--text-color-secondary);
  font-size: 0.75rem;
  font-weight: 500;
}

.metric-chip__value {
  font-weight: 500;
  font-variant-numeric: tabular-nums;
}

.detail-actions {
  display: flex;
  gap: 0.5rem;
  margin-left: -0.5rem;
}

/* Shared ---------------------------------------------------------- */

.eyebrow {
  display: block;
  color: var(--text-color-secondary);
  font-size: 0.6875rem;
  font-weight: 600;
  letter-spacing: 0.06em;
  text-transform: uppercase;
}

/* Responsive ----------------------------------------------------- */

@media (max-width: 900px) {
  .header-actions {
    justify-content: flex-start;
  }
  .context-head {
    flex-direction: column;
    align-items: flex-start;
  }
}

.run-identifiers { margin-block: 1rem; }
.run-identifiers dd { overflow-wrap: anywhere; }
</style>
