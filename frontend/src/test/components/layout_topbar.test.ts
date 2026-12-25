/* eslint-disable vue/one-component-per-file */
import { enableAutoUnmount, mount } from "@vue/test-utils";
import { defineComponent, reactive, nextTick } from "vue";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({
  isNarrow: { __v_isRef: true, value: false },
  routeMeta: { public: false as boolean, standalone: false as boolean },
  appMode: { __v_isRef: true, value: "local" },
  siteProfile: { __v_isRef: true, value: null as string | null },
  appConfig: {
    __v_isRef: true,
    value: { features: { sherpaGuidance: false } },
  },
  hasLLMConfigured: { __v_isRef: true, value: false },
  backendConnected: { __v_isRef: true, value: true },
  checkingStatus: { __v_isRef: true, value: false },
  toastAdd: vi.fn(),
  routerPush: vi.fn(),
  routerReplace: vi.fn(),
  routeLocation: { fullPath: "/", path: "/", query: {} },
  notifySystemEvent: vi.fn(),
  checkBackendStatus: vi.fn(),
  startHealthCheck: vi.fn(),
  stopHealthCheck: vi.fn(),
  jobStore: {
    connect: vi.fn().mockResolvedValue(undefined),
    disconnect: vi.fn(),
  },
  guidanceStart: vi.fn().mockResolvedValue(true),
  guidanceStop: vi.fn(),
  activityStart: vi.fn(),
  activityStop: vi.fn(),
  authStore: {
    user: { id: 7, username: "alice", capabilities: { admin: false } } as {
      id: number;
      username: string;
      capabilities: { admin: boolean };
    } | null,
    logout: vi.fn(),
    clearCredentials: vi.fn(),
  },
  renewNow: vi.fn(),
  projectStore: {
    currentProjectId: 1,
    currentProject: { id: 1, name: "Demo Project" },
    projectList: [{ id: 1, name: "Demo Project", modified: "2026-03-16" }],
    fetchProjects: vi.fn().mockResolvedValue(undefined),
    selectProject: vi.fn(),
    createProject: vi.fn(),
    updateProject: vi.fn(),
    exportProject: vi.fn(),
    importProject: vi.fn(),
  },
  notificationStore: {
    unreadCount: 2,
  },
  workflowStore: {
    nodes: [] as Array<Record<string, unknown>>,
    hasUnsavedChanges: false,
    workflowId: null as number | null,
    saveWorkflow: vi.fn(),
  },
  experimentStore: {
    experiments: [] as Array<Record<string, unknown>>,
  },
  provenanceStore: {
    projectId: null as number | null,
    summary: null as null | { verified_at: string; records: Array<Record<string, unknown>> },
    error: null,
    refresh: vi.fn().mockResolvedValue(undefined),
  },
  llmStore: {
    connectionStatus: "disconnected",
    configStatus: "missing",
    startConfigPolling: vi.fn(),
    stopConfigPolling: vi.fn(),
  },
}));

vi.mock("@/composables/useViewport", () => ({
  useViewport: () => ({ isNarrow: mocks.isNarrow }),
}));

vi.mock("vue-router", async () => {
  const actual = await vi.importActual<typeof import("vue-router")>("vue-router");
  return {
    ...actual,
    useRoute: () => ({
      meta: mocks.routeMeta,
    }),
    useRouter: () => ({
      push: mocks.routerPush,
      replace: mocks.routerReplace,
      currentRoute: { value: mocks.routeLocation },
    }),
  };
});

vi.mock("primevue/usetoast", () => ({
  useToast: () => ({
    add: mocks.toastAdd,
  }),
}));

vi.mock("@/composables/useAppConfig", () => ({
  useAppConfig: () => ({
    appMode: mocks.appMode,
    siteProfile: mocks.siteProfile,
    appConfig: mocks.appConfig,
    hasLLMConfigured: mocks.hasLLMConfigured,
    reloadConfig: vi.fn().mockResolvedValue(true),
  }),
}));

vi.mock("@/composables/useBackendStatus", () => ({
  useBackendStatus: () => ({
    backendConnected: mocks.backendConnected,
    checkingStatus: mocks.checkingStatus,
    checkBackendStatus: mocks.checkBackendStatus,
    startHealthCheck: mocks.startHealthCheck,
    stopHealthCheck: mocks.stopHealthCheck,
  }),
}));

