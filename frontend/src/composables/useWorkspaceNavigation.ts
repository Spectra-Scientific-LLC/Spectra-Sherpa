import { inject, provide, readonly, shallowRef, type InjectionKey } from "vue";

export interface WorkspaceNavigationItem {
  id: string;
  label: string;
  disabled: boolean;
  panelId: string;
}

/** A view inside the selected section (e.g. My Dataset › Targets). */
export interface WorkspaceNavigationView {
  id: string;
  label: string;
}

export interface WorkspaceNavigationEntry {
  path: string;
  selected: string;
  items: WorkspaceNavigationItem[];
  select: (id: string) => void;
  /** Views of the selected section, listed under it in the sidebar. */
  views?: WorkspaceNavigationView[];
  view?: string;
  selectView?: (id: string) => void;
}

export function createWorkspaceNavigation() {
  const entry = shallowRef<WorkspaceNavigationEntry | null>(null);
  let owner: symbol | null = null;
  return {
    entry: readonly(entry),
    publish(key: symbol, next: WorkspaceNavigationEntry) {
      // Publishing after render must not schedule another render indefinitely.
      if (owner === key && JSON.stringify(entry.value) === JSON.stringify(next)) return;
      owner = key;
      entry.value = next;
    },
    release(key: symbol) {
      // An old route's teardown must not erase a newly mounted page.
      if (owner !== key) return;
      owner = null;
      entry.value = null;
    },
  };
}

type WorkspaceNavigation = ReturnType<typeof createWorkspaceNavigation>;
export const workspaceNavigationKey: InjectionKey<WorkspaceNavigation> = Symbol("workspace-navigation");

export function provideWorkspaceNavigation() {
  const navigation = createWorkspaceNavigation();
  provide(workspaceNavigationKey, navigation);
  return navigation;
}

export function useWorkspaceNavigation() {
  return inject(workspaceNavigationKey, null);
}
