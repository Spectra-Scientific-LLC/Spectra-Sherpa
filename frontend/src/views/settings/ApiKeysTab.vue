<template>
  <div class="api-keys-container">
    <div v-if="appConfig?.features?.credentialStorage === false" class="key-section" role="status">
      <strong>Saved API keys are unavailable on this computer.</strong>
      <p class="description">
        The operating system's credential protection could not be used, so Spectra Sherpa will not
        store or use API keys. Analysis still works; features that need a saved key stay disabled.
      </p>
    </div>
    <!-- BYO Chat Config — local/OSS mode only. -->
    <div v-if="appMode === 'local'" class="key-section">
      <div class="section-header">
        <h3>Model <MethodHelp topic="localChat" label="Configure local chat" /></h3>
        <Tag v-if="byoChatConfigured" severity="success" value="Configured" />
        <span v-else class="badge optional">Optional</span>
      </div>

      <div class="field">
        <label for="byo-provider">LLM Provider</label>
        <Dropdown
          inputId="byo-provider"
          v-model="byoProvider"
          :options="byoProviders"
          optionLabel="label"
          optionValue="value"
          class="provider-dropdown"
          @change="onByoProviderChange"
        />
      </div>

      <div class="field">
        <label for="byo-url">API Base URL</label>
        <InputText
          id="byo-url"
          v-model="byoUrl"
          placeholder="https://api.deepseek.com/v1"
          class="key-input"
          :disabled="byoProvider !== 'custom'"
        />
      </div>

      <div class="field">
        <label for="byo-model">Model Name</label>
        <InputText
          id="byo-model"
          v-model="byoModel"
          placeholder="deepseek-chat"
          class="key-input"
          :disabled="byoProvider !== 'custom'"
        />
      </div>

      <div class="field">
        <label for="byo-key">
          {{ byoRequiresKey ? `${byoProviderLabel} API Key` : "API Key (not required for Ollama)" }}
          <span v-if="byoCanReuseSavedKey" class="saved-indicator"><i class="pi pi-check-circle" /> Saved</span>
        </label>
        <div class="password-input-wrapper">
          <InputText
            id="byo-key"
            v-model="byoKey"
            :type="showByoKey ? 'text' : 'password'"
            :placeholder="byoCanReuseSavedKey ? 'Leave empty to keep existing key' : `Enter your ${byoProviderLabel} API key`"
            class="key-input"
            autocomplete="off"
          />
          <Button
            :icon="showByoKey ? 'pi pi-eye-slash' : 'pi pi-eye'"
            class="p-button-text p-button-sm toggle-visibility"
            @click="showByoKey = !showByoKey"
          />
        </div>
        <small class="hint">
          <span v-if="byoRequiresKey && !byoCanReuseSavedKey && byoProviderUrl">
            Get your API key from
            <a :href="byoProviderUrl" target="_blank" rel="noopener">{{ byoProviderUrl }}</a>
          </span>
          <span v-else-if="!byoRequiresKey">Ollama does not use an API key.</span>
        </small>
      </div>

      <div class="field">
        <div class="switch-field">
          <InputSwitch v-model="byoAllowPrivateEndpoint" inputId="byo-allow-private-endpoint" />
          <label for="byo-allow-private-endpoint">Allow a private or loopback model endpoint</label>
        </div>
        <small class="hint">
          Required for Ollama on localhost. Enable only for a model server you trust; this relaxes the endpoint SSRF guard.
        </small>
      </div>

      <div class="field">
        <div class="switch-field">
          <InputSwitch v-model="byoVerbose" inputId="byo-verbose" />
          <label for="byo-verbose">Verbose Responses</label>
        </div>
      </div>

      <div v-if="!byoVerbose" class="field">
        <label for="byo-max-paragraphs">
          Max Paragraphs
          <span class="paragraph-count">{{ byoMaxParagraphs }}</span>
        </label>
        <div class="slider-row">
          <span class="slider-bound">1</span>
          <input
            id="byo-max-paragraphs"
            v-model.number="byoMaxParagraphs"
            type="range"
            min="1"
            max="10"
            step="1"
            class="paragraph-slider"
          />
          <span class="slider-bound">10</span>
        </div>
      </div>

      <div class="actions">
        <Button
          v-if="!primarySection"
          label="Save"
          icon="pi pi-save"
          :loading="savingByo"
          :disabled="byoNeedsKey || savingByo || testingByo"
          @click="saveByoChatConfig"
        />
        <Button
          label="Test connection"
          icon="pi pi-bolt"
          class="p-button-outlined"
          :loading="testingByo"
          :disabled="testingByo || byoNeedsKey"
          @click="testByoChatConnection"
        />
      </div>
      <div v-if="byoMessage" class="message success">
        <i class="pi pi-check-circle" />
        {{ byoMessage }}
      </div>
      <div v-if="byoError" class="message error">
        <i class="pi pi-times-circle" />
        {{ byoError }}
      </div>
    </div>

    <!-- App Authentication Key — local and explicitly composed products only (not enterprise managed-auth) -->
    <div v-if="isFeatureEnabled('apiTokenSettings')" class="key-section">
      <div class="section-header">
        <h3>Application access <MethodHelp topic="applicationAccess" label="Configure application access" /></h3>
        <span class="badge required">Required</span>
      </div>
      <p class="description">
        Stored in this browser; sent only to your Sherpa backend.
      </p>
      <div class="field">
        <label for="app-key">App API Key</label>
        <InputText
          id="app-key"
          v-model="appApiKey"
          placeholder="local-key"
          class="key-input"
          autocomplete="off"
        />
      </div>
      <div class="actions">
        <Button
          label="Save App Key"
          icon="pi pi-save"
          :loading="savingApp"
          :disabled="!appApiKey.trim() || savingApp"
          @click="saveAppKey"
        />
      </div>
      <div v-if="appMessage" class="message success">
        <i class="pi pi-check-circle" />
        {{ appMessage }}
      </div>
      <div v-if="appError" class="message error">
        <i class="pi pi-times-circle" />
        {{ appError }}
      </div>
    </div>

    <!-- HITRAN key for FTIR synthesis live downloads. -->
    <div class="key-section">
      <div class="section-header">
        <h3>HITRAN <MethodHelp topic="hitran" label="HITRAN synthesis setup" /></h3>
        <Tag v-if="isHitranKeySaved" severity="success" value="Saved" />
        <span v-else class="badge optional">Optional</span>
      </div>
      <p class="description">
        Used for live synthesis downloads. Stored encrypted; sent only to HITRAN.
      </p>
      <div class="field">
        <label for="hitran-key">
          HITRAN API Key
          <span v-if="isHitranKeySaved" class="saved-indicator"><i class="pi pi-check-circle" /> Saved</span>
        </label>
        <div class="password-input-wrapper">
          <InputText
            id="hitran-key"
            v-model="hitranApiKey"
            :type="showHitranKey ? 'text' : 'password'"
            :placeholder="isHitranKeySaved ? 'Leave empty to keep existing key' : 'Enter your HITRAN API key'"
            class="key-input"
            autocomplete="off"
          />
          <Button
            :icon="showHitranKey ? 'pi pi-eye-slash' : 'pi pi-eye'"
            class="p-button-text p-button-sm toggle-visibility"
            @click="showHitranKey = !showHitranKey"
            v-tooltip.left="showHitranKey ? 'Hide key' : 'Show key'"
          />
        </div>
        <small class="hint">
          Generate a free key from your HITRAN profile:
          <a href="https://hitran.org/profile/" target="_blank" rel="noopener">https://hitran.org/profile/</a>
        </small>
      </div>
      <div class="actions">
        <Button
          label="Save HITRAN Key"
          icon="pi pi-save"
          :loading="savingHitran"
          :disabled="!hitranApiKey.trim() || savingHitran"
          @click="saveHitranKey"
        />
        <Button
          v-if="isHitranKeySaved"
          label="Validate Key"
          icon="pi pi-check-circle"
          class="p-button-outlined"
          :loading="validatingHitran"
          :disabled="savingHitran || validatingHitran"
          @click="validateHitranKey"
        />
        <Button
          v-else
          label="Validate Key"
          icon="pi pi-check-circle"
          class="p-button-outlined"
          :loading="validatingHitran"
          :disabled="!hitranApiKey.trim() || savingHitran || validatingHitran"
          @click="validateHitranKey"
        />
        <Button
          v-if="isHitranKeySaved"
          label="Delete HITRAN Key"
          icon="pi pi-trash"
          class="p-button-outlined p-button-danger"
          :disabled="savingHitran || validatingHitran || deletingKey === 'hitran'"
          @click="deleteKey('hitran')"
        />
      </div>
      <div v-if="hitranMessage" class="message success">
        <i class="pi pi-check-circle" />
        {{ hitranMessage }}
      </div>
      <div v-if="hitranError" class="message error">
        <i class="pi pi-times-circle" />
        {{ hitranError }}
      </div>
    </div>

    <!-- Sherpa model provider configuration -->
    <!-- Gated by sherpaAdvisor capability. Hidden in OSS-only mode
         where /llm-config and /llm/chat are not served. -->
    <div v-if="canConfigureLlm" class="key-section">
      <div class="section-header">
        <h3>Sherpa Model Configuration</h3>
        <span class="badge optional">Optional</span>
      </div>
      <p class="description">
        Configure the model provider used by Sherpa features (workflow suggestions, code generation, peak identification).
        DeepSeek is preconfigured but you can change to another OpenAI-compatible provider.
      </p>
      <div v-if="isDemoMode" class="message info">
        <i class="pi pi-info-circle" />
        Demo mode uses managed Sherpa model settings. Saving or deleting API keys is disabled.
      </div>

      <!-- LLM Provider Selection -->
      <div class="field">
        <label for="llm-provider">LLM Provider</label>
        <Dropdown
          inputId="llm-provider"
          v-model="llmProvider"
          :options="llmProviders"
          optionLabel="label"
          optionValue="value"
          placeholder="Select LLM Provider"
          class="provider-dropdown"
        />
      </div>

      <!-- API Base URL -->
      <div class="field">
        <label for="llm-base-url">API Base URL</label>
        <InputText
          id="llm-base-url"
          v-model="llmBaseUrl"
          placeholder="https://api.deepseek.com"
          class="key-input"
          :disabled="llmProvider !== 'custom'"
        />
        <small class="hint">
          Base URL for the LLM API endpoint. Auto-configured for known providers.
        </small>
      </div>

      <!-- Model Name -->
      <div class="field">
        <label for="llm-model">Model Name</label>
        <InputText
          id="llm-model"
          v-model="llmModel"
          placeholder="deepseek-chat"
          class="key-input"
          :disabled="llmProvider !== 'custom'"
        />
        <small class="hint">
          Model identifier. Auto-configured for known providers.
        </small>
      </div>

      <!-- API Key -->
      <div class="field">
        <label for="llm-key">
          {{ llmProviderLabel }} API Key
          <span v-if="isCurrentProviderKeySaved" class="saved-indicator">
            <i class="pi pi-check-circle" /> Saved
          </span>
        </label>
        <div class="password-input-wrapper">
          <InputText
            id="llm-key"
            v-model="llmApiKey"
            :type="showLlmKey ? 'text' : 'password'"
            :placeholder="isCurrentProviderKeySaved ? 'Leave empty to keep existing key' : `Enter your ${llmProviderLabel} API key`"
            class="key-input"
            autocomplete="off"
          />
          <Button
            :icon="showLlmKey ? 'pi pi-eye-slash' : 'pi pi-eye'"
            class="p-button-text p-button-sm toggle-visibility"
            @click="showLlmKey = !showLlmKey"
            v-tooltip.left="showLlmKey ? 'Hide key' : 'Show key'"
          />
        </div>
        <small class="hint">
          <span v-if="isCurrentProviderKeySaved">
            API key already saved. Enter a new key to update it, or leave empty to keep the existing one.
          </span>
          <span v-else>
            Get your API key from
            <a :href="llmProviderUrl" target="_blank" rel="noopener">{{ llmProviderUrl }}</a>
          </span>
        </small>
      </div>

      <!-- Verbose Mode -->
      <div class="field">
        <div class="switch-field">
          <InputSwitch v-model="llmVerbose" inputId="llm-verbose" />
          <label for="llm-verbose">Verbose Responses</label>
        </div>
        <small class="hint">
          When disabled, AI responses will be limited to 2 paragraphs for brevity.
        </small>
      </div>

      <div class="actions">
        <Button
          v-if="!isDemoMode && !primarySection"
          label="Save"
          icon="pi pi-save"
          :loading="savingLlm"
          :disabled="(!llmApiKey.trim() && !isCurrentProviderKeySaved) || savingLlm"
          @click="saveLlmKey"
        />
        <Button
          v-if="hasLlmKey"
          label="Test connection"
          icon="pi pi-bolt"
          class="p-button-outlined"
          :loading="testing"
          :disabled="testing"
          @click="testLlmConnection"
        />
      </div>
      <div v-if="llmMessage" class="message success">
        <i class="pi pi-check-circle" />
        {{ llmMessage }}
      </div>
      <div v-if="llmError" class="message error">
        <i class="pi pi-times-circle" />
        {{ llmError }}
      </div>
    </div>

    <!-- Current Saved Keys — LLM provider keys, hidden alongside the LLM config UI. -->
    <div v-if="canConfigureLlm" class="key-section">
      <h3>Saved API Keys</h3>
      <p class="description">
        API keys currently stored in the database (encrypted).
      </p>
      <div v-if="loading" class="loading-state">
        <i class="pi pi-spin pi-spinner" />
        Loading saved keys...
      </div>
      <div v-else-if="savedKeys.length === 0" class="empty-state">
        <i class="pi pi-info-circle" />
        No API keys configured yet.
      </div>
      <div v-else class="saved-keys-list">
        <div v-for="keyInfo in savedKeys" :key="keyInfo.service_name" class="key-item">
          <div class="key-info">
            <span class="service-name">{{ formatServiceName(keyInfo.service_name) }}</span>
            <span v-if="keyInfo.last_used_at" class="last-used">
              Last used: {{ formatDate(keyInfo.last_used_at) }}
            </span>
            <span v-else class="last-used">Never used</span>
          </div>
          <Button
            v-if="!isDemoMode"
            icon="pi pi-trash"
            class="p-button-text p-button-sm p-button-danger"
            :aria-label="`Delete ${formatServiceName(keyInfo.service_name)} API key`"
            :disabled="deletingKey === keyInfo.service_name"
            @click="deleteKey(keyInfo.service_name)"
          />
        </div>
      </div>
      <div v-if="deleteKeyError" class="message error" role="alert">
        <i class="pi pi-times-circle" />
        {{ deleteKeyError }}
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import MethodHelp from "@/components/MethodHelp.vue";
/* eslint-disable @typescript-eslint/no-explicit-any -- LLM config responses and errors remain loosely typed across providers. */
import { ref, computed, onMounted, watch } from "vue";
import { useConfirmAction } from "@/composables/useConfirmAction";
import { formatTimestamp } from "@/utils/format";
import Button from "primevue/button";
import InputText from "primevue/inputtext";
import InputSwitch from "primevue/inputswitch";
import Dropdown from "primevue/dropdown";
import Tag from "primevue/tag";
import api from "@/api/client";
import { readStoredApiKey, writeStoredApiKey } from "@/utils/authStorage";
import { useAppConfig } from "@/composables/useAppConfig";
import { useWorkspacePrimary, type WorkspacePrimary } from "@/navigation/useWorkspacePrimary";

