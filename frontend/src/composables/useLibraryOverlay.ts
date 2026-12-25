import { computed, ref, watch } from "vue";
import { SCIENTIFIC_COLORS } from "@/theme/plotTheme";
import { seriesPalette } from "@/utils/colors";
import { scaleLibraryTraceToSamplePeaks } from "@/utils/libraryTraceScaling";

type LibraryCompareCandidate = {
  rank?: number;
  sample_rank?: number;
  global_rank?: number;
  sample_index?: number;
  library_index?: number;
  sample_trace_index?: number;
  library_trace_index?: number;
  sample?: string;
  library?: string;
  hqi?: number;
  hqi_band?: string;
  raw_hqi_band?: string;
  candidate_status?: string;
  overlap_sufficient?: boolean;
  coverage_fraction?: number;
  baseline_suspected?: boolean;
  confidence_caveats?: string;
  sample_spacing?: number | null;
  library_spacing?: number | null;
  alignment_spacing?: number | null;
  grid_aligned?: boolean;
  interpolation?: string;
  x?: Array<number | null>;
  sample_x?: Array<number | null>;
  sample_y?: Array<number | null>;
  library_x?: Array<number | null>;
  library_y?: Array<number | null>;
  comparison_x?: Array<number | null>;
  comparison_sample_y?: Array<number | null>;
  comparison_library_y?: Array<number | null>;
  y_units?: string;
};

type LibraryCompareTrace = {
  sample_index?: number;
  library_index?: number;
  sample?: string;
  library?: string;
  x?: Array<number | null>;
  y?: Array<number | null>;
};

type LibraryPayload = {
  data?: LibraryCompareCandidate[];
  samples?: LibraryCompareTrace[];
  libraries?: LibraryCompareTrace[];
};

type OverlayTrace = {
  type: "scatter";
  mode: "lines";
  name: string;
  x: Array<number | null>;
  y: Array<number | null>;
  line: { color: string; width: number };
};

