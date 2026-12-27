import catalogWire from "../../../src/spectra_sherpa/data/chat_models_v1.json";

interface CatalogProvider {
  id: string;
  label: string;
  transport: string;
  base_url: string;
  /** Endpoint the hosted advisor uses. Null when it has no transport for this vendor. */
  advisor_base_url: string | null;
  key_url: string;
  default_model: string;
  models: Array<{ id: string; label: string }>;
}
const catalog = catalogWire as unknown as {
  schema_version: string;
  default_provider: string;
  providers: CatalogProvider[];
};
if (catalog.schema_version !== "spectrasherpa.chat-models/1") {
  throw new Error("Chat model catalog schema is unsupported");
}

export interface ChatPreset {
  value: string;
  label: string;
  model: string;
  url: string;
  keyUrl: string;
  transport: string;
  models: Array<{ id: string; label: string }>;
}

const preset = (entry: CatalogProvider, url: string): ChatPreset => ({
  value: entry.id, label: entry.label, model: entry.default_model, url,
  keyUrl: entry.key_url, transport: entry.transport, models: entry.models,
});
const custom: ChatPreset = {
  value: "custom", label: "Custom", model: "", url: "", keyUrl: "",
  transport: "openai_compatible", models: [],
};

// /llm-config presets and local BYO transports have distinct URL conventions.
// These defaults apply to new selections, never to saved overrides.
export const chatPresets: ChatPreset[] = catalog.providers.flatMap(entry =>
  entry.advisor_base_url ? [preset(entry, entry.advisor_base_url)] : []);
export const defaultChatProvider = chatPresets.find(p => p.value === catalog.default_provider)!;
export const llmProviders = [...chatPresets, { ...custom, label: "Custom (OpenAI-compatible)" }];

export const byoProviders: ChatPreset[] = [
  ...catalog.providers.map(entry => preset(entry, entry.base_url)), custom,
];
export const defaultByoProvider = byoProviders.find(p => p.value === catalog.default_provider)!;

export const chatProviderLabel = (id: string) =>
  chatPresets.find(p => p.value === id)?.label ?? id;

/** One list for any provider: this release's models, then any others the provider reports. */
export function modelOptions(known: ChatPreset["models"], live: readonly string[]) {
  const names = new Map(known.map(model => [model.id, model.label]));
  for (const id of live) if (!names.has(id)) names.set(id, "");
  return [...names].map(([value, name]) => ({ value, label: value, name }));
}

export const normalizedByoEndpoint = (url: string) => url.trim().replace(/\/+$/, "");

export function savedByoProvider(transport: string, endpoint: string): string {
  // A proxy or alternate path must remain editable as a custom endpoint.
  return byoProviders.find(p => p.transport === transport &&
    (transport !== "openai_compatible" || p.url === normalizedByoEndpoint(endpoint)))?.value ?? "custom";
}
