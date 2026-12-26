<template>
  <section class="run-detail">
    <Teleport v-if="!actionsInMenu" :to="actionsTarget || 'body'" :disabled="!actionsTarget">
      <div class="run-detail__actions" role="group" aria-label="Run actions">
        <template v-for="action in headerActions" :key="action.label">
          <select
            v-if="action.items?.length"
            v-model="producedArtifactUid"
            class="p-inputtext p-inputtext-sm"
            aria-label="Fitted model to open"
          >
            <option value="">Choose a fitted model</option>
            <option
              v-for="item in action.items"
              :key="item.value || item.label"
              :value="item.value || item.label"
            >
              {{ item.label }}
            </option>
          </select>
          <Button
            :label="action.label"
            :icon="action.icon"
            :title="action.title"
            :aria-label="action.ariaLabel || action.label"
            class="p-button-text p-button-sm"
            :disabled="action.disabled"
            @click="action.command?.()"
          />
        </template>
        <Teleport :to="primaryActionsTarget || 'body'" :disabled="!primaryActionsTarget">
          <ContextualActions :show-error="false" :context="runActionContext" />
        </Teleport>
      </div>
    </Teleport>
    <!-- In the Runs page these actions live in its Actions menu; only the contributed primary stays a button. -->
    <Teleport v-else :to="primaryActionsTarget || 'body'" :disabled="!primaryActionsTarget">
      <ContextualActions :show-error="false" :context="runActionContext" />
    </Teleport>
    <p v-if="contextualError" role="alert">{{ contextualError }}</p>
    <WorkspaceState v-if="error" kind="error" variant="page" :message="error">
      <Button
        icon="pi pi-refresh"
        label="Retry"
        class="p-button-text p-button-sm"
        @click="loadRun()"
      />
    </WorkspaceState>
    <WorkspaceState v-else-if="loading" kind="loading" variant="page" message="Loading run…" />
    <template v-else-if="detail">
      <p v-if="detail.error" role="status" class="evidence-gaps">
        <strong>{{
          detail.run.status === "partial" ? "Incomplete saved run:" : "Run issue:"
        }}</strong>
        {{ detail.error }}
      </p>
      <SavedPairedEvaluation
        v-if="detail.run.source_type === 'paired_evaluation'"
        :run-id="detail.run.id"
      />
      <template v-else>
        <p v-if="summaryError" role="status" class="summary-error">{{ summaryError }}</p>
        <p v-for="warning in baselineWarnings" :key="warning" role="status" class="evidence-gaps">
          <strong>Baseline warning:</strong> {{ warning }}
        </p>
        <p v-if="heldOutReuse" role="status" class="evidence-gaps">
          <strong>Held-out reuse:</strong> {{ heldOutReuse }}
        </p>
        <div v-if="detail.prediction_context" role="note" aria-label="Prediction scope">
          <p v-for="line in predictionScopeLines(detail.prediction_context)" :key="line">
            {{ line }}
          </p>
        </div>
        <table v-if="publisherFoldResults.length" aria-label="Publisher-fold replay results">
          <caption>
            Pooled out-of-fold R²
          </caption>
          <thead>
            <tr>
              <th>Target</th>
              <th>Published</th>
              <th>Sherpa</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in publisherFoldResults" :key="row.target">
              <th
                scope="row"
                :title="row.label === row.target ? undefined : `Publisher column ${row.target}`"
              >
                {{ row.label }}
              </th>
              <td>{{ row.published }}</td>
              <td>{{ row.sherpa.toFixed(4) }}</td>
            </tr>
          </tbody>
        </table>
        <table
          v-for="cv in calibrationCvResults"
          :key="cv.nodeId"
          aria-label="Cross-validated calibration results"
        >
          <caption>
            Cross-validated calibration ·
            {{
              cv.label
            }}
          </caption>
          <tbody>
            <tr>
              <th scope="row">Latent variables</th>
              <td>{{ cv.components }} ({{ cv.rule }})</td>
            </tr>
            <tr>
              <th scope="row">RMSECV</th>
              <td>{{ cv.rmsecv }}</td>
            </tr>
            <tr>
              <th scope="row">Q²</th>
              <td>{{ cv.q2 }}</td>
            </tr>
            <tr>
              <th scope="row">Fold design</th>
              <td>{{ cv.design }}</td>
            </tr>
            <tr>
              <th scope="row">Samples</th>
              <td>{{ cv.samples }}</td>
            </tr>
          </tbody>
        </table>
        <RunModelsTable
          :models="detail.fitted_models ?? []"
          :total="detail.run.produced_artifact_uids?.length ?? 0"
          :regression="runSummary?.regression ?? null"
          :step-labels="nodeLabels"
          :detailed-step="primaryModelNode(definition)?.node_id ?? null"
        />
        <ModelSummaryCard
          :summary="modelSummary"
          compact
          display="context"
          :titled="!actionsInMenu"
          :show-method="
            !summaryRegression ||
            !expandedSections.includes('Summary') ||
            route.query.view === 'provenance'
          "
          :development-run="runRole === 'Development'"
          :can-edit-selection="Boolean(detail.run.workflow_id && detail.run.project_id)"
          @edit-selection="openWorkflow"
        />
        <p v-if="studyDesign" class="study-design">
          {{ studyDesign.design }} · {{ studyDesign.rule }}<br />
          <strong>Within each fold</strong> {{ studyDesign.steps.join(" → ") }}
        </p>
        <TemplatePublicationSummary v-if="publication" :publication="publication" />
        <RetainedPopulationSummary
          ref="retainedSummaryAnchor"
          :value="detail.population_summary"
          :run-id="detail.run.id"
          :labels="nodeLabels"
          @inspect="inspectPopulationSource"
          @download="downloadPopulationMap"
        />
        <section
          v-if="populationInspection"
          class="population-inspection"
          aria-label="Excluded observations"
        >
          <button type="button" @click="populationRequests.invalidate()">Close exclusions</button>
          <p v-if="populationInspection.loading" role="status">Loading saved exclusions…</p>
          <p v-else-if="populationInspection.error" role="alert">
            {{ populationInspection.error }}
          </p>
          <RetainedPopulationMap
            v-else
            :key="populationInspection.nodeId"
            :value="populationInspection.value"
            :node-id="populationInspection.nodeId"
            :node-label="nodeLabels[populationInspection.nodeId]"
          />
        </section>
        <p v-if="populationDownloadError" role="status">{{ populationDownloadError }}</p>
        <section class="inspection" :class="{ 'inspection--summary': !inspectingNode }">
          <aside v-if="inspectingNode" aria-label="Saved run nodes">
            <button
              v-for="node in nodes"
              :key="node.id"
              :aria-current="selectedNode === node.id ? 'true' : undefined"
              @click="selectNode(node.id)"
            >
              <span>{{ node.label }}</span><small>{{
                detail.node_statuses[node.id] || "Not recorded"
              }}</small>
            </button>
          </aside>
          <div class="result">
            <Panel
              header="Summary"
              toggleable
              :collapsed="!expandedSections.includes('Summary')"
              @update:collapsed="setSectionCollapsed('Summary', $event)"
            >
              <section v-if="expandedSections.includes('Summary')" class="summary">
                <RetainedRegressionFigures
                  v-if="summaryRegression && route.query.view !== 'provenance'"
                  :value="summaryRegression.value"
                  :role="summaryRegression.role"
                  :statistics="modelSummary?.regression ?? []"
                  :component-curve="summaryCvBaseline"
                  :curve-plots="
                    summaryRegression.role === 'cross_validation' ? summaryCurvePlots : undefined
                  "
                  :calibration-cv="
                    summaryRegression.role === 'held_out_test' && summaryCvBaseline
                      ? retainedPlsCv
                      : undefined
                  "
                >
                  <template #method>
                    <section
                      v-if="
                        summaryMethod.length &&
                        modelSummary?.regression.filter(
                          (item) => item.role === summaryRegression?.role,
                        ).length === 1
                      "
                      class="method-chain"
                      aria-label="Method chain"
                    >
                      <h3>
                        {{ runRole === "Held-out evaluation" ? "What was frozen" : "Method" }}
                      </h3>
                      <ol>
                        <li v-for="(step, index) in summaryMethod" :key="index">{{ step }}</li>
                      </ol>
                    </section>
                  </template>
                </RetainedRegressionFigures>
                <p
                  v-if="
                    runRole === 'Development' &&
                    modelSummary?.componentSelection?.cvStatus === 'available' &&
                    !retainedPlsCv &&
                    summaryRegression?.role !== 'cross_validation'
                  "
                  role="note"
                >
                  Sample-level cross-validation predictions were not retained for this run.
                </p>
                <ModelSummaryCard
                  :summary="modelSummary"
                  display="details"
                  :can-edit-selection="Boolean(detail.run.workflow_id && detail.run.project_id)"
                  @edit-selection="openWorkflow"
                />
                <template v-if="application">
                  <h2>Application</h2>
                  <dl>
                    <dt>Dataset</dt>
                    <dd>{{ application.dataset?.name || "Not recorded" }}</dd>
                    <dt>Scope</dt>
                    <dd>{{ application.scope }}</dd>
                  </dl>
                  <ul>
                    <li v-for="item in application.results || []" :key="item.artifact_uid">
                      {{ item.artifact_uid }}: {{ item.status
                      }}<span v-if="item.error">. {{ item.error }}</span>
                      <span
                        v-if="
                          item.status === 'completed' &&
                          !applicationTrust.some((view) => view.artifactUid === item.artifact_uid)
                        "
                        >. Applicability unavailable: no matching row-level fitted screen was
                        retained.</span
                      >
                    </li>
                  </ul>
                  <section
                    v-for="view in applicationTrust"
                    :key="view.artifactUid"
                    class="application-trust"
                    :aria-label="`Prediction trust for ${view.artifactUid}`"
                  >
                    <h3>
                      {{ view.modelType.toUpperCase() }} prediction trust · {{ view.artifactUid }}
                    </h3>
                    <ReferenceQualityCard
                      title="Training reference-value quality"
                      :evidence="applicationReference(view.artifactUid, 'training')"
                      :calibration-rows="applicationReferenceFitRows(view.artifactUid)"
                    />
                    <ReferenceQualityCard
                      title="Applied cohort reference-value quality"
                      :evidence="applicationReference(view.artifactUid, 'evaluation')"
                      :unavailable-reason="
                        applicationReference(view.artifactUid, 'evaluation')
                          ? null
                          : 'No measured response declaration is bound to this applied cohort; prediction error cannot be evaluated from this run.'
                      "
                    />
                    <p>
                      Saved workflow version:
                      {{ applicationVersion(view.artifactUid) ?? "Unavailable" }}
                    </p>
                    <p>{{ view.claimScope }}</p>
                    <RetainedApplicationFigures
                      v-if="detail.prediction_context?.role === 'prediction_only'"
                      :view="view"
                      :heading="predictionTableFor(view.artifactUid)?.heading ?? 'Prediction'"
                      :sample-ids="applicationPlotIds"
                    />
                    <ApplicabilityPlot v-else :view="view" />
                    <p>
                      Method: {{ view.method || "Unavailable" }} · Fitted reference:
                      {{ view.referenceCount ?? "Unavailable" }} samples · T² limit:
                      {{ view.t2Limit ?? "Unavailable" }} · Q limit:
                      {{ view.qLimit ?? "Unavailable" }}
                    </p>
                    <p v-if="view.rows.length > 200">
                      Showing the first 200 of {{ view.rows.length }} rows. Download the complete
                      table.
                    </p>
                    <Button
                      label="Download prediction trust CSV"
                      class="p-button-text p-button-sm"
                      @click="exportApplicationTrust(view)"
                    />
                    <div class="application-trust__scroll">
                      <table>
                        <thead>
                          <tr>
                            <th>Applied dataset position</th>
                            <th>Prediction</th>
                            <th>Global T²/Q screen</th>
                            <th>T²</th>
                            <th>Q</th>
                            <th v-if="viewsWithRowNotes.has(view.artifactUid)">Evidence note</th>
                            <th>Advisor</th>
                          </tr>
                        </thead>
                        <tbody>
                          <tr v-for="row in view.rows.slice(0, 200)" :key="row.sampleIndex">
                            <td>{{ row.sampleIndex + 1 }}</td>
                            <td>{{ formatPrediction(row.prediction) }}</td>
                            <td>{{ trustLabel(row.status) }}</td>
                            <td>{{ row.t2 ?? "—" }}</td>
                            <td>{{ row.q ?? "—" }}</td>
                            <td v-if="viewsWithRowNotes.has(view.artifactUid)">
                              {{ row.reason || "—" }}
                            </td>
                            <td>
                              <Button
                                label="Ask Sherpa"
                                class="p-button-text p-button-sm"
                                :disabled="!applicationAdvisorAvailable"
                                @click="askApplicationAdvisor(view, row.sampleIndex)"
                              />
                            </td>
                          </tr>
                        </tbody>
                      </table>
                    </div>
                  </section>
                </template>
                <details
                  class="run-provenance"
                  :open="route.query.view === 'provenance' || undefined"
                >
                  <summary>Provenance</summary>
                  <slot name="provenance" />
                  <dl>
                    <dt>Executed</dt>
                    <dd :title="detail.run.executed_at">
                      {{ formatTimestamp(detail.run.executed_at) }}
                    </dd>
                    <dt>Recorded run name</dt>
                    <dd>{{ detail.run.name }}</dd>
                    <dt>Kind</dt>
                    <dd>{{ detail.run.run_kind }}</dd>
                    <dt v-if="detail.evidence.reason">Evidence note</dt>
                    <dd v-if="detail.evidence.reason">{{ detail.evidence.reason }}</dd>
                    <dt>Notes</dt>
                    <dd>{{ detail.notes || "None" }}</dd>
                  </dl>
                  <details class="audit-details" :open="route.query.view === 'provenance'">
                    <summary>Recorded evidence</summary>
                    <dl>
                      <dt>Saved workflow revision</dt>
                      <dd>{{ detail.integrity_hash || "Not recorded" }}</dd>
                      <dt>Retention</dt>
                      <dd>{{ detail.evidence.qualification }}</dd>
                      <dt>Executed at (UTC)</dt>
                      <dd>{{ detail.run.executed_at }}</dd>
                    </dl>
                  </details>
                  <section v-if="detail.batch" aria-label="Batch verification">
                    <h2>Batch verification</h2>
                    <dl>
                      <dt>Batch</dt>
                      <dd>
                        {{ detail.batch.batch_id }} · {{ detail.batch.batch_index }} /
                        {{ detail.batch.batch_size }}
                      </dd>
                      <dt>Execution mode</dt>
                      <dd>
                        {{
                          detail.batch.execution_mode === "apply_model"
                            ? "Apply trained model — no refit"
                            : "Run workflow — train/evaluate"
                        }}
                      </dd>
                      <dt>Dataset definition</dt>
                      <dd>
                        {{ detail.batch.dataset?.name }} —
                        {{ detail.batch.dataset_view?.name || "Default" }}
                      </dd>
                      <dt>Scope</dt>
                      <dd>{{ detail.batch.scope_label }}</dd>
                      <dt>Included samples</dt>
                      <dd>{{ detail.batch.n_included_samples }}</dd>
                    </dl>
                  </section>
                  <section aria-label="Execution environment">
                    <h2>Execution environment</h2>
                    <template v-if="detail.environment_snapshot">
                      <dl>
                        <dt>Python</dt>
                        <dd>{{ detail.environment_snapshot.python || "Not recorded" }}</dd>
                        <dt>Backend build</dt>
                        <dd>
                          {{ detail.environment_snapshot.backend_build_commit || "Not recorded" }}
                        </dd>
                      </dl>
                      <SavedValue :value="detail.environment_snapshot.packages" />
                      <details>
                        <summary>Capture and numerical library details</summary>
                        <SavedValue :value="detail.environment_snapshot" />
                      </details>
                      <Button
                        label="Export environment evidence"
                        class="p-button-text p-button-sm"
                        @click="exportEnvironment"
                      />
                    </template>
                    <p v-else>
                      Not recorded for this run. The current server environment is not substituted.
                    </p>
                  </section>
                </details>
                <p v-if="definitionError" role="status">{{ definitionError }}</p>
                <p v-if="applicationError" role="status">{{ applicationError }}</p>
                <section
                  v-if="evidenceGaps.length"
                  class="evidence-gaps"
                  aria-label="Incomplete durable evidence"
                >
                  <h2>Incomplete durable evidence</h2>
                  <p>
                    The computation may have completed, but these named outputs are not fully
                    recoverable from this saved run.
                  </p>
                  <ul>
                    <li v-for="gap in evidenceGaps" :key="`${gap.node_id}:${gap.output}`">
                      <Button
                        :label="evidenceGapLabel(gap)"
                        class="p-button-link p-button-sm"
                        @click="openEvidenceGap(gap)"
                      />
                      <Tag :value="evidenceScopeLabel(gap.category)" severity="warn" />
                      <span>{{ gap.reason }}</span>
                      <small>{{ gap.recovery }}</small>
                    </li>
                  </ul>
                  <Button
                    v-if="detail.run.workflow_id && detail.run.project_id"
                    label="Open workflow"
                    icon="pi pi-refresh"
                    class="p-button-outlined p-button-sm"
                    @click="openWorkflow"
                  />
                </section>
              </section>
            </Panel>
            <Panel
              header="Results"
              toggleable
              :collapsed="!expandedSections.includes('Results')"
              @update:collapsed="setSectionCollapsed('Results', $event)"
            >
              <template v-if="expandedSections.includes('Results')">
                <p v-if="!selectedNode">No node results were retained.</p>
                <ProgressSpinner v-else-if="nodeLoading" />
                <template v-else>
                  <h2>{{ selectedDefinition?.label || selectedNode }}</h2>
                  <p v-if="nodeFailure" role="alert">{{ nodeFailure }}</p>
                  <p v-for="message in outputMessages" :key="message" role="status">
                    {{ message }}
                  </p>
                  <RetainedPopulationMap
                    v-if="route.query.output === 'exclusions'"
                    :key="`${detail.run.id}:${selectedNode}`"
                    :value="values.exclusions"
                    :node-id="selectedNode"
                    :node-label="selectedDefinition?.label || selectedNode"
                  />
                  <section
                    v-if="nodeTrust"
                    class="application-trust"
                    aria-label="Retained prediction trust"
                  >
                    <h3>Per-file prediction trust</h3>
                    <p>Fitted model: {{ values.model_id }}</p>
                    <p>
                      Applied workflow version:
                      {{ detail.run.workflow_version_id ?? "Unavailable" }}
                    </p>
                    <ApplicabilityPlot :view="nodeTrust" :sample-ids="trustSampleIds" />
                    <p>
                      {{ nodeTrust.claimScope }} Method: {{ nodeTrust.method || "Unavailable" }} ·
                      Fitted reference: {{ nodeTrust.referenceCount ?? "Unavailable" }} samples · T²
                      limit: {{ nodeTrust.t2Limit ?? "Unavailable" }} · Q limit:
                      {{ nodeTrust.qLimit ?? "Unavailable" }}
                    </p>
                    <p v-if="nodeTrust.rows.length > 200">
                      Showing the first 200 of {{ nodeTrust.rows.length }} rows. Download the
                      complete table.
                    </p>
                    <Button
                      label="Download prediction trust CSV"
                      class="p-button-text p-button-sm"
                      @click="exportApplicationTrust(nodeTrust, trustSampleIds)"
                    />
                    <div class="application-trust__scroll">
                      <table>
                        <thead>
                          <tr>
                            <th>{{ trustSampleIds ? "Sample ID" : "File dataset position" }}</th>
                            <th>Prediction</th>
                            <th>Global T²/Q screen</th>
                            <th>T²</th>
                            <th>Q</th>
                            <th>Advisor</th>
                          </tr>
                        </thead>
                        <tbody>
                          <tr v-for="row in nodeTrust.rows.slice(0, 200)" :key="row.sampleIndex">
                            <td>{{ trustSampleIds?.[row.sampleIndex] ?? row.sampleIndex + 1 }}</td>
                            <td>{{ formatPrediction(row.prediction) }}</td>
                            <td>{{ trustLabel(row.status) }}</td>
                            <td>{{ row.t2 ?? "—" }}</td>
                            <td>{{ row.q ?? "—" }}</td>
                            <td>
                              <Button
                                label="Ask Sherpa"
                                class="p-button-text p-button-sm"
                                :disabled="!applicationAdvisorAvailable"
                                @click="askRunApplicationAdvisor(row.sampleIndex)"
                              />
                            </td>
                          </tr>
                        </tbody>
                      </table>
                    </div>
                  </section>
                  <p
                    v-else-if="
                      detail.run.run_kind === 'batch_inference' &&
                      selectedDefinition?.node_type === 'model.load_apply'
                    "
                    role="status"
                  >
                    Applicability unavailable: no matching, exact fitted row-level screen was
                    retained for this applied model.
                  </p>
                  <Dropdown
                    v-if="presentationOptions.length"
                    :model-value="selectedPresentation?.presentation.presentation_id"
                    :options="presentationOptions"
                    option-label="label"
                    option-value="value"
                    aria-label="Scientific result"
                    @update:model-value="selectPresentation"
                  />
                  <p v-if="presentationError" role="status">{{ presentationError }}</p>
                  <p v-if="presentationAvailabilityNotice" role="status">
                    {{ presentationAvailabilityNotice }}
                  </p>
                  <ValidationLedger
                    v-if="validationRows.length"
                    :rows="validationRows"
                    :title="`${detail?.run.name || 'run'}-${selectedNode || 'validation'}`"
                  />
                  <p v-if="ledgerUnavailableReason" role="status">{{ ledgerUnavailableReason }}</p>
                  <section v-if="predictionTable" aria-label="Retained predictions">
                    <p v-if="!predictionTable.identityLabel">
                      Specimen IDs were unavailable. Row numbers refer to the saved input.
                    </p>
                    <div class="prediction-table-scroll">
                      <table class="prediction-table">
                        <thead>
                          <tr>
                            <th scope="col">Source row</th>
                            <th v-if="predictionTable.identityLabel" scope="col">
                              {{ predictionTable.identityLabel }}
                            </th>
                            <th scope="col">{{ predictionTable.heading }}</th>
                          </tr>
                        </thead>
                        <tbody>
                          <tr v-for="row in predictionTable.rows" :key="row.index">
                            <td>{{ row.index + 1 }}</td>
                            <td v-if="predictionTable.identityLabel">{{ row.identity }}</td>
                            <td>
                              {{
                                typeof row.value === "number"
                                  ? Number(row.value.toPrecision(8))
                                  : "Unavailable"
                              }}
                            </td>
                          </tr>
                        </tbody>
                      </table>
                    </div>
                  </section>
                  <section v-else-if="showRetainedValueFallback" aria-label="Retained values">
                    <p>The saved view is unavailable. These values are shown as recorded.</p>
                    <section v-for="(value, port) in values" :key="port">
                      <h3>{{ port }}</h3>
                      <SavedValue :value="value" />
                    </section>
                  </section>
                  <SavedValue
                    v-else-if="
                      !validationRows.length &&
                      nodeOutput &&
                      selectedPresentation &&
                      !selectedPresentation.presentation.modes.includes('plot') &&
                      selectedPresentation.presentation.kind !== 'numeric_matrix'
                    "
                    :value="nodeOutput.presentation_value"
                    scientific
                  />
                  <QuickPlotModal
                    v-else-if="
                      nodeOutput &&
                      selectedDefinition &&
                      (!validationRows.length ||
                        selectedPresentation?.presentation.modes.includes('plot'))
                    "
                    :key="selectedNode"
                    embedded
                    :model-value="true"
                    :table-only="
                      !!selectedPresentation &&
                      !selectedPresentation.presentation.modes.includes('plot')
                    "
                    :node-output="nodeOutput"
                    :node-type="selectedDefinition.node_type"
                    :node-label="selectedDefinition.label || selectedNode"
                    :node-input="nodeInput"
                    :node-inputs="nodeInputs"
                  />
                  <p v-else-if="!selectedDefinition">
                    No saved node definition is available for scientific plotting. Retained values
                    are shown below.
                  </p>
                  <p v-else-if="!rawNodeOutput">No scientific output was retained for this node.</p>
                  <section
                    v-if="samplePredictions"
                    :aria-label="`${samplePredictions.title} by sample`"
                  >
                    <h3>{{ samplePredictions.title }}</h3>
                    <Button
                      label="Download CSV"
                      class="p-button-text p-button-sm"
                      @click="downloadSamplePredictions"
                    />
                    <div class="prediction-table-scroll">
                      <table class="prediction-table">
                        <thead>
                          <tr>
                            <th scope="col">Sample</th>
                            <th
                              v-for="(column, i) in samplePredictions.columns"
                              :key="i"
                              scope="col"
                            >
                              {{ column }}
                            </th>
                          </tr>
                        </thead>
                        <tbody>
                          <tr v-for="(row, i) in samplePredictions.rows" :key="i">
                            <th scope="row">{{ row.sample }}</th>
                            <td v-for="(cell, j) in row.cells" :key="j">
                              {{ formatAppliedCell(cell, samplePredictions.decimals[j]) }}
                            </td>
                          </tr>
                        </tbody>
                      </table>
                    </div>
                  </section>
                  <details v-if="Object.keys(values).length" class="audit-details">
                    <summary>Raw saved outputs (for audit)</summary>
                    <details
                      v-for="(value, port) in values"
                      :key="port"
                      @toggle="rawOpen[port] = ($event.target as HTMLDetailsElement).open"
                    >
                      <summary>{{ port }}</summary>
                      <pre v-if="rawOpen[port]">{{ JSON.stringify(value, null, 2) }}</pre>
                    </details>
                  </details>
                </template>
              </template>
            </Panel>
            <Panel
              header="Validation"
              toggleable
              :collapsed="!expandedSections.includes('Validation')"
              @update:collapsed="setSectionCollapsed('Validation', $event)"
            >
              <template v-if="expandedSections.includes('Validation')">
                <p v-if="nodeLoading" role="status">Loading validation…</p>
                <template v-else>
                  <h3>Diagnostics</h3>
                  <SavedValue v-if="diagnostics" :value="diagnostics" scientific />
                  <p v-else>No validation diagnostics were retained for this node.</p>
                  <h3>Parameters used in this run</h3>
                  <SavedValue
                    v-if="effectiveParameters !== undefined"
                    :value="effectiveParameters"
                  />
                  <p v-else role="status">
                    Not recorded for this run; current defaults are not substituted.
                  </p>
                  <h3>Parameters set in the workflow</h3>
                  <SavedValue v-if="selectedDefinition" :value="selectedDefinition.parameters" />
                  <p v-else>Authored parameters were not retained.</p>
                </template>
              </template>
            </Panel>
          </div>
        </section>
      </template>
      <details class="run-name-editor">
        <summary>Rename run</summary>
        <div class="run-name-row">
          <label for="retained-run-name">Run name</label>
          <input
            id="retained-run-name"
            v-model="runNameDraft"
            class="run-detail__name"
            aria-label="Run name"
            maxlength="255"
            :disabled="runNameSaving"
            @blur="saveRunName"
            @keydown.enter.prevent="($event.target as HTMLInputElement).blur()"
          />
        </div>
        <p v-if="runNameError" role="alert">{{ runNameError }}</p>
      </details>
    </template>
  </section>
