<template>
  <div class="api-keys-container">
    <div v-if="appConfig?.features?.credentialStorage === false" class="key-section" role="status">
      <strong>Saved API keys are unavailable on this computer.</strong>
      <p class="description">
        The operating system's credential protection could not be used, so Spectra Sherpa will not
        store or use API keys. Analysis still works; features that need a saved key stay disabled.
      </p>
    </div>
    <!-- App Authentication Key — local and explicitly composed products only (not enterprise managed-auth) -->
    <div v-if="appMode !== 'local' && isFeatureEnabled('apiTokenSettings')" class="key-section">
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

    <!-- BYO Chat Config — local/OSS mode only. -->
    <div v-if="appMode === 'local'" class="key-section">
      <div class="section-header">
        <h3>BYO Chat <MethodHelp topic="localChat" label="Configure local chat" /></h3>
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
          :placeholder="defaultByoProvider.url"
          class="key-input"
          :disabled="byoProvider !== 'custom'"
        />
      </div>

      <div class="field">
        <label for="byo-model">Model</label>
        <div class="model-row">
          <ChatModelSelect v-model="byoModel" input-id="byo-model" :options="byoModelOptions" />
          <Button
            icon="pi pi-refresh"
            class="p-button-outlined"
            title="Get this provider's current models"
            aria-label="Get this provider's current models"
            :loading="loadingByoModels"
            :disabled="loadingByoModels || byoNeedsKey || !byoUrl.trim()"
            @click="loadByoModels"
          />
        </div>
      </div>

      <div class="field">
        <label for="byo-key">
          {{ byoRequiresKey ? `${byoProviderLabel} API Key` : byoTransportProvider === "ollama" ? "API Key (not required for Ollama)" : "API Key (optional)" }}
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
          <span v-else-if="byoTransportProvider === 'ollama'">Ollama does not use an API key.</span>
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
          label="Save LLM Configuration"
          icon="pi pi-save"
          :loading="savingByo"
          :disabled="byoNeedsKey || !byoModel.trim() || savingByo || testingByo"
          @click="saveByoChatConfig"
        />
        <Button
          label="Test Connection"
          icon="pi pi-bolt"
          class="p-button-outlined"
          :loading="testingByo"
          :disabled="testingByo || !byoModel.trim() || byoNeedsKey"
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
          @change="onLlmProviderChange"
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
          :placeholder="defaultChatProvider.url"
          class="key-input"
          :disabled="llmProvider !== 'custom'"
        />
        <small class="hint">
          Base URL for the LLM API endpoint. Auto-configured for known providers.
        </small>
      </div>

      <!-- Model Name -->
      <div class="field">
        <label for="llm-model">Model</label>
        <ChatModelSelect v-model="llmModel" input-id="llm-model" :options="llmModelOptions" />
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
          v-if="!isDemoMode"
          label="Save LLM Configuration"
          icon="pi pi-save"
          :loading="savingLlm"
          :disabled="(!llmApiKey.trim() && !isCurrentProviderKeySaved) || savingLlm"
          @click="saveLlmKey"
        />
        <Button
          v-if="hasLlmKey"
          label="Test Connection"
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
        Saved API keys are encrypted.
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
import {
  byoProviders, chatPresets, defaultByoProvider, defaultChatProvider,
  llmProviders, modelOptions, normalizedByoEndpoint, savedByoProvider,
} from "@/utils/llmProviders";
import ChatModelSelect from "@/components/ChatModelSelect.vue";
import api from "@/api/client";
import { readStoredApiKey, writeStoredApiKey } from "@/utils/authStorage";
import { useAppConfig } from "@/composables/useAppConfig";

const props = defineProps<{ hitranOnly?: boolean }>();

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
const llmProvider = ref(defaultChatProvider.value);
const llmBaseUrl = ref(defaultChatProvider.url);
const llmModel = ref(defaultChatProvider.model);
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
const byoProvider = ref(defaultByoProvider.value);
const byoUrl = ref(defaultByoProvider.url);
const byoModel = ref(defaultByoProvider.model);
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

const byoPreset = computed(() => byoProviders.find(p => p.value === byoProvider.value));
const byoProviderLabel = computed(() => byoPreset.value?.label ?? "LLM");
const byoTransportProvider = computed(() => byoPreset.value?.transport ?? "openai_compatible");
// A local OpenAI-compatible server that the user allowed usually has no key.
const byoRequiresKey = computed(() => byoTransportProvider.value !== "ollama"
  && !(byoProvider.value === "custom" && byoAllowPrivateEndpoint.value));
const byoCanReuseSavedKey = computed(() =>
  byoHasSavedKey.value
  && byoTransportProvider.value === byoSavedTransportProvider.value
  && normalizedByoEndpoint(byoUrl.value) === normalizedByoEndpoint(byoSavedEndpointUrl.value),
);
const byoNeedsKey = computed(() =>
  byoRequiresKey.value && !byoKey.value.trim() && !byoCanReuseSavedKey.value,
);

