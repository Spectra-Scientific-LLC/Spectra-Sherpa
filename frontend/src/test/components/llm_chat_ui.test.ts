/* eslint-disable vue/one-component-per-file */
import { flushPromises, mount } from "@vue/test-utils";
import { defineComponent, reactive, ref } from "vue";
import type { Component, PropType } from "vue";
import type { DiagnosticScope } from "@/utils/diagnosticAdvisor";
import { beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({
  appMode: { __v_isRef: true, value: "local" as string },
  appConfig: {
    __v_isRef: true,
    value: { subscription: { plan: "none" } } as Record<string, unknown> | null,
  },
  siteProfile: { __v_isRef: true, value: null as string | null },
  isDemoMode: { __v_isRef: true, value: false },
  featureFlags: {
    chatAssistant: false,
    sherpaAdvisor: false,
    sherpaWorkflowGenerationRun: false,
    sherpaCampaignGeneration: false,
  } as Record<string, boolean>,
  apiGet: vi.fn(),
  apiPut: vi.fn(),
  routerPush: vi.fn(),
  routerResolve: vi.fn((target: { path?: string; query?: Record<string, unknown> }) => {
    const tab = typeof target.query?.tab === "string" ? `?tab=${target.query.tab}` : "";
    return { href: `${target.path || ""}${tab}` };
  }),
  route: {
    path: "/workflow",
    query: {} as Record<string, unknown>,
  },
  toastAdd: vi.fn(),
  llmStore: {
    conversations: [] as Array<Record<string, unknown>>,
    currentConversationId: null as string | null,
    messages: [] as Array<Record<string, unknown>>,
    loading: false,
    streaming: false,
    connectionStatus: "connected",
    lastError: null as string | null,
    currentConfig: null as Record<string, unknown> | null,
    connect: vi.fn(),
    disconnect: vi.fn(),
    stopConfigPolling: vi.fn(),
    refreshConversations: vi.fn(),
    checkConfigChange: vi.fn(),
    sendMessage: vi.fn(),
    loadConversation: vi.fn(),
    deleteConversation: vi.fn(),
    startNewConversation: vi.fn(),
  },
  sherpaStore: {
    diagnosticScope: null as DiagnosticScope | null,
    setDiagnosticScope: vi.fn(),
    messages: [] as Array<Record<string, unknown>>,
    conversations: [] as Array<Record<string, unknown>>,
    currentConversationId: null as string | null,
    state: "idle",
    isSyncing: false,
    isChatting: false,
    analysisStatus: "",
    stopAnalysis: vi.fn(),
    activeTools: [] as Array<Record<string, unknown>>,
    subscriptionRequired: null as string | null,
    subscriptionUpgradeUrl: null as string | null,
    resumeRecap: null as Record<string, unknown> | null,
    init: vi.fn(),
    dispose: vi.fn(),
    syncWorkflow: vi.fn(),
    sendMessage: vi.fn(),
    clearMessages: vi.fn(),
    refreshConversations: vi.fn(),
    maybeLoadResumeRecap: vi.fn(),
    dismissResumeRecap: vi.fn(),
    startNewConversation: vi.fn(),
    loadConversation: vi.fn(),
    deleteConversation: vi.fn(),
    openSubscriptionUpgrade: vi.fn(),
    prepareProductWorkflowContext: vi.fn(),
  },
  advisorStore: {
    activeChannelId: null as number | null,
    activeNodeId: null as number | null,
    activeTopicId: null as number | null,
    activeNode: null as Record<string, unknown> | null,
    topics: [] as Array<Record<string, unknown>>,
    createTopic: vi.fn(async () => ({ id: 101, conversation_id: null })),
    setActiveTopic: vi.fn(async () => undefined),
  },
  experimentStore: {
    experiments: [] as Array<Record<string, unknown>>,
    fetchExperiments: vi.fn(async () => undefined),
  },
  workflowStore: {
    nodes: [] as Array<Record<string, unknown>>,
    edges: [] as Array<Record<string, unknown>>,
    workflowName: "Untitled",
    workflowDescription: "",
    currentTemplateId: null as string | null,
    workflowId: null as number | null,
    lastExecutionResults: {} as Record<string, unknown>,
    lastExecutionDiagnostics: {} as Record<string, unknown>,
    getNodeMetadata: vi.fn(() => null),
  },
  projectStore: {
    currentProjectId: 42,
  },
  authStore: {
    user: { id: 7, username: "alice" },
  },
}));

vi.mock("@/api/client", () => ({
  default: {
    get: mocks.apiGet,
    put: mocks.apiPut,
    post: vi.fn(),
    delete: vi.fn(),
  },
}));