</template>

<script setup lang="ts">
import SavedPairedEvaluation from "@/components/SavedPairedEvaluation.vue";
import RetainedPopulationSummary from "@/components/results/RetainedPopulationSummary.vue";
import RetainedPopulationMap from "@/components/results/RetainedPopulationMap.vue";
/* eslint-disable @typescript-eslint/no-explicit-any -- saved node payloads use the shared scientific renderer contract. */
import { computed, ref, shallowRef, watch, onBeforeUnmount } from "vue";
import { useRoute, useRouter } from "vue-router";
import Button from "primevue/button";
import Panel from "primevue/panel";
import ProgressSpinner from "primevue/progressspinner";
import WorkspaceState from "@/components/workspace/WorkspaceState.vue";
import Dropdown from "primevue/dropdown";
import Tag from "primevue/tag";
import api from "@/api/client";
import ReferenceQualityCard from "@/components/ReferenceQualityCard.vue";
import type { ReferenceValueEvidence } from "@/types";
import { applicationReferenceEvidence } from "@/utils/referenceQuality";
import { focusSavedRun, releaseSavedRun } from "@/lib/sherpaAttention";
import { useProjectStore } from "@/stores/project";
import { useAuthStore } from "@/stores/auth";
import { useAdvisorStore } from "@/stores/advisor";
import { useAppConfig } from "@/composables/useAppConfig";
import { requestAdvisorPrompt } from "@/lib/advisorPromptActions";
import { buildNodeOutput } from "@/utils/nodeOutput";
import {
  availableScientificPresentations,
  resolveScientificPresentation,
  projectScientificPresentation,
  presentationResolutionError,
  scientificPlotOptions,
} from "@/utils/scientificPresentation";
import QuickPlotModal from "@/views/workflow-builder/modals/QuickPlotModal.vue";
import SavedValue from "./SavedValue.vue";
import {
  appliedResultTable,
  type AppliedCell,
  type AppliedResultTable,
} from "@/utils/appliedResultTable";
import { columnDecimals, formatMeasurement } from "@/utils/scientificDisplay";
import { downloadCsv, downloadJson } from "@/utils/download";
import {
  applicationTrustView,
  retainedNodeTrustView,
  type ApplicationTrustView,
} from "@/utils/applicationTrust";
import ContextualActions from "@/components/ContextualActions.vue";
import { useContextualActions } from "@/composables/useContextualActions";
import ValidationLedger from "@/components/ValidationLedger.vue";
import ApplicabilityPlot from "@/components/ApplicabilityPlot.vue";
import RetainedApplicationFigures from "@/components/RetainedApplicationFigures.vue";
import RetainedRegressionFigures from "@/components/RetainedRegressionFigures.vue";
import { buildPlsComponentCurvePlot } from "@/utils/scientificPlots";
import TemplatePublicationSummary from "@/components/TemplatePublicationSummary.vue";
import { templatePublication } from "@/composables/useTemplateProvenanceFilter";
import ModelSummaryCard from "@/components/ModelSummaryCard.vue";
import RunModelsTable from "@/components/results/RunModelsTable.vue";
import { modelResultSteps, runModelNames, type RunModel } from "@/utils/runModels";
import {
  buildModelSummary,
  compactModelMethod,
  primaryModelNode,
  publisherAnalyteLabel,
  selectedPlsCvComparison,
  summarySources,
  type ModelSummary,
  type PresentationContracts,
  type SummaryRole,
  type SummarySource,
} from "@/utils/modelSummary";
import {
  extractValidationLedgerRows,
  validationLedgerUnavailableReason,
  type ValidationLedgerRow,
} from "@/utils/validationLedger";
import { evidenceScopeLabel, visibleEvidenceGapLabel, type EvidenceGap } from "@/utils/runEvidence";
import { formatTimestamp } from "@/utils/format";
import { useScopedRequest, type ScopedRequestTicket } from "@/composables/useScopedRequest";
import { registerProjectScopeReset } from "@/stores/projectScopeRegistry";
import { predictionScopeLines, type PredictionContext } from "@/utils/predictionScope";
import { heldOutHistoryWarning } from "@/utils/heldOutHistory";