vi.mock("@/composables/useNotifier", () => ({
  useNotifier: () => ({
    notifySystemEvent: mocks.notifySystemEvent,
  }),
}));

vi.mock("@/stores/auth", async () => {
  const { reactive } = await vi.importActual<typeof import("vue")>("vue");
  mocks.authStore = reactive(mocks.authStore) as typeof mocks.authStore;
  return {
    useAuthStore: () => mocks.authStore,
  };
});

vi.mock("@/composables/useSessionRenewal", () => ({
  useSessionRenewal: () => ({
    start: vi.fn(),
    stop: vi.fn(),
    noteActivity: vi.fn(),
    maybeRenew: vi.fn(),
    renewNow: mocks.renewNow,
  }),
}));

vi.mock("@/stores/job", () => ({
  useJobStore: () => mocks.jobStore,
}));

vi.mock("@/stores/project", () => ({
  useProjectStore: () => reactive(mocks.projectStore),
}));

vi.mock("@/stores/projectProvenance", async (importOriginal) => ({
  ...await importOriginal<typeof import("@/stores/projectProvenance")>(),
  useProjectProvenanceStore: () => mocks.provenanceStore,
}));

vi.mock("@/stores/notification", () => ({
  useNotificationStore: () => mocks.notificationStore,
}));

vi.mock("@/stores/workflow", () => ({
  useWorkflowStore: () => mocks.workflowStore,
}));

vi.mock("@/stores/experiment", () => ({
  useExperimentStore: () => mocks.experimentStore,
}));

vi.mock("@/stores/llm", () => ({
  useLlmStore: () => mocks.llmStore,
}));

const ButtonStub = defineComponent({
  name: "PrimeButton",
  inheritAttrs: false,
  props: {
    disabled: { type: Boolean, default: false },
  },
  emits: ["click"],
  template: `
    <button v-bind="$attrs" :disabled="disabled" @click="$emit('click', $event)">
      <slot />
    </button>
  `,
});

const DropdownStub = defineComponent({
  name: "Dropdown",
  inheritAttrs: false,
  props: {
    modelValue: { type: [Number, String, null], default: null },
    options: { type: Array, default: () => [] },
  },
  emits: ["update:modelValue", "change"],
  template: '<div v-bind="$attrs"><slot name="value" :value="modelValue" /></div>',
});

const MenuStub = defineComponent({
  name: "PrimeMenu",
  template: '<div class="menu-stub"><slot /></div>',
});

const RouterViewStub = defineComponent({
  name: "RouterView",
  template: '<div data-test="router-view" />',
});

const TopbarStub = defineComponent({
  name: "Topbar",
  props: {
    navCollapsed: { type: Boolean, default: false },
    chatCollapsed: { type: Boolean, default: false },
    showChatToggle: { type: Boolean, default: true },
  },
  template: '<div data-test="topbar-stub" />',
});

const ChatPanelStub = defineComponent({
  name: "ChatPanel",
  props: {
    compact: { type: Boolean, default: false },
    collapsed: { type: Boolean, default: false },
  },
  template: '<div data-test="chat-panel-stub" />',
});

const SidebarStub = defineComponent({
  name: "Sidebar",
  props: {
    collapsed: { type: Boolean, default: false },
  },
  emits: ["expand", "navigate"],
  template: '<div data-test="sidebar-stub" />',
});

vi.mock("@/components/Sidebar.vue", () => ({ default: { name: "Sidebar" } }));
vi.mock("primevue/sidebar", () => ({
  default: defineComponent({
    name: "NavDrawer",
    props: { visible: { type: Boolean, default: false } },
    template: '<div v-if="visible" data-test="nav-drawer"><slot /></div>',
  }),
}));

vi.mock("@/components/SherpaUpgradeModal.vue", () => ({
  default: defineComponent({ name: "SherpaUpgradeModal", template: "<div />" }),
}));

vi.mock("@/components/DemoUpgradeModal.vue", () => ({
  default: defineComponent({ name: "DemoUpgradeModal", template: "<div />" }),
}));

vi.mock("@/components/AppFooter.vue", () => ({
  default: defineComponent({ name: "AppFooter", template: "<div />" }),
}));

vi.mock("@/components/AboutDialog.vue", () => ({
  default: defineComponent({ name: "AboutDialog", template: "<div />" }),
}));

vi.mock("@/components/guidance/GuidanceToast.vue", () => ({
  default: defineComponent({ name: "GuidanceToast", template: "<div />" }),
}));

