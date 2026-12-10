<template>
  <section class="settings-content">
    <WorkspacePageHeader :title="settingsTitle" :identity="settingsIdentity" />
    <WorkspaceTabs
:model-value="activeTab" :tab-ids="settingsTabIds" class="settings-tabs"
      @update:model-value="selectSettingsTab">
    <TabPanel v-if="isManaged" header="Preferences">
    <!-- Hosted Pro exposes personal disclosure and acquisition preferences. -->
    <div v-if="isHostedPro" class="demo-region">
      <div class="demo-notice" role="status">
        <h3>Hosted providers are managed by your operator</h3>
      </div>
      <ApiKeysTab hitran-only />
      <IntegrationsTab v-if="auth.user" :key="auth.sessionRevision" privacy-only />
      <PlateFormatSettingsSection />
      <DisplayPreferencesSection />
      <div v-if="showGuidanceSettings" class="my-preferences">
        <span class="eyebrow">Your Account</span>
        <h3 class="my-preferences-title">My preferences</h3>
        <GuidanceSettingsSection class="pro-guidance" />
      </div>
    </div>
    <div v-else-if="isDemoMode" class="demo-region">
      <div class="demo-notice">
        <div class="demo-notice-body">
          <span class="eyebrow">Managed</span>
          <h3>Deployment settings managed by administrator</h3>
          <p>HITRAN requires your own key.</p>
        </div>
      </div>

      <ApiKeysTab />
      <IntegrationsTab v-if="auth.user" :key="auth.sessionRevision" privacy-only />
      <PlateFormatSettingsSection />
      <DisplayPreferencesSection />

      <div v-if="showGuidanceSettings" class="my-preferences">
        <span class="eyebrow">Your Account</span>
        <h3 class="my-preferences-title">My preferences</h3>
        <GuidanceSettingsSection class="demo-guidance" />
      </div>
    </div>

    </TabPanel>
      <TabPanel v-if="!isManaged" header="API Keys">
        <ApiKeysTab />
      </TabPanel>
      <TabPanel v-if="!isManaged" header="Integrations">
        <IntegrationsTab v-if="appMode === 'local' || auth.user" :key="appMode === 'local' ? 'local' : auth.sessionRevision" />
      </TabPanel>
      <TabPanel v-if="!isManaged" header="Data">
        <PlateFormatSettingsSection />
        <DisplayPreferencesSection />
      </TabPanel>
      <TabPanel v-if="!isManaged && showGuidanceSettings" header="Guidance">
        <GuidanceSettingsSection />
      </TabPanel>
      <TabPanel header="Storage">
        <RetainedStorageRecovery />
      </TabPanel>
    </WorkspaceTabs>
  </section>
</template>