const props = defineProps<{ hitranOnly?: boolean; primarySection?: "chat" | "api-keys" }>();

// Capability gate: only show the LLM-config surface when the server has
// announced sherpaAdvisor support. Per /llm-config and /llm/*
// live on the commercial server only; OSS-only installs would 404 here.
const { isFeatureEnabled, appMode, appConfig } = useAppConfig();
const isDemoMode = computed(() => Boolean(appConfig.value?.demo));
const canConfigureLlm = computed(
  () => !props.hitranOnly && isFeatureEnabled("sherpaAdvisor") && !isDemoMode.value,
);

interface SavedKeyInfo {
  service_name: string;
  last_used_at: string | null;
}

const appApiKey = ref(readStoredApiKey());
const llmProvider = ref("deepseek");
const llmBaseUrl = ref("https://api.deepseek.com");
const llmModel = ref("deepseek-chat"); // Cost-effective default
const llmApiKey = ref("");
const llmVerbose = ref(localStorage.getItem("llm_verbose") !== "false"); // Default true
const showLlmKey = ref(false);
const hitranApiKey = ref("");
const showHitranKey = ref(false);

const appMessage = ref("");
const appError = ref("");
const llmMessage = ref("");
const llmError = ref("");
const hitranMessage = ref("");
const hitranError = ref("");

