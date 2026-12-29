import { mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";
import Menu from "primevue/menu";
import ChatProviderMenu from "@/components/ChatProviderMenu.vue";

const mocks = vi.hoisted(() => ({
  post: vi.fn(),
  toast: vi.fn(),
  mode: "local",
  demo: false,
  advisor: true,
  store: {
    currentConfig: { provider: "deepseek", verbose: false },
    checkConfigChange: vi.fn(),
    reconnect: vi.fn(),
  },
}));
vi.mock("@/api/client", () => ({ default: { post: mocks.post } }));
vi.mock("@/stores/llm", () => ({ useLlmStore: () => mocks.store }));
vi.mock("primevue/usetoast", () => ({ useToast: () => ({ add: mocks.toast }) }));
vi.mock("@/composables/useAppConfig", () => ({
  useAppConfig: () => ({
    appMode: { value: mocks.mode },
    appConfig: { value: { demo: mocks.demo } },
    isFeatureEnabled: (key: string) => key === "sherpaAdvisor" && mocks.advisor,
  }),
}));

function mountMenu(compact = false) {
  return mount(ChatProviderMenu, {
    props: { compact },
    global: { stubs: { Menu: true, Button: true }, directives: { tooltip: {} } },
  });
}

describe("shared chat provider menu", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.mode = "local";
    mocks.demo = false;
    mocks.advisor = true;
  });

  it.each([true, false])("switches once and reconnects after refresh (compact %s)", async compact => {
    const wrapper = mountMenu(compact);
    const items = wrapper.getComponent(Menu).props("model")!;
    expect(items.map(item => item.label)).toEqual(["DeepSeek", "OpenAI", "Google Gemini"]);
    expect(items[0].active).toBe(true);
    const select = items[1].command as () => Promise<void>;
    await Promise.all([select(), select()]);
    expect(mocks.post).toHaveBeenCalledTimes(1);
    expect(mocks.post).toHaveBeenCalledWith("/llm-config", {
      provider: "openai", base_url: "https://api.openai.com/v1", model: "gpt-6-luna", verbose: false,
    });
    expect(mocks.store.checkConfigChange).toHaveBeenCalledBefore(mocks.store.reconnect);
    expect(mocks.store.reconnect).toHaveBeenCalledTimes(1);
    wrapper.unmount();
  });

  it.each([
    ["local", false, false],
    ["enterprise", true, false],
    ["local", true, true],
  ] as const)("hides unavailable settings (%s, advisor %s, demo %s)", (mode, advisor, demo) => {
    Object.assign(mocks, { mode, advisor, demo });
    const wrapper = mountMenu();
    expect(wrapper.findComponent(Menu).exists()).toBe(false);
    expect(wrapper.find("[aria-label]").exists()).toBe(false);
    wrapper.unmount();
  });

  it("keeps the connection after a rejected write and permits retry", async () => {
    mocks.post.mockRejectedValueOnce(new Error("refused"));
    const wrapper = mountMenu();
    const select = wrapper.getComponent(Menu).props("model")![2].command as () => Promise<void>;
    await select();
    expect(mocks.toast).toHaveBeenCalledWith(expect.objectContaining({ severity: "error" }));
    expect(mocks.store.reconnect).not.toHaveBeenCalled();
    await select();
    expect(mocks.store.reconnect).toHaveBeenCalledTimes(1);
    wrapper.unmount();
  });
});