interface Evidence {
  state: string;
  reason?: string;
  storage?: string;
  sha256?: string;
}
interface Definition {
  template_origin?: unknown;
  nodes: Array<{
    node_id: string;
    node_type: string;
    label?: string;
    parameters: Record<string, unknown>;
  }>;
  edges: Array<{ from_node_id: string; to_node_id: string; from_output: string; to_input: string }>;
}
interface Detail {
  fitted_models?: RunModel[];
  population_summary?: unknown;
  prediction_context?: PredictionContext | null;
  held_out_history?: Record<string, unknown> | null;
  batch?: {
    batch_id: string;
    batch_index: number;
    batch_size: number;
    execution_mode: string;
    scope_label: string;
    dataset?: { name: string };
    dataset_view?: { name: string };
    n_included_samples: number;
  } | null;
  environment_snapshot?: Record<string, unknown> | null;
  params_snapshot?: Record<string, Record<string, unknown>> | null;
  run: {
    id: number;
    project_id: number | null;
    workflow_id?: number | null;
    workflow_version_id?: number | null;
    name: string;
    display_name?: string | null;
    workflow_name?: string | null;
    status: string;
    executed_at: string;
    produced_artifact_uids?: string[] | null;
    run_kind: string;
    source_type?: string | null;
  };
  evidence: {
    qualification: string;
    reason?: string;
    outputs: Record<string, Record<string, Evidence>>;
  };
  evidence_gaps?: EvidenceGap[];
  node_statuses: Record<string, string>;
  integrity_hash?: string;
  error?: string;
  notes?: string;
}
const route = useRoute();
const router = useRouter();
const project = useProjectStore();
const auth = useAuthStore();
const advisor = useAdvisorStore();
const { appConfig, appMode, isFeatureEnabled } = useAppConfig();
const applicationAdvisorAvailable = computed(
  () =>
    appMode.value !== "local" &&
    appConfig.value?.advisorContextPolicy !== "receipt" &&
    (isFeatureEnabled("sherpaAdvisor") || appConfig.value?.siteProfile === "pro"),
);
const emit = defineEmits<{ (event: "renamed"): void }>();
const props = defineProps<{
  actionsTarget?: HTMLElement | null;
  primaryActionsTarget?: HTMLElement | null;
  /** The host lists this run's actions in its own Actions menu. */
  actionsInMenu?: boolean;
}>();
const runActionContext = computed(() =>
  !loading.value &&
  !error.value &&
  detail.value &&
  detail.value.run.project_id === project.currentProjectId &&
  project.currentProjectId != null
    ? { surface: "run" as const, projectId: project.currentProjectId, runId: detail.value.run.id }
    : null,
);
const detail = ref<Detail | null>(null);
const retainedSummaryAnchor = ref<InstanceType<typeof RetainedPopulationSummary> | null>(null);
const producedArtifactUid = ref("");
watch(
  () => detail.value?.run.id,
  () => {
    producedArtifactUid.value = "";
  },
);
function openProducedModel() {
  const run = detail.value?.run;
  const artifacts = run?.produced_artifact_uids || [];
  const uid = artifacts.length === 1 ? artifacts[0] : producedArtifactUid.value;
  if (!run?.project_id || !artifacts.includes(uid)) return;
  void router.push({
    path: "/runs",
    query: { tab: "models", project: run.project_id, artifact: uid },
  });
}
type RunAction = {
  label: string;
  value?: string;
  icon?: string;
  title?: string;
  ariaLabel?: string;
  disabled?: boolean;
  command: () => void;
  items?: RunAction[];
};
const headerActions = computed<RunAction[]>(() => {
  const actions: RunAction[] = [
    { label: "History", icon: "pi pi-arrow-left", ariaLabel: "Back to Runs", command: backToRuns },
  ];
  const run = detail.value?.run;
  if (!run || loading.value || error.value) return actions;
  if (run.workflow_id && run.project_id)
    actions.push({
      label: "Workflow",
      icon: "pi pi-sitemap",
      title: run.workflow_name || "Source workflow",
      ariaLabel: run.workflow_name ? `Workflow: ${run.workflow_name}` : "Workflow",
      command: openWorkflow,
    });
  if (run.workflow_id) actions.push({ label: "Report", icon: "pi pi-file", command: openReport });
  if (run.status === "completed" && run.source_type !== "paired_evaluation")
    actions.push({
      label: "Open Deploy",
      icon: "pi pi-send",
      command: () => {
        void router.push({
          path: "/deploy",
          query: { run: run.id, project: run.project_id, application: `run:${run.id}` },
        });
      },
    });
  const artifacts = run.produced_artifact_uids || [];
  const modelNames = runModelNames(detail.value?.fitted_models ?? []);
  if (artifacts.length)
    actions.push({
      label: "Open model",
      disabled: !run.project_id || (artifacts.length > 1 && !producedArtifactUid.value),
      command: openProducedModel,
      // Responsive menus preserve explicit selection when the inline chooser is hidden.
      items:
        artifacts.length > 1
          ? artifacts.map((uid) => ({
              label: modelNames[uid] ?? uid,
              value: uid,
              command: () => {
                producedArtifactUid.value = uid;
                openProducedModel();
              },
            }))
          : undefined,
    });
  return actions;
});
const {
  actions: contextualActions,
  running: contextualRunning,
  error: contextualError,
  execute: executeContextualAction,
} = useContextualActions();
const headerMenuActions = computed(() => [
  ...headerActions.value.map((action) => {
    if (!action.items) return action;
    // Opening a submenu is navigation between choices, not an artifact choice.
    const { command: _command, ...submenu } = action;
    return { ...submenu, disabled: !detail.value?.run.project_id };
  }),
  ...(props.primaryActionsTarget ? [] : contextualActions.value).map((action) => ({
    label: action.label,
    icon: action.icon,
    disabled: contextualRunning.value !== null,
    loading: contextualRunning.value === action.key,
    command: () => {
      void executeContextualAction(action.key);
    },
  })),
]);
const runNameDraft = ref("");
const runNameSaving = ref(false);
const runNameError = ref("");
const definition = ref<Definition | null>(null);
const publication = computed(() =>
  templatePublication({ template_data: definition.value?.template_origin }),
);
const definitionError = ref("");
const loading = ref(false);
const nodeLoading = ref(false);
const error = ref("");
const values = shallowRef<Record<string, any>>({});
const diagnostics = shallowRef<any>(null);
const nodeFailure = computed(() =>
  typeof diagnostics.value?.error === "string" ? diagnostics.value.error : null,
);
const baselineWarnings = ref<string[]>([]);
const heldOutReuse = computed(() => heldOutHistoryWarning(detail.value?.held_out_history));
const descriptors = shallowRef<any>(null);
const presentations = shallowRef<any>(null);
const nodeInputs = shallowRef<Record<string, any>>({});
const application = shallowRef<any>(null);
const applicationOutputs = shallowRef<unknown[]>([]);
const applicationIdentity = shallowRef<{
  n_samples?: number;
  specimen_ids?: unknown[];
  sample_ids?: unknown[];
} | null>(null);
const predictionTable = computed(() => {
  if (
    detail.value?.prediction_context?.role !== "prediction_only" ||
    selectedDefinition.value?.node_type !== "model.load_apply" ||
    (selectedPresentation.value && selectedPresentation.value.sourcePort !== "result")
  )
    return null;
  return predictionTableFor(values.value.model_id);
});
function predictionTableFor(uid: string) {
  const output = applicationOutputs.value.find(
    (item) =>
      item && typeof item === "object" && (item as Record<string, unknown>).artifact_uid === uid,
  ) as
    | {
        predictions?: unknown[];
        sample_indices?: number[];
        metadata?: {
          selected_target?: string;
          target_names?: string[];
          response_identity?: { names?: string[]; units?: Array<string | null> };
        };
      }
    | undefined;
  if (
    !Array.isArray(output?.predictions) ||
    !Array.isArray(output.sample_indices) ||
    output.predictions.length !== output.sample_indices.length ||
    !output.predictions.length
  )
    return null;
  const predictions = output.predictions.map((row) =>
    Array.isArray(row) && row.length === 1 ? row[0] : row,
  );
  if (
    predictions.some(
      (value) => value !== null && (typeof value !== "number" || !Number.isFinite(value)),
    )
  )
    return null;
  const identity = applicationIdentity.value;
  const indices = output.sample_indices;
  if (
    indices.some(
      (index) =>
        !Number.isSafeInteger(index) ||
        index < 0 ||
        (identity?.n_samples != null && index >= identity.n_samples),
    ) ||
    new Set(indices).size !== indices.length
  )
    return null;
  const aligned = (column: unknown[] | undefined) =>
    Array.isArray(column) &&
    column.length === identity?.n_samples &&
    indices.every((index) => typeof column[index] === "string" && column[index].trim());
  const hasSpecimens = aligned(identity?.specimen_ids);
  const hasSamples = aligned(identity?.sample_ids);
  const column = hasSpecimens
    ? identity?.specimen_ids
    : hasSamples
      ? identity?.sample_ids
      : undefined;
  const metadata = output.metadata;
  const recorded = metadata?.response_identity;
  const target =
    metadata?.selected_target ||
    (metadata?.target_names?.length === 1 ? metadata.target_names[0] : undefined) ||
    (recorded?.names?.length === 1 ? recorded.names[0] : undefined);
  const responseIndex = target ? (recorded?.names?.indexOf(target) ?? -1) : -1;
  // A destination's reference units alone do not establish the model output's units.
  const units = responseIndex >= 0 ? recorded?.units?.[responseIndex] : undefined;
  return {
    identityLabel: hasSpecimens
      ? "Specimen ID"
      : hasSamples
        ? "Sample ID (specimen ID unavailable)"
        : null,
    heading: `${target ? `Predicted ${target}` : "Prediction (response name unavailable)"} (${units?.trim() || "units not recorded"})`,
    rows: indices.map((index, i) => ({ index, identity: column?.[index], value: predictions[i] })),
  };
}
const applicationPlotIds = computed(() => {
  const identity = applicationIdentity.value;
  if (!identity) return undefined;
  return [identity.specimen_ids, identity.sample_ids].find(
    (candidate): candidate is string[] =>
      Array.isArray(candidate) &&
      candidate.length === identity.n_samples &&
      candidate.every((id) => typeof id === "string" && id.trim().length > 0),
  );
});
const appliedSampleIds = computed<string[] | null>(() => {
  if (selectedDefinition.value?.node_type !== "model.load_apply") return null;
  const input = nodeInputs.value?.X_new as
    { y_axis?: { sample_table?: { sample_id?: unknown } } } | undefined;
  const ids = input?.y_axis?.sample_table?.sample_id;
  if (!Array.isArray(ids) || !ids.every((id) => typeof id === "string" && id.length > 0))
    return null;
  return new Set(ids).size === ids.length ? (ids as string[]) : null;
});
// The per-file trust table already lists every prediction; it then names rows by sample ID instead.
const trustSampleIds = computed(() => {
  const ids = appliedSampleIds.value;
  return nodeTrust.value && ids && ids.length === nodeTrust.value.rows.length ? ids : null;
});
// The applied model's saved output by sample, named from what the run saved with it and
// following the output chosen above. Hidden when the trust table or the validation ledger
// already lists these values per sample.
const samplePredictions = computed<AppliedResultTable | null>(() => {
  if (
    predictionTable.value ||
    selectedDefinition.value?.node_type !== "model.load_apply" ||
    nodeTrust.value ||
    validationRows.value.length
  )
    return null;
  const presentation = selectedPresentation.value?.presentation;
  const port = selectedPresentation.value?.sourcePort ?? "result";
  return appliedResultTable(
    values.value,
    port,
    appliedSampleIds.value,
    presentation?.label ?? null,
    columnDecimals,
  );
});
function formatAppliedCell(cell: AppliedCell, decimals: number | null): string {
  if (cell == null) return "—";
  return typeof cell === "number" && decimals != null
    ? formatMeasurement(cell, decimals)
    : String(cell);
}
function downloadSamplePredictions() {
  const table = samplePredictions.value;
  if (!table) return;
  const rows = [
    ["Sample", ...table.columns],
    ...table.rows.map((row) => [row.sample, ...row.cells]),
  ];
  downloadCsv(
    rows.map((row) => row.map((cell) => safeCsvCell(cell ?? ""))),
    `${detail.value?.run.name || "run"}-${table.title.toLowerCase().replace(/[^a-z0-9]+/g, "-")}.csv`,
  );
}
const applicationTrust = computed(() =>
  applicationOutputs.value
    .map(applicationTrustView)
    .filter((value): value is ApplicationTrustView => value !== null),
);
const viewsWithRowNotes = computed(
  () =>
    new Set(
      applicationTrust.value
        .filter((view) => view.rows.slice(0, 200).some((row) => row.reason))
        .map((view) => view.artifactUid),
    ),
);
function applicationMetadata(artifactUid: string): Record<string, unknown> | null {
  const output = applicationOutputs.value.find(
    (item) =>
      item &&
      typeof item === "object" &&
      !Array.isArray(item) &&
      (item as Record<string, unknown>).artifact_uid === artifactUid,
  );
  if (!output || typeof output !== "object" || Array.isArray(output)) return null;
  const metadata = (output as Record<string, unknown>).metadata;
  return metadata && typeof metadata === "object" && !Array.isArray(metadata)
    ? (metadata as Record<string, unknown>)
    : null;
}
function applicationReference(
  artifactUid: string,
  population: "training" | "evaluation",
): ReferenceValueEvidence | null {
  const output = applicationOutputs.value.find(
    (item) =>
      item &&
      typeof item === "object" &&
      !Array.isArray(item) &&
      (item as Record<string, unknown>).artifact_uid === artifactUid,
  );
  return applicationReferenceEvidence(output, population);
}
function applicationReferenceFitRows(artifactUid: string): number | null {
  const context = applicationMetadata(artifactUid)?.training_reference_fit_context;
  if (!context || typeof context !== "object" || Array.isArray(context)) return null;
  const rows = (context as Record<string, unknown>).calibration_rows;
  return typeof rows === "number" && Number.isSafeInteger(rows) && rows >= 0 ? rows : null;
}
const nodeTrust = computed(() => {
  if (
    detail.value?.run.run_kind !== "batch_inference" ||
    selectedDefinition.value?.node_type !== "model.load_apply" ||
    !selectedNode.value ||
    typeof values.value.model_id !== "string" ||
    !values.value.model_id ||
    !values.value.applicability
  )
    return null;
  const screen = values.value.applicability;
  const predictionPort = Array.isArray(screen.rows) ? "labels" : "result";
  const evidence = detail.value.evidence.outputs[selectedNode.value];
  if (
    !["model_id", "applicability", predictionPort].every(
      (port) => evidence?.[port]?.state === "exact",
    )
  )
    return null;
  const prediction = values.value[predictionPort];
  return retainedNodeTrustView(values.value.model_id, screen, prediction);
});
const applicationError = ref("");
const rawOpen = ref<Record<string, boolean>>({});
const outputMessages = ref<string[]>([]);
const modelSummary = shallowRef<ModelSummary | null>(null);
/** Every retained score of the run. The model summary keeps only those of the model it describes. */
const runSummary = shallowRef<ModelSummary | null>(null);
const retainedSummaryRecords = shallowRef<Array<{ source: SummarySource; value: unknown }>>([]);
const publisherFoldResults = computed(() => {
  const replay = retainedSummaryRecords.value.find(
    (record) => record.source.kind === "publisher_fold_replay",
  )?.value;
  if (
    !replay ||
    typeof replay !== "object" ||
    !("metrics" in replay) ||
    !Array.isArray(replay.metrics)
  )
    return [];
  return replay.metrics.flatMap((row) =>
    typeof row?.target === "string" &&
    Number.isFinite(row.sherpa_r2) &&
    (typeof row.published_r2 === "number" || typeof row.published_r2 === "string")
      ? [
          {
            target: row.target as string,
            label: publisherAnalyteLabel(row.target as string),
            published: String(row.published_r2),
            sherpa: row.sherpa_r2 as number,
          },
        ]
      : [],
  );
});
const CV_DESIGNS: Record<string, string> = {
  contiguous: "contiguous blocks",
  venetian: "venetian blinds",
  random: "random",
  leave_one_out: "leave-one-out",
  group: "whole groups",
  published: "published folds",
};
const CV_RULES: Record<string, string> = {
  fixed: "fixed",
  minimum: "minimum RMSECV",
  one_standard_error: "one-standard-error rule",
};
const studyDesign = computed(() => {
  const curve = retainedPlsCurve.value as
    | { cross_validation?: { study?: Record<string, unknown>; refitted_node_ids?: unknown } }
    | undefined;
  const cv = curve?.cross_validation;
  const study = cv?.study;
  if (!study || !Array.isArray(cv?.refitted_node_ids)) return null;
  const steps = cv.refitted_node_ids.flatMap((id) =>
    typeof id === "string" ? [nodeLabels.value[id] || id] : [],
  );
  const method = String(study.cv_method);
  const field = study.fold_column || study.group_column;
  const folds = method === "leave_one_out" ? "" : ` · ${study.folds} folds`;
  const repeats =
    Number(study.repeats) > 1 ? ` · ${study.repeats} repeats · mean scores and predictions` : "";
  return {
    steps,
    rule: CV_RULES[String(study.selection_rule)],
    design: `${CV_DESIGNS[method] ?? method}${field ? " by " + field : ""}${folds}${repeats}`,
  };
});
const calibrationCvResults = computed(() =>
  retainedSummaryRecords.value.flatMap((record) => {
    const value = record.value as Record<string, unknown> | null;
    if (
      record.source.kind !== "calibration_cv" ||
      !value ||
      value.schema_version !== "spectrasherpa-calibration-cv/1"
    )
      return [];
    const selected = value.selected as Record<string, unknown> | undefined;
    const rmsecv = selected?.rmsecv;
    const q2 = selected?.q2;
    if (
      typeof rmsecv !== "number" ||
      typeof q2 !== "number" ||
      typeof value.selected_components !== "number"
    )
      return [];
    const method = String(value.cv_method ?? "");
    const folds =
      typeof value.folds === "number" && method !== "leave_one_out" ? `, ${value.folds} folds` : "";
    const repeats =
      typeof value.repeats === "number" && value.repeats > 1 ? `, ${value.repeats} repeats` : "";
    const group =
      typeof value.group_column === "string" && value.group_column
        ? ` by ${value.group_column}`
        : "";
    return [
      {
        nodeId: record.source.nodeId,
        label: nodeLabels.value[record.source.nodeId] || record.source.nodeId,
        components: value.selected_components,
        rule:
          CV_RULES[String(value.selection_rule)] ?? String(value.selection_rule ?? "not recorded"),
        rmsecv: rmsecv.toPrecision(4),
        q2: q2.toFixed(4),
        design: `${CV_DESIGNS[method] ?? method}${group}${folds}${repeats}`,
        samples: typeof value.n_samples === "number" ? value.n_samples : "not recorded",
      },
    ];
  }),
);
const summaryError = ref("");
const populationDownloadError = ref("");
const populationInspection = ref<{
  nodeId: string;
  loading: boolean;
  value?: unknown;
  error?: string;
} | null>(null);
async function inspectPopulationSource(nodeId: string) {
  if (detail.value?.evidence.outputs[nodeId]?.exclusions?.state !== "exact") return;
  const request = populationRequests.begin();
  populationInspection.value = { nodeId, loading: true };
  try {
    const value = await read(nodeId, "exclusions");
    if (request.isCurrent()) populationInspection.value = { nodeId, loading: false, value };
  } catch (error) {
    if (request.isCurrent())
      populationInspection.value = {
        nodeId,
        loading: false,
        error: `Saved exclusions unavailable: ${failure(error)}`,
      };
  }
}
async function downloadPopulationMap(nodeId: string) {
  const owner = activeRunTicket;
  const run = detail.value?.run;
  const evidence = detail.value?.evidence.outputs[nodeId]?.exclusions;
  populationDownloadError.value = "";
  if (!owner?.isCurrent() || !run || evidence?.state !== "exact") return;
  try {
    const value = await read(nodeId, "exclusions");
    if (!owner.isCurrent()) return;
    downloadJson(
      { run_id: run.id, node_id: nodeId, port: "exclusions", evidence, value },
      `run-${run.id}-${nodeId}-exclusions.json`,
    );
  } catch (error) {
    if (owner.isCurrent())
      populationDownloadError.value = `Retained row map unavailable: ${failure(error)}`;
  }
}
const tabs = ["Summary", "Results", "Validation"];
const routedRunViews = {
  summary: "Summary",
  results: "Results",
  steps: "Results",
  outputs: "Results",
  provenance: "Summary",
  samples: "Results",
  predictions: "Results",
} as const;
const heldOutEvidence = computed(() =>
  [...(runSummary.value?.regression ?? []), ...(runSummary.value?.classification ?? [])].filter(
    (row) => row.role === "held_out_test",
  ),
);
const hasHeldOutEvidence = computed(() => heldOutEvidence.value.length > 0);
const evaluationNodeType =
  /^diagnostics\.(labeled_)?(regression|classification)_evaluator(?:_v2)?$/;