const savingApp = ref(false);
const savingLlm = ref(false);
const savingHitran = ref(false);
const validatingHitran = ref(false);
const testing = ref(false);
const loading = ref(true);

const savedKeys = ref<SavedKeyInfo[]>([]);
const hasLlmKey = ref(false);

// BYO Chat (local mode)
const byoProviders = [
  { label: "DeepSeek", value: "deepseek" },
  { label: "OpenAI", value: "openai" },
  { label: "Anthropic (Claude)", value: "anthropic" },
  { label: "Ollama (local)", value: "ollama" },
  { label: "Custom", value: "custom" },
];
const byoProviderDefaults: Record<string, { url: string; model: string }> = {
  deepseek: { url: "https://api.deepseek.com/v1", model: "deepseek-chat" },
  openai: { url: "https://api.openai.com/v1", model: "gpt-4o-mini" },
  anthropic: { url: "https://api.anthropic.com", model: "claude-sonnet-4-6" },
  ollama: { url: "http://localhost:11434/v1", model: "llama3" },
  custom: { url: "", model: "" },
};
const byoProviderTransports: Record<string, string> = {
  deepseek: "openai_compatible",
  openai: "openai_compatible",
  anthropic: "anthropic",
  ollama: "ollama",
  custom: "openai_compatible",
};
const byoProvider = ref("deepseek");
const byoUrl = ref("https://api.deepseek.com/v1");
const byoModel = ref("deepseek-chat");
const byoKey = ref("");
const showByoKey = ref(false);
const byoChatConfigured = ref(false);
const byoHasSavedKey = ref(false);
const byoSavedTransportProvider = ref("");
const byoSavedEndpointUrl = ref("");
const byoAllowPrivateEndpoint = ref(false);
const byoVerbose = ref(localStorage.getItem("llm_verbose") !== "false");
const byoMaxParagraphs = ref(parseInt(localStorage.getItem("llm_max_paragraphs") ?? "2", 10) || 2);
const byoMessage = ref("");
const byoError = ref("");
const savingByo = ref(false);
const testingByo = ref(false);

