<!-- Saved selections (data portfolios) shown where they come from: dataset › source files › selection. -->
<template>
  <section class="selections-card" aria-label="Selections">
    <header class="selections-card__head">
      <h2>Selections</h2>
      <small>{{ savedCount }} saved</small>
    </header>
    <p v-if="error" role="alert">{{ error }}</p>
    <ul class="selections-tree" role="tree" aria-label="Selections by dataset and source files">
      <li role="treeitem" aria-expanded="true">
        <span class="selections-node">
          <i class="pi pi-database" aria-hidden="true"></i>
          <strong>{{ datasetName }}</strong>
          <small v-if="totalSamples != null">{{ totalSamples.toLocaleString() }} samples</small>
        </span>
        <ul role="group">
          <li role="treeitem">
            <button
              type="button" class="selections-leaf" :aria-current="activeId == null ? 'true' : undefined"
              :disabled="busy" @click="emit('show-default')">
              <span>Default</span>
              <small>{{ describe(totalSamples, defaultTarget) }}</small>
            </button>
          </li>
          <li v-for="group in groups" :key="group.key" role="treeitem" aria-expanded="true">
            <span class="selections-node">
              <i class="pi pi-file" aria-hidden="true"></i>
              <span>{{ group.label }}</span>
              <small v-if="group.detail">{{ group.detail }}</small>
            </span>
            <ul role="group">
              <li v-for="selection in group.selections" :key="selection.id" role="treeitem" class="selections-row">
                <button
                  type="button" class="selections-leaf" :aria-current="activeId === selection.id ? 'true' : undefined"
                  :disabled="busy" @click="emit('show', selection.id)">
                  <span>{{ selection.name }}</span>
                  <small>{{ describe(selection.included, selection.target) }}</small>
                </button>
                <RowActions
                  :subject="selection.name"
                  :actions="[{ label: 'Delete selection', icon: 'pi pi-trash', danger: true, disabled: busy, command: () => emit('remove', selection.id) }]" />
              </li>
            </ul>
          </li>
        </ul>
      </li>
    </ul>
    <slot name="save" />
  </section>
</template>

<script setup lang="ts">
import { computed } from "vue";
import RowActions from "@/components/RowActions.vue";

export interface SelectionGroup {
  key: string;
  label: string;
  detail?: string;
  selections: Array<{ id: number; name: string; included: number | null; target: string | null }>;
}

const props = defineProps<{
  datasetName: string;
  totalSamples: number | null;
  defaultTarget: string | null;
  groups: SelectionGroup[];
  activeId: number | null;
  busy?: boolean;
  error?: string;
}>();
const emit = defineEmits<{ show: [id: number]; "show-default": []; remove: [id: number] }>();

const savedCount = computed(() => props.groups.reduce((total, group) => total + group.selections.length, 0));
function describe(included: number | null, target: string | null): string {
  const samples = included == null ? null
    : props.totalSamples != null && included !== props.totalSamples
      ? `${included.toLocaleString()} of ${props.totalSamples.toLocaleString()} samples`
      : `all ${included.toLocaleString()} samples`;
  return [samples, target].filter(Boolean).join(" · ");
}
</script>

<style scoped>
.selections-card { padding: 1rem; border: 1px solid var(--surface-border); border-radius: 12px; background: var(--surface-card); display: grid; gap: .6rem; }
.selections-card__head { display: flex; justify-content: space-between; align-items: baseline; gap: .5rem; }
.selections-card__head h2 { margin: 0; font-size: .95rem; font-weight: 600; }
.selections-card__head small, .selections-node small, .selections-leaf small { color: var(--text-color-secondary); }
.selections-tree, .selections-tree ul { list-style: none; margin: 0; padding: 0; }
/* Each level steps in, with a guide line, so dataset › files › selection reads as a tree. */
.selections-tree ul { margin-left: .55rem; padding-left: .75rem; border-left: 1px solid var(--surface-border); }
.selections-node { display: flex; flex-wrap: wrap; align-items: baseline; gap: .35rem .5rem; padding: .3rem 0; font-size: .85rem; overflow-wrap: anywhere; }
.selections-node .pi { color: var(--text-color-secondary); font-size: .8rem; }
.selections-row { display: flex; align-items: center; gap: .25rem; }
.selections-leaf {
  flex: 1 1 auto; min-width: 0; display: grid; gap: .1rem; text-align: left; padding: .35rem .5rem; margin: .1rem 0;
  border: 1px solid transparent; border-radius: 8px; background: none; color: var(--text-color); font: inherit; font-size: .85rem; cursor: pointer;
}
.selections-leaf:hover:not(:disabled) { background: var(--surface-hover); }
.selections-leaf[aria-current] { border-color: var(--ss-accent); background: var(--ss-accent-faint); }
.selections-leaf[aria-current] > span { color: var(--ss-accent); font-weight: 600; }
.selections-leaf:disabled { cursor: progress; opacity: .7; }
</style>
