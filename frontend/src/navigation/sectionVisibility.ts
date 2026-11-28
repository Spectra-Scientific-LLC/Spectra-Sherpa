import { computed } from "vue";
import { useAppConfig } from "@/composables/useAppConfig";

export function useWorkspaceSectionVisibility() {
  const { appMode, appConfig, siteProfile, isFeatureEnabled } = useAppConfig();
  const managed = computed(() => siteProfile?.value === "demo" ||
    (appMode?.value === "enterprise" && siteProfile?.value === "pro"));
  const guidance = computed(() => appMode?.value !== "local" && isFeatureEnabled?.("sherpaGuidance"));
  const customNodes = computed(() => !managed.value && appMode?.value === "local" && !appConfig?.value?.desktop);
  const settingsSectionIds = computed(() => managed.value ? ["general", "storage"] : [
    "general", "compute", appMode?.value === "local" ? "chat" : "api-keys", "integrations",
    ...(customNodes.value ? ["custom-nodes"] : []), ...(guidance.value ? ["guidance"] : []), "storage",
  ]);

  function sectionVisible(id: string): boolean {
    if (id === "host:data.synthesis") return appMode?.value !== "enterprise" || siteProfile?.value !== "pro";
    if (id.startsWith("host:settings.")) return settingsSectionIds.value.includes(id.slice("host:settings.".length));
    if (id.startsWith("host:deploy.") && appMode?.value === "enterprise") return id === "host:deploy.application";
    if (id === "host:project.audit") {
      const audit = appConfig?.value?.audit;
      return !["demo", "pro"].includes(siteProfile?.value ?? "") && Boolean(audit?.localQuery || audit?.fullPipeline);
    }
    return true;
  }

  return { sectionVisible, settingsSectionIds, customNodes, guidance };
}