vi.mock("vue-router", () => ({
  useRouter: () => ({
    push: mocks.routerPush,
    resolve: mocks.routerResolve,
  }),
  useRoute: () => mocks.route,
}));

vi.mock("primevue/usetoast", () => ({
  useToast: () => ({
    add: mocks.toastAdd,
  }),
}));

vi.mock("@/composables/useAppConfig", () => ({
  useAppConfig: () => ({
    appMode: mocks.appMode,
    appConfig: mocks.appConfig,
    siteProfile: mocks.siteProfile,
    isFeatureEnabled: (feature: string) => Boolean(mocks.featureFlags[feature]),
    reloadConfig: vi.fn().mockResolvedValue(true),
  }),
}));

vi.mock("@/composables/useDemoMode", () => ({
  useDemoMode: () => ({
    isDemoMode: mocks.isDemoMode,
  }),
}));

vi.mock("@/stores/llm", () => ({
  useLlmStore: () => mocks.llmStore,
}));

vi.mock("@/stores/sherpa", () => ({
  useSherpaStore: () => mocks.sherpaStore,
}));

vi.mock("@/stores/advisor", () => ({
  useAdvisorStore: () => mocks.advisorStore,
}));

vi.mock("@/stores/experiment", () => ({
  useExperimentStore: () => mocks.experimentStore,
}));

vi.mock("@/stores/workflow", () => ({
  useWorkflowStore: () => mocks.workflowStore,
}));

vi.mock("@/stores/project", () => ({
  useProjectStore: () => mocks.projectStore,
}));

vi.mock("@/stores/auth", () => ({
  useAuthStore: () => mocks.authStore,
}));

vi.mock("@/utils/format", () => ({
  formatDateTime: () => "2026-03-13 10:00",
}));

import ChatPanel from "@/components/ChatPanel.vue";

const ButtonStub = defineComponent({
  name: "AppButtonStub",
  inheritAttrs: false,
  props: {
    disabled: { type: Boolean, default: false },
    label: { type: String, default: "" },
  },
  emits: ["click"],
  template: `
    <button v-bind="$attrs" :disabled="disabled" @click="$emit('click', $event)">
      <slot>{{ label }}</slot>
    </button>
  `,
});

const InputTextStub = defineComponent({
  name: "InputText",
  inheritAttrs: false,
  props: {
    modelValue: { type: String, default: "" },
    disabled: { type: Boolean, default: false },
  },
  emits: ["update:modelValue", "keyup.enter"],
  template: `
    <input
      v-bind="$attrs"
      :value="modelValue"
      :disabled="disabled"
      @input="$emit('update:modelValue', $event.target.value)"
      @keyup.enter="$emit('keyup.enter', $event)"
    />
  `,
});

const MenuStub = defineComponent({
  name: "AppMenuStub",
  props: {
    model: { type: Array as PropType<Array<Record<string, unknown>>>, default: () => [] },
  },
  methods: {
    toggle() {
      return undefined;
    },
  },
  template: "<div class=\"menu-stub\"><slot /></div>",
});

const InputSwitchStub = defineComponent({
  name: "InputSwitch",
  inheritAttrs: false,
  props: {
    modelValue: { type: Boolean, default: false },
    disabled: { type: Boolean, default: false },
  },
  emits: ["update:modelValue", "change"],
  template: `
    <button
      v-bind="$attrs"
      data-test="input-switch"
      :data-disabled="String(disabled)"
      @click="disabled ? undefined : ($emit('update:modelValue', !modelValue), $emit('change'))"
    >
      {{ modelValue ? "on" : "off" }}
    </button>
  `,
});

const DropdownStub = defineComponent({
  name: "Dropdown",
  inheritAttrs: false,
  props: {
    modelValue: { type: [String, Number, null] as PropType<string | number | null>, default: null },
    options: { type: Array as PropType<Array<Record<string, unknown>>>, default: () => [] },
    optionLabel: { type: String, default: "label" },
    optionValue: { type: String, default: "value" },
    placeholder: { type: String, default: "" },
    disabled: { type: Boolean, default: false },
  },
  emits: ["update:modelValue"],
  template: `
    <select
      v-bind="$attrs"
      :value="modelValue ?? ''"
      :disabled="disabled"
      @change="$emit('update:modelValue', $event.target.value || null)"
    >
      <option value="">{{ placeholder }}</option>
      <option v-for="opt in options" :key="opt[optionValue]" :value="opt[optionValue]">
        {{ opt[optionLabel] }}
      </option>
    </select>
  `,
});