watch(byoVerbose, (val) => localStorage.setItem("llm_verbose", val ? "true" : "false"));
watch(byoMaxParagraphs, (val) => localStorage.setItem("llm_max_paragraphs", String(val)));
watch(byoProvider, (val) => localStorage.setItem("llm_provider", val));
watch(byoUrl, (val) => localStorage.setItem("llm_url", val));
watch(byoModel, (val) => localStorage.setItem("llm_model", val));

const byoProviderLabel = computed(() => byoProviders.find(p => p.value === byoProvider.value)?.label ?? "LLM");
const byoTransportProvider = computed(() => byoProviderTransports[byoProvider.value] ?? "openai_compatible");
const byoRequiresKey = computed(() => byoTransportProvider.value !== "ollama");
const normalizedByoEndpoint = (url: string) => url.trim().replace(/\/+$/, "");
const byoCanReuseSavedKey = computed(() =>
  byoHasSavedKey.value
  && byoTransportProvider.value === byoSavedTransportProvider.value
  && normalizedByoEndpoint(byoUrl.value) === normalizedByoEndpoint(byoSavedEndpointUrl.value),
);
const byoNeedsKey = computed(() =>
  byoRequiresKey.value && !byoKey.value.trim() && !byoCanReuseSavedKey.value,
);
const byoProviderUrls: Record<string, string> = {
  deepseek: "https://platform.deepseek.com/api_keys",
  openai: "https://platform.openai.com/api-keys",
  anthropic: "https://console.anthropic.com/settings/keys",
  ollama: "http://localhost:11434",
  custom: "",
};
const byoProviderUrl = computed(() => byoProviderUrls[byoProvider.value] ?? "");

