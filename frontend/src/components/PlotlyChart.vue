<template>
  <div class="plotly-chart" tabindex="0" @pointerdown="notePlotFocus" @focusin="notePlotFocus">
    <div v-if="loading" class="plotly-overlay">Rendering chart...</div>
    <div v-if="!loading && isEmpty" class="plotly-empty" role="status">
      {{ emptyMessage }}
    </div>
    <div v-if="!isEmpty && (hasSubset || contextText)" class="plot-context-controls">
      <DisplaySubsetIndicator v-if="hasSubset" />
      <MethodHelp v-if="contextText" topic="displayExports" label="Plot context" :context="contextText" />
    </div>
    <div v-if="populationUnavailable" class="plot-context-controls">
      <span role="status">Excluded overlay unavailable</span>
      <MethodHelp topic="workflowExclusions" label="Excluded observation projection" :context="populationUnavailable" />
    </div>
    <div v-if="populationActions && selectedObservations.length" class="observation-actions" aria-label="Workflow observation selection">
      <span>{{ selectedObservations.length }} selected</span>
      <Button label="Exclude from next run" size="small" :disabled="!canExclude" @click="changeObservationSelection(true)" />
      <Button label="Restore for next run" size="small" :disabled="!canRestore" @click="changeObservationSelection(false)" />
      <Button label="Clear selection" size="small" text @click="selectedObservations = []" />
      <span v-if="populationError" role="alert">{{ populationError }}</span>
    </div>
    <label v-if="spectra.length" class="peak-picker">
      Spectrum
      <select v-model="selectedSpectrum">
        <option v-for="label in spectra" :key="label" :value="label">{{ label }}</option>
        <option value="">All spectra</option>
      </select>
    </label>
    <div v-show="!isEmpty" ref="chartEl" class="plotly-canvas"></div>
  </div>
</template>