vi.mock("@/components/guidance/GuidanceGlowOverlay.vue", () => ({
  default: defineComponent({ name: "GuidanceGlowOverlay", template: "<div />" }),
}));

vi.mock("@/composables/useGuidance", () => ({
  useGuidance: () => ({
    start: mocks.guidanceStart,
    stop: mocks.guidanceStop,
  }),
}));

vi.mock("@/composables/useActivityTracker", () => ({
  useActivityTracker: () => ({
    start: mocks.activityStart,
    stop: mocks.activityStop,
  }),
}));

vi.mock("primevue/toast", () => ({
  default: defineComponent({ name: "Toast", template: "<div />" }),
}));

// ChangePasswordDialog and UserProfileDialog were removed from OSS in
// Phase 1b — they live in the server-provided auth module now.

vi.mock("@/composables/useTopbarMenu", () => ({
  useTopbarMenu: () => ({
    items: { value: [] as unknown[] },
    addItems: vi.fn(),
    removeItems: vi.fn(),
    clear: vi.fn(),
    _internal: { value: [] as unknown[] },
  }),
}));

vi.mock("@/components/ProjectDialog.vue", () => ({
  default: defineComponent({ name: "ProjectDialog", template: "<div />" }),
}));

vi.mock("@/components/ProjectDetailsDrawer.vue", () => ({
  default: defineComponent({ name: "ProjectDetailsDrawer", template: "<div />" }),
}));

vi.mock("@/components/NotificationCenterDrawer.vue", () => ({
  default: defineComponent({ name: "NotificationCenterDrawer", template: "<div />" }),
}));

import MainLayout from "@/layouts/MainLayout.vue";
import Topbar from "@/components/Topbar.vue";

enableAutoUnmount(afterEach);

const mainLayoutMountOptions = {
  global: {
    stubs: {
      RouterView: RouterViewStub,
      Topbar: TopbarStub,
      ChatPanel: ChatPanelStub,
      Sidebar: SidebarStub,
    },
  },
};

const mountTopbar = (chatCollapsed = true) =>
  mount(Topbar, {
    props: {
      navCollapsed: false,
      chatCollapsed,
      showChatToggle: true,
    },
    global: {
      stubs: {
        Button: ButtonStub,
        Dropdown: DropdownStub,
        Menu: MenuStub,
        RouterLink: { props: ["to"], template: '<a :href="to"><slot /></a>' },
      },
    },
  });