// Each view owns its selection and fallback layout. Both resolve the same retained traces.
export function useLibraryOverlay(
  readPayload: () => LibraryPayload | undefined,
  formatHqi: (value?: number) => string,
  formatSpacing: (value?: number | null) => string,
) {
  const selectedLibrarySample = ref<string | null>(null);
  const selectedLibraryCandidateKeys = ref<string[]>([]);

  const libraryCompareTracePayload = computed(readPayload);

  const libraryCompareCandidates = computed<LibraryCompareCandidate[]>(() => {
    const raw = libraryCompareTracePayload.value?.data;
    return Array.isArray(raw) ? raw : [];
  });

  const libraryCompareSampleTraceMap = computed(() => {
    const traces = libraryCompareTracePayload.value?.samples;
    const map = new Map<number, LibraryCompareTrace>();
    if (!Array.isArray(traces)) return map;
    for (const trace of traces) {
      const index = Number(trace?.sample_index);
      if (Number.isFinite(index)) map.set(index, trace as LibraryCompareTrace);
    }
    return map;
  });

  const libraryCompareLibraryTraceMap = computed(() => {
    const traces = libraryCompareTracePayload.value?.libraries;
    const map = new Map<number, LibraryCompareTrace>();
    if (!Array.isArray(traces)) return map;
    for (const trace of traces) {
      const index = Number(trace?.library_index);
      if (Number.isFinite(index)) map.set(index, trace as LibraryCompareTrace);
    }
    return map;
  });

  const libraryCompareSampleOptions = computed(() => {
    const seen = new Set<string>();
    const options: Array<{ label: string; value: string }> = [];
    for (const candidate of libraryCompareCandidates.value) {
      const label = String(candidate.sample ?? `Sample ${Number(candidate.sample_index ?? options.length) + 1}`);
      if (seen.has(label)) continue;
      seen.add(label);
      options.push({ label, value: label });
    }
    return options;
  });

  const filteredLibraryCompareCandidates = computed(() => {
    if (!selectedLibrarySample.value) return libraryCompareCandidates.value;
    return libraryCompareCandidates.value.filter((candidate) => String(candidate.sample ?? "") === selectedLibrarySample.value);
  });

  const selectedLibraryCandidateRecords = computed<LibraryCompareCandidate[]>(() =>
    filteredLibraryCompareCandidates.value.filter((candidate) =>
      selectedLibraryCandidateKeys.value.includes(libraryCandidateKey(candidate))
    )
  );

  const selectedLibraryAlignmentStatus = computed(() => {
    const candidate =
      selectedLibraryCandidateRecords.value[0] ?? filteredLibraryCompareCandidates.value[0];
    if (!candidate) return null;
    const aligned = candidate.grid_aligned !== false;
    const spacing = formatSpacing(candidate.alignment_spacing);
    const sampleSpacing = formatSpacing(candidate.sample_spacing);
    const librarySpacing = formatSpacing(candidate.library_spacing);
    const spacingLabel = spacing
      ? `Δ ${spacing} cm-1`
      : sampleSpacing && librarySpacing
        ? `sample/library Δ ${sampleSpacing}/${librarySpacing} cm-1`
        : "";
    return {
      aligned,
      label: `${aligned ? "Grid aligned" : "Grid alignment warning"}${spacingLabel ? ` · ${spacingLabel}` : ""}`,
    };
  });

  watch(
    libraryCompareSampleOptions,
    (options) => {
      if (options.length === 0) {
        selectedLibrarySample.value = null;
        selectedLibraryCandidateKeys.value = [];
        return;
      }
      if (!options.some((option) => option.value === selectedLibrarySample.value)) {
        selectedLibrarySample.value = options[0].value;
      }
    },
    { immediate: true },
  );

  watch(
    selectedLibrarySample,
    () => {
      selectedLibraryCandidateKeys.value = [];
    },
  );

  watch(
    () => filteredLibraryCompareCandidates.value.map(libraryCandidateKey).join("|"),
    () => {
      if (filteredLibraryCompareCandidates.value.length === 0) {
        selectedLibraryCandidateKeys.value = [];
        return;
      }
      const validKeys = new Set(filteredLibraryCompareCandidates.value.map(libraryCandidateKey));
      const nextKeys = selectedLibraryCandidateKeys.value.filter((key) => validKeys.has(key));
      if (nextKeys.length === 0) {
        nextKeys.push(libraryCandidateKey(filteredLibraryCompareCandidates.value[0]));
      }
      selectedLibraryCandidateKeys.value = nextKeys;
    },
    { immediate: true },
  );

  const tracesForSelection = computed(() => {
    const candidates = selectedLibraryCandidateRecords.value;
    const firstCandidate = candidates[0] ?? filteredLibraryCompareCandidates.value[0];
    if (!firstCandidate) return [];
    const firstSampleTraceIndex = Number(firstCandidate?.sample_trace_index ?? firstCandidate?.sample_index);
    const firstSampleTrace = Number.isFinite(firstSampleTraceIndex)
      ? libraryCompareSampleTraceMap.value.get(firstSampleTraceIndex)
      : undefined;
    const sampleX = firstCandidate?.sample_x ?? firstCandidate?.x ?? firstSampleTrace?.x;
    const sampleY = firstCandidate?.sample_y ?? firstSampleTrace?.y;
    if (!sampleX || !sampleY) return [];
    const traces: OverlayTrace[] = [
      {
        type: "scatter",
        mode: "lines",
        x: sampleX,
        y: sampleY,
        name: firstCandidate.sample || "Sample",
        line: { color: SCIENTIFIC_COLORS.inverse, width: 2 },
      },
    ];
    for (const candidate of candidates) {
      const libraryTraceIndex = Number(candidate?.library_trace_index ?? candidate?.library_index);
      const libraryTrace = Number.isFinite(libraryTraceIndex)
        ? libraryCompareLibraryTraceMap.value.get(libraryTraceIndex)
        : undefined;
      const libraryX = candidate?.library_x ?? candidate?.x ?? libraryTrace?.x;
      const libraryY = candidate?.library_y ?? libraryTrace?.y;
      if (!libraryX || !libraryY) continue;
      traces.push({
        type: "scatter",
        mode: "lines",
        x: libraryX,
        y: scaleLibraryTraceToSamplePeaks(libraryX, libraryY, sampleX, sampleY),
        name: `${candidate.library || "Library"} (HQI ${formatHqi(candidate.hqi)})`,
        line: { color: libraryTraceColorForCandidate(candidate), width: 2 },
      });
    }
    return traces;
  });

  function libraryCandidateKey(candidate: LibraryCompareCandidate): string {
    return `${Number(candidate.sample_index ?? -1)}:${Number(candidate.library_index ?? -1)}`;
  }

  function isLibraryCandidateChecked(candidate: LibraryCompareCandidate): boolean {
    return selectedLibraryCandidateKeys.value.includes(libraryCandidateKey(candidate));
  }

  function toggleLibraryCandidate(candidate: LibraryCompareCandidate): void {
    const key = libraryCandidateKey(candidate);
    selectedLibraryCandidateKeys.value = isLibraryCandidateChecked(candidate)
      ? selectedLibraryCandidateKeys.value.filter((item) => item !== key)
      : [...selectedLibraryCandidateKeys.value, key];
  }

  function libraryTraceColorForCandidate(candidate: LibraryCompareCandidate): string {
    const palette = seriesPalette("library");
    const index = Number(candidate.library_trace_index ?? candidate.library_index ?? candidate.sample_rank ?? 0);
    return palette[Math.abs(Math.trunc(Number.isFinite(index) ? index : 0)) % palette.length];
  }

  return {
    selectedLibrarySample, libraryCompareSampleOptions, filteredLibraryCompareCandidates,
    selectedLibraryCandidateRecords, selectedLibraryAlignmentStatus, libraryCandidateKey,
    isLibraryCandidateChecked, toggleLibraryCandidate, libraryTraceColorForCandidate,
    libraryCompareCandidates, tracesForSelection,
  };
}