<script setup lang="ts">
import MethodHelp from "@/components/MethodHelp.vue";
import DisplaySubsetIndicator from "@/components/DisplaySubsetIndicator.vue";
import { selectionIndices } from "@/utils/sampleReview";
import { focusPlot, releasePlot, nextPlotAttentionId } from "@/lib/sherpaAttention";
import { scientificPlotRefusal } from "@/utils/scientificPlotState";
import { useDisplayPreferences } from "@/composables/useDisplayPreferences";
import { displayPlot } from "@/utils/displayPlot";
import { plotContext, plotHasSubset } from "@/utils/plotContext";
import { computed, inject, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { PLOT_SURFACE } from "@/theme/plotTheme";
import Button from "primevue/button";
import { WORKFLOW_POPULATION_ACTIONS, type WorkflowPopulationActions } from "@/utils/workflowPopulation";
import { displayObservationTraces, traceObservationRefs } from "@/utils/workflowPopulationTrace";

type PlotlyData = Record<string, unknown>;
type PlotlyLayout = Record<string, unknown>;
type PlotlyConfig = Record<string, unknown>;

interface PlotlyClickEvent {
  points: Array<{
    x: number;
    y: number;
    z?: number;
    pointIndex: number;
    curveNumber: number;
    data: PlotlyData;
  }>;
}

interface PlotlyHoverEvent {
  points: Array<{
    x: number;
    y: number;
    z?: number;
    pointIndex: number;
    curveNumber: number;
    data: PlotlyData;
  }>;
}

const props = defineProps<{
  data: PlotlyData[];
  peakSpectra?: boolean;
  selectedPointIds?: string[];
  linkLineSelection?: boolean;
  layout?: PlotlyLayout;
  config?: PlotlyConfig;
  loading?: boolean;
  emptyMessage?: string;
  attentionNodeId?: string;
  attentionPlotKey?: string;
  context?: string;
  sourcePopulation?: { shown: number; total: number };
  workflowPopulation?: { availability?: string; reason?: string; sources?: Record<string, { workflow_excluded_count?: number }> };
}>();

const emit = defineEmits<{
  click: [event: PlotlyClickEvent];
  hover: [event: PlotlyHoverEvent];
  selected: [event: unknown];
  deselect: [];
}>();

const attentionId = nextPlotAttentionId();
const notePlotFocus = () => focusPlot(attentionId, props.attentionNodeId, props.attentionPlotKey);
onBeforeUnmount(() => releasePlot(attentionId));
const chartEl = ref<HTMLDivElement | null>(null);
const displayPreferences = useDisplayPreferences();
const plotSurface = inject(PLOT_SURFACE, "screen");
const providedPopulationActions = inject<WorkflowPopulationActions | null>(WORKFLOW_POPULATION_ACTIONS, null);
const populationScope = providedPopulationActions?.scope?.();
const populationActions = computed(() => providedPopulationActions?.scope?.() === populationScope ? providedPopulationActions : null);
const selectedObservations = ref<string[]>([]);
const populationError = ref("");
const canExclude = computed(() => selectedObservations.value.some(ref => {
  const state = populationActions.value?.resolve(ref);
  return state?.restorable && !state.excluded;
}));
const canRestore = computed(() => selectedObservations.value.some(ref => populationActions.value?.resolve(ref)?.excluded));
// Pick existing line/marker pairs only. Consensus guides belong to the
// complete overlay and the retained table remains available independently.
const spectra = computed(() => {
  if (!props.peakSpectra) return [];
  const names = props.data.flatMap(trace => trace.mode === "lines" && typeof trace.legendgroup === "string"
    ? [trace.legendgroup] : []);
  return names.length >= 2 && names.every(Boolean) && new Set(names).size === names.length ? names : [];
});
const selectedSpectrum = ref("");
watch(spectra, names => {
  selectedSpectrum.value = names.length > 12 ? names[0] : "";
}, { immediate: true });
const visibleTraces = computed(() => selectedSpectrum.value
  ? props.data.filter(trace => trace.legendgroup === selectedSpectrum.value)
  : props.data || []);
const visibleLayout = computed(() => selectedSpectrum.value
  ? { ...props.layout, annotations: [], shapes: [], showlegend: false }
  : props.layout || {});
const observationData = computed(() => displayObservationTraces(visibleTraces.value, populationActions.value, new Set(selectedObservations.value)));
const observationConfig = computed(() => ({ ...props.config,
  ...(populationActions.value && props.data.some(trace => traceObservationRefs(trace).length) ? {
    modeBarButtonsToRemove: ((props.config?.modeBarButtonsToRemove ?? []) as string[]).filter(name => !["lasso2d", "select2d"].includes(name)),
  } : {}),
}));
const changeObservationSelection = (exclude: boolean) => {
  try {
    if (!populationActions.value) throw new Error("Reopen the plot in the current workflow.");
    populationActions.value.change(selectedObservations.value, exclude);
    populationError.value = "";
    selectedObservations.value = [];
  } catch (error) { populationError.value = error instanceof Error ? error.message : "Could not change workflow exclusions."; }
};
const observationEvent = (event: unknown, toggle = false) => {
  if (!populationActions.value || !event || typeof event !== "object") return;
  const points = (event as { points?: Array<{ pointIndex?: number; pointNumber?: number; data?: PlotlyData }> }).points ?? [];
  const refs = points.flatMap(point => {
    const refs = point.data ? traceObservationRefs(point.data) : [];
    const index = point.pointIndex ?? point.pointNumber;
    return typeof index === "number" && refs[index] && populationActions.value?.resolve(refs[index]) ? [refs[index]] : [];
  });
  if (!refs.length) return;
  const selected = new Set(toggle ? selectedObservations.value : []);
  for (const ref of refs) if (toggle && selected.has(ref)) selected.delete(ref); else selected.add(ref);
  selectedObservations.value = [...selected];
};
const displayed = computed(() => displayPlot(
  observationData.value, visibleLayout.value, displayPreferences,
  new Set(props.selectedPointIds || []),
  plotSurface,
));
// Container-anchored top titles otherwise share the modebar's first row.
// Reserve one screen toolbar row without changing the retained projection or
// the print layout used by offline reports.
const narrowPanel = ref(false);
const interactiveLayout = computed(() => {
  let layout = displayed.value.layout;
  const compact = (layout.meta as PlotlyLayout | undefined)?.compactAxes as PlotlyLayout | undefined;
  if (narrowPanel.value && plotSurface !== "print" && typeof compact?.x === "string" && typeof compact.y === "string") {
    layout = { ...layout,
      xaxis: { ...(layout.xaxis as PlotlyLayout), title: compact.x },
      yaxis: { ...(layout.yaxis as PlotlyLayout), title: compact.y },
    };
  }
  const title = layout.title as PlotlyLayout | undefined;
  const margin = layout.margin as PlotlyLayout | undefined;
  if (plotSurface === "print" || props.config?.displayModeBar === false
    || !title || typeof title !== "object" || title.yref !== "container" || title.yanchor !== "top"
    || typeof title.y !== "number" || title.y < 0.95
    || typeof layout.height !== "number" || layout.height <= 0 || typeof margin?.t !== "number") return layout;
  const toolbarRow = 32;
  return { ...layout, title: { ...title, y: title.y - toolbarRow / layout.height },
    margin: { ...margin, t: margin.t + toolbarRow } };
});
const refusal = computed(() => scientificPlotRefusal(props.layout));
const hasSubset = computed(() => plotHasSubset(props.layout || {}, displayed.value.omitted, props.sourcePopulation));
const contextText = computed(() => plotContext(
  props.layout || {}, props.context,
  displayed.value.omitted ? displayed.value.omissionDescription : "",
));
const populationUnavailable = computed(() => props.workflowPopulation?.availability === "unavailable"
  && Object.values(props.workflowPopulation.sources ?? {}).some(source => (source.workflow_excluded_count ?? 0) > 0)
  ? props.workflowPopulation.reason || "This operation has no scientifically defined out-of-fit observation projection. Active results remain unchanged."
  : "");
const emptyMessage = computed(
  () => refusal.value || props.emptyMessage || "No renderable plot data available.",
);
const isEmpty = computed(() => !!refusal.value || !props.data || props.data.length === 0);

type PlotlyClient = {
  downloadImage: (element: HTMLDivElement, options: Record<string, unknown>) => Promise<unknown>;
  react: (
    element: HTMLDivElement,
    data: PlotlyData[],
    layout: PlotlyLayout,
    config: PlotlyConfig,
  ) => unknown | Promise<unknown>;
  restyle: (element: HTMLDivElement, update: Record<string, unknown>) => unknown | Promise<unknown>;
  relayout: (element: HTMLDivElement, update: PlotlyLayout) => unknown | Promise<unknown>;
  purge: (element: HTMLDivElement) => void;
  Plots: {
    resize: (element: HTMLDivElement) => void;
  };
};

type PlotlyElement = HTMLDivElement & {
  on: (eventName: string, handler: (data: unknown) => void) => void;
};

let plotlyClientPromise: Promise<PlotlyClient> | null = null;
let listenersBound = false;
let resizeObserver: ResizeObserver | null = null;
let resizeFrame: number | null = null;
let disposed = false;
let renderRevision = 0;
let chartWork: Promise<unknown> = Promise.resolve();
let needsFullRender = true;

const cloneForPlotly = <T,>(value: T): T => {
  if (value == null) {
    return value;
  }
  if (typeof structuredClone === "function") {
    try {
      return structuredClone(value);
    } catch {
      // Vue proxies and some DOM-backed values can fail structuredClone.
    }
  }
  return JSON.parse(JSON.stringify(value)) as T;
};

const getPlotlyClient = async (): Promise<PlotlyClient> => {
  if (!plotlyClientPromise) {
    plotlyClientPromise = import("plotly.js-cartesian-dist-min").then(
      (mod) =>
        (mod as unknown as { default?: PlotlyClient }).default ?? (mod as unknown as PlotlyClient),
    );
  }
  return plotlyClientPromise;
};

let applyingLinkedSelection = false;

const setupEventListeners = (element: HTMLDivElement) => {
  if (disposed || chartEl.value !== element || listenersBound) return;

  const plotlyElement = element as PlotlyElement;
  if (typeof plotlyElement.on !== "function") return;

  plotlyElement.on("plotly_click", (data) => {
    observationEvent(data, true);
    emit("click", data as PlotlyClickEvent);
  });

  plotlyElement.on("plotly_hover", (data) => {
    emit("hover", data as PlotlyHoverEvent);
  });

  plotlyElement.on("plotly_selected", (data) => {
    observationEvent(data);
    if (!applyingLinkedSelection) emit("selected", data);
  });
  plotlyElement.on("plotly_deselect", () => {
    if (!applyingLinkedSelection) emit("deselect");
  });
  listenersBound = true;
};

const applySelection = () => {
  chartWork = chartWork
    .catch(() => undefined)
    .then(async () => {
      const element = chartEl.value;
      if (
        disposed ||
        !element ||
        isEmpty.value ||
        needsFullRender ||
        props.selectedPointIds === undefined
      )
        return;
      const Plotly = await getPlotlyClient();
      if (disposed || chartEl.value !== element) return;
      const selected = [...props.selectedPointIds];
      applyingLinkedSelection = true;
      try {
        // Native lasso geometry otherwise re-applies its old selection on restyle.
        // Its programmatic deselect event must not erase the linked ID selection.
        const plotted = element as HTMLDivElement & { layout?: { selections?: unknown[] } };
        if (plotted.layout?.selections?.length) await Plotly.relayout(element, { selections: [] });
        const indices = selectionIndices(displayed.value.data, new Set(selected));
        await Plotly.restyle(element, {
          selectedpoints: selected.length ? indices : displayed.value.data.map(() => null),
          ...(props.linkLineSelection
            ? {
                "line.width": indices.map((points) => (points.length ? 3 : 1) * displayPreferences.lineScale),
                opacity: indices.map((points) => (selected.length && !points.length ? 0.18 : 1)),
              }
            : {}),
        });
      } finally {
        applyingLinkedSelection = false;
      }
    });
};
watch(() => props.selectedPointIds, () => {
  const plot = chartEl.value as (HTMLDivElement & { data?: PlotlyData[] }) | null;
  if (plot?.data) {
    const desired = displayed.value.data;
    const previewChanged = plot.data.length !== desired.length || desired.some((trace, index) => {
      const before = plot.data?.[index].customdata;
      const after = trace.customdata;
      if (!Array.isArray(before) || !Array.isArray(after)) return false;
      return before.length !== after.length || after.some((id, row) => id !== before[row]);
    });
    if (previewChanged) {
      void render();
      return;
    }
  }
  applySelection();
}, { deep: true });

const isDisplayed = (element: HTMLDivElement): boolean =>
  element.isConnected !== false && element.getClientRects().length > 0;

const scheduleResize = () => {
  if (resizeFrame !== null) {
    cancelAnimationFrame(resizeFrame);
  }
  resizeFrame = requestAnimationFrame(async () => {
    resizeFrame = null;
    const element = chartEl.value;
    if (disposed || !element) return;
    const Plotly = await getPlotlyClient();
    // Plotly.Plots.resize throws when v-show has left the chart in a hidden
    // tab or collapsed panel. ResizeObserver will schedule this again once
    // the element receives a visible client rect.
    if (!disposed && chartEl.value === element && isDisplayed(element)) {
      const narrow = element.clientWidth > 0 && element.clientWidth < 340;
      if (narrow !== narrowPanel.value) {
        narrowPanel.value = narrow;
        if ((props.layout?.meta as PlotlyLayout | undefined)?.compactAxes) await render();
      }
      if (!disposed && chartEl.value === element && isDisplayed(element)) Plotly.Plots.resize(element);
    }
  });
};

const render = (layoutOnly = false): Promise<boolean> => {
  const revision = ++renderRevision;
  if (!layoutOnly) needsFullRender = true;
  const task = chartWork
    .catch(() => undefined)
    .then(async () => {
      const element = chartEl.value;
      if (disposed || !element || revision !== renderRevision) return false;
      const Plotly = await getPlotlyClient();
      if (disposed || chartEl.value !== element || revision !== renderRevision) return false;
      if (isEmpty.value) {
        Plotly.purge(element);
        listenersBound = false;
        needsFullRender = true;
        return false;
      }
      // Programmatic redraws of a linked chart must not erase the shared IDs.
      applyingLinkedSelection = props.selectedPointIds !== undefined;
      try {
        if (layoutOnly && !needsFullRender) {
          const flat: Record<string, unknown> = {};
          for (const [key, val] of Object.entries(cloneForPlotly(interactiveLayout.value))) {
            if (val && typeof val === "object" && !Array.isArray(val)) {
              for (const [subKey, subVal] of Object.entries(val as Record<string, unknown>))
                flat[`${key}.${subKey}`] = subVal;
            } else flat[key] = val;
          }
          await Plotly.relayout(element, flat);
        } else {
          await Plotly.react(
            element,
            cloneForPlotly(displayed.value.data),
            cloneForPlotly(interactiveLayout.value),
            { responsive: true, displaylogo: false, ...cloneForPlotly(observationConfig.value) },
          );
        }
      } finally {
        applyingLinkedSelection = false;
      }
      if (disposed || chartEl.value !== element) {
        Plotly.purge(element);
        return false;
      }
      // Stale work must never purge a newer rendering. All chart writes are serialized.
      if (revision !== renderRevision) return false;
      needsFullRender = false;
      setupEventListeners(element);
      applySelection();
      return true;
    });
  chartWork = task;
  return task;
};

async function downloadImage(options: Record<string, unknown>) {
  await nextTick();
  const element = chartEl.value;
  if (disposed || !element || isEmpty.value)
    throw new Error(refusal.value || "No rendered plot is available for download.");
  const rendered = await render();
  const revision = renderRevision;
  if (!rendered) throw new Error("The plot changed before download. Try again.");
  const task = chartWork.then(async () => {
    const Plotly = await getPlotlyClient();
    if (disposed || chartEl.value !== element || revision !== renderRevision)
      throw new Error("The plot changed before download. Try again.");
    await Plotly.downloadImage(element, options);
  });
  chartWork = task;
  await task;
}
defineExpose({ downloadImage });

onMounted(() => {
  void render();
  // Plotly computes width at render time; container may not be laid out yet.
  // Resize after the browser paints so the chart fills the full width.
  void nextTick(() => {
    scheduleResize();
    if (typeof ResizeObserver !== "undefined" && chartEl.value) {
      resizeObserver = new ResizeObserver(scheduleResize);
      resizeObserver.observe(chartEl.value);
    }
  });
});

// Full re-render when data or config change
watch(
  () => [observationData.value, observationConfig.value],
  () => {
    void render();
  },
  { deep: true },
);
watch(displayPreferences, () => { void render(); }, { deep: true });

// Layout and data updates share the same chart work queue as image export.
watch(
  () => props.layout,
  () => {
    void render(true);
  },
  { deep: true },
);

onBeforeUnmount(() => {
  disposed = true;
  renderRevision += 1;
  resizeObserver?.disconnect();
  resizeObserver = null;
  if (resizeFrame !== null) {
    cancelAnimationFrame(resizeFrame);
    resizeFrame = null;
  }
  if (chartEl.value && plotlyClientPromise) {
    const element = chartEl.value;
    void plotlyClientPromise.then((Plotly) => {
      Plotly.purge(element);
    });
  }
  listenersBound = false;
});
</script>

<style scoped>
.observation-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.5rem;
  padding: 0.5rem;
  color: var(--ss-text);
}
.plotly-chart:has(.peak-picker) {
  display: flex;
  flex-direction: column;
}
.plotly-chart:has(.peak-picker) .plotly-canvas {
  min-height: 0;
  flex: 1;
}
.peak-picker {
  display: flex;
  align-items: center;
  gap: .5rem;
  flex-wrap: wrap;
  padding-block: .25rem;
}
.peak-picker select {
  min-width: 0;
  max-width: 100%;
  min-height: 2.25rem;
  width: min(100%, 26rem);
  color: var(--ss-panel-text);
  background: var(--ss-panel);
  border: 1px solid var(--ss-panel-border);
  border-radius: .35rem;
  padding-inline: .5rem;
  font: inherit;
}
.plotly-chart {
  position: relative;
  width: 100%;
  height: 100%;
  min-height: 320px;
}

.plotly-canvas {
  width: 100%;
  height: 100%;
}

.plot-context-controls {
  display: flex;
  align-items: center;
  gap: .25rem;
}

.plotly-overlay,
.plotly-empty {
  position: absolute;
  top: 12px;
  left: 12px;
  right: 12px;
  padding: 8px 12px;
  border-radius: 8px;
  background: color-mix(in srgb, var(--ss-panel-inset) 8%, transparent);
  color: var(--ss-text-strong);
  font-size: 0.9rem;
  z-index: 2;
}
</style>
