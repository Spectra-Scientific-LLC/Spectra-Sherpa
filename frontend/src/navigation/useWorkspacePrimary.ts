import { watch, type Ref } from "vue";
import type { NavActionContext } from "@/extension-contract/navigation-v1";
import { navigationRegistry } from "./workspace";

export interface WorkspacePrimary {
  section: string;
  label: string;
  key?: string;
  disabled?: boolean;
  available?(context: Readonly<NavActionContext>): boolean;
  execute(signal: AbortSignal): void | Promise<void>;
}

/** Publish the current page decision for both its header and the native menu. */
export function useWorkspacePrimary(pageId: string, choice: Readonly<Ref<WorkspacePrimary | null>>) {
  watch([() => choice.value?.section, () => choice.value?.label, () => choice.value?.key],
    ([section, label, key], _, onCleanup) => {
      if (!section || !label) return;
      const current = () => {
        const action = choice.value;
        return action?.section === section && action.label === label && action.key === key ? action : null;
      };
      onCleanup(navigationRegistry.register("host", {
        primaryActions: [{
          id: `${pageId}.${section}.decision`,
          scope: { pageId, sectionId: `${pageId}.${section}` },
          label,
          accelerator: "CmdOrCtrl+Enter",
          available: (context) => {
            const action = current();
            return Boolean(action && (action.available?.(context) ?? true));
          },
          disabled: () => current()?.disabled === true,
          execute: (_, signal) => {
            if (!signal.aborted) return current()?.execute(signal);
          },
        }],
      }));
    }, { immediate: true, flush: "post" });
}