const onByoProviderChange = () => {
  const defaults = byoProviderDefaults[byoProvider.value];
  if (defaults && byoProvider.value !== "custom") {
    byoUrl.value = defaults.url;
    byoModel.value = defaults.model;
  }
};

const loadByoChatConfig = async () => {
  try {
    const res = await api.get("/config/byo-chat-config");
    byoChatConfigured.value = res.data.configured;
    byoHasSavedKey.value = Boolean(res.data.has_key);
    byoSavedTransportProvider.value = res.data.provider || "openai_compatible";
    byoSavedEndpointUrl.value = res.data.endpoint_url || "";
    byoAllowPrivateEndpoint.value = Boolean(res.data.allow_private_endpoint);
    if (res.data.endpoint_url) byoUrl.value = res.data.endpoint_url;
    if (res.data.model) byoModel.value = res.data.model;
    if (res.data.provider === "anthropic" || res.data.provider === "ollama") {
      byoProvider.value = res.data.provider;
    } else {
      // OpenAI-compatible URLs share one transport; keep a helpful vendor
      // label when the endpoint matches a known default.
      byoProvider.value = "custom";
      for (const [key, defaults] of Object.entries(byoProviderDefaults)) {
        if (key !== "custom" && res.data.endpoint_url?.includes(new URL(defaults.url).hostname)) {
          byoProvider.value = key;
          break;
        }
      }
    }
  } catch {
    // Not critical if this fails
  }
};

const saveByoChatConfig = async () => {
  byoMessage.value = "";
  byoError.value = "";
  savingByo.value = true;
  try {
    if (byoNeedsKey.value) {
      byoError.value = "API key is required.";
      return;
    }
    await api.post("/config/byo-chat-config", {
      endpoint_url: byoUrl.value.trim(),
      endpoint_key: byoKey.value.trim(),
      model: byoModel.value.trim() || "deepseek-chat",
      provider: byoTransportProvider.value,
      allow_private_endpoint: byoAllowPrivateEndpoint.value,
    });
    byoChatConfigured.value = true;
    byoHasSavedKey.value = Boolean(byoKey.value.trim()) || byoCanReuseSavedKey.value;
    byoSavedTransportProvider.value = byoTransportProvider.value;
    byoSavedEndpointUrl.value = byoUrl.value.trim();
    byoKey.value = "";
    localStorage.setItem("llm_verbose", byoVerbose.value ? "true" : "false");
    localStorage.setItem("llm_max_paragraphs", String(byoMaxParagraphs.value));
    window.dispatchEvent(new CustomEvent("llm-config-changed"));
    byoMessage.value = "BYO Chat configuration saved. The chat panel will use the new settings.";
  } catch (err: any) {
    byoError.value = err.response?.data?.detail || "Failed to save chat configuration.";
  } finally {
    savingByo.value = false;
  }
};

const testByoChatConnection = async () => {
  byoMessage.value = "";
  byoError.value = "";
  testingByo.value = true;
  try {
    const payload = {
      endpoint_url: byoUrl.value.trim(),
      endpoint_key: byoKey.value.trim(),
      model: byoModel.value.trim() || "deepseek-chat",
      provider: byoTransportProvider.value,
      allow_private_endpoint: byoAllowPrivateEndpoint.value,
    };
    const response = await api.post("/config/byo-chat-config/test", payload);
    if (!response.data.success) {
      byoError.value = response.data.message || "LLM connection failed.";
      return;
    }
    // Persist immediately on a successful test. Without this the user sees
    // "Connection successful" but the traffic light stays red and the chat
    // panel still raises "set CHAT_ENDPOINT_URL" — the test endpoint only
    // validates the credentials, it does not write them to .env / os.environ.
    await api.post("/config/byo-chat-config", payload);
    byoChatConfigured.value = true;
    byoHasSavedKey.value = Boolean(byoKey.value.trim()) || byoCanReuseSavedKey.value;
    byoSavedTransportProvider.value = byoTransportProvider.value;
    byoSavedEndpointUrl.value = byoUrl.value.trim();
    byoKey.value = "";
    localStorage.setItem("llm_verbose", byoVerbose.value ? "true" : "false");
    localStorage.setItem("llm_max_paragraphs", String(byoMaxParagraphs.value));
    window.dispatchEvent(new CustomEvent("llm-config-changed"));
    byoMessage.value = "LLM connection successful — configuration saved.";
  } catch (err: any) {
    byoError.value = err.response?.data?.detail || "Failed to test chat configuration.";
  } finally {
    testingByo.value = false;
  }
};

