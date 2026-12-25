// /llm-config presets and local BYO transports have distinct model and URL
// conventions. These defaults apply to new selections, never to saved overrides.
const deepseek = {
  value: "deepseek", label: "DeepSeek", model: "deepseek-chat",
  url: "https://api.deepseek.com", keyUrl: "https://platform.deepseek.com/api_keys",
};
const openai = {
  value: "openai", label: "OpenAI", model: "gpt-5-mini",
  url: "https://api.openai.com/v1", keyUrl: "https://platform.openai.com/api-keys",
};
const custom = { value: "custom", label: "Custom", model: "", url: "", keyUrl: "" };

export const defaultChatProvider = deepseek;
export const chatPresets = [
  deepseek,
  openai,
  {
    value: "gemini", label: "Google", model: "gemini-2.5-flash",
    url: "https://generativelanguage.googleapis.com/v1beta/openai/",
    keyUrl: "https://aistudio.google.com/apikey",
  },
];

export const chatProviderLabel = (id: string) =>
  chatPresets.find(p => p.value === id)?.label ?? id;

export const llmProviders = [
  ...chatPresets.map(p => p.value === "gemini" ? { ...p, label: "Google Gemini" } : p),
  { ...custom, label: "Custom (OpenAI-compatible)" },
];

export const defaultByoProvider = { ...deepseek, url: deepseek.url + "/v1", transport: "openai_compatible" };
export const byoProviders = [
  defaultByoProvider,
  { ...openai, model: "gpt-4o-mini", transport: "openai_compatible" },
  {
    value: "anthropic", label: "Anthropic (Claude)", transport: "anthropic",
    url: "https://api.anthropic.com", model: "claude-sonnet-4-6",
    keyUrl: "https://console.anthropic.com/settings/keys",
  },
  {
    value: "ollama", label: "Ollama (local)", transport: "ollama",
    url: "http://localhost:11434/v1", model: "llama3", keyUrl: "http://localhost:11434",
  },
  { ...custom, transport: "openai_compatible" },
];

export const normalizedByoEndpoint = (url: string) => url.trim().replace(/\/+$/, "");

export function savedByoProvider(transport: string, endpoint: string): string {
  // A proxy or alternate path must remain editable as a custom endpoint.
  return byoProviders.find(p => p.transport === transport &&
    (transport !== "openai_compatible" || p.url === normalizedByoEndpoint(endpoint)))?.value ?? "custom";
}