describe("MainLayout chat panel defaults", () => {
  beforeEach(() => {
    mocks.isNarrow.value = false;
    localStorage.clear();
    mocks.routeMeta.public = false;
    mocks.routeMeta.standalone = false;
    mocks.appMode.value = "local";
    mocks.siteProfile.value = null;
    mocks.appConfig.value = { features: { sherpaGuidance: false } };
    mocks.backendConnected.value = true;
    mocks.authStore.user = { id: 7, username: "alice", capabilities: { admin: false } };
    mocks.jobStore.connect.mockClear();
    mocks.jobStore.disconnect.mockClear();
    mocks.guidanceStart.mockReset();
    mocks.guidanceStart.mockResolvedValue(true);
    mocks.guidanceStop.mockClear();
    mocks.activityStart.mockClear();
    mocks.activityStop.mockClear();
  });

  it.each([
    ['local', null, false], ['enterprise', 'demo', false], ['enterprise', 'pro', false],
  ] as const)('does not repeat the product map on workspace pages (%s / %s)', (mode, profile, visible) => {
    mocks.appMode.value = mode;
    mocks.siteProfile.value = profile;
    const wrapper = mount(MainLayout, mainLayoutMountOptions);
    expect(wrapper.find('[aria-label="SpectraSherpa products"]').exists()).toBe(visible);
  });

  it("keeps the narrow drawer open for ordinary clicks and closes it on navigation", async () => {
    mocks.isNarrow.value = true;
    const wrapper = mount(MainLayout, mainLayoutMountOptions);
    wrapper.findComponent(SidebarStub).vm.$emit("expand");
    await nextTick();
    const drawer = wrapper.get('[data-test="nav-drawer"]');
    await drawer.getComponent(SidebarStub).trigger("click");
    expect(wrapper.find('[data-test="nav-drawer"]').exists()).toBe(true);
    drawer.getComponent(SidebarStub).vm.$emit("navigate");
    await nextTick();
    expect(wrapper.find('[data-test="nav-drawer"]').exists()).toBe(false);
  });

  it("starts with the chat panel collapsed on first load", () => {
    const wrapper = mount(MainLayout, mainLayoutMountOptions);

    expect(localStorage.getItem("chatCollapsed")).toBe("true");
    expect(wrapper.findComponent(TopbarStub).props("chatCollapsed")).toBe(true);
    expect(wrapper.findComponent(ChatPanelStub).props("collapsed")).toBe(true);
  });

  it("preserves an existing chat panel preference", () => {
    localStorage.setItem("chatCollapsed", "false");
    const wrapper = mount(MainLayout, mainLayoutMountOptions);

    expect(wrapper.findComponent(TopbarStub).props("chatCollapsed")).toBe(false);
    expect(wrapper.findComponent(ChatPanelStub).props("collapsed")).toBe(false);
  });

  it.each([true, false])("only closes compact chat when it reveals the workspace (%s)", async (isCompact) => {
    mocks.isNarrow.value = isCompact;
    localStorage.setItem("chatCollapsed", "false");
    const wrapper = mount(MainLayout, mainLayoutMountOptions);
    wrapper.getComponent(ChatPanelStub).vm.$emit("reveal-workspace");
    await nextTick();
    expect(wrapper.getComponent(ChatPanelStub).props("collapsed")).toBe(isCompact);
  });

  it("renders standalone routes without the application chrome", () => {
    mocks.routeMeta.standalone = true;
    const wrapper = mount(MainLayout, mainLayoutMountOptions);

    expect(wrapper.find('[data-test="router-view"]').exists()).toBe(true);
    expect(wrapper.findComponent(TopbarStub).exists()).toBe(false);
    expect(wrapper.findComponent(SidebarStub).exists()).toBe(false);
    expect(wrapper.findComponent(ChatPanelStub).exists()).toBe(false);
  });

  it("does not start guidance when hosted configuration does not advertise it", async () => {
    mocks.appMode.value = "enterprise";
    mocks.appConfig.value = { features: { sherpaGuidance: false } };
    mount(MainLayout, mainLayoutMountOptions);
    await nextTick();
    await nextTick();
    expect(mocks.guidanceStart).not.toHaveBeenCalled();
  });
  it("starts guidance after authenticated server-backed config is ready", async () => {
    mocks.appMode.value = "enterprise";
    mocks.appConfig.value = { features: { sherpaGuidance: true } };

    mount(MainLayout, mainLayoutMountOptions);
    await nextTick();
    await nextTick();

    expect(mocks.guidanceStart).toHaveBeenCalledTimes(1);
    expect(mocks.activityStart).toHaveBeenCalledTimes(1);
  });

  it("does not start guidance before an authenticated user is available", async () => {
    mocks.appMode.value = "enterprise";
    mocks.appConfig.value = { features: { sherpaGuidance: true } };
    mocks.authStore.user = null;

    mount(MainLayout, mainLayoutMountOptions);
    await nextTick();
    await nextTick();

    expect(mocks.guidanceStart).not.toHaveBeenCalled();
    expect(mocks.activityStart).not.toHaveBeenCalled();
  });

  it("starts guidance once when login rehydrates the user after layout mount", async () => {
    mocks.appMode.value = "enterprise";
    mocks.appConfig.value = { features: { sherpaGuidance: true } };
    mocks.authStore.user = null;

    mount(MainLayout, mainLayoutMountOptions);
    await nextTick();
    await nextTick();

    expect(mocks.guidanceStart).not.toHaveBeenCalled();
    expect(mocks.activityStart).not.toHaveBeenCalled();

    mocks.authStore.user = { id: 7, username: "alice", capabilities: { admin: false } };
    await nextTick();
    await nextTick();

    expect(mocks.guidanceStart).toHaveBeenCalledTimes(1);
    expect(mocks.activityStart).toHaveBeenCalledTimes(1);

    await nextTick();

    expect(mocks.guidanceStart).toHaveBeenCalledTimes(1);
    expect(mocks.activityStart).toHaveBeenCalledTimes(1);
  });

  it("does not attach the activity tracker if readiness is lost during guidance.start()", async () => {
    // Review finding: guidance.start() can resolve after a retry/backoff
    // window that spanned a logout.  The tracker must not bind to a
    // torn-down session — readiness is re-checked after the await.
    mocks.appMode.value = "enterprise";
    mocks.appConfig.value = { features: { sherpaGuidance: true } };

    let resolveStart: () => void = () => {};
    mocks.guidanceStart.mockImplementation(
      () =>
        new Promise<boolean>((resolve) => {
          resolveStart = () => resolve(true);
        }),
    );

    mount(MainLayout, mainLayoutMountOptions);
    await nextTick();
    await nextTick();
    expect(mocks.guidanceStart).toHaveBeenCalledTimes(1);
    expect(mocks.activityStart).not.toHaveBeenCalled();

    // Readiness lost while start() is still in flight.
    mocks.authStore.user = null;
    await nextTick();
    await nextTick();

    // start() finally resolves — the post-await readiness re-check must
    // refuse to start the tracker and must stop guidance instead.
    resolveStart();
    await nextTick();
    await nextTick();

    expect(mocks.activityStart).not.toHaveBeenCalled();
    expect(mocks.guidanceStop).toHaveBeenCalled();
  });

  it("restarts guidance if readiness returns before a cancelled startup unwinds", async () => {
    // Review follow-up: a quick logout/login bounce can restore readiness
    // before the cancelled guidance.start() promise resolves.  The stale
    // startup must not be marked started, and MainLayout must kick off a
    // fresh startup once its in-flight guard is cleared.
    mocks.appMode.value = "enterprise";
    mocks.appConfig.value = { features: { sherpaGuidance: true } };

    let resolveFirstStart: () => void = () => {};
    mocks.guidanceStart.mockImplementationOnce(
      () =>
        new Promise<boolean>((resolve) => {
          resolveFirstStart = () => resolve(false);
        }),
    );
    mocks.guidanceStart.mockResolvedValue(true);

    mount(MainLayout, mainLayoutMountOptions);
    await nextTick();
    await nextTick();
    expect(mocks.guidanceStart).toHaveBeenCalledTimes(1);

    mocks.authStore.user = null;
    await nextTick();
    await nextTick();
    mocks.authStore.user = { id: 8, username: "bob", capabilities: { admin: false } };
    await nextTick();
    await nextTick();

    resolveFirstStart();
    await nextTick();
    await nextTick();
    await nextTick();

    expect(mocks.guidanceStart).toHaveBeenCalledTimes(2);
    expect(mocks.activityStart).toHaveBeenCalledTimes(1);
  });
});