const llmProviders = [
  { label: "DeepSeek", value: "deepseek" },
  { label: "OpenAI", value: "openai" },
  { label: "Google Gemini", value: "gemini" },
  { label: "Custom (OpenAI-compatible)", value: "custom" },
];

const llmProviderLabel = computed(() => {
  const provider = llmProviders.find(p => p.value === llmProvider.value);
  return provider?.label || "LLM";
});

const isCurrentProviderKeySaved = computed(() => {
  const serviceName = llmProvider.value === "custom" ? "custom_llm" : llmProvider.value;
  return savedKeys.value.some(k => k.service_name === serviceName);
});
const isHitranKeySaved = computed(() => savedKeys.value.some(k => k.service_name === "hitran"));

const llmProviderUrl = computed(() => {
  switch (llmProvider.value) {
    case "deepseek":
      return "https://platform.deepseek.com/api_keys";
    case "openai":
      return "https://platform.openai.com/api-keys";
    case "gemini":
      return "https://aistudio.google.com/apikey";
    default:
      return "#";
  }
});

// Watch provider changes to update defaults
watch(llmProvider, (newProvider) => {
  if (newProvider === "deepseek") {
    llmBaseUrl.value = "https://api.deepseek.com";
    llmModel.value = "deepseek-chat";
  } else if (newProvider === "openai") {
    llmBaseUrl.value = "https://api.openai.com/v1";
    llmModel.value = "gpt-5-mini";
  } else if (newProvider === "gemini") {
    llmBaseUrl.value = "https://generativelanguage.googleapis.com/v1beta/openai/";
    llmModel.value = "gemini-2.5-flash";
  } else {
    // Custom - leave as is
  }

  // Clear API key field when switching providers to prevent confusion
  llmApiKey.value = "";
  llmMessage.value = "";
  llmError.value = "";
});

const formatServiceName = (service: string): string => {
  const names: Record<string, string> = {
    app: "App Authentication",
    deepseek: "DeepSeek LLM",
    openai: "OpenAI LLM",
    gemini: "Google Gemini LLM",
    hitran: "HITRAN",
  };
  return names[service] || service;
};

const formatDate = (dateStr: string | null): string => (dateStr ? formatTimestamp(dateStr) : "Never");

const loadSavedKeys = async () => {
  loading.value = true;
  try {
    const response = await api.get("/api-keys");
    savedKeys.value = response.data;
    hasLlmKey.value = savedKeys.value.some(k =>
      k.service_name === "deepseek" ||
      k.service_name === "openai" ||
      k.service_name === "gemini"
    );

    // Load LLM configuration — only when Sherpa advisor is available.
    // OSS-only installs have no /llm-config endpoint.
    if (canConfigureLlm.value) {
      try {
        const configResponse = await api.get("/llm-config");
        if (configResponse.data) {
          llmProvider.value = configResponse.data.provider;
          llmBaseUrl.value = configResponse.data.base_url;
          llmModel.value = configResponse.data.model;
          llmVerbose.value = configResponse.data.verbose;
        }
      } catch {
        console.log("No LLM config found, using defaults");
      }
    }
  } catch (error) {
    console.error("Failed to load saved keys:", error);
  } finally {
    loading.value = false;
  }
};

const saveAppKey = async () => {
  appMessage.value = "";
  appError.value = "";
  savingApp.value = true;

  try {
    const newKey = appApiKey.value.trim();
    if (!newKey) {
      appError.value = "Key cannot be empty.";
      return;
    }
    // The app key is a client-side localStorage value — no server storage needed.
    // Validate that the key authenticates via /auth/me before committing to localStorage.
    await api.get("/auth/me", { headers: { "X-API-Key": newKey } });
    writeStoredApiKey(newKey);
    appMessage.value = "App API key saved successfully!";
  } catch {
    appError.value = "Key validation failed — the key was not accepted by the backend.";
  } finally {
    savingApp.value = false;
  }
};

const saveHitranKey = async () => {
  hitranMessage.value = "";
  hitranError.value = "";
  savingHitran.value = true;

  try {
    const key = hitranApiKey.value.trim();
    if (!key) {
      hitranError.value = "HITRAN API key cannot be empty.";
      return;
    }
    await api.post("/api-keys", {
      service_name: "hitran",
      key,
    });
    hitranApiKey.value = "";
    hitranMessage.value = "HITRAN API key saved successfully.";
    await loadSavedKeys();
  } catch (error: any) {
    hitranError.value = error.response?.data?.detail || "Failed to save HITRAN API key.";
  } finally {
    savingHitran.value = false;
  }
};

const validateHitranKey = async () => {
  hitranMessage.value = "";
  hitranError.value = "";
  validatingHitran.value = true;

  try {
    const response = await api.post("/api-keys/hitran/validate", {
      key: hitranApiKey.value.trim() || null,
    });
    if (response.data?.valid) {
      hitranMessage.value = response.data.message || "HITRAN key validated.";
    } else {
      hitranError.value = response.data?.message || "HITRAN key validation failed.";
    }
  } catch (error: any) {
    hitranError.value = error.response?.data?.detail || "Failed to validate HITRAN API key.";
  } finally {
    validatingHitran.value = false;
  }
};