const runRole = computed(() => {
  const saved = detail.value;
  if (!saved) return undefined;
  if (
    saved.prediction_context?.role === "prediction_only" ||
    saved.run.run_kind === "batch_inference"
  )
    return "Application";
  if (saved.run.source_type === "paired_evaluation") return "Paired evaluation";
  // A development split uses the same metric role as a frozen evaluation,
  // so only a contributed role marks a frozen evaluation saved as training.
  if (contextualActions.value.some((action) => action.retainedRunRole === "held_out_evaluation"))
    return "Held-out evaluation";
  if (saved.run.run_kind === "training") return "Development";
  if (hasHeldOutEvidence.value) return "Held-out evaluation";
  return undefined;
});
const summaryRegression = computed(() => {
  const roles: SummaryRole[] =
    runRole.value === "Held-out evaluation"
      ? ["held_out_test"]
      : runRole.value === "Development"
        ? ["held_out_test", "cross_validation"]
        : [];
  for (const role of roles) {
    const statistics = modelSummary.value?.regression.filter((item) => item.role === role);
    const record = retainedSummaryRecords.value.find(
      ({ source, value }) =>
        statistics?.some((item) => item.source === `${source.nodeId}/${source.port}`) &&
        extractValidationLedgerRows(value).some((row) => row.role === role),
    );
    if (record) return { value: record.value, role, nodeId: record.source.nodeId };
  }
  return null;
});
const retainedPlsCurve = computed(
  () =>
    retainedSummaryRecords.value.find(
      (record) =>
        record.source.port === "component_curve" && record.source.kind === "component_selection",
    )?.value,
);
const retainedPlsCv = computed(() => selectedPlsCvComparison(retainedPlsCurve.value));
const summaryCurvePlots = computed(() =>
  (modelSummary.value?.componentSelection?.responses ?? []).map((response, index) => ({
    target: response.name,
    plot: buildPlsComponentCurvePlot(retainedPlsCurve.value, index),
  })),
);
const summaryMethod = computed(() => {
  const summary = modelSummary.value;
  if (!summary?.model) return [];
  return [
    ...summary.preprocessing,
    [summary.model.method, ...summary.model.settings.map(([, value]) => value)].join(" · "),
  ];
});
const summaryCvBaseline = computed(() => {
  const record = summaryRegression.value;
  const modelNode = modelSummary.value?.model?.nodeId;
  const curve = modelSummary.value?.componentSelection;
  if (!modelNode || curve?.cvStatus !== "available") return null;
  if (record?.role === "cross_validation" && record.nodeId === modelNode) return curve;
  if (record?.role !== "held_out_test") return null;
  const edges = definition.value?.edges ?? [];
  const predictorIds = edges
    .filter(
      (edge) =>
        edge.from_node_id === modelNode &&
        edge.from_output === "fitted_state" &&
        edge.to_input === "fitted_state",
    )
    .map((edge) => edge.to_node_id);
  return edges.some(
    (edge) =>
      (edge.from_node_id === modelNode || predictorIds.includes(edge.from_node_id)) &&
      edge.to_node_id === record.nodeId &&
      ["default", "y_pred"].includes(edge.to_input),
  )
    ? curve
    : null;
});
const expandedSections = ref<string[]>([]);
const inspectingNode = computed(
  () => expandedSections.value.includes("Results") || expandedSections.value.includes("Validation"),
);
function setSectionCollapsed(section: string, collapsed: boolean) {
  expandedSections.value = collapsed
    ? expandedSections.value.filter((name) => name !== section)
    : [...new Set([...expandedSections.value, section])];
  if (!collapsed && !routedView.value) setTab(section);
}
const routedView = computed(() => {
  const view = route.query.view;
  if (
    view === "predictions" &&
    !preferredApplicationNode.value &&
    detail.value?.evidence.outputs.__application__?.selection?.state === "exact"
  )
    return "Summary";
  if (typeof view === "string" && Object.prototype.hasOwnProperty.call(routedRunViews, view)) {
    return routedRunViews[view as keyof typeof routedRunViews];
  }
  return undefined;
});
const tab = computed(() => {
  if (routedView.value) return routedView.value;
  if (tabs.includes(String(route.query.view))) return String(route.query.view);
  // A link that names a saved presentation (such as a classifier's confusion matrix) asks for that result.
  if (typeof route.query.presentation === "string" && route.query.presentation) return "Results";
  // Otherwise results first: a run opens on its Summary board unless the link names a view.
  // (The page records its own automatic step choice in the address, so a step alone does not count.)
  return "Summary";
});
const selectedNode = computed(() => (typeof route.query.node === "string" ? route.query.node : ""));
function exportEnvironment() {
  if (!detail.value?.environment_snapshot) return;
  downloadJson(
    {
      run_id: detail.value.run.id,
      workflow_integrity_hash: detail.value.integrity_hash,
      environment_snapshot: detail.value.environment_snapshot,
    },
    `run-${detail.value.run.id}-environment.json`,
  );
}
const effectiveParameters = computed(() => detail.value?.params_snapshot?.[selectedNode.value]);
const selectedDefinition = computed(() =>
  definition.value?.nodes.find((node) => node.node_id === selectedNode.value),
);
const nodes = computed(() => {
  const ids = new Set([
    ...Object.keys(detail.value?.node_statuses || {}),
    ...Object.keys(detail.value?.evidence.outputs || {}),
    ...(definition.value?.nodes.map((node) => node.node_id) || []),
  ]);
  return [...ids]
    .filter((id) => !id.startsWith("__"))
    .map((id) => ({
      id,
      label: definition.value?.nodes.find((node) => node.node_id === id)?.label || id,
    }));
});
const nodeLabels = computed(() =>
  Object.fromEntries(nodes.value.map((node) => [node.id, node.label])),
);
// Prefer retained scientific evaluation over input/load nodes, while honoring
// explicit node links (including links to missing evidence).
const preferredNode = computed(() => {
  const saved = definition.value?.nodes ?? [];
  const retained = (id: string) =>
    Object.values(detail.value?.evidence.outputs[id] ?? {}).some(
      (evidence) => evidence.state === "exact",
    ) || detail.value?.evidence.outputs.__diagnostics__?.[id]?.state === "exact";
  const evaluation = saved.find(
    (node) => evaluationNodeType.test(node.node_type) && retained(node.node_id),
  );
  const model = saved.find(
    (node) => /^(model|classification)\./.test(node.node_type) && retained(node.node_id),
  );
  return evaluation?.node_id ?? model?.node_id ?? nodes.value[0]?.id;
});
const preferredApplicationNode = computed(
  () =>
    definition.value?.nodes.find(
      (node) =>
        node.node_type === "model.load_apply" &&
        detail.value?.evidence.outputs[node.node_id]?.result?.state === "exact",
    )?.node_id,
);