describe("Topbar action hover labels", () => {
  beforeEach(() => {
    mocks.projectStore.currentProject = { id: 1, name: "Demo Project" };
    mocks.projectStore.currentProjectId = 1;
    mocks.authStore.user = { id: 7, username: "alice", capabilities: { admin: false } };
    mocks.appMode.value = "local";
    mocks.siteProfile.value = null;
    mocks.workflowStore.workflowId = null;
    mocks.workflowStore.nodes = [];
    mocks.workflowStore.hasUnsavedChanges = false;
    mocks.workflowStore.saveWorkflow.mockReset();
    mocks.workflowStore.saveWorkflow.mockResolvedValue(undefined);
    mocks.projectStore.selectProject.mockReset();
    mocks.projectStore.fetchProjects.mockReset();
    mocks.projectStore.fetchProjects.mockResolvedValue(undefined);
    mocks.projectStore.projectList = [{ id: 1, name: "Demo Project", modified: "2026-03-16" }];
    mocks.experimentStore.experiments = [];
    mocks.provenanceStore.projectId = null;
    mocks.provenanceStore.summary = null;
    mocks.provenanceStore.error = null;
  });

  it.each([
    ["enterprise", "demo", "Hosted"],
    ["local", null, "Local"],
    ["hybrid", null, "Local"],
  ])("labels compute from the user's perspective in %s/%s", (mode, profile, label) => {
    mocks.appMode.value = mode as string;
    mocks.siteProfile.value = profile;
    const wrapper = mountTopbar(true);
    expect(wrapper.get(`[aria-label="Compute: ${label}"]`).classes()).toContain("status-blue");
  });

  it("loads selector choices for a cold deep link and preserves the loaded project name", async () => {
    mocks.projectStore.projectList = [];
    mocks.projectStore.fetchProjects.mockImplementationOnce(async () => {
      reactive(mocks.projectStore).projectList = [{ id: 1, name: "Loaded project", modified: "2026-09-22" }];
    });
    const wrapper = mountTopbar(true);
    await nextTick();
    expect(mocks.projectStore.fetchProjects).toHaveBeenCalledOnce();
    expect(wrapper.text()).not.toContain("Unknown Project");
    expect(wrapper.findComponent(DropdownStub).props("options")).toEqual(mocks.projectStore.projectList);
  });

  it("saves a dirty workflow before switching projects", async () => {
    mocks.workflowStore.workflowId = 144;
    mocks.workflowStore.hasUnsavedChanges = true;
    mocks.projectStore.currentProject = { id: 2, name: "Second Project" };
    const wrapper = mountTopbar(true);
    const dropdown = wrapper.findComponent(DropdownStub);

    await dropdown.vm.$emit("update:modelValue", 2);
    await dropdown.vm.$emit("change");
    await nextTick();

    expect(mocks.workflowStore.saveWorkflow).toHaveBeenCalledWith({ createVersion: false });
    expect(mocks.projectStore.selectProject).toHaveBeenCalledWith(2);
    expect(mocks.workflowStore.saveWorkflow.mock.invocationCallOrder[0]).toBeLessThan(
      mocks.projectStore.selectProject.mock.invocationCallOrder[0],
    );
  });

  it.each(["resolve", "reject"])("ignores a superseded project save on %s", async (outcome) => {
    mocks.workflowStore.workflowId = 144;
    mocks.workflowStore.hasUnsavedChanges = true;
    let finish!: () => void;
    mocks.workflowStore.saveWorkflow.mockReturnValueOnce(
      new Promise<void>((resolve, reject) => {
        finish = outcome === "resolve" ? resolve : () => reject(new Error("late save failure"));
      }),
    );
    const dropdown = mountTopbar(true).getComponent(DropdownStub);
    mocks.toastAdd.mockClear();
    dropdown.vm.$emit("update:modelValue", 2);
    mocks.workflowStore.hasUnsavedChanges = false;
    dropdown.vm.$emit("update:modelValue", 3);
    finish();
    await nextTick();
    expect(mocks.projectStore.selectProject.mock.calls).toEqual([[3]]);
    expect(mocks.toastAdd).not.toHaveBeenCalled();
  });

  it("clears the prior report link after admission even if the current option was reselected", async () => {
    mocks.routeLocation = {
      fullPath: "/report?project=1&run=8",
      path: "/report",
      query: { project: "1", run: "8" },
    };
    mocks.routerReplace.mockClear();
    try {
      let admit!: () => void;
      mocks.projectStore.selectProject.mockReturnValueOnce(
        new Promise<void>((resolve) => {
          admit = resolve;
        }),
      );
      const dropdown = mountTopbar(true).getComponent(DropdownStub);
      dropdown.vm.$emit("update:modelValue", 2);
      dropdown.vm.$emit("update:modelValue", 1);
      mocks.projectStore.currentProjectId = 2;
      admit();
      await nextTick();
      expect(mocks.routerReplace).toHaveBeenCalledWith(
        expect.objectContaining({
          path: "/report",
          query: expect.objectContaining({ project: "2" }),
        }),
      );
      expect(mocks.routerReplace.mock.calls[0][0].query).not.toHaveProperty("run");
    } finally {
      mocks.routeLocation = { fullPath: "/", path: "/", query: {} };
    }
  });

  it("keeps the current project when a dirty workflow cannot be saved", async () => {
    mocks.workflowStore.workflowId = 144;
    mocks.workflowStore.hasUnsavedChanges = true;
    mocks.workflowStore.saveWorkflow.mockRejectedValueOnce(new Error("save failed"));
    const wrapper = mountTopbar(true);
    const dropdown = wrapper.findComponent(DropdownStub);

    await dropdown.vm.$emit("update:modelValue", 2);
    await dropdown.vm.$emit("change");
    await nextTick();

    expect(mocks.projectStore.selectProject).not.toHaveBeenCalled();
    expect(mocks.toastAdd).toHaveBeenCalledWith(
      expect.objectContaining({ summary: "Project Switch Stopped" }),
    );
  });

  it("adds descriptive titles to the action icons to the right of the status lights", () => {
    const wrapper = mountTopbar(true);

    expect(wrapper.get('[aria-label="Toggle chat panel"]').attributes("title")).toBe(
      "Open chat panel",
    );
    expect(wrapper.get('[aria-label="Notifications"]').attributes("title")).toBe(
      "Open notifications",
    );
    expect(wrapper.get('[aria-label="User menu"]').attributes("title")).toBe("Open user menu");
  });

  it("shows the active project name in the project-selector dropdown", () => {
    const wrapper = mountTopbar(true);

    // The dropdown's #value slot renders the current project's name as its
    // selected display.  This is the single source of project-context truth
    // in the topbar — a previously duplicated standalone <span> next to the
    // folder icon was removed because it showed the same name twice.
    expect(wrapper.get(".project-value").text()).toBe("Project 1 · Demo Project");
  });

  it("updates the chat toggle label when the chat panel is open", () => {
    const wrapper = mountTopbar(false);
    expect(wrapper.get(".project-value").text()).toBe("Project 1");

    expect(wrapper.get('[aria-label="Toggle chat panel"]').attributes("title")).toBe(
      "Collapse chat panel",
    );
  });

  it.each([
    ["source", "Source", "missing"],
    ["dataset", "Dataset", "missing"],
    ["model", "Calibrated model", "faulty"],
  ])("shows available %s green despite incomplete provenance", (kind, label, state) => {
    mocks.provenanceStore.projectId = 1;
    mocks.provenanceStore.summary = {
      verified_at: "2026-10-04T00:00:00Z",
      records: [{ kind, label, state, name: "Corn M5", digest: null, detail: "No selection link",
        availability: { state: "healthy", detail: "Available in project." } }],
    };

    const wrapper = mountTopbar(true);

    const light = kind === "source"
      ? wrapper.get(`.provenance-indicators [aria-label^="${label}: Available in project."]`)
      : wrapper.get(`[aria-label="Workflow progress"] a[href="${kind === "dataset" ? "/data?tab=my-dataset" : "/runs?tab=models"}"] .status-light`);
    expect(light.classes()).toContain("status-green");
    expect(wrapper.get('.status-indicators [aria-label="Backend: Connected"]').classes()).toContain("status-green");
  });

  it("shows unavailable model files red even with healthy provenance", () => {
    mocks.provenanceStore.projectId = 1;
    mocks.provenanceStore.summary = {
      verified_at: "2026-10-04T00:00:00Z",
      records: [{ kind: "model", label: "Calibrated model", state: "healthy", name: "PLS",
        availability: { state: "faulty", detail: "Model files missing." } }],
    };
    const wrapper = mountTopbar(true);
    expect(wrapper.get('[aria-label="Workflow progress"] [aria-label="Models: Model files missing."] .status-light').classes()).toContain("status-red");
  });
});

