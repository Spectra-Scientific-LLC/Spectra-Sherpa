<!-- Gives each workspace one decision beside its role and identity. -->
<template>
  <header class="workspace-header workspace-page-header">
    <div class="workspace-page-heading">
      <span v-if="role" class="workspace-page-role">{{ role }}</span>
      <div class="workspace-page-title"><h1>{{ title }}</h1><slot name="badge" /></div>
      <p v-if="identity" class="workspace-page-identity">{{ identity }}</p>
    </div>
    <ResponsiveHeaderActions :items="actions" :menu-label="menuLabel" :menu-only="!$slots.secondary && actions.length > 0">
      <template v-if="$slots.primary || primary" #primary>
        <slot name="primary">
          <Button
            v-if="primary" ref="primaryButton" :label="primary.label" :icon="primary.icon"
            :data-action="primary.dataAction" :data-guidance-ready="primary.guidanceReady" :title="primary.title"
            :disabled="primary.disabled || running" :loading="primary.loading || running" @click="run" />
        </slot>
      </template>
      <slot name="secondary" />
      <template v-if="$slots.after" #after><slot name="after" /></template>
    </ResponsiveHeaderActions>
  </header>
</template>

<script setup lang="ts">
import Button from "primevue/button";
import { useToast } from "primevue/usetoast";
import { ref, type ComponentPublicInstance } from "vue";
import ResponsiveHeaderActions, { type HeaderActionMenuItem } from "@/components/ResponsiveHeaderActions.vue";

/** The tab's existing main action, shown as the one filled button. */
export interface PagePrimaryAction {
  label: string;
  icon?: string;
  disabled?: boolean;
  loading?: boolean;
  title?: string;
  dataAction?: string;
  guidanceReady?: string;
  run: () => void | Promise<unknown>;
}

const props = withDefaults(defineProps<{
  title: string; role?: string; identity?: string; actions?: HeaderActionMenuItem[]; menuLabel?: string;
  primary?: PagePrimaryAction | null;
}>(), {
  role: "",
  identity: "",
  actions: () => [],
  menuLabel: "Actions",
  primary: null,
});
// Pages mounted without a toast service still render; failures then surface on the page.
const toast = (() => { try { return useToast(); } catch { return null; } })();
const running = ref(false);
const primaryButton = ref<ComponentPublicInstance | null>(null);

async function run(): Promise<void> {
  const action = props.primary;
  if (!action || action.disabled || running.value) return;
  running.value = true;
  try {
    await action.run();
  } catch (cause) {
    toast?.add({ severity: "error", summary: action.label, detail: cause instanceof Error ? cause.message : "Action failed." });
  } finally {
    running.value = false;
  }
}

defineExpose({ focusPrimary: () => {
  const element = primaryButton.value?.$el;
  if (element instanceof HTMLElement) element.focus();
} });
</script>

<style scoped>
/* These workspaces place their first control directly after the header. */
:where(.simplified-dashboard, .report-content, .data-content, .models-content) > .workspace-page-header {
  margin-block-end: 1rem;
}

.workspace-page-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: .75rem 1rem;
  min-width: 0;
}
.workspace-page-heading { min-width: 0; flex: 0 1 auto; overflow-wrap: anywhere; }
.workspace-page-heading h1 { margin: 0; }
.workspace-page-title { display: flex; flex-wrap: wrap; align-items: center; gap: .75rem; }
.workspace-page-role {
  display: inline-block;
  margin-block-end: .25rem;
  padding: .15rem .5rem;
  border-radius: 999px;
  background: var(--ss-accent-faint);
  color: var(--ss-accent);
}
.workspace-page-identity { margin: .25rem 0 0; color: var(--text-color-secondary); }
/* The page's one filled action sits at the right end, after Actions and any companion button. */
.workspace-page-header :deep(.responsive-header-actions__primary) { order: 3; }
.workspace-page-header :deep(.responsive-header-actions__after) { order: 2; }
</style>