const evidenceGaps = computed(() => detail.value?.evidence_gaps ?? []);
const evidenceGapLabel = (gap: EvidenceGap): string =>
  visibleEvidenceGapLabel(
    gap,
    Object.fromEntries(nodes.value.map((node) => [node.id, node.label])),
  );
function openEvidenceGap(gap: EvidenceGap) {
  if (gap.node_id.startsWith("__")) return;
  void router.replace({ query: { ...route.query, view: "Results", node: gap.node_id } });
}
const rawNodeOutput = computed(() =>
  Object.keys(values.value).length
    ? buildNodeOutput(
        values.value,
        undefined,
        diagnostics.value,
        descriptors.value,
        presentations.value,
      )
    : null,
);
const presentationOptions = computed(() =>
  availableScientificPresentations(undefined, rawNodeOutput.value).map((item) => ({
    value: item.presentation.presentation_id,
    label: item.presentation.label,
  })),
);
const selectedPresentationId = computed(() => {
  // An explicit selection must still report absent evidence. On first open,
  // choose a retained, contract-declared presentation, as the canvas does.
  if (typeof route.query.presentation === "string") return route.query.presentation;
  const preferred = rawNodeOutput.value?.presentation_contract?.payload.default_presentation;
  return presentationOptions.value.some((option) => option.value === preferred)
    ? preferred
    : (presentationOptions.value[0]?.value ?? preferred);
});
const presentationAvailabilityNotice = computed(() => {
  if (typeof route.query.presentation === "string") return null;
  const contract = rawNodeOutput.value?.presentation_contract?.payload;
  if (
    !contract ||
    !selectedPresentationId.value ||
    selectedPresentationId.value === contract.default_presentation
  )
    return null;
  const preferred = contract.presentations.find(
    (item) => item.presentation_id === contract.default_presentation,
  );
  const shown = presentationOptions.value.find(
    (item) => item.value === selectedPresentationId.value,
  );
  return shown && preferred
    ? `${preferred.label} is unavailable for this run. Showing retained ${shown.label}.`
    : null;
});
const selectedPresentation = computed(() =>
  resolveScientificPresentation(undefined, rawNodeOutput.value, selectedPresentationId.value),
);
const presentationError = computed(() =>
  rawNodeOutput.value?.presentation_contract
    ? presentationResolutionError(undefined, rawNodeOutput.value, selectedPresentationId.value)
    : null,
);
const nodeOutput = computed(() =>
  rawNodeOutput.value?.presentation_contract
    ? projectScientificPresentation(rawNodeOutput.value, selectedPresentation.value)
    : rawNodeOutput.value,
);
const showRetainedValueFallback = computed(() => {
  if (!rawNodeOutput.value?.presentation_contract) return false;
  // Missing selected evidence keeps its existing explicit refusal. A generic
  // view substitutes only for a renderer, never for a missing scientific port.
  if (!selectedPresentation.value) return false;
  if (!selectedPresentation.value.presentation.modes.includes("plot")) return false;
  try {
    scientificPlotOptions(nodeOutput.value);
    return false;
  } catch {
    return true;
  }
});
const validationRows = computed<ValidationLedgerRow[]>(() =>
  extractValidationLedgerRows(nodeOutput.value?.presentation_value),
);
const ledgerUnavailableReason = computed(() =>
  validationLedgerUnavailableReason(nodeOutput.value?.presentation_value, validationRows.value),
);
const nodeInput = computed(() => Object.values(nodeInputs.value)[0]);
let cache = new Map<string, Promise<any>>();
let activeRunTicket: ScopedRequestTicket | null = null;
let pendingRunNameSave: Promise<void> | null = null;
const runIdentity = () => [
  auth.user?.id,
  auth.sessionRevision,
  String(route.params.runId ?? ""),
  String(route.query.project ?? ""),
  project.currentProjectId,
];
function clearNodeEvidence() {
  values.value = {};
  diagnostics.value = null;
  descriptors.value = null;
  presentations.value = null;
  nodeInputs.value = {};
  outputMessages.value = [];
  rawOpen.value = {};
  nodeLoading.value = false;
}
const nodeRequests = useScopedRequest(
  // This lane loads all retained ports for the node. Presentation selection is
  // a projection of those records, not a new owner (and can resolve on arrival).
  () => [...runIdentity(), selectedNode.value],
  clearNodeEvidence,
);
const nameRequests = useScopedRequest(runIdentity, () => {
  runNameSaving.value = false;
  runNameError.value = "";
  pendingRunNameSave = null;
});
function clearRunEvidence() {
  activeRunTicket = null;
  nodeRequests.invalidate();
  populationRequests.invalidate();
  nameRequests.invalidate();
  releaseSavedRun();
  cache = new Map();
  detail.value = null;
  definition.value = null;
  error.value = "";
  definitionError.value = "";
  application.value = null;
  applicationOutputs.value = [];
  applicationIdentity.value = null;
  applicationError.value = "";
  modelSummary.value = null;
  runSummary.value = null;
  retainedSummaryRecords.value = [];
  summaryError.value = "";
  loading.value = false;
  baselineWarnings.value = [];
  runNameDraft.value = "";
}
const populationRequests = useScopedRequest(
  () => runIdentity(),
  () => {
    populationInspection.value = null;
  },
);
const runRequests = useScopedRequest(runIdentity, clearRunEvidence);
registerProjectScopeReset(runRequests.invalidate);
const retainedIdentity = computed(() => {
  const saved = detail.value;
  if (
    !saved ||
    loading.value ||
    error.value ||
    !activeRunTicket?.isCurrent() ||
    saved.run.id !== Number(route.params.runId) ||
    saved.run.project_id == null ||
    saved.run.project_id !== project.currentProjectId ||
    (route.query.project != null && Number(route.query.project) !== project.currentProjectId)
  )
    return null;
  const workflowSha = saved.integrity_hash;
  const buildSha = saved.environment_snapshot?.backend_build_commit;
  return {
    runId: saved.run.id,
    projectId: saved.run.project_id,
    workflowSha:
      typeof workflowSha === "string" && /^[a-f\d]{64}$/i.test(workflowSha) ? workflowSha : null,
    buildSha: typeof buildSha === "string" && /^[a-f\d]{40}$/i.test(buildSha) ? buildSha : null,
  };
});
// Names the fitted model the way the design titles a run: targets, method and its size.
const modelTitle = computed(() => {
  const summary = modelSummary.value;
  if (!summary?.model) return null;
  const targets = [...new Set(summary.regression.map((item) => item.target).filter(Boolean))];
  const size = summary.model.settings
    .map(([, value]) => value)
    .find((value) => /latent variables?$|components?$/.test(value))
    ?.replace(/ latent variables?$/, " LV");
  const method = compactModelMethod(summary.model.method);
  const target =
    targets.length > 2
      ? `${targets.slice(0, 2).join(", ")} +${targets.length - 2}`
      : targets.join(", ");
  return [target, [method, size].filter(Boolean).join(" ")].filter(Boolean).join(" · ");
});
const retainedHeader = computed(() => {
  const run = detail.value?.run;
  if (!run || !retainedIdentity.value) return undefined;
  const workflow =
    run.workflow_name && run.workflow_name !== (run.display_name || run.name)
      ? run.workflow_name
      : null;
  return {
    title: modelTitle.value || run.display_name || run.name,
    role: runRole.value,
    identity: [
      `Run #${run.id}`,
      modelTitle.value ? run.display_name || run.name : null,
      workflow,
      run.status === "completed" ? "Completed" : run.status,
      formatTimestamp(run.executed_at),
    ]
      .filter(Boolean)
      .join(" · "),
  };
});
defineExpose({ headerActions: headerMenuActions, retainedIdentity, retainedHeader });
const failure = (err: any) =>
  String(err?.response?.data?.detail || err?.message || "Saved evidence could not be loaded.");