const mountWithUiStubs = (component: Component) =>
  mount(component, {
    global: {
      stubs: {
        Button: ButtonStub,
        InputText: InputTextStub,
        Menu: MenuStub,
        InputSwitch: InputSwitchStub,
        Dropdown: DropdownStub,
      },
      directives: {
        tooltip: () => undefined,
      },
    },
  });

describe("ChatPanel", () => {
  it("offers a saved-evidence follow-up without asking to rerun the current workflow", async () => {
    mocks.appMode.value = "enterprise";
    mocks.featureFlags.sherpaAdvisor = true;
    mocks.route.query = {tab:"sherpa"};
    mocks.workflowStore.workflowId = 5;
    mocks.workflowStore.lastExecutionResults = {};
    mocks.sherpaStore.diagnosticScope = { project_id:42, model_kind:"pca", reference:{workflow_id:5,run_id:77,node_id:"pca",graph_digest:"a".repeat(64),source_digest:"b".repeat(64),review_revision:3,selected_ids:["a"],select_all:false,response_index:0,variable_ids:[],baseline_run_id:null} };
    const wrapper=mountWithUiStubs(ChatPanel);await flushPromises();
    expect(wrapper.find('input[placeholder="Ask a follow-up about this saved diagnostic evidence..."]').exists()).toBe(true);
    expect(wrapper.get('[aria-label="Diagnostic discussion scope"]').text()).toContain("1 selected observation");
    expect(wrapper.get('[aria-label="Diagnostic discussion scope"]').text()).not.toContain("Response");
    wrapper.unmount();
  });
  beforeEach(() => {
    vi.clearAllMocks();
    Object.assign(mocks, {
      appConfig: ref({ subscription: { plan: "none" } }),
      appMode: ref("local"),
      siteProfile: ref(null),
      projectStore: reactive({ currentProjectId: 42 }),
    });
    mocks.appMode.value = "local";
    mocks.appConfig.value = { subscription: { plan: "none" } };
    mocks.isDemoMode.value = false;
    mocks.featureFlags.chatAssistant = false;
    mocks.featureFlags.sherpaAdvisor = false;
    mocks.featureFlags.sherpaWorkflowGenerationRun = false;
    mocks.apiGet.mockImplementation((url: string) => {
      if (url === "/egress/defaults") {
        return Promise.resolve({ data: { allow_llm_chat: true } });
      }
      return Promise.resolve({ data: [] });
    });
    mocks.route.path = "/workflow";
    mocks.route.query = {};
    mocks.llmStore.currentConfig = null;
    mocks.llmStore.messages = [];
    mocks.llmStore.conversations = [];
    mocks.llmStore.loading = false;
    mocks.llmStore.streaming = false;
    mocks.sherpaStore.diagnosticScope = null;
    mocks.sherpaStore.messages = [];
    mocks.sherpaStore.conversations = [];
    mocks.sherpaStore.currentConversationId = null;
    mocks.sherpaStore.state = "idle";
    mocks.sherpaStore.isSyncing = false;
    mocks.sherpaStore.isChatting = false;
    mocks.sherpaStore.analysisStatus = "";
    mocks.sherpaStore.activeTools = [];
    mocks.sherpaStore.subscriptionRequired = null;
    mocks.sherpaStore.subscriptionUpgradeUrl = null;
    mocks.sherpaStore.resumeRecap = null;
    mocks.sherpaStore.prepareProductWorkflowContext.mockReset();
    mocks.sherpaStore.maybeLoadResumeRecap.mockReset();
    mocks.sherpaStore.dismissResumeRecap.mockReset();
    mocks.advisorStore.activeChannelId = null;
    mocks.advisorStore.activeNodeId = null;
    mocks.advisorStore.activeTopicId = null;
    mocks.advisorStore.activeNode = null;
    mocks.advisorStore.topics = [];
    mocks.workflowStore.workflowId = null;
    mocks.workflowStore.nodes = [];
    mocks.workflowStore.edges = [];
    mocks.workflowStore.lastExecutionResults = {};
    mocks.experimentStore.experiments = [];
    mocks.projectStore.currentProjectId = 42;
    mocks.authStore.user = { id: 7, username: "alice" };
  });

  it("waits for project access and does not recommend disclosure for provider outages", async () => {
    mocks.appMode.value = "enterprise";
    mocks.siteProfile.value = "pro";
    mocks.apiGet.mockImplementation(async (url: string) => ({
      data: url.endsWith("/availability")
        ? { write: true, chat: false, chat_privacy_configured: false, chat_configured: false }
        : {},
    }));
    const wrapper = mountWithUiStubs(ChatPanel);
    expect(wrapper.text()).toContain("Checking Advisor access");
    expect(wrapper.text()).not.toContain("Data & Privacy");
    await flushPromises();
    expect(wrapper.text()).toContain("Advisor provider unavailable");
    expect(wrapper.text()).not.toContain("Data & Privacy");
    wrapper.unmount();
  });

  it("uses only project conversations on Pro mount and project switch", async () => {
    mocks.appMode.value = "enterprise";
    mocks.siteProfile.value = "pro";
    const wrapper = mountWithUiStubs(ChatPanel);
    await flushPromises();
    expect(mocks.sherpaStore.refreshConversations).toHaveBeenCalledWith(42);
    expect(mocks.llmStore.refreshConversations).not.toHaveBeenCalled();
    mocks.projectStore.currentProjectId = 43;
    await flushPromises();
    expect(mocks.sherpaStore.refreshConversations).toHaveBeenCalledWith(43);
    expect(mocks.llmStore.refreshConversations).not.toHaveBeenCalled();
    wrapper.unmount();
  });

  it("waits for deployment config before selecting conversation authority", async () => {
    mocks.appMode.value = "enterprise";
    mocks.appConfig.value = null;
    const wrapper = mountWithUiStubs(ChatPanel);
    await flushPromises();
    expect(mocks.sherpaStore.refreshConversations).not.toHaveBeenCalled();
    expect(mocks.llmStore.refreshConversations).not.toHaveBeenCalled();
    mocks.siteProfile.value = "pro";
    mocks.appConfig.value = { siteProfile: "pro" };
    await flushPromises();
    expect(mocks.sherpaStore.refreshConversations).toHaveBeenCalledWith(42);
    expect(mocks.llmStore.refreshConversations).not.toHaveBeenCalled();
    wrapper.unmount();
  });

  it("retains the visible legacy conversation index in Product", async () => {
    mocks.appMode.value = "test_product";
    const wrapper = mountWithUiStubs(ChatPanel);
    await flushPromises();
    expect(mocks.llmStore.refreshConversations).toHaveBeenCalledWith(42);
    mocks.projectStore.currentProjectId = 43;
    await flushPromises();
    expect(mocks.llmStore.refreshConversations).toHaveBeenCalledWith(43);
    wrapper.unmount();
  });

  it.each([['local', 'Delete', 'Deleted'], ['test_product', 'Archive', 'Archived']])(
    'names the actual %s conversation removal and its success message', async (mode, action, past) => {
      mocks.appMode.value = mode;
      mocks.llmStore.conversations = [{id: 'disposable', title: 'Test topic', updatedAt: new Date().toISOString()}];
      const wrapper = mountWithUiStubs(ChatPanel);
      await flushPromises();
      await wrapper.get(`[aria-label="${action} conversation"]`).trigger('click');
      await flushPromises();
      expect(mocks.llmStore.deleteConversation).toHaveBeenCalledWith('disposable');
      expect(mocks.toastAdd).toHaveBeenCalledWith(expect.objectContaining({summary: `Conversation ${past}`}));
      wrapper.unmount();
    },
  );

  it("reveals Settings from the chat privacy notice", async () => {
    mocks.apiGet.mockImplementation((url: string) => Promise.resolve({
      data: url === "/egress/defaults" ? { allow_llm_chat: false } : [],
    }));
    const wrapper = mountWithUiStubs(ChatPanel);
    await flushPromises();
    await wrapper.get("button.setup-link").trigger("click");
    await flushPromises();
    expect(mocks.routerPush).toHaveBeenCalledWith("/settings");
    expect(wrapper.emitted("reveal-workspace")).toHaveLength(1);
  });

  it("shows local BYO endpoint setup copy in local mode", async () => {
    const wrapper = mountWithUiStubs(ChatPanel);
    await flushPromises();

    expect(wrapper.text()).toContain("Configure BYO Chat in Settings. Advanced setup uses CHAT_ENDPOINT_URL and CHAT_ENDPOINT_KEY.");
    expect(wrapper.find(".setup-link").exists()).toBe(false);
  });

  it("shows subscription-required copy and hides local settings in non-local mode without chat access", async () => {
    mocks.appMode.value = "test_product";
    mocks.appConfig.value = { subscription: { plan: "none" } };
    mocks.featureFlags.chatAssistant = false;

    const wrapper = mountWithUiStubs(ChatPanel);
    await flushPromises();

    expect(wrapper.text()).toContain("Chat requires a Sherpa subscription.");
    expect(wrapper.find(".llm-settings-btn").exists()).toBe(false);
  });

  it("shows deployment-unavailable copy when subscribed but chatAssistant is off", async () => {
    mocks.appMode.value = "enterprise";
    mocks.appConfig.value = { subscription: { plan: "pro" } };
    mocks.featureFlags.chatAssistant = false;

    const wrapper = mountWithUiStubs(ChatPanel);
    await flushPromises();

    expect(wrapper.text()).toContain("Chat is unavailable for this deployment.");
    expect(wrapper.find(".llm-settings-btn").exists()).toBe(false);
  });

  it("does not attach broad experiment or project context to test_product LLM chat", async () => {
    mocks.appMode.value = "test_product";
    mocks.appConfig.value = { subscription: { plan: "pro" }, advisorContextPolicy: "receipt" };
    mocks.featureFlags.chatAssistant = true;
    mocks.workflowStore.workflowId = 12;
    mocks.workflowStore.nodes = [{ id: "data", type: "data.file_load", params: { path: "/private/a.spa" } }];
    mocks.experimentStore.experiments = [{ id: 99, name: "Private spectra" }];
    mocks.projectStore.currentProjectId = 42;
    const confirmed = {
      schema: "spectra-test_product-advisor-context/1",
      disclosure_receipt: { public_id: "hdr_example" },
    };
    mocks.sherpaStore.prepareProductWorkflowContext.mockResolvedValue(confirmed);

    const wrapper = mountWithUiStubs(ChatPanel);
    await flushPromises();
    const input = wrapper.find("input");
    await input.setValue("Review this workflow");
    await input.trigger("keyup.enter");
    await flushPromises();

    expect(mocks.llmStore.sendMessage).toHaveBeenCalledWith("Review this workflow", {
      workflow_context: confirmed,
    });
    expect(JSON.stringify(mocks.llmStore.sendMessage.mock.calls)).not.toContain("Private spectra");
    expect(JSON.stringify(mocks.llmStore.sendMessage.mock.calls)).not.toContain("/private/a.spa");
    expect(JSON.stringify(mocks.llmStore.sendMessage.mock.calls)).not.toContain('"project_id":42');
  });

  it("shows privacy-gated message before provider/subscription messages when chat access is disabled", async () => {
    mocks.apiGet.mockImplementation((url: string) => {
      if (url === "/egress/defaults") {
        return Promise.resolve({ data: { allow_llm_chat: false } });
      }
      return Promise.resolve({ data: [] });
    });

    const wrapper = mountWithUiStubs(ChatPanel);
    await flushPromises();

    expect(wrapper.text()).toContain("Chat access is disabled in Settings > Data & Privacy.");
    expect(wrapper.text()).not.toContain("Configure BYO Chat in Settings. Advanced setup uses CHAT_ENDPOINT_URL and CHAT_ENDPOINT_KEY.");
  });

  it("shows only Sherpa Advisor in demo mode when Sherpa is available", async () => {
    mocks.appMode.value = "enterprise";
    mocks.isDemoMode.value = true;
    mocks.appConfig.value = { subscription: { plan: "demo" } };
    mocks.featureFlags.chatAssistant = true;
    mocks.featureFlags.sherpaAdvisor = true;

    const wrapper = mountWithUiStubs(ChatPanel);
    await flushPromises();

    expect(wrapper.text()).toContain("Sherpa Advisor");
    expect(wrapper.text()).not.toContain("BYO Chat");
  });

  it("renders BYO Chat markdown and math with the shared renderer", async () => {
    mocks.featureFlags.chatAssistant = true;
    mocks.llmStore.messages = [
      { role: "assistant", content: "**PLS-DA**\n\n$$y = x^2$$" },
    ];

    const wrapper = mountWithUiStubs(ChatPanel);
    await flushPromises();

    const assistantBubble = wrapper.find(".chat-message.assistant .chat-bubble--md");
    expect(assistantBubble.exists()).toBe(true);
    expect(assistantBubble.html()).toContain("<strong>PLS-DA</strong>");
    expect(assistantBubble.html()).toContain("katex");
  });

  it("hides the open-in-new-tab affordance while on the Sherpa Advisor tab", async () => {
    // Sherpa Advisor has no standalone fullscreen route (/llm-chat is BYO
    // Chat only); the "Open in new tab" affordance therefore only shows
    // when the LLM tab is active.
    mocks.appMode.value = "enterprise";
    mocks.appConfig.value = { subscription: { plan: "demo" } };
    mocks.featureFlags.chatAssistant = true;
    mocks.featureFlags.sherpaAdvisor = true;

    const wrapper = mountWithUiStubs(ChatPanel);
    await flushPromises();

    // LLM tab — button is present.
    expect(wrapper.find('[aria-label="Open in new tab"]').exists()).toBe(true);

    const sherpaTab = wrapper.findAll("button").find((button) => button.text() === "Sherpa Advisor");
    expect(sherpaTab).toBeTruthy();
    await sherpaTab!.trigger("click");
    await flushPromises();

    // Sherpa tab — button is hidden.
    expect(wrapper.find('[aria-label="Open in new tab"]').exists()).toBe(false);
  });

  it("loads the standalone Sherpa view from route state without auto-syncing the workflow", async () => {
    mocks.appMode.value = "enterprise";
    mocks.appConfig.value = { subscription: { plan: "demo" } };
    mocks.featureFlags.chatAssistant = true;
    mocks.featureFlags.sherpaAdvisor = true;
    mocks.route.path = "/llm-chat";
    mocks.route.query = { tab: "sherpa" };
    mocks.workflowStore.workflowId = 123;

    const wrapper = mountWithUiStubs(ChatPanel);
    await flushPromises();

    expect(wrapper.find('[aria-label="Sherpa topics"]').exists()).toBe(true);
    expect(mocks.sherpaStore.syncWorkflow).not.toHaveBeenCalled();
  });

  it("shows a Sherpa topics button in the top bar", async () => {
    mocks.appMode.value = "enterprise";
    mocks.appConfig.value = { subscription: { plan: "demo" } };
    mocks.featureFlags.sherpaAdvisor = true;
    mocks.sherpaStore.conversations = [
      { id: "conv-1", title: "PLS-DA validation", updatedAt: "2026-04-10T12:00:00Z" },
    ];

    const wrapper = mountWithUiStubs(ChatPanel);
    await flushPromises();

    const sherpaTab = wrapper.findAll("button").find((button) => button.text() === "Sherpa Advisor");
    expect(sherpaTab).toBeTruthy();
    await sherpaTab!.trigger("click");
    await flushPromises();

    expect(wrapper.find('[aria-label="Sherpa topics"]').exists()).toBe(true);
    expect(wrapper.text()).toContain("Topics");
  });

  it("creates and activates a server-backed Sherpa topic when starting a new Sherpa conversation", async () => {
    mocks.appMode.value = "enterprise";
    mocks.appConfig.value = { subscription: { plan: "demo" } };
    mocks.featureFlags.sherpaAdvisor = true;
    mocks.advisorStore.activeNodeId = 55;
    mocks.advisorStore.topics = [];

    const wrapper = mountWithUiStubs(ChatPanel);
    await flushPromises();

    const sherpaTab = wrapper.findAll("button").find((button) => button.text() === "Sherpa Advisor");
    expect(sherpaTab).toBeTruthy();
    await sherpaTab!.trigger("click");
    await flushPromises();

    expect(wrapper.find('[aria-label="Start new Sherpa conversation"]').exists()).toBe(false);
    const topicMenu = wrapper.findAllComponents(MenuStub).find(menu => menu.props('model').some((item: any) => item.label === 'New conversation'))!;
    await (topicMenu.props('model')[0].command as () => Promise<void>)();
    await flushPromises();

    expect(mocks.advisorStore.createTopic).toHaveBeenCalledWith({ title: "Topic 1" });
    expect(mocks.advisorStore.setActiveTopic).toHaveBeenCalledWith(101);
    expect(mocks.sherpaStore.startNewConversation).toHaveBeenCalled();
  });

  it("does not start an unpersisted server Sherpa topic without an active memory node", async () => {
    mocks.appMode.value = "enterprise";
    mocks.appConfig.value = { subscription: { plan: "demo" } };
    mocks.featureFlags.sherpaAdvisor = true;
    mocks.advisorStore.activeNodeId = null;

    const wrapper = mountWithUiStubs(ChatPanel);
    await flushPromises();

    const sherpaTab = wrapper.findAll("button").find((button) => button.text() === "Sherpa Advisor");
    expect(sherpaTab).toBeTruthy();
    await sherpaTab!.trigger("click");
    await flushPromises();

    expect(wrapper.find('[aria-label="Start new Sherpa conversation"]').exists()).toBe(false);
    const topicMenu = wrapper.findAllComponents(MenuStub).find(menu => menu.props('model').some((item: any) => item.label === 'New conversation'))!;
    await (topicMenu.props('model')[0].command as () => Promise<void>)();
    await flushPromises();

    expect(mocks.advisorStore.createTopic).not.toHaveBeenCalled();
    expect(mocks.sherpaStore.startNewConversation).not.toHaveBeenCalled();
    expect(mocks.toastAdd).toHaveBeenCalledWith(
      expect.objectContaining({
        severity: "warn",
        summary: "Select a worksheet first",
      }),
    );
  });

  it("guards against duplicate server topic creation from rapid clicks", async () => {
    mocks.appMode.value = "enterprise";
    mocks.appConfig.value = { subscription: { plan: "demo" } };
    mocks.featureFlags.sherpaAdvisor = true;
    mocks.advisorStore.activeNodeId = 55;
    let resolveCreateTopic: (value: { id: number; conversation_id: null }) => void = () => undefined;
    mocks.advisorStore.createTopic.mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          resolveCreateTopic = resolve;
        }),
    );

    const wrapper = mountWithUiStubs(ChatPanel);
    await flushPromises();

    const sherpaTab = wrapper.findAll("button").find((button) => button.text() === "Sherpa Advisor");
    expect(sherpaTab).toBeTruthy();
    await sherpaTab!.trigger("click");
    await flushPromises();

    const topicMenu = wrapper.findAllComponents(MenuStub).find(menu => menu.props('model').some((item: any) => item.label === 'New conversation'))!;
    const start = topicMenu.props('model')[0].command as () => Promise<void>;
    const first = start();
    await start();

    expect(mocks.advisorStore.createTopic).toHaveBeenCalledTimes(1);

    resolveCreateTopic({ id: 202, conversation_id: null });
    await first;
    await flushPromises();

    expect(mocks.advisorStore.setActiveTopic).toHaveBeenCalledWith(202);
    expect(mocks.sherpaStore.startNewConversation).toHaveBeenCalledTimes(1);
  });

  it("shows the interrupt prompt and an enabled Stop while waiting for acceptance", async () => {
    mocks.appMode.value = "enterprise";
    mocks.isDemoMode.value = true;
    mocks.appConfig.value = { subscription: { plan: "demo" } };
    mocks.featureFlags.sherpaAdvisor = true;
    mocks.sherpaStore.state = "chatting";
    mocks.sherpaStore.isChatting = true;
    mocks.sherpaStore.messages = [{ role: "user", content: "tell me about PCA" }];
    mocks.sherpaStore.activeTools = [];

    const wrapper = mountWithUiStubs(ChatPanel);
    await flushPromises();

    expect(wrapper.text()).toContain("Analysis in progress. Hit stop to interrupt");
    const stop = wrapper.get('[aria-label="Stop analysis"]');
    expect(stop.attributes("disabled")).toBeUndefined();
    await stop.trigger("click");
    expect(mocks.sherpaStore.stopAnalysis).toHaveBeenCalledOnce();
  });

  it("renders a dismissible Sherpa session recap card outside the chat turns", async () => {
    mocks.appMode.value = "enterprise";
    mocks.isDemoMode.value = true;
    mocks.appConfig.value = { subscription: { plan: "demo" } };
    mocks.featureFlags.sherpaAdvisor = true;
    mocks.sherpaStore.resumeRecap = {
      projectId: 42,
      recap: "You selected PLS-DA and saved a caveat about class balance.",
      lastActiveAt: "2026-05-10T08:00:00Z",
      cached: false,
    };

    const wrapper = mountWithUiStubs(ChatPanel);
    await flushPromises();

    expect(wrapper.find(".sherpa-recap-card").exists()).toBe(true);
    expect(wrapper.text()).toContain("Session recap");
    expect(wrapper.text()).toContain("You selected PLS-DA");

    await wrapper.find('[aria-label="Dismiss session recap"]').trigger("click");

    expect(mocks.sherpaStore.dismissResumeRecap).toHaveBeenCalled();
  });

  it("shows the server progress status instead of an empty assistant bubble", async () => {
    mocks.appMode.value = "enterprise";
    mocks.isDemoMode.value = true;
    mocks.appConfig.value = { subscription: { plan: "demo" } };
    mocks.featureFlags.sherpaAdvisor = true;
    mocks.sherpaStore.state = "chatting";
    mocks.sherpaStore.isChatting = true;
    mocks.sherpaStore.messages = [
      { role: "user", content: "tell me about PCA" },
      { role: "assistant", content: "" },
    ];
    mocks.sherpaStore.analysisStatus =
      "Analysis in progress. Hit stop to interrupt · 15s — Waiting for the model response.";
    mocks.sherpaStore.activeTools = [];

    const wrapper = mountWithUiStubs(ChatPanel);
    await flushPromises();

    expect(wrapper.text()).toContain(mocks.sherpaStore.analysisStatus);
    expect(wrapper.findAll(".chat-message.assistant .chat-bubble")).toHaveLength(1);
  });

  it("keeps Sherpa input available for general questions when no workflow is loaded", async () => {
    mocks.appMode.value = "enterprise";
    mocks.appConfig.value = { subscription: { plan: "demo" } };
    mocks.featureFlags.chatAssistant = true;
    mocks.featureFlags.sherpaAdvisor = true;
    mocks.workflowStore.workflowId = null;

    const wrapper = mountWithUiStubs(ChatPanel);
    await flushPromises();

    const sherpaTab = wrapper.findAll("button").find((button) => button.text() === "Sherpa Advisor");
    expect(sherpaTab).toBeTruthy();
    await sherpaTab!.trigger("click");
    await flushPromises();

    const input = wrapper.find("input");
    expect(input.attributes("placeholder")).toBe(
      "Ask Sherpa about chemistry, datasets, or your next workflow step..."
    );
    expect(input.attributes("disabled")).toBeUndefined();

    expect(mocks.sherpaStore.syncWorkflow).not.toHaveBeenCalled();
  });

  it("sends workflow requests without a Gen Mode control or browser classifier", async () => {
    mocks.appMode.value = "enterprise";
    mocks.appConfig.value = { subscription: { plan: "demo" } };
    mocks.featureFlags.chatAssistant = true;
    mocks.featureFlags.sherpaAdvisor = true;
    mocks.featureFlags.sherpaWorkflowGenerationRun = true;
    mocks.workflowStore.workflowId = 12;

    const wrapper = mountWithUiStubs(ChatPanel);
    await flushPromises();

    const sherpaTab = wrapper.findAll("button").find((button) => button.text() === "Sherpa Advisor");
    expect(sherpaTab).toBeTruthy();
    await sherpaTab!.trigger("click");
    await flushPromises();

    expect(wrapper.find('[aria-label="Toggle Gen Mode"]').exists()).toBe(false);
    const input = wrapper.find("input");
    await input.setValue("Can you generate a PLSDA model of the same data?");
    await input.trigger("keyup.enter");

    expect(mocks.sherpaStore.sendMessage).toHaveBeenCalledWith(
      "Can you generate a PLSDA model of the same data?",
    );
  });

  it("sends quantitative questions through the same server-owned request path", async () => {
    mocks.appMode.value = "enterprise";
    mocks.appConfig.value = { subscription: { plan: "demo" } };
    mocks.featureFlags.chatAssistant = true;
    mocks.featureFlags.sherpaAdvisor = true;
    mocks.featureFlags.sherpaWorkflowGenerationRun = true;
    mocks.workflowStore.workflowId = 12;

    const wrapper = mountWithUiStubs(ChatPanel);
    await flushPromises();

    const sherpaTab = wrapper.findAll("button").find((button) => button.text() === "Sherpa Advisor");
    expect(sherpaTab).toBeTruthy();
    await sherpaTab!.trigger("click");
    await flushPromises();

    const input = wrapper.find("input");
    await input.setValue("Give me the median of each feature");
    await input.trigger("keyup.enter");

    expect(mocks.sherpaStore.sendMessage).toHaveBeenCalledWith(
      "Give me the median of each feature",
    );
  });

  it("prompts users to run the workflow before asking Sherpa about results", async () => {
    mocks.appMode.value = "enterprise";
    mocks.featureFlags.chatAssistant = true;
    mocks.featureFlags.sherpaAdvisor = true;
    mocks.workflowStore.workflowId = 12;
    mocks.workflowStore.lastExecutionResults = {};

    const wrapper = mountWithUiStubs(ChatPanel);
    await flushPromises();

    const sherpaTab = wrapper.findAll("button").find((button) => button.text() === "Sherpa Advisor");
    expect(sherpaTab).toBeTruthy();
    await sherpaTab!.trigger("click");
    await flushPromises();

    const input = wrapper.find("input");
    expect(input.attributes("placeholder")).toBe(
      "Run the workflow first, then ask Sherpa about the results..."
    );
    expect(mocks.sherpaStore.syncWorkflow).not.toHaveBeenCalled();
    expect(wrapper.find('[aria-label="Re-sync workflow"]').exists()).toBe(true);
  });

  it("shows an upgrade action when Sherpa reports a subscription upgrade URL", async () => {
    mocks.appMode.value = "enterprise";
    mocks.featureFlags.sherpaAdvisor = true;
    mocks.sherpaStore.subscriptionRequired = "Upgrade required.";
    mocks.sherpaStore.subscriptionUpgradeUrl = "https://example.com/upgrade";

    const wrapper = mountWithUiStubs(ChatPanel);
    await flushPromises();

    const sherpaTab = wrapper.findAll("button").find((button) => button.text() === "Sherpa Advisor");
    expect(sherpaTab).toBeTruthy();
    await sherpaTab!.trigger("click");
    await flushPromises();

    const upgradeButton = wrapper.findAll("button").find((button) => button.text() === "Upgrade Plan");
    expect(upgradeButton).toBeTruthy();

    await upgradeButton!.trigger("click");
    expect(mocks.sherpaStore.openSubscriptionUpgrade).toHaveBeenCalled();
  });
});
