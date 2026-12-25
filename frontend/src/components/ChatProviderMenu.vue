<template>
  <Button
    v-if="available"
    icon="pi pi-cog"
    class="p-button-text llm-settings-btn"
    :class="{ 'p-button-sm': compact }"
    aria-label="BYO Chat Settings"
    @click="llmMenu?.toggle($event)"
    v-tooltip.bottom="'BYO Chat Settings'"
  />
  <Menu v-if="available" ref="llmMenu" :model="llmMenuItems" :popup="true" class="llm-menu">
    <template #item="{ item }">
      <div class="llm-menu-item" :class="{ active: item.active }">
        <i class="pi pi-sparkles" style="color: var(--ss-action); font-size: 0.85rem"></i>
        <span class="llm-provider-name">{{ item.label }}</span>
        <span class="llm-model-name">{{ item.model }}</span>
      </div>
    </template>
  </Menu>
</template>

<script setup lang="ts">
import { computed, ref } from "vue";
import Button from "primevue/button";
import Menu from "primevue/menu";
import { useToast } from "primevue/usetoast";
import api from "@/api/client";
import { useAppConfig } from "@/composables/useAppConfig";
import { useLlmStore } from "@/stores/llm";
import { getErrorMessage } from "@/utils/errors";
import { chatPresets } from "@/utils/llmProviders";

defineProps<{ compact?: boolean }>();
const store = useLlmStore();
const toast = useToast();
const { appMode, appConfig, isFeatureEnabled } = useAppConfig();
// /llm-config is server-only. Recheck access when a menu command fires.
const available = computed(() => appMode.value === "local" &&
  !appConfig.value?.demo && isFeatureEnabled("sherpaAdvisor"));
const llmMenu = ref<InstanceType<typeof Menu>>();
const switching = ref(false);
const llmMenuItems = computed(() => chatPresets.map(preset => ({
  label: preset.label,
  model: preset.model,
  active: store.currentConfig?.provider === preset.value,
  disabled: switching.value || !store.currentConfig,
  command: () => switchProvider(preset),
})));

async function switchProvider(preset: typeof chatPresets[number]) {
  if (!available.value || !store.currentConfig || switching.value) return;
  switching.value = true;
  try {
    await api.post("/llm-config", {
      provider: preset.value,
      base_url: preset.url,
      model: preset.model,
      verbose: store.currentConfig.verbose,
    });
    await store.checkConfigChange();
    await store.reconnect();
    toast.add({
      severity: "success",
      summary: "LLM Provider Changed",
      detail: `Now using ${preset.label} (${preset.model})`,
      life: 3000,
    });
  } catch (error: unknown) {
    toast.add({
      severity: "error",
      summary: "Provider Change Failed",
      detail: getErrorMessage(error, "Unknown error"),
      life: 3000,
    });
  } finally {
    switching.value = false;
  }
}
</script>

<style scoped>
.llm-settings-btn {
  color: var(--ss-text-muted);
}

/* LLM Menu Styles */
.llm-menu {
  min-width: 250px;
}

.llm-menu :deep(.p-menu-list) {
  padding: 4px;
}

.llm-menu-item {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 12px;
  cursor: pointer;
  border-radius: 6px;
  transition: background 0.2s;
}

.llm-menu-item:hover {
  background: var(--ss-surface-subtle);
}

.llm-menu-item.active {
  background: var(--ss-info-surface);
  border: 1px solid var(--ss-action);
}

.llm-provider-name {
  font-size: 0.9rem;
  font-weight: 600;
  color: var(--ss-text-strong);
  flex: 1;
}

.llm-model-name {
  font-size: 0.75rem;
  color: var(--ss-text-muted);
  background: var(--ss-surface-subtle);
  padding: 2px 8px;
  border-radius: 4px;
  white-space: nowrap;
}
</style>