function setTab(value: string) {
  if (value) void router.replace({ query: { ...route.query, view: value } });
}
function selectNode(id: string) {
  void router.replace({
    query: { ...route.query, node: id, presentation: undefined, output: undefined },
  });
}
// Automatic choices refine the address the user opened; keep its scroll target.
function selectDefaultNode(id: string) {
  void router.replace({
    query: { ...route.query, node: id, presentation: undefined, output: undefined },
    hash: route.hash,
  });
}
function selectPresentation(id: string) {
  void router.replace({ query: { ...route.query, presentation: id } });
}
function backToRuns() {
  const query = { ...route.query };
  delete query.node;
  delete query.view;
  delete query.presentation;
  delete query.tab;
  query.section = "run_history";
  void router.push({ path: "/runs", query });
}
function openWorkflow() {
  if (!detail.value?.run.workflow_id || !detail.value.run.project_id) return;
  void router.push({
    path: "/workflow",
    query: {
      project_id: detail.value.run.project_id,
      workflow_id: detail.value.run.workflow_id,
    },
  });
}
function read(node: string, port: string, projection?: "application_identity"): Promise<any> {
  const owner = activeRunTicket;
  if (!owner?.isCurrent())
    return Promise.reject(new DOMException("Run scope changed.", "AbortError"));
  const runId = String(route.params.runId);
  const projectId = project.currentProjectId;
  const key = `${projectId}/${runId}/${node}/${port}/${projection ?? ""}`;
  const evidence = detail.value?.evidence.outputs[node]?.[port];
  if (!evidence?.storage)
    return Promise.reject(new Error(evidence?.reason || `No retained output: ${node}/${port}`));
  if (!cache.has(key)) {
    // The cache belongs to the run, not an individual node/view. Node changes
    // reject stale presentation effects without aborting another same-run reader.
    cache.set(
      key,
      api
        .get(`/runs/${runId}/outputs/${encodeURIComponent(node)}/${encodeURIComponent(port)}`, {
          params: { project_id: projectId, projection },
          signal: owner.signal,
        })
        .then((response) => (projection ? response.data[projection] : response.data.value)),
    );
  }
  return cache.get(key)!;
}
async function saveRunName() {
  const run = detail.value?.run;
  const projectId = project.currentProjectId;
  if (runNameSaving.value) return pendingRunNameSave ?? undefined;
  if (!run || projectId == null) return;
  const name = runNameDraft.value.trim();
  if (!name) {
    runNameDraft.value = run.name;
    runNameError.value = "Enter a run name.";
    return;
  }
  if (name === run.name) {
    runNameDraft.value = name;
    return;
  }
  runNameSaving.value = true;
  runNameError.value = "";
  const request = nameRequests.begin();
  const task = (async () => {
    try {
      const response = await api.patch(
        `/runs/${run.id}/name`,
        { name },
        {
          params: { project_id: projectId },
          signal: request.signal,
        },
      );
      if (!request.isCurrent() || detail.value?.run.id !== run.id) return;
      detail.value.run.name = response.data.name;
      detail.value.run.display_name = response.data.name;
      runNameDraft.value = response.data.name;
      emit("renamed");
    } catch (err) {
      if (request.isCurrent() && detail.value?.run.id === run.id) {
        runNameDraft.value = run.name;
        runNameError.value = failure(err);
      }
    } finally {
      if (request.isCurrent()) runNameSaving.value = false;
    }
  })();
  pendingRunNameSave = task;
  try {
    await task;
  } finally {
    if (pendingRunNameSave === task) pendingRunNameSave = null;
  }
}
async function openReport(): Promise<void> {
  const run = detail.value?.run;
  const owner = activeRunTicket;
  if (!run?.workflow_id || !run.project_id) return;
  if (runNameSaving.value || runNameDraft.value.trim() !== run.name) await saveRunName();
  if (
    !owner?.isCurrent() ||
    runNameError.value ||
    detail.value?.run.id !== run.id ||
    runNameDraft.value.trim() !== detail.value.run.name
  )
    return;
  await router.push({
    path: "/report",
    query: {
      workflow: run.workflow_id,
      run: run.id,
      project: run.project_id,
    },
  });
}
async function loadRun(allowProjectSelection = true) {
  clearRunEvidence();
  populationDownloadError.value = "";
  const request = runRequests.begin();
  activeRunTicket = request;
  if (!route.params.runId) {
    loading.value = false;
    return;
  }
  loading.value = true;
  try {
    const linkedProjectId = Number(route.query.project);
    if (
      Number.isSafeInteger(linkedProjectId) &&
      linkedProjectId > 0 &&
      linkedProjectId !== project.currentProjectId &&
      allowProjectSelection
    ) {
      await project.selectProject(linkedProjectId);
    } else if (allowProjectSelection) {
      await project.ensureProjectForBrowserTab();
    }
    if (!request.isCurrent()) return;
    if (
      !project.currentProjectId ||
      (route.query.project && Number(route.query.project) !== project.currentProjectId)
    )
      throw new Error("Select the project that owns this run.");
    const response = await api.get<Detail>(`/runs/${route.params.runId}/evidence`, {
      params: { project_id: project.currentProjectId },
      signal: request.signal,
    });
    if (!request.isCurrent()) return;
    detail.value = response.data;
    runNameDraft.value = response.data.run.name;
    runNameError.value = "";
    focusSavedRun(Number(response.data.run.workflow_id), Number(route.params.runId));
    void advisor.switchScope({
      projectId: project.currentProjectId,
      tabKey: "models",
      subscopeKey: `run:${route.params.runId}`,
      resourceType: "execution_run",
      resourceId: Number(route.params.runId),
      title: response.data.run.name,
    });
    if (response.data.run.source_type === "paired_evaluation") return;
    try {
      const saved = await read("__workflow__", "definition");
      if (!request.isCurrent()) return;
      if (saved?.schema_version !== 1 || !Array.isArray(saved.nodes) || !Array.isArray(saved.edges))
        throw new Error("Saved workflow definition is unsupported.");
      definition.value = saved;
    } catch (err) {
      if (request.isCurrent()) definitionError.value = failure(err);
    }
    if (!request.isCurrent()) return;
    if (detail.value.evidence.outputs.__application__?.selection?.state === "exact") {
      try {
        const saved = await read("__application__", "selection");
        if (!request.isCurrent()) return;
        application.value = saved;
        const successful = Array.isArray(saved?.successful_artifact_uids)
          ? saved.successful_artifact_uids
          : [];
        const outputs: unknown[] = [];
        for (const uid of successful) {
          if (typeof uid !== "string") continue;
          if (detail.value.evidence.outputs[uid]?.default?.state !== "exact") {
            applicationError.value = `Prediction evidence for ${uid} is unavailable: exact output was not retained.`;
            continue;
          }
          try {
            outputs.push(await read(uid, "default"));
          } catch (err) {
            if (request.isCurrent())
              applicationError.value = `Prediction evidence for ${uid} could not be loaded: ${failure(err)}`;
          }
          if (!request.isCurrent()) return;
        }
        applicationOutputs.value = outputs;
        if (
          response.data.prediction_context?.role === "prediction_only" &&
          response.data.evidence.outputs.__application__?.input?.state === "exact"
        ) {
          const identity = await read("__application__", "input", "application_identity").catch(
            () => null,
          );
          if (!request.isCurrent()) return;
          applicationIdentity.value = identity;
        }
      } catch (err) {
        if (request.isCurrent()) applicationError.value = failure(err);
      }
    } else if (detail.value.evidence.outputs.__application__?.selection) {
      applicationError.value =
        "Application context unavailable: exact selection evidence was not retained.";
    }
    if (!request.isCurrent()) return;
    if (route.query.trust === "1" && detail.value.run.run_kind === "batch_inference") {
      const filePrefix = /^file_\d+::/.exec(selectedNode.value)?.[0];
      const modelNode = definition.value?.nodes.find(
        (node) =>
          node.node_type === "model.load_apply" &&
          (!filePrefix || node.node_id.startsWith(filePrefix)),
      );
      if (modelNode && modelNode.node_id !== selectedNode.value) {
        await router.replace({
          query: { ...route.query, node: modelNode.node_id },
          hash: route.hash,
        });
        if (!request.isCurrent()) return;
      }
    }
    void loadBaselineWarnings(request);
    void loadModelSummary(request);
    const defaultNode =
      route.query.view === "predictions" ? preferredApplicationNode.value : preferredNode.value;
    if (!selectedNode.value && defaultNode) selectDefaultNode(defaultNode);
    else await loadNode();
  } catch (err) {
    if (request.isCurrent()) error.value = failure(err);
  } finally {
    if (request.isCurrent()) loading.value = false;
  }
}
function formatPrediction(value: unknown): string {
  return Array.isArray(value) ? value.join(", ") : String(value ?? "Unavailable");
}
function applicationVersion(artifactUid: string): number | null {
  const lineage = Array.isArray(application.value?.artifact_lineage)
    ? application.value.artifact_lineage
    : [];
  const record = lineage.find((item: any) => item?.artifact_uid === artifactUid);
  if (Number.isSafeInteger(record?.workflow_version_id)) return record.workflow_version_id;
  return nodeTrust.value?.artifactUid === artifactUid &&
    Number.isSafeInteger(detail.value?.run.workflow_version_id)
    ? detail.value!.run.workflow_version_id!
    : null;
}
function trustLabel(status: ApplicationTrustView["rows"][number]["status"]): string {
  return status === "outside_global_screen"
    ? "Outside global screen"
    : status === "within_global_screen"
      ? "Within global screen; unqualified"
      : "Unavailable";
}
function askApplicationAdvisor(view: ApplicationTrustView, sampleIndex: number): void {
  const run = detail.value?.run;
  const record = detail.value?.evidence.outputs[view.artifactUid]?.default;
  if (!applicationAdvisorAvailable.value || !run?.workflow_id || !run.project_id || !record?.sha256)
    return;
  requestAdvisorPrompt(
    "Explain this applied row's retained global predictor-space screen, its limits, and the next check. Do not infer prediction correctness or local support.",
    {
      diagnosticScope: {
        project_id: run.project_id,
        model_kind: "application",
        reference: {
          kind: "saved_application",
          artifact_uid: view.artifactUid,
          workflow_id: run.workflow_id,
          run_id: run.id,
          output_sha256: record.sha256,
          sample_index: sampleIndex,
        },
      },
    },
  );
}
function askRunApplicationAdvisor(sampleIndex: number): void {
  const run = detail.value?.run;
  const record = detail.value?.evidence.outputs[selectedNode.value]?.applicability;
  if (!applicationAdvisorAvailable.value || !run?.workflow_id || !run.project_id || !record?.sha256)
    return;
  requestAdvisorPrompt(
    "Explain this saved per-file prediction row's retained global predictor-space screen and its limits. Do not infer prediction correctness or local support.",
    {
      diagnosticScope: {
        project_id: run.project_id,
        model_kind: "run_application",
        reference: {
          kind: "saved_run_application",
          workflow_id: run.workflow_id,
          run_id: run.id,
          node_id: selectedNode.value,
          output_sha256: record.sha256,
          sample_index: sampleIndex,
        },
      },
    },
  );
}
function safeCsvCell(value: string | number | null): string | number | null {
  if (typeof value !== "string") return value;
  let index = 0;
  while (index < value.length) {
    const code = value.charCodeAt(index);
    if (code > 32 && code !== 127 && code !== 0xfeff && value[index].trim() !== "") break;
    index += 1;
  }
  return "=+-@".includes(value[index] ?? "") && index < value.length ? `'${value}` : value;
}
function exportApplicationTrust(
  view: ApplicationTrustView,
  sampleIds: string[] | null = null,
): void {
  downloadCsv(
    [
      [
        "artifact_uid",
        "workflow_version_id",
        "model_type",
        "dataset_position",
        "prediction",
        "global_screen",
        "t2",
        "q",
        "t2_limit",
        "q_limit",
        "reference_count",
        "method",
        "reason",
        ...(sampleIds ? ["sample_id"] : []),
      ],
      ...view.rows.map((row) =>
        [
          view.artifactUid,
          applicationVersion(view.artifactUid),
          view.modelType,
          row.sampleIndex + 1,
          formatPrediction(row.prediction),
          trustLabel(row.status),
          row.t2,
          row.q,
          view.t2Limit,
          view.qLimit,
          view.referenceCount,
          view.method,
          row.reason,
          ...(sampleIds ? [sampleIds[row.sampleIndex] ?? null] : []),
        ].map((value) => safeCsvCell(value)),
      ),
    ],
    `prediction-trust-${view.artifactUid.replace(/[^A-Za-z0-9._-]/g, "_")}.csv`,
  );
}
// Separate from the model card so a failed presentation read cannot hide a warning.
async function loadBaselineWarnings(request: ScopedRequestTicket) {
  if (!detail.value || !definition.value) return;
  const outputs = detail.value.evidence.outputs.__diagnostics__ ?? {};
  const warnings: string[] = [];
  for (const node of definition.value.nodes) {
    if (node.node_type !== "baseline.penalized_ls" || !outputs[node.node_id]) continue;
    // Missing diagnostics stay silent here; the node view names read failures.
    const value: any = await read("__diagnostics__", node.node_id).catch(() => null);
    if (!request.isCurrent()) return;
    if (typeof value?.warning === "string") warnings.push(value.warning);
  }
  baselineWarnings.value = warnings;
}
// The model card reads only retained, backend-computed statistics; a record
// that cannot be read is named rather than replaced with a recomputation.
type ProducedModelRecord = { n_components?: unknown; source_run_id?: unknown; node_id?: unknown };
async function loadModelSummary(request: ScopedRequestTicket) {
  if (!detail.value || !definition.value) return;
  try {
    const outputs = detail.value.evidence.outputs.__diagnostics__ ?? {};
    const contracts: PresentationContracts | null = outputs._scientific_presentations
      ? await read("__diagnostics__", "_scientific_presentations")
      : null;
    if (!request.isCurrent()) return;
    const model = primaryModelNode(definition.value);
    const records: Array<{ source: SummarySource; value: unknown }> = [];
    const missing: string[] = [];
    let curveMissing: string | null = null;
    for (const source of summarySources(definition.value, contracts, model?.node_id ?? null)) {
      const evidence = detail.value?.evidence.outputs[source.nodeId]?.[source.port];
      // A possible output is not a retention gap unless the run recorded it.
      if (!evidence) continue;
      if (!evidence.storage) {
        if (source.port === "component_curve")
          curveMissing = `${source.nodeId}/component_curve (not saved in this run)`;
        continue;
      }
      try {
        const value = await read(source.nodeId, source.port);
        records.push({ source, value });
        // Component tuning remains development evidence even when a frozen fit
        // computes the same curve. Don't add it to the held-out headline.
        if (
          source.port === "component_curve" &&
          source.nodeId === model?.node_id &&
          runRole.value === "Development" &&
          evidence.state === "exact"
        ) {
          const comparison = selectedPlsCvComparison(value);
          if (comparison)
            records.push({
              source: { ...source, kind: "regression_comparison" },
              value: comparison,
            });
        }
      } catch {
        missing.push(`${source.nodeId}/${source.port}`);
      }
      if (!request.isCurrent()) return;
    }
    // With several models, the first evaluation in the workflow can belong to another model.
    // Only evaluations that the server tied to this model may stand beside its settings.
    const producedCount = detail.value?.run.produced_artifact_uids?.length ?? 0;
    const owned =
      producedCount > 1 && model
        ? modelResultSteps(detail.value?.fitted_models ?? [], model.node_id)
        : null;
    const attributed = owned
      ? records.filter((record) => owned.has(record.source.nodeId))
      : records;
    const params = detail.value?.params_snapshot ?? null;
    let summary = buildModelSummary(definition.value, params, attributed);
    // Automatic component choice without a saved curve: the fitted model this run's model
    // node produced still records how many components it kept. Only that model counts.
    const produced = detail.value?.run.produced_artifact_uids ?? [];
    const runId = detail.value?.run.id;
    const modelNodeId = summary.model?.nodeId;
    let countRecovered = false;
    if (produced.length === 1 && summary.model?.componentCountMissing) {
      try {
        const { data } = await api.get<ProducedModelRecord>(
          `/models/${encodeURIComponent(produced[0])}`,
          { signal: request.signal },
        );
        if (!request.isCurrent()) return;
        if (
          typeof data?.n_components === "number" &&
          data.source_run_id === runId &&
          data.node_id === modelNodeId
        ) {
          summary = buildModelSummary(definition.value, params, attributed, data.n_components);
          countRecovered = summary.model?.componentCountMissing === false;
        }
      } catch {
        /* The summary keeps saying the count was not recorded. */
      }
      // A lookup that ends after the user moved on must not write into the new view.
      if (!request.isCurrent()) return;
    }
    modelSummary.value = summary;
    runSummary.value = owned ? buildModelSummary(definition.value, params, records) : summary;
    retainedSummaryRecords.value = records.filter((record) =>
      [
        "regression_comparison",
        "component_selection",
        "publisher_fold_replay",
        "calibration_cv",
      ].includes(record.source.kind),
    );
    // The model record restores only the count; the curve's RMSEC/RMSECV, Q², CV design and
    // selection rule are still missing, so the limitation stays, stated precisely.
    if (curveMissing) {
      missing.unshift(
        countRecovered
          ? `${modelNodeId}/component_curve (fitted LV count recovered from the saved model; component-selection and cross-validation curve not saved)`
          : curveMissing,
      );
    }
    if (missing.length)
      summaryError.value = `Some summary statistics could not be loaded: ${missing.join(", ")}.`;
  } catch (err) {
    if (request.isCurrent()) summaryError.value = `Model summary unavailable: ${failure(err)}`;
  }
}
async function loadNode() {
  const request = nodeRequests.begin();
  clearNodeEvidence();
  if (!detail.value || !selectedNode.value || !inspectingNode.value) return;
  const id = selectedNode.value;
  nodeLoading.value = true;
  const messages: string[] = [];
  const loaded: Record<string, any> = {};
  const inputs: Record<string, any> = {};
  try {
    for (const [port, evidence] of Object.entries(detail.value.evidence.outputs[id] || {})) {
      if (port === "_internal" || port.startsWith("__")) continue;
      if (evidence.state !== "exact")
        messages.push(
          `${port}: ${evidence.state === "missing" ? "Not retained. " : ""}${evidence.reason || evidence.state}`,
        );
      if (!evidence.storage) continue;
      try {
        loaded[port] = await read(id, port);
      } catch (err) {
        messages.push(`${port}: ${failure(err)}`);
      }
      if (!request.isCurrent()) return;
    }
    const optional = async (port: string) => {
      if (!request.isCurrent()) return null;
      if (!detail.value?.evidence.outputs.__diagnostics__?.[port]) return null;
      try {
        return await read("__diagnostics__", port);
      } catch (err) {
        messages.push(failure(err));
        return null;
      }
    };
    const diag = await optional(id);
    const scientific = await optional("_scientific_values");
    const presentation = await optional("_scientific_presentations");
    if (!request.isCurrent()) return;
    for (const edge of definition.value?.edges.filter((edge) => edge.to_node_id === id) || []) {
      try {
        inputs[edge.to_input] = await read(edge.from_node_id, edge.from_output);
      } catch (err) {
        messages.push(`Input ${edge.to_input}: ${failure(err)}`);
      }
      if (!request.isCurrent()) return;
    }
    if (!request.isCurrent()) return;
    values.value = loaded;
    nodeInputs.value = inputs;
    diagnostics.value = diag;
    descriptors.value = scientific?.[id];
    const record = presentation?.[id];
    presentations.value = record
      ? { digest: record.contract_digest, payload: record.contract }
      : null;
    outputMessages.value = [...new Set(messages)];
  } finally {
    if (request.isCurrent()) nodeLoading.value = false;
  }
}
onBeforeUnmount(releaseSavedRun);
// A project dropdown change must not re-select the old run's project.
// Install this before the immediate deep-link load: project selection can
// synchronously invalidate that first request and needs a replacement owner.
watch(
  () => project.currentProjectId,
  () => void loadRun(false),
);
watch([() => auth.user?.id, () => auth.sessionRevision], () => {
  // A validated replacement session may reopen the same route, but must refetch
  // its retained evidence. Logout only clears it; it does not start anonymous IO.
  if (auth.user && project.currentProjectId != null) void loadRun(false);
});
watch([() => route.params.runId, () => route.query.project], () => void loadRun(), {
  immediate: true,
});
watch(
  [() => detail.value?.run.id, tab, () => route.query.view],
  ([id, view], [previousId]) => {
    if (id !== previousId || !tabs.includes(String(route.query.view)))
      expandedSections.value = [view];
    else if (!expandedSections.value.includes(view)) expandedSections.value.push(view);
  },
  { immediate: true },
);
watch([selectedNode, inspectingNode], () => void loadNode());
watch(
  [() => route.hash, retainedSummaryAnchor, () => detail.value?.run.id, loading],
  () => {
    // The target exists only after this run's scoped async read has rendered.
    // Never scroll a late result or a previously selected run into view.
    if (
      route.hash !== "#retained-observation-exclusions" ||
      loading.value ||
      detail.value?.run.id !== Number(route.params.runId)
    )
      return;
    const target = retainedSummaryAnchor.value?.$el;
    if (target instanceof HTMLElement) target.scrollIntoView({ block: "start" });
  },
  { flush: "post" },
);
onBeforeUnmount(() => {
  runRequests.dispose();
  nodeRequests.dispose();
  populationRequests.dispose();
  nameRequests.dispose();
  cache.clear();
});
</script>