<script setup lang="ts">
import WorkspacePageHeader from "@/components/workspace/WorkspacePageHeader.vue";
import { computed, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import WorkspaceTabs from "@/components/workspace/WorkspaceTabs.vue";
import TabPanel from "primevue/tabpanel";
import ApiKeysTab from "./ApiKeysTab.vue";
import GuidanceSettingsSection from "./GuidanceSettingsSection.vue";
import IntegrationsTab from "./IntegrationsTab.vue";
import PlateFormatSettingsSection from "./PlateFormatSettingsSection.vue";
import DisplayPreferencesSection from "./DisplayPreferencesSection.vue";
import RetainedStorageRecovery from "@/components/RetainedStorageRecovery.vue";
import { useAppConfig } from "@/composables/useAppConfig";
import { useDemoMode } from "@/composables/useDemoMode";
import { useAuthStore } from "@/stores/auth";

const auth = useAuthStore();
const route = useRoute();
const router = useRouter();
const activeTab = ref("api-keys");
const { isDemoMode } = useDemoMode();
const { appMode, siteProfile, isFeatureEnabled } = useAppConfig();
const isHostedPro = computed(() => appMode.value === "enterprise" && siteProfile?.value === "pro");
const isManaged = computed(() => isHostedPro.value || isDemoMode.value);
const showGuidanceSettings = computed(
  () => appMode.value !== "local" && isFeatureEnabled("sherpaGuidance"),
);
const settingsTabIds = computed(() => isManaged.value ? ["preferences", "storage"] : [
  "api-keys", "integrations", "data", ...(showGuidanceSettings.value ? ["guidance"] : []), "storage",
]);
watch([() => route.query.tab, () => route.hash, settingsTabIds], () => {
  const requested = typeof route.query.tab === "string" ? route.query.tab : route.hash?.slice(1);
  activeTab.value = requested && settingsTabIds.value.includes(requested) ? requested : settingsTabIds.value[0];
}, { immediate: true });
// The header names the open settings page and the scope its values apply to.
const SETTINGS_PAGES: Record<string, { title: string; identity: string }> = {
  preferences: { title: "Preferences", identity: "Your own display, plate and disclosure choices" },
  "api-keys": { title: "API Keys", identity: "Keys for chat providers, HITRAN and application access · apply to all projects" },
  integrations: { title: "Integrations", identity: "What leaves this computer · applies to all projects" },
  data: { title: "Data", identity: "Plate format and display defaults · apply to all projects" },
  guidance: { title: "Guidance", identity: "How much Sherpa suggests while you work" },
  storage: { title: "Storage", identity: "Saved run outputs on this computer" },
};
const settingsTitle = computed(() => SETTINGS_PAGES[activeTab.value]?.title ?? "Settings");
const settingsIdentity = computed(() => SETTINGS_PAGES[activeTab.value]?.identity ?? "");
function selectSettingsTab(tab: string): void {
  activeTab.value = tab;
  void router.replace({ query: { ...route.query, tab }, hash: "" });
}
</script>

<style scoped>
/* Settings read as a single column of cards, like a form, not a full-width canvas. */
.settings-tabs :deep(.p-tabview-panel) { display: grid; gap: 1rem; }
.settings-tabs :deep(.p-tabview-panel) > * { max-width: 860px; }
.settings-content {
  display: flex;
  flex-direction: column;
  gap: 1.5rem;
  padding: 0 1rem 3rem;
  color: var(--text-color);
  font-size: 0.9375rem;
  line-height: 1.5;
}

:global(.content:has(.settings-content)) {
  background: var(--workspace-background);
}

.eyebrow {
  color: var(--text-color-secondary);
  font-size: 0.6875rem;
  font-weight: 600;
  letter-spacing: 0.06em;
  text-transform: uppercase;
}

.demo-region {
  display: flex;
  flex-direction: column;
  gap: 1.25rem;
  max-width: 920px;
}

.demo-notice {
  display: flex;
  padding: 1.25rem;
  max-width: 920px;
  margin: 0;
  border: 1px solid var(--surface-border);
  border-radius: 8px;
  background: var(--surface-card);
}

.demo-notice-body {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
}

.demo-notice h3 {
  margin: 0;
  font-size: 1.125rem;
  font-weight: 500;
  color: var(--text-color);
}

.demo-notice p {
  margin: 0.25rem 0 0;
  font-size: 0.9375rem;
  color: var(--text-color-secondary);
  line-height: 1.5;
}

.demo-hint {
  margin-top: 0.5rem !important;
  font-size: 0.8125rem;
}

.my-preferences {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
  max-width: 920px;
  padding: 1.25rem;
  border: 1px solid var(--surface-border);
  background: var(--surface-card);
  border-radius: 8px;
}

.my-preferences-title {
  margin: 0;
  font-size: 1.125rem;
  font-weight: 500;
  color: var(--text-color);
}

.my-preferences-subtitle {
  margin: 0 0 0.75rem;
  font-size: 0.875rem;
  color: var(--text-color-secondary);
  line-height: 1.5;
}

.demo-guidance {
  width: 100%;
  text-align: left;
}

/* Match the rimmed workspace subtabs. */
.settings-tabs :deep(.p-tabview-nav) {
  gap: 0.375rem;
  border-bottom: 1px solid var(--surface-border);
  background: transparent;
}

.settings-tabs :deep(.p-tabview-nav li .p-tabview-nav-link) {
  background: transparent;
  border: 1px solid color-mix(in srgb, var(--text-color-secondary) 55%, var(--surface-border));
  border-radius: 6px 6px 0 0;
  margin-bottom: 0;
  color: var(--text-color-secondary);
  font-weight: 500;
  font-size: 0.9375rem;
  padding: 0.625rem 1rem;
}

.settings-tabs :deep(.p-tabview-nav li.p-highlight .p-tabview-nav-link) {
  color: var(--primary-color);
  border-color: var(--primary-color);
  background: color-mix(in srgb, var(--primary-color) 8%, transparent);
}

.settings-tabs :deep(.p-tabview-panels) {
  padding: 1.5rem 0;
  background: transparent;
}
</style>