const saveLlmKey = async () => {
  llmMessage.value = "";
  llmError.value = "";
  savingLlm.value = true;

  try {
    // Save the LLM API key (service_name will be "deepseek", "openai", "gemini", etc.)
    const serviceName = llmProvider.value === "custom" ? "custom_llm" : llmProvider.value;

    // Only save API key if a new one is provided
    if (llmApiKey.value.trim()) {
      await api.post("/api-keys", {
        service_name: serviceName,
        key: llmApiKey.value.trim(),
      });
    } else if (!isCurrentProviderKeySaved.value) {
      // If no key provided and no existing key, error
      llmError.value = `Please enter an API key for ${llmProviderLabel.value}.`;
      savingLlm.value = false;
      return;
    }

    // Save LLM configuration (provider, base_url, model, verbose) to backend
    await api.post("/llm-config", {
      provider: serviceName,
      base_url: llmBaseUrl.value,
      model: llmModel.value,
      verbose: llmVerbose.value,
    });

    llmMessage.value = `${llmProviderLabel.value} configuration saved successfully!`;
    hasLlmKey.value = true;

    // Clear the API key field after successful save
    llmApiKey.value = "";

    await loadSavedKeys();

    // Notify other components (like AI assistant) that config changed
    console.log('[Settings] Dispatching llm-config-changed event');
    window.dispatchEvent(new CustomEvent("llm-config-changed"));
  } catch (error: any) {
    llmError.value = `Failed to save ${llmProviderLabel.value} configuration. Please check your app authentication key.`;
    console.error("Save error:", error);
  } finally {
    savingLlm.value = false;
  }
};

const testLlmConnection = async () => {
  llmMessage.value = "";
  llmError.value = "";
  testing.value = true;

  try {
    const response = await api.post("/llm/chat", {
      message: "Hello, please respond with 'OK' to confirm connection.",
      conversation_id: null,
    });

    if (response.data.response) {
      llmMessage.value = `✓ LLM connection successful! Response: "${response.data.response.substring(0, 50)}..."`;
    }
  } catch (error: any) {
    if (error.response?.status === 401) {
      llmError.value = "Authentication failed. Please check your App API Key.";
    } else {
      llmError.value = `LLM connection failed: ${error.response?.data?.detail || error.message}`;
    }
  } finally {
    testing.value = false;
  }
};

const confirmAction = useConfirmAction();
const deletingKey = ref<string | null>(null);
const deleteKeyError = ref("");

const deleteKey = async (serviceName: string) => {
  if (deletingKey.value) return;
  const accepted = await confirmAction({
    title: "Delete API key",
    message: `Delete the API key for ${formatServiceName(serviceName)}? Features that use it stop working until a new key is saved.`,
    acceptLabel: "Delete key",
    destructive: true,
  });
  if (!accepted) return;

  deletingKey.value = serviceName;
  deleteKeyError.value = "";
  try {
    await api.delete(`/api-keys/${serviceName}`);
    await loadSavedKeys();

    if (serviceName === "deepseek" || serviceName === "openai" || serviceName === "gemini") {
      hasLlmKey.value = false;
    }
    if (serviceName === "hitran") {
      hitranMessage.value = "HITRAN API key deleted.";
      hitranError.value = "";
    }
  } catch {
    const failure = `Could not delete the ${formatServiceName(serviceName)} API key. Try again.`;
    // Report where the button was: the HITRAN section can show without the saved-keys list.
    if (serviceName === "hitran") hitranError.value = failure;
    else deleteKeyError.value = failure;
  } finally {
    deletingKey.value = null;
  }
};

onMounted(async () => {
  await loadSavedKeys();
  if (appMode.value === "local") {
    await loadByoChatConfig();
  }
});
useWorkspacePrimary("settings", computed<WorkspacePrimary | null>(() => {
  if (props.primarySection === "chat" && appMode.value === "local") return {
    section: "chat", label: "Save", key: byoProvider.value,
    disabled: byoNeedsKey.value || savingByo.value || testingByo.value, execute: saveByoChatConfig,
  };
  if (props.primarySection === "api-keys" && canConfigureLlm.value) return {
    section: "api-keys", label: "Save", key: llmProvider.value,
    disabled: (!llmApiKey.value.trim() && !isCurrentProviderKeySaved.value) || savingLlm.value, execute: saveLlmKey,
  };
  return null;
}));
</script>

<style scoped>
.api-keys-container {
  display: flex;
  flex-direction: column;
  gap: 1.25rem;
  max-width: 920px;
  color: var(--text-color);
  font-size: 0.9375rem;
}

.key-section {
  background: var(--surface-card);
  border: 1px solid var(--surface-border);
  border-radius: 8px;
  padding: 1.25rem;
}

.section-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.75rem;
  margin-bottom: 0.5rem;
}

.section-header h3 {
  margin: 0;
  font-size: 1rem;
  font-weight: 500;
  color: var(--text-color);
}