<style scoped>
.population-inspection {
  padding: 0.75rem;
  border: 1px solid var(--surface-border);
  border-radius: 0.5rem;
}
.run-detail {
  min-width: 0;
  container-type: inline-size;
  overflow-wrap: anywhere;
}
/* Record-keeping sits below the results, collapsed, as the run boards place it. */
.run-provenance {
  margin-top: 1rem;
  padding: 0.75rem 1rem;
  border: 1px solid var(--surface-border);
  border-radius: 12px;
  background: var(--surface-card);
}
.run-provenance > summary {
  cursor: pointer;
  font-weight: 600;
}
.run-provenance[open] > summary {
  margin-bottom: 0.75rem;
}
.run-detail > .run-name-editor {
  margin-top: 1rem;
}
.run-name-editor {
  margin-block: 0.5rem;
}
.run-name-editor[open] summary {
  margin-block-end: 0.75rem;
}
.run-name-row {
  display: flex;
  align-items: center;
  gap: 0.75rem;
}
.run-name-row label {
  flex: none;
}
.run-name-editor summary {
  cursor: pointer;
  color: var(--text-color-secondary);
}
.run-detail__identity {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 0.75rem;
  overflow-wrap: anywhere;
}
.run-detail__name {
  flex: 1;
  min-width: 0;
  background: var(--surface-card);
  border: 1px solid var(--surface-border);
  border-radius: 4px;
  color: var(--text-color);
  font: inherit;
  font-size: 1.125rem;
  font-weight: 600;
  max-width: min(100%, 30rem);
  padding: 0.3rem 0.45rem;
}
.run-detail__name:focus-visible {
  outline: 2px solid var(--primary-color);
  outline-offset: 2px;
}
.run-detail__identity > span:last-child {
  color: var(--text-color-secondary);
}
.run-detail__actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 0.5rem;
}
.run-detail :deep(.p-button) {
  max-width: 100%;
  white-space: normal;
  overflow-wrap: anywhere;
}
.run-detail :deep(.p-selectbutton) {
  display: flex;
  flex-wrap: wrap;
}
h2 {
  font-size: 1.15rem;
}
.summary {
  padding: 1rem 0;
}
.summary-error {
  color: var(--text-color-secondary);
  font-size: 0.875rem;
}
dl {
  display: grid;
  grid-template-columns: minmax(8rem, 12rem) minmax(0, 1fr);
  gap: 0.75rem;
}
dd {
  margin: 0;
  overflow-wrap: anywhere;
}
.inspection {
  display: grid;
  grid-template-columns: minmax(9rem, 14rem) minmax(0, 1fr);
  gap: 1rem;
  margin-top: 1rem;
}
.inspection.inspection--summary {
  grid-template-columns: minmax(0, 1fr);
}
aside {
  border-right: 1px solid var(--surface-border);
}
aside button {
  display: flex;
  flex-direction: column;
  width: 100%;
  text-align: left;
  border: 0;
  background: transparent;
  padding: 0.65rem;
  color: inherit;
  cursor: pointer;
  overflow-wrap: anywhere;
}
aside button[aria-current] {
  background: var(--highlight-bg);
  color: var(--highlight-text-color);
}
small {
  opacity: 0.7;
}
.result {
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 1rem;
}
pre {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  max-height: 32rem;
  overflow: auto;
  font-size: 0.8rem;
}
details {
  border-top: 1px solid var(--surface-border);
  padding: 0.75rem 0;
}
.prediction-table-scroll {
  overflow-x: auto;
}
.prediction-table {
  border-collapse: collapse;
  text-align: left;
}
.prediction-table th,
.prediction-table td {
  padding: 0.375rem 0.75rem;
  border-bottom: 1px solid var(--surface-border);
}
.audit-details > summary {
  cursor: pointer;
  color: var(--text-color-secondary);
  font-size: 0.875rem;
}
.audit-details dl,
.audit-details > details {
  margin-top: 0.75rem;
  font-size: 0.875rem;
}
.evidence-gaps {
  margin-top: 1.25rem;
  padding: 1rem;
  border: 1px solid var(--ss-warning);
  border-radius: 0.5rem;
}
.evidence-gaps ul {
  display: grid;
  gap: 0.75rem;
  padding-left: 1.25rem;
}
.evidence-gaps li {
  display: grid;
  grid-template-columns: max-content max-content minmax(0, 1fr);
  align-items: baseline;
  gap: 0.35rem 0.75rem;
}
.evidence-gaps li small {
  grid-column: 1 / -1;
}
.method-chain {
  margin-block: 1rem;
  padding: 0.75rem 1rem;
  border: 1px solid var(--surface-border);
  border-radius: 0.5rem;
}
.method-chain h3 {
  margin: 0 0 0.5rem;
}
.method-chain ol {
  margin: 0;
  padding-inline-start: 1.25rem;
}
.application-trust {
  margin-top: 1rem;
  padding: 1rem;
  border: 1px solid var(--surface-border);
  border-radius: 0.5rem;
}
.application-trust__scroll {
  max-height: 28rem;
  overflow: auto;
  margin-top: 0.75rem;
}
.application-trust table {
  border-collapse: collapse;
  min-width: 100%;
  text-align: left;
}
.application-trust th,
.application-trust td {
  padding: 0.45rem 0.6rem;
  border-bottom: 1px solid var(--surface-border);
  vertical-align: top;
}
@container (max-width: 40rem) {
  .run-detail :deep(.p-panel-content) {
    padding-inline: 0.25rem;
  }
  .result :deep(.p-dropdown) {
    max-width: 100%;
  }
  .inspection {
    grid-template-columns: minmax(0, 1fr);
    gap: 0.5rem;
  }
  .evidence-gaps li {
    grid-template-columns: minmax(0, 1fr);
  }
  dl {
    grid-template-columns: minmax(0, 1fr);
    gap: 0.4rem;
  }
  .run-detail :deep(.saved-value) {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