describe("MainLayout explicit session renewal", () => {
  const expiringToken = () => {
    const payload = window
      .btoa(JSON.stringify({ sub: "7", exp: Date.now() / 1000 + 3 * 60 }))
      .replace(/=/g, "")
      .replace(/\+/g, "-")
      .replace(/\//g, "_");
    return `header.${payload}.signature`;
  };
  beforeEach(() => {
    localStorage.clear();
    mocks.routeMeta.public = false;
    mocks.routeMeta.standalone = false;
    mocks.authStore.clearCredentials.mockReset();
    mocks.renewNow.mockReset();
  });

  it("does not log out when no renewal was attempted", async () => {
    localStorage.setItem("token", expiringToken());
    mocks.renewNow.mockResolvedValue("skipped");
    const wrapper = mount(MainLayout, mainLayoutMountOptions);
    await nextTick();
    const renew = wrapper.findAll("button").find(button => button.text() === "Renew session");
    await renew!.trigger("click");
    await vi.waitFor(() => expect(mocks.renewNow).toHaveBeenCalled());
    await nextTick();
    expect(mocks.authStore.clearCredentials).not.toHaveBeenCalled();
  });

  it("keeps a session another tab committed while the failed attempt ran", async () => {
    localStorage.setItem("token", expiringToken());
    mocks.renewNow.mockImplementation(async () => {
      localStorage.setItem("token", "renewed-in-another-tab");
      return "failed";
    });
    const wrapper = mount(MainLayout, mainLayoutMountOptions);
    await nextTick();
    const renew = wrapper.findAll("button").find(button => button.text() === "Renew session");
    await renew!.trigger("click");
    await vi.waitFor(() => expect(mocks.renewNow).toHaveBeenCalled());
    await nextTick();
    expect(mocks.authStore.clearCredentials).not.toHaveBeenCalled();
  });
});