.badge {
  padding: 0.125rem 0.5rem;
  border: 1px solid var(--surface-border);
  border-radius: 4px;
  background: transparent;
  font-size: 0.6875rem;
  font-weight: 500;
  text-transform: uppercase;
  letter-spacing: 0.04em;
}

.badge.required {
  border-color: color-mix(in srgb, var(--ss-danger) 35%, transparent);
  color: var(--ss-danger);
}

.badge.optional {
  border-color: color-mix(in srgb, var(--primary-color) 35%, transparent);
  color: var(--primary-color);
}

.description {
  margin: 0 0 1.25rem;
  font-size: 0.875rem;
  color: var(--text-color-secondary);
  line-height: 1.5;
}

.description code {
  background: transparent;
  border: 1px solid var(--surface-border);
  padding: 0.0625rem 0.25rem;
  border-radius: 3px;
  font-size: 0.8125rem;
  color: var(--text-color);
}

.field {
  margin-bottom: 1rem;
}

.field label {
  display: block;
  font-weight: 500;
  font-size: 0.875rem;
  color: var(--text-color);
  margin-bottom: 0.375rem;
}

.saved-indicator {
  margin-left: 0.5rem;
  font-size: 0.75rem;
  font-weight: 500;
  color: var(--green-600, var(--green-500, var(--ss-success)));
  display: inline-flex;
  align-items: center;
  gap: 0.25rem;
}

.saved-indicator i {
  font-size: 0.85rem;
}

.switch-field {
  display: flex;
  align-items: center;
  gap: 12px;
}

.switch-field label {
  margin: 0;
  cursor: pointer;
}

.key-input,
.provider-dropdown {
  width: 100%;
}

.password-input-wrapper {
  position: relative;
  display: flex;
  align-items: center;
  width: 100%;
}

.password-input-wrapper .key-input {
  flex: 1;
  padding-right: 48px;
}

.password-input-wrapper .toggle-visibility {
  position: absolute;
  right: 4px;
  color: var(--text-color-secondary);
}

.password-input-wrapper .toggle-visibility:hover {
  color: var(--text-color);
}

.hint {
  display: block;
  margin-top: 6px;
  font-size: 0.8rem;
  color: var(--text-color-secondary);
}

.slider-row {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-top: 8px;
}

.paragraph-slider {
  flex: 1;
  height: 24px;
  background: transparent;
  -webkit-appearance: none;
  appearance: none;
  cursor: pointer;
}

.paragraph-slider::-webkit-slider-runnable-track {
  height: 4px;
  background: var(--surface-border);
  border-radius: 2px;
}

.paragraph-slider::-moz-range-track {
  height: 4px;
  background: var(--surface-border);
  border-radius: 2px;
}

.paragraph-slider::-webkit-slider-thumb {
  -webkit-appearance: none;
  width: 16px;
  height: 16px;
  margin-top: -6px;
  border-radius: 50%;
  background: var(--primary-color);
  border: none;
  cursor: grab;
}

.paragraph-slider::-moz-range-thumb {
  width: 16px;
  height: 16px;
  border-radius: 50%;
  background: var(--primary-color);
  border: none;
  cursor: grab;
}

.slider-bound {
  font-size: 0.8rem;
  color: var(--text-color-secondary);
  min-width: 14px;
  text-align: center;
}

.paragraph-count {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  background: var(--primary-color);
  color: var(--primary-color-text);
  border-radius: 4px;
  font-size: 0.75rem;
  font-weight: 600;
  width: 22px;
  height: 18px;
  margin-left: 8px;
  vertical-align: middle;
}

.hint a {
  color: var(--primary-color);
  text-decoration: none;
}

.hint a:hover {
  text-decoration: underline;
}

.hint code {
  background: var(--surface-ground);
  padding: 2px 4px;
  border-radius: 3px;
  font-size: 0.75rem;
}

.actions {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  margin-top: 20px;
}

.message {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 16px;
  padding: 12px 16px;
  border-radius: 6px;
  font-size: 0.9rem;
}

.message.success {
  background: var(--ss-success-surface);
  color: var(--ss-success);
  border: 1px solid var(--ss-success-border);
}

.message.error {
  background: var(--ss-danger-surface);
  color: var(--ss-danger);
  border: 1px solid var(--ss-danger-border);
}

.message.info {
  background: var(--ss-action-tint);
  color: var(--ss-action);
  border: 1px solid var(--ss-action-tint);
}

.saved-keys-list {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.key-item {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 12px 16px;
  background: var(--surface-ground);
  border: 1px solid var(--surface-border);
  border-radius: 6px;
}

.key-info {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.service-name {
  font-weight: 600;
  color: var(--text-color);
}

.last-used {
  font-size: 0.8rem;
  color: var(--text-color-secondary);
}

.loading-state,
.empty-state {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 16px;
  color: var(--text-color-secondary);
  font-size: 0.9rem;
}

.empty-state {
  background: var(--surface-ground);
  border: 1px dashed var(--surface-border);
  border-radius: 6px;
}
</style>