// Names the endpoint itself reported. They belong to one endpoint only.
const byoLiveModels = ref<string[]>([]);
const loadingByoModels = ref(false);
const byoModelOptions = computed(() => modelOptions(byoPreset.value?.models ?? [], byoLiveModels.value));
watch([byoTransportProvider, byoUrl], () => { byoLiveModels.value = []; });

const loadByoModels = async () => {
  byoMessage.value = "";
  byoError.value = "";
  loadingByoModels.value = true;
  const transport = byoTransportProvider.value;
  const url = byoUrl.value;
  const isCurrent = () => transport === byoTransportProvider.value && url === byoUrl.value;
  try {
    const { data } = await api.post<{ models: string[] }>("/config/byo-chat-config/models", {
      endpoint_url: url.trim(),
      endpoint_key: byoKey.value.trim(),
      provider: transport,
      allow_private_endpoint: byoAllowPrivateEndpoint.value,
    });
    if (!isCurrent()) return;
    byoLiveModels.value = data.models;
    if (!data.models.length) byoError.value = "The provider listed no chat models.";
    else if (!byoModel.value.trim()) byoModel.value = data.models[0];
    else byoMessage.value = `${data.models.length} models listed.`;
  } catch (err: any) {
    if (isCurrent()) byoError.value = err.response?.data?.detail || "Could not get the model list.";
  } finally {
    loadingByoModels.value = false;
  }
};

const byoProviderUrl = computed(() => byoPreset.value?.keyUrl ?? "");

const onByoProviderChange = () => {
  byoKey.value = "";
  byoMessage.value = "";
  byoError.value = "";
  const defaults = byoPreset.value;
  if (defaults && byoProvider.value !== "custom") {
    byoUrl.value = defaults.url;
    byoModel.value = defaults.model;
  } else {
    // A model of the previous vendor means nothing to another server.
    byoModel.value = "";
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
    // With no saved endpoint, the form keeps the default provider it already shows.
    if (byoSavedEndpointUrl.value) {
      byoProvider.value = savedByoProvider(byoSavedTransportProvider.value, byoSavedEndpointUrl.value);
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
      model: byoModel.value.trim(),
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
      model: byoModel.value.trim(),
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

const llmPreset = computed(() => llmProviders.find(p => p.value === llmProvider.value));
const llmModelOptions = computed(() => modelOptions(llmPreset.value?.models ?? [], []));
const llmProviderLabel = computed(() => llmPreset.value?.label ?? "LLM");
const llmServiceName = computed(() => llmProvider.value === "custom" ? "custom_llm" : llmProvider.value);

const isCurrentProviderKeySaved = computed(() => {
  const serviceName = llmServiceName.value;
  return savedKeys.value.some(k => k.service_name === serviceName);
});
const isHitranKeySaved = computed(() => savedKeys.value.some(k => k.service_name === "hitran"));

const llmProviderUrl = computed(() => llmPreset.value?.keyUrl || "#");

// Only an explicit user selection should replace a saved model or endpoint.
const onLlmProviderChange = () => {
  const defaults = llmPreset.value;
  if (defaults && defaults.value !== "custom") {
    llmBaseUrl.value = defaults.url;
    llmModel.value = defaults.model;
  }

  // Clear API key field when switching providers to prevent confusion
  llmApiKey.value = "";
  llmMessage.value = "";
  llmError.value = "";
};

const formatServiceName = (service: string): string => {
  if (service === "app") return "App Authentication";
  if (service === "hitran") return "HITRAN";
  const preset = llmProviders.find(p => p.value === service);
  return preset ? `${preset.label} LLM` : service;
};

const formatDate = (dateStr: string | null): string => (dateStr ? formatTimestamp(dateStr) : "Never");

const loadSavedKeys = async () => {
  loading.value = true;
  try {
    const response = await api.get("/api-keys");
    savedKeys.value = response.data;
    hasLlmKey.value = savedKeys.value.some(k => chatPresets.some(p => k.service_name === p.value));

    // Load LLM configuration — only when Sherpa advisor is available.
    // OSS-only installs have no /llm-config endpoint.
    if (canConfigureLlm.value) {
      try {
        const configResponse = await api.get("/llm-config");
        if (configResponse.data) {
          llmProvider.value = configResponse.data.provider === "custom_llm" ? "custom" : configResponse.data.provider;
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
    const serviceName = llmServiceName.value;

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
      llmError.value = "Authentication failed. Check the credentials for this connection.";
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

.model-row {
  display: flex;
  gap: 0.5rem;
}

.key-section {
  container-type: inline-size;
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

@container (min-width: 32rem) {
  .field:has(> label:first-child):not(:has(.slider-row)) {
    display: grid;
    grid-template-columns: 10rem minmax(0, 1fr);
    align-items: center;
    gap: .375rem .75rem;
  }
  .field > label:first-child { margin: 0; text-align: end; }
  .field > .hint { grid-column: 2; }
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
