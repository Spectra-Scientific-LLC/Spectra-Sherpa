<template>
  <section class="chat-panel" :class="{ compact, collapsed }" @click="inspectDiagnosticCitation">
    <div class="chat-panel__inner">
      <section
        v-if="sherpaStore.diagnosticScope && activeTab === 'sherpa'"
        aria-label="Diagnostic discussion scope"
        class="diagnostic-context"
      >
        <p>{{ diagnosticScopeLabel }}. Follow-ups stay with this saved evidence.</p>
        <button type="button" :disabled="sherpaBusy" @click="sherpaStore.setDiagnosticScope(null)">
          Leave diagnostic discussion
        </button>
      </section>
      <section
        v-if="diagnosticCitation"
        aria-label="Cited diagnostic evidence"
        role="status"
        class="diagnostic-context"
      >
        <strong>{{ diagnosticCitation.title }}</strong>
        <p>{{ diagnosticCitation.detail }}</p>
        <p>This value belongs to the cited saved run. Reopen that run's diagnostic workbench to inspect its plot.</p>
        <button type="button" @click="diagnosticCitation = null">Close evidence</button>
      </section>
      <p v-if="qualified && advisorStatusMessage" role="status">{{ advisorStatusMessage }}</p>
      <Button v-if="qualified && availability?.write && availability.chat_configured && availability.chat_privacy_configured === false"
        label="Allow metadata and workflow disclosure" :loading="enablingDisclosure" @click="enableQualificationDisclosure" />
      <!-- Panel Top Bar with Tab Toggle -->
      <div class="panel-topbar">
        <div v-if="showTabToggle" class="tab-toggle">
          <button
            v-if="showLlmTab"
            class="tab-btn"
            :class="{ active: activeTab === 'llm' }"
            @click="setActiveTab('llm')"
          >
            {{ chatTabLabel }}
          </button>
          <button
            v-if="sherpaEnabled"
            class="tab-btn"
            :class="{ active: activeTab === 'sherpa' }"
            @click="switchToSherpa"
          >
            Sherpa Advisor
          </button>
        </div>
        <div v-else class="tab-toggle tab-toggle--static">
          <span class="tab-label">{{ activeTabLabel }}</span>
        </div>
        <div class="panel-topbar-actions">
          <div v-if="qualified && activeTab === 'sherpa'" class="sherpa-conversation-picker">
            <select aria-label="Project conversations" :value="sherpaStore.currentConversationId ?? ''"
              @focus="sherpaStore.refreshConversations()"
              @change="sherpaStore.loadConversation(($event.target as HTMLSelectElement).value)">
              <option value="" disabled>Select a conversation</option>
              <option v-for="conversation in sherpaStore.conversations" :key="conversation.id" :value="conversation.id">{{ conversation.title }}</option>
            </select>
            <Button label="New conversation" class="p-button-text p-button-sm" @click="sherpaStore.startNewConversation()" />
          </div>
          <div v-if="!qualified && activeTab === 'sherpa'" class="sherpa-conversation-picker">
            <Button
              icon="pi pi-list"
              label="Topics"
              class="p-button-text p-button-sm sherpa-topics-btn"
              aria-label="Sherpa topics"
              @click="toggleSherpaConversationMenu"
              v-tooltip.bottom="'Sherpa topics'"
            />
            <Menu
              ref="sherpaConversationMenu"
              :model="sherpaConversationMenuItems"
              :popup="true"
              class="sherpa-menu"
            >
              <template #item="{ item }">
                <div
                  class="sherpa-menu-item"
                  :class="{
                    active: item.active,
                    'sherpa-menu-item--disabled': item.disabled,
                    'sherpa-menu-item--action': item.isAction,
                  }"
                >
                  <i v-if="item.icon" :class="item.icon"></i>
                  <div class="sherpa-menu-copy">
                    <span class="sherpa-menu-title">{{ item.label }}</span>
                    <span v-if="item.updatedAt" class="sherpa-menu-meta">{{ item.updatedAt }}</span>
                  </div>
                </div>
              </template>
            </Menu>
          </div>
          <div v-if="activeTab === 'llm'" class="sherpa-conversation-picker">
            <Button
              icon="pi pi-list"
              label="Conversations"
              class="p-button-text p-button-sm sherpa-topics-btn"
              :aria-label="`${chatTabLabel} conversations`"
              @click="toggleLlmConversationMenu"
              v-tooltip.bottom="`${chatTabLabel} conversations`"
            />
            <Menu
              ref="llmConversationMenu"
              :model="llmConversationMenuItems"
              :popup="true"
              class="sherpa-menu"
            >
              <template #item="{ item }">
                <div
                  class="sherpa-menu-item"
                  :class="{
                    active: item.active,
                    'sherpa-menu-item--disabled': item.disabled,
                    'sherpa-menu-item--action': item.isAction,
                  }"
                >
                  <i v-if="item.icon" :class="item.icon"></i>
                  <div class="sherpa-menu-copy">
                    <span class="sherpa-menu-title">{{ item.label }}</span>
                    <span v-if="item.updatedAt" class="sherpa-menu-meta">{{ item.updatedAt }}</span>
                  </div>
                </div>
              </template>
            </Menu>
            <Button
              icon="pi pi-plus"
              class="p-button-text p-button-sm llm-new-conv-btn"
              aria-label="Start new LLM conversation"
              @click="startNewLlmConversation"
              v-tooltip.bottom="'New conversation'"
            />
          </div>
          <!-- LLM settings (only on LLM tab, local mode only — server owns model selection).
               Further gated by sherpaAdvisor capability: provider switching writes
               to /llm-config which is server-only. Hidden on OSS-only installs. -->
          <Button
            v-if="activeTab === 'llm' && appMode === 'local' && isFeatureEnabled('sherpaAdvisor')"
            icon="pi pi-cog"
            class="p-button-text p-button-sm llm-settings-btn"
            aria-label="BYO Chat Settings"
            @click="toggleLlmMenu"
            v-tooltip.bottom="'BYO Chat Settings'"
          />
          <Menu ref="llmMenu" :model="llmMenuItems" :popup="true" class="llm-menu">
            <template #item="{ item }">
              <div class="llm-menu-item" :class="{ active: item.active }">
                <i class="pi pi-sparkles" style="color: var(--ss-action); font-size: 0.85rem"></i>
                <span class="llm-provider-name">{{ item.label }}</span>
                <span class="llm-model-name">{{ item.model }}</span>
              </div>
            </template>
          </Menu>
          <!-- Sherpa refresh (only on Sherpa tab) -->
          <Button
            v-if="!qualified && activeTab === 'sherpa'"
            icon="pi pi-refresh"
            class="p-button-text p-button-sm llm-settings-btn"
            :loading="sherpaStore.isSyncing"
            aria-label="Re-sync workflow"
            @click="sherpaStore.syncWorkflow()"
            v-tooltip.bottom="'Re-sync workflow'"
          />
          <Button
            v-if="activeTab === 'llm'"
            icon="pi pi-external-link"
            class="p-button-text p-button-sm open-tab-btn"
            aria-label="Open in new tab"
            @click="openInNewTab"
            v-tooltip.bottom="'Open in new tab'"
          />
          <!-- Narrow-mode only: at widths where chat takes over the
               workspace, the Topbar (and its chat toggle) is hidden,
               so the panel needs its own close affordance. -->
          <Button
            icon="pi pi-times"
            class="p-button-text p-button-sm chat-close-btn-narrow"
            aria-label="Close chat panel"
            data-chat-close
            @click="emit('toggle')"
            v-tooltip.bottom="'Close'"
          />
        </div>
      </div>

      <section class="card chat-view" :class="{ 'no-sidebar': activeTab !== 'llm' }">
        <!-- Conversation sidebar (LLM tab only) -->
        <div v-if="activeTab === 'llm'" class="chat-sidebar">
          <div class="conversation-list">
            <div
              v-for="conversation in store.conversations"
              :key="conversation.id"
              class="conversation-item"
              :class="{ active: conversation.id === store.currentConversationId }"
            >
              <button class="conversation-button" @click="loadConversation(conversation.id)">
                <strong>{{ conversation.title }}</strong>
                <span>{{ formatDateTime(conversation.updatedAt) }}</span>
              </button>
              <Button
                :icon="appMode === 'local' ? 'pi pi-trash' : 'pi pi-inbox'"
                :aria-label="conversationRemovalLabel"
                class="p-button-text p-button-sm p-button-danger delete-btn"
                @click="deleteConversation(conversation.id)"
                v-tooltip.left="conversationRemovalLabel"
              />
            </div>
          </div>
        </div>

        <div class="chat-main">
          <div class="chat-layout">
            <div ref="messageContainer" class="chat-messages">
              <!-- LLM messages -->
              <template v-if="activeTab === 'llm'">
                <!-- No LLM configured -->
                <div v-if="!llmChatAllowed" class="no-key-notice">
                  <i class="pi pi-info-circle"></i>
                  <span>Chat access is disabled in Settings &gt; Data &amp; Privacy.</span>
                  <button type="button" class="setup-link" @click="openChatPrivacySettings">Enable</button>
                </div>
                <div v-else-if="!llmChatEnabled && appMode === 'local'" class="no-key-notice">
                  <i class="pi pi-info-circle"></i>
                  <span
                    >Configure BYO Chat in Settings. Advanced setup uses
                    <code>CHAT_ENDPOINT_URL</code> and <code>CHAT_ENDPOINT_KEY</code>.</span
                  >
                </div>
                <div v-else-if="!llmChatEnabled" class="no-key-notice">
                  <i class="pi pi-info-circle"></i>
                  <span>{{
                    hasSherpaSubscription
                      ? "Chat is unavailable for this deployment."
                      : "Chat requires a Sherpa subscription."
                  }}</span>
                </div>
                <template v-else>
                  <div
                    v-for="message in store.messages"
                    :key="message.id"
                    class="chat-message"
                    :class="message.role"
                  >
                    <div v-if="message.role === 'system'" class="system-notification">
                      {{ message.content }}
                    </div>
                    <div
                      v-else-if="message.role === 'assistant'"
                      class="chat-bubble chat-bubble--md"
                      :class="{ 'byok-turn': message.workbenchFacts?.length || message.workbenchNotice }"
                    >
                      <section v-if="message.workbenchFacts?.length" class="byok-facts" :aria-label="message.workbenchFactsVersion === 1 ? 'Workbench evidence' : undefined">
                        <strong v-if="message.workbenchFactsVersion === 1">Workbench evidence</strong>
                        <p v-for="(line, index) in message.workbenchFacts" :key="index">{{ line }}</p>
                      </section>
                      <template v-if="message.content">
                        <strong v-if="message.modelAttribution">{{ message.modelAttribution }}</strong>
                        <ChatMarkdown :source="message.content" :supplier="llmSupplier" />
                        <FollowUpChips v-if="!message.workbenchFacts" :suggestions="splitFollowUps(message.content).suggestions" @select="sendLlmFollowUp" />
                      </template>
                      <div v-if="message.workbenchNotice" class="byok-notice" role="status">
                        <strong>Notice</strong>
                        <p>{{ message.workbenchNotice }}</p>
                      </div>
                    </div>
                    <div v-else class="chat-bubble">{{ message.content }}</div>
                  </div>
                  <div v-if="store.loading" class="chat-message assistant">
                    <div class="chat-bubble">Streaming...</div>
                  </div>
                </template>
              </template>

              <!-- Sherpa messages -->
              <template v-else>
                <div v-if="sherpaStore.resumeRecap" class="sherpa-recap-card">
                  <div class="sherpa-recap-card__icon">
                    <i class="pi pi-history"></i>
                  </div>
                  <div class="sherpa-recap-card__body">
                    <div class="sherpa-recap-card__eyebrow">Session recap</div>
                    <p>{{ sherpaStore.resumeRecap.recap }}</p>
                  </div>
                  <button
                    type="button"
                    class="sherpa-recap-card__dismiss"
                    aria-label="Dismiss session recap"
                    @click="sherpaStore.dismissResumeRecap()"
                  >
                    <i class="pi pi-times"></i>
                  </button>
                </div>
                <div
                  v-for="message in sherpaStore.messages"
                  :key="message.id"
                  class="chat-message"
                  :class="message.role"
                >
                  <div v-if="message.role === 'system'" class="system-notification">
                    {{ message.content }}
                  </div>
                  <div
                    v-else-if="message.role !== 'assistant' || message.content"
                    class="chat-bubble"
                    :class="{ 'chat-bubble--md': message.role === 'assistant' }"
                  >
                    <ChatMarkdown v-if="message.role === 'assistant'" :source="message.content" />
                    <template v-else>{{ message.content }}</template>
                    <MemoryAttribution
                      v-if="message.role === 'assistant'"
                      :scopes="message.memoryScopes"
                    />
                    <FollowUpChips
                      v-if="message.role === 'assistant'"
                      :suggestions="message.followUps?.length ? message.followUps : splitFollowUps(message.content).suggestions"
                      @select="sendSherpaFollowUp"
                    />
                  </div>
                </div>
                <div v-if="sherpaStore.isSyncing" class="chat-message assistant">
                  <div class="chat-bubble" role="status" aria-live="polite">{{ sherpaStore.analysisStatus || "Analysis in progress. Hit stop to interrupt" }}</div>
                </div>
                <div
                  v-for="tool in activeSherpaTools"
                  :key="`${tool.tool_name}-${tool.status}`"
                  class="chat-message assistant"
                >
                  <div class="chat-bubble">
                    {{
                      tool.status === "started"
                        ? `Running tool: ${tool.tool_name}...`
                        : `Completed tool: ${tool.tool_name}.`
                    }}
                  </div>
                </div>
                <div
                  v-if="sherpaStore.pendingProductProposal"
                  class="product-proposal-card"
                >
                  <div class="product-proposal-card__eyebrow">Workflow proposal · preview only</div>
                  <strong>{{ productProposalName }}</strong>
                  <p>{{ productProposalExplanation }}</p>
                  <div class="product-proposal-card__facts">
                    <span>{{ productProposalNodeCount }} nodes</span>
                    <span>{{ productProposalEdgeCount }} edges</span>
                    <span :title="productProposalDigest">Digest {{ productProposalDigest.slice(0, 12) }}…</span>
                  </div>
                  <div class="product-proposal-card__operations">
                    <span>Operations:</span>
                    <code>{{ productProposalOperations.join(" → ") }}</code>
                  </div>
                  <details class="product-proposal-card__details">
                    <summary>Review exact workflow and parameters</summary>
                    <pre>{{ productProposalDag }}</pre>
                  </details>
                  <p class="product-proposal-card__notice">
                    Applying creates a new sheet with provenance. It does not change or execute the current workflow.
                  </p>
                  <div class="product-proposal-card__actions">
                    <Button
                      label="Apply as new sheet"
                      size="small"
                      :loading="confirmingProductProposal"
                      @click="confirmProductProposal"
                    />
                    <Button
                      label="Dismiss"
                      size="small"
                      text
                      :disabled="confirmingProductProposal"
                      @click="sherpaStore.rejectProductProposal()"
                    />
                  </div>
                </div>
                <div v-if="sherpaStatusMessage" class="chat-message assistant">
                  <div class="chat-bubble" role="status" aria-live="polite">{{ sherpaStatusMessage }}</div>
                </div>
              </template>
            </div>

            <div v-if="activeTab === 'llm' && llmBusy" class="chat-message assistant" role="status" aria-live="polite">
              <div class="chat-bubble">{{ store.analysisStatus || "Analysis in progress. Hit stop to interrupt" }}</div>
            </div>
            <div class="chat-input-shell">
              <div
                v-if="
                  activeTab === 'sherpa' &&
                  sherpaStore.subscriptionRequired &&
                  sherpaStore.subscriptionUpgradeUrl
                "
                class="chat-upgrade-row"
              >
                <Button
                  label="Upgrade Plan"
                  size="small"
                  outlined
                  @click="sherpaStore.openSubscriptionUpgrade()"
                />
              </div>
              <div class="chat-input">
                <InputText
                  v-model="userMessage"
                  :placeholder="inputPlaceholder"
                  class="chat-input__field"
                  :disabled="inputDisabled"
                  @keyup.enter="sendMessage"
                />
                <ChatRequestButton
                  :busy="canStopAnalysis"
                  :disabled="!userMessage.trim() || inputDisabled"
                  @stop="stopAnalysis"
                  @send="sendMessage"
                />
              </div>
            </div>
          </div>
        </div>
      </section>
    </div>
  </section>
</template>

<script setup lang="ts">
import { navigationTab } from "@/router/legacyRoutes";
import { diagnosticCitation as resolveDiagnosticCitation } from "@/utils/diagnosticAdvisor";
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import Button from "primevue/button";
import InputText from "primevue/inputtext";
import Menu from "primevue/menu";
import { useToast } from "primevue/usetoast";

import ChatRequestButton from "@/components/ChatRequestButton.vue";
import ChatMarkdown from "@/components/ChatMarkdown.vue";
import { splitFollowUps } from "@/utils/followUps";
import FollowUpChips from "@/components/FollowUpChips.vue";
import MemoryAttribution from "@/components/MemoryAttribution.vue";
import { useAdvisorStore } from "@/stores/advisor";
import { useLlmStore } from "@/stores/llm";
import { useSherpaStore } from "@/stores/sherpa";
import { useExperimentStore } from "@/stores/experiment";
import { useWorkflowStore } from "@/stores/workflow";
import { useProjectStore } from "@/stores/project";
import { useDataStore } from "@/stores/data";
import { useRunsStore } from "@/stores/runs";
import { attentionSnapshot } from "@/lib/sherpaAttention";
import type { ByokView } from "@/types";
import { useAuthStore } from "@/stores/auth";
import { useAppConfig } from "@/composables/useAppConfig";
import { useProjectAvailability } from "@/composables/useProjectAvailability";
import { useDemoMode } from "@/composables/useDemoMode";
import {
  ADVISOR_PROMPT_REQUEST_EVENT,
  type AdvisorPromptRequestDetail,
} from "@/lib/advisorPromptActions";
import { formatDateTime } from "@/utils/format";
import { getErrorMessage } from "@/utils/errors";
import { bindAdvisorExecutionContext } from "@/utils/advisorExecutionContext";
import { summarizeNodePlots } from "@/utils/plotStateSummary";
import api from "@/api/client";

const props = withDefaults(
  defineProps<{
    compact?: boolean;
    collapsed?: boolean;
  }>(),
  {
    compact: false,
    collapsed: false,
  },
);

const emit = defineEmits<{
  (event: "toggle"): void;
  (event: "reveal-workspace"): void;
}>();

const router = useRouter();
const route = useRoute();

async function openChatPrivacySettings(): Promise<void> {
  if (route.path === "/settings" || !await router.push("/settings")) {
    emit("reveal-workspace");
  }
}

const store = useLlmStore();
const sherpaStore = useSherpaStore();
const advisorStore = useAdvisorStore();
const experimentStore = useExperimentStore();
const workflowStore = useWorkflowStore();
const projectStore = useProjectStore();
const authStore = useAuthStore();
const toast = useToast();
const { qualified, availability, error: availabilityError, loading: checkingAccess, refresh: refreshAvailability } = useProjectAvailability();
const enablingDisclosure = ref(false);
async function enableQualificationDisclosure() {
  enablingDisclosure.value = true;
  try {
    await api.put("/egress/defaults", { allow_llm_chat: true, allow_llm_context: true });
    await api.post("/egress/permissions/bulk", { permissions: [
      { data_type: "metadata", destination: "llm_context", allowed: true },
      { data_type: "workflows", destination: "llm_context", allowed: true },
    ] });
    await refreshAvailability();
  } catch {
    availabilityError.value = "Disclosure settings could not be updated. Try again in Settings.";
  } finally { enablingDisclosure.value = false; }
}
const { appMode, appConfig, isFeatureEnabled, reloadConfig } = useAppConfig();
const boundedContext = computed(() => appConfig.value?.advisorContextPolicy === "receipt");
const { isDemoMode } = useDemoMode();
const isCreatingSherpaTopic = ref(false);

const llmSupplier = computed(() => store.currentConfig?.provider ?? undefined);

const userMessage = ref("");
const messageContainer = ref<HTMLDivElement | null>(null);
const hadRealtime = ref(false);
const llmChatAllowed = ref(true);
const confirmingProductProposal = ref(false);

const productProposal = computed<Record<string, any> | null>(() =>
  sherpaStore.pendingProductProposal?.proposal ?? null,
);
const productProposalName = computed(() => String(productProposal.value?.suggested_name || "Alternative workflow"));
const productProposalExplanation = computed(() => String(productProposal.value?.human_explanation || ""));
const productProposalNodeCount = computed(() =>
  Array.isArray(productProposal.value?.dag_spec?.nodes) ? productProposal.value.dag_spec.nodes.length : 0,
);
const productProposalEdgeCount = computed(() =>
  Array.isArray(productProposal.value?.dag_spec?.edges) ? productProposal.value.dag_spec.edges.length : 0,
);
const productProposalDigest = computed(() => String(productProposal.value?.proposal_digest || ""));
const productProposalOperations = computed(() => {
  const nodes = productProposal.value?.dag_spec?.nodes;
  return Array.isArray(nodes) ? nodes.map((node: any) => String(node?.type || "unknown")) : [];
});
const productProposalDag = computed(() => JSON.stringify(productProposal.value?.dag_spec ?? {}, null, 2));

const scrollToBottom = async () => {
  await nextTick();
  if (messageContainer.value) {
    messageContainer.value.scrollTop = messageContainer.value.scrollHeight;
  }
};

// ── Tab toggle ───────────────────────────────────────────────

type ChatTab = "llm" | "sherpa";

const sherpaEnabled = computed(() => qualified.value || isFeatureEnabled("sherpaAdvisor"));
const llmChatEnabled = computed(() => isFeatureEnabled("chatAssistant"));
const showLlmTab = computed(() => !qualified.value && !(isDemoMode.value && sherpaEnabled.value));
const showTabToggle = computed(() => showLlmTab.value && sherpaEnabled.value);
const chatTabLabel = computed(() => (appMode.value === "local" ? "BYO Chat" : "Chat"));
const activeTabLabel = computed(() =>
  activeTab.value === "sherpa" ? "Sherpa Advisor" : chatTabLabel.value,
);
const hasSherpaSubscription = computed(
  () => qualified.value ? !!availability.value?.chat : boundedContext.value ? isFeatureEnabled("sherpaAdvisor") : (appConfig.value?.subscription?.plan || "none") !== "none",
);
const advisorStatusMessage = computed(() => {
  if (availabilityError.value) return availabilityError.value;
  if (checkingAccess.value) return "Checking Advisor access…";
  const access = availability.value;
  if (!access) return "Select a project to use Advisor.";
  if (access.chat) return "";
  if (!access.write) return "Advisor requires project write access.";
  if (!access.chat_configured) return "Advisor provider unavailable.";
  if (access.chat_privacy_configured === false) return "Advisor context sharing is off in Data & Privacy.";
  return "Advisor is unavailable for this project.";
});
const hasExecutionResults = computed(
  () => Object.keys(workflowStore.lastExecutionResults || {}).length > 0,
);

const requestedTab = computed<ChatTab | null>(() => {
  const rawTab = navigationTab(route.query);
  if (rawTab === "sherpa" || rawTab === "llm") {
    return rawTab;
  }
  return null;
});

const resolveInitialTab = (): ChatTab => {
  if (requestedTab.value === "sherpa" && sherpaEnabled.value) {
    return "sherpa";
  }
  if (requestedTab.value === "llm" && showLlmTab.value) {
    return "llm";
  }
  if (!showLlmTab.value && sherpaEnabled.value) {
    return "sherpa";
  }
  return "llm";
};

const activeTab = ref<ChatTab>(resolveInitialTab());

const setActiveTab = (tab: ChatTab) => {
  if (tab === "sherpa" && !sherpaEnabled.value) {
    return;
  }
  if (tab === "llm" && !showLlmTab.value) {
    return;
  }
  activeTab.value = tab;
};

const switchToSherpa = () => {
  setActiveTab("sherpa");
};

watch(() => sherpaStore.currentConversationId, () => { diagnosticCitation.value = null; });
const diagnosticScopeLabel = computed(() => {
  const scope = sherpaStore.diagnosticScope;
  if (!scope) return "";
  if ("kind" in scope.reference && scope.reference.kind === "saved_application")
    return `Diagnostic discussion · Saved application model ${scope.reference.artifact_uid} · Run ${scope.reference.run_id} · Applied dataset position ${scope.reference.sample_index + 1}`;
  if ("kind" in scope.reference && scope.reference.kind === "saved_run_application")
    return `Diagnostic discussion · Saved prediction run ${scope.reference.run_id} · Node ${scope.reference.node_id} · File dataset position ${scope.reference.sample_index + 1}`;
  if ("kind" in scope.reference && scope.reference.kind === "saved_model_qualification")
    return `Diagnostic discussion · Saved model ${scope.reference.artifact_uid} · External qualification dossier ${scope.reference.dossier_digest.slice(0, 12)}`;
  const count = scope.reference.selected_ids.length;
  const selection = scope.reference.select_all
    ? "All retained observations"
    : `${count} selected observation${count === 1 ? "" : "s"}`;
  if ("kind" in scope.reference)
    return `Diagnostic discussion · Saved PLS-DA model ${scope.reference.artifact_uid} · Run ${scope.reference.run_id} · ${selection} · calibration only`;
  const response = scope.model_kind === "pls"
    ? ` · ${scope.response_label || `Response ${scope.reference.response_index + 1}`}`
    : "";
  return `Diagnostic discussion · Run ${scope.reference.run_id} · Review ${scope.reference.review_revision} · ${selection}${response}`;
});
const diagnosticCitation = ref<{ title: string; detail: string } | null>(null);
function inspectDiagnosticCitation(event: MouseEvent) {
  const link = (event.target as Element | null)?.closest("a");
  const href = link?.getAttribute("href") || "";
  if (!href.startsWith("#diagnostic-")) return;
  event.preventDefault();
  diagnosticCitation.value = resolveDiagnosticCitation(href, sherpaStore.messages.map(message => message.diagnostic_scope));
}

const handleAdvisorPromptRequest = async (event: Event) => {
  const detail = (event as CustomEvent<AdvisorPromptRequestDetail>).detail;
  const prompt = typeof detail?.prompt === "string" ? detail.prompt.trim() : "";
  if (!prompt || !sherpaEnabled.value) {
    return;
  }

  if (sherpaBusy.value) return;
  sherpaStore.setDiagnosticScope(detail.diagnosticScope ?? null);
  diagnosticCitation.value = null;
  switchToSherpa();
  if (props.collapsed) {
    emit("toggle");
  }
  if (detail.autoSend !== false) {
    // Freeze the selected evidence in the store before yielding to navigation
    // or another contextual action. Opening the panel needs no network wait.
    userMessage.value = "";
    await sherpaStore.sendMessage(prompt);
  } else {
    await nextTick();
    userMessage.value = prompt;
  }
};

const inputPlaceholder = computed(() => {
  if (activeTab.value === "sherpa" && sherpaStore.diagnosticScope) return "Ask a follow-up about this saved diagnostic evidence...";
  if (qualified.value) return "Ask about this project and workflow setup...";
  if (activeTab.value === "sherpa") {
    if (workflowStore.workflowId && !hasExecutionResults.value) {
      return "Run the workflow first, then ask Sherpa about the results...";
    }
    return workflowStore.workflowId
      ? "Ask Sherpa about your workflow results, diagnostics, or next steps..."
      : "Ask Sherpa about chemistry, datasets, or your next workflow step...";
  }
  return "Ask about spectra, exports, or processing... (Type '/' to clear chat)";
});

const llmBusy = computed(() => store.loading || store.streaming);
const sherpaBusy = computed(() => sherpaStore.isChatting);
const activeTabBusy = computed(() => (activeTab.value === "llm" ? llmBusy.value : sherpaBusy.value));

const inputDisabled = computed(() => {
  if (activeTab.value === "llm") {
    return !llmChatEnabled.value || !llmChatAllowed.value || llmBusy.value;
  }
  return sherpaBusy.value || (qualified.value && !availability.value?.chat);
});

const canStopAnalysis = computed(() => activeTab.value === "sherpa"
  ? sherpaStore.isChatting || sherpaStore.isSyncing
  : llmBusy.value);
const stopAnalysis = () => activeTab.value === "sherpa" ? sherpaStore.stopAnalysis() : store.stopAnalysis();
const sherpaStatusMessage = computed(() => sherpaStore.isChatting
  ? sherpaStore.analysisStatus || "Analysis in progress. Hit stop to interrupt"
  : null);

const activeSherpaTools = computed(() =>
  sherpaStore.activeTools.filter((tool) => tool.status === "started"),
);

// ── LLM Provider Menu ────────────────────────────────────────

const llmMenu = ref();
const sherpaConversationMenu = ref();
const llmConversationMenu = ref();
const selectedProvider = ref<string>("deepseek");

const llmProviders = [
  { label: "DeepSeek", value: "deepseek", model: "deepseek-chat" },
  { label: "OpenAI", value: "openai", model: "gpt-5-mini" },
  { label: "Google", value: "gemini", model: "gemini-2.5-flash" },
];

const llmMenuItems = computed(() => {
  return llmProviders.map((provider) => ({
    label: provider.label,
    model: provider.model,
    active: store.currentConfig?.provider === provider.value,
    command: () => switchProvider(provider.value),
  }));
});

const toggleLlmMenu = (event: Event) => {
  llmMenu.value.toggle(event);
};

const sherpaConversationMenuItems = computed(() => {
  const items: Array<Record<string, unknown>> = [
    {
      label: "New conversation",
      icon: "pi pi-plus",
      isAction: true,
      command: () => startNewSherpaConversation(),
    },
  ];

  if (appMode.value !== "local") {
    const activeTopicId = advisorStore.activeTopicId;
    if (advisorStore.topics.length > 0) {
      items.push({ separator: true });
      items.push(
        ...advisorStore.topics.map((topic, index) => ({
          label:
            topic.title
            || sherpaStore.conversations.find((item) => item.id === topic.conversation_id)?.title
            || `Topic ${index + 1}`,
          updatedAt: formatDateTime(topic.last_used_at),
          icon: topic.id === activeTopicId ? "pi pi-check" : "pi pi-comment",
          active: topic.id === activeTopicId,
          command: () => {
            void onSherpaTopicSelect(topic.id, topic.conversation_id);
          },
        })),
      );
    } else {
      items.push({ separator: true });
      items.push({
        label: "No saved topics yet",
        icon: "pi pi-info-circle",
        disabled: true,
      });
    }
    return items;
  }

  if (sherpaStore.conversations.length > 0) {
    items.push({ separator: true });
    items.push(
      ...sherpaStore.conversations.map((conversation) => ({
        label: conversation.title,
        updatedAt: formatDateTime(conversation.updatedAt),
        icon:
          conversation.id === sherpaStore.currentConversationId ? "pi pi-check" : "pi pi-comment",
        active: conversation.id === sherpaStore.currentConversationId,
        command: () => {
          void onSherpaConversationSelect(conversation.id);
        },
      })),
    );
  } else {
    items.push({ separator: true });
    items.push({
      label: "No saved topics yet",
      icon: "pi pi-info-circle",
      disabled: true,
    });
  }

  return items;
});

const toggleSherpaConversationMenu = (event: Event) => {
  sherpaConversationMenu.value?.toggle(event);
};

const llmConversationMenuItems = computed(() => {
  const items: Array<Record<string, unknown>> = [
    {
      label: "New conversation",
      icon: "pi pi-plus",
      isAction: true,
      command: () => startNewLlmConversation(),
    },
  ];

  if (store.conversations.length > 0) {
    items.push({ separator: true });
    items.push(
      ...store.conversations.map((conversation) => ({
        label: conversation.title,
        updatedAt: formatDateTime(conversation.updatedAt),
        icon: conversation.id === store.currentConversationId ? "pi pi-check" : "pi pi-comment",
        active: conversation.id === store.currentConversationId,
        command: () => {
          void loadConversation(conversation.id);
        },
      })),
    );
  } else {
    items.push({ separator: true });
    items.push({
      label: "No saved conversations yet",
      icon: "pi pi-info-circle",
      disabled: true,
    });
  }

  return items;
});

const toggleLlmConversationMenu = (event: Event) => {
  llmConversationMenu.value?.toggle(event);
};

const switchProvider = async (provider: string) => {
  selectedProvider.value = provider;
  await onProviderChange();
};

// Sync with current config
watch(
  () => [showLlmTab.value, sherpaEnabled.value, requestedTab.value] as const,
  ([llmVisible, sherpaVisible, tabFromRoute]) => {
    if (tabFromRoute === "sherpa" && sherpaVisible) {
      setActiveTab("sherpa");
      return;
    }
    if (tabFromRoute === "llm" && llmVisible) {
      setActiveTab("llm");
      return;
    }
    if (!llmVisible && sherpaVisible) {
      setActiveTab("sherpa");
      return;
    }
    if (activeTab.value === "sherpa" && !sherpaVisible && llmVisible) {
      setActiveTab("llm");
    }
  },
  { immediate: true },
);

watch(
  () => store.currentConfig,
  (config) => {
    if (config) {
      selectedProvider.value = config.provider;
    }
  },
  { immediate: true },
);

const handleConfigChange = async () => {
  await reloadConfig();
  if (appMode.value !== "local") return;
  await Promise.all([store.checkConfigChange(), loadEgressDefaults()]);
};

const loadEgressDefaults = async () => {
  try {
    const { data } = await api.get("/egress/defaults");
    llmChatAllowed.value = data?.allow_llm_chat ?? appMode.value === "local";
  } catch {
    llmChatAllowed.value = false;
  }
};

// ── Lifecycle ────────────────────────────────────────────────

onMounted(async () => {
  // Skip WS connect and data fetches when not authenticated in enterprise mode.
  // Use authStore.user (not isAuthenticated) to avoid acting on a stale token
  // before /auth/me validates it.
  if (authStore.user || appMode.value === "local") {
    store.connect();
    void experimentStore.fetchExperiments().catch((error: unknown) => {
      console.warn("Chat experiment list could not be loaded", error);
    });
    sherpaStore.init();
    await loadEgressDefaults();
    if (appMode.value === "local") {
      // Local mode derives chat readiness from /config rather than server-owned /llm/debug/config.
      await store.checkConfigChange();
    }
  }

  // Listen for config change notifications
  window.addEventListener("llm-config-changed", handleConfigChange);
  window.addEventListener("egress-defaults-changed", loadEgressDefaults);
  window.addEventListener(ADVISOR_PROMPT_REQUEST_EVENT, handleAdvisorPromptRequest);
});

onUnmounted(() => {
  window.removeEventListener("llm-config-changed", handleConfigChange);
  window.removeEventListener("egress-defaults-changed", loadEgressDefaults);
  window.removeEventListener(ADVISOR_PROMPT_REQUEST_EVENT, handleAdvisorPromptRequest);
  store.stopConfigPolling();
  store.disconnect();
  sherpaStore.dispose();
});

// ── Auto-scroll ──────────────────────────────────────────────

watch(
  () => store.messages.length,
  async () => {
    if (activeTab.value === "llm") {
      await scrollToBottom();
    }
  },
);

watch(
  () => store.messages.map((message) => message.content).join("\n"),
  async () => {
    if (activeTab.value === "llm" && (store.streaming || store.loading)) {
      await scrollToBottom();
    }
  },
);

watch(
  () => sherpaStore.messages.length,
  async () => {
    if (activeTab.value === "sherpa") {
      await scrollToBottom();
    }
  },
);

// ── Auto-scroll for active tab messages ───────────────────────

watch(
  () => [
    activeTab.value,
    store.loading,
    store.streaming,
    sherpaStore.isSyncing,
    sherpaStore.isChatting,
  ],
  async () => {
    await scrollToBottom();
  },
);

watch(
  () => [appConfig.value, authStore.user?.id, projectStore.currentProjectId] as const,
  async ([config, userId, projectId]) => {
    // Wait for deployment authority before choosing a conversation API. Pro
    // has no legacy LLM tab and must never refresh that hidden conversation index.
    if (!config || (!userId && appMode.value !== "local")) return;
    await sherpaStore.refreshConversations(projectId);
    await sherpaStore.maybeLoadResumeRecap(projectId);
    if (showLlmTab.value && appMode.value !== "local") {
      await store.refreshConversations(projectId);
    }
  },
  { immediate: true },
);

// ── Connection status toasts ─────────────────────────────────

watch(
  () => store.connectionStatus,
  (status, prev) => {
    if (prev === "connected" && status === "disconnected" && hadRealtime.value) {
      toast.add({
        severity: "warn",
        summary: "Realtime disconnected",
        detail: store.lastError || "Trying to reconnect...",
        life: 4000,
      });
    }
    if (status === "connected") {
      if (hadRealtime.value && prev === "disconnected") {
        toast.add({
          severity: "success",
          summary: "Realtime restored",
          detail: "Chat streaming is back online.",
          life: 2500,
        });
      }
      hadRealtime.value = true;
    }
  },
);

// ── Build typed workflow context for server-side LLM ──────────

function buildWorkflowChatContext(): Record<string, unknown> | null {
  const {
    nodes,
    edges,
    workflowName,
    workflowDescription,
    currentTemplateId,
    lastExecutionResults,
    lastExecutionDiagnostics,
    getNodeMetadata,
    workflowId,
  } = workflowStore;

  if (nodes.length === 0) return null;

  const deriveShapeAndType = (
    result: Record<string, unknown> | null | undefined,
  ): { resultShape: number[] | null; outputType: string | null } => {
    let resultShape: number[] | null = null;
    let outputType: string | null = null;

    if (!result || typeof result !== "object") {
      return { resultShape, outputType };
    }

    const primary =
      result.default && typeof result.default === "object"
        ? (result.default as Record<string, unknown>)
        : result;

    if (typeof primary.type === "string" && primary.type.trim()) {
      outputType = primary.type;
    }

    if (Array.isArray(primary.shape) && primary.shape.every((value) => typeof value === "number")) {
      resultShape = primary.shape as number[];
    } else if (typeof primary.n_samples === "number" && typeof primary.n_features === "number") {
      resultShape = [primary.n_samples, primary.n_features];
    }

    return { resultShape, outputType };
  };

  // Build V2 node list with library metadata
  const contextNodes = nodes.map((n) => {
    const meta = getNodeMetadata(n.type);
    const execState = n.executionState;
    const rawResult =
      lastExecutionResults && typeof lastExecutionResults === "object"
        ? (lastExecutionResults[n.id] as Record<string, unknown> | undefined)
        : undefined;
    const inferredResult = deriveShapeAndType(rawResult);
    const hasPersistedResult = rawResult !== undefined;

    // Filter param_descriptions to params actually set on this node
    const setParamNames = new Set(Object.keys(n.params || {}));
    const paramDescriptions =
      meta?.parameters
        ?.filter((p) => setParamNames.has(p.name))
        .map((p) => ({ name: p.name, label: p.label, description: p.description || null })) ?? null;

    // Result summary for this node (strip raw arrays, keep scalars + shapes)
    const resultShape = execState?.output_shape ?? inferredResult.resultShape;
    const resultStatistics: Record<string, number> | null = null;
    const executionStatus =
      execState?.status && execState.status !== "pending"
        ? execState.status
        : hasPersistedResult
          ? "completed"
          : (execState?.status ?? null);

    return {
      node_id: n.id,
      node_type: n.type,
      label: meta?.label ?? n.type,
      parameters: n.params || {},
      result_shape: resultShape,
      result_statistics: resultStatistics,
      // Saved typed projections at default selection (not the current open plot) —
      // grounds "explain the plot" answers in the real plot state instead of
      // textbook defaults. Null when the node has no executed result.
      plot_states: hasPersistedResult ? summarizeNodePlots(rawResult, workflowStore.lastExecutionPresentations?.[String(n.id)], workflowStore.lastExecutionResultDescriptors?.[String(n.id)]) : null,
      // V2 fields
      description: meta?.description ?? null,
      param_descriptions: paramDescriptions,
      output_type: execState?.output_type ?? inferredResult.outputType ?? meta?.output_type ?? null,
      execution_status: executionStatus,
    };
  });

  const contextEdges = edges.map((e) => ({
    from_node_id: e.from,
    to_node_id: e.to,
    from_output: e.fromPort || "default",
    to_input: e.toPort || "default",
  }));

  // Derive n_samples/n_features from DATA-type node results
  let nSamples: number | null = null;
  let nFeatures: number | null = null;
  if (lastExecutionResults) {
    for (const node of nodes) {
      if (node.type.startsWith("data.")) {
        const res = lastExecutionResults[node.id] as Record<string, unknown> | undefined;
        if (res?.n_samples != null) nSamples = res.n_samples as number;
        if (res?.n_features != null) nFeatures = res.n_features as number;
        if (nSamples != null) break;
      }
    }
  }

  // Build results_summary: per-node, keeping scalars and shapes but not raw arrays
  let resultsSummary: Record<string, Record<string, unknown>> | null = null;
  if (lastExecutionResults) {
    resultsSummary = {};
    for (const [nodeId, rawResult] of Object.entries(lastExecutionResults)) {
      if (!rawResult || typeof rawResult !== "object") continue;
      const result = rawResult as Record<string, unknown>;
      const metadata = result.metadata;
      const summary: Record<string, unknown> = {
        type: result.type ?? null,
        shape: result.shape ?? null,
        n_samples: result.n_samples ?? null,
        n_features: result.n_features ?? null,
        metadata:
          metadata && typeof metadata === "object"
            ? Object.fromEntries(
                Object.entries(metadata as Record<string, unknown>).filter(
                  ([, value]) =>
                    value == null ||
                    typeof value === "string" ||
                    typeof value === "number" ||
                    typeof value === "boolean",
                ),
              )
            : null,
      };
      resultsSummary[nodeId] = summary;
    }
  }

  return bindAdvisorExecutionContext({
    workflow_id: workflowId ?? null,
    workflow_name: workflowName,
    workflow_description: workflowDescription || null,
    template_id: currentTemplateId ?? null,
    nodes: contextNodes,
    edges: contextEdges,
    n_samples: nSamples,
    n_features: nFeatures,
    diagnostics: Object.keys(lastExecutionDiagnostics).length > 0 ? lastExecutionDiagnostics : null,
    results_summary: resultsSummary,
  }, workflowStore);
}

// ── Send message (dispatches to active tab's store) ──────────

const sendMessage = async () => {
  if (!userMessage.value.trim()) {
    return;
  }
  if (activeTabBusy.value) {
    return;
  }

  // Sherpa tab: send via sherpa store
  if (activeTab.value === "sherpa") {
    // Handle "/" clear in Sherpa tab too
    if (userMessage.value.trim() === "/") {
      sherpaStore.startNewConversation();
      toast.add({
        severity: "success",
        summary: "New Sherpa Conversation",
        detail: "Started a new Sherpa conversation",
        life: 2000,
      });
      userMessage.value = "";
      return;
    }
    const messageBody = userMessage.value;
    userMessage.value = "";
    await sherpaStore.sendMessage(messageBody);
    return;
  }

  // LLM tab: existing logic
  if (userMessage.value.trim() === "/") {
    store.startNewConversation();
    toast.add({
      severity: "success",
      summary: "Chat Cleared",
      detail: "Started a new conversation",
      life: 2000,
    });
    userMessage.value = "";
    return;
  }

  if (appMode.value === "local") {
    await store.sendMessage(userMessage.value, undefined, captureByokView());
    userMessage.value = "";
    return;
  }

  const metadata: Record<string, unknown> = {};
  // Product mode is disclosure-led. Broad experiment and local-project
  // objects are valid only for the ordinary in-process chat path.
  if (!boundedContext.value && experimentStore.experiments.length > 0) {
    metadata.experiments = experimentStore.experiments;
  }
  if (!boundedContext.value && projectStore.currentProjectId != null) {
    metadata.project_id = projectStore.currentProjectId;
  }
  let wfCtx: Record<string, unknown> | null;
  try {
    wfCtx = boundedContext.value
      ? await sherpaStore.prepareProductWorkflowContext(workflowStore.workflowId)
      : buildWorkflowChatContext();
  } catch (error: unknown) {
    toast.add({
      severity: "warn",
      summary: "Workflow context not shared",
      detail: getErrorMessage(error, "Product workflow disclosure was refused."),
      life: 4500,
    });
    return;
  }
  if (wfCtx) {
    metadata.workflow_context = wfCtx;
  }

  await store.sendMessage(
    userMessage.value,
    Object.keys(metadata).length > 0 ? metadata : undefined,
  );
  userMessage.value = "";
};

function captureByokView(): ByokView | undefined {
  const project_id = projectStore.currentProjectId;
  if (project_id == null) return;
  if (route.path === "/data" && navigationTab(route.query) === "my-dataset") {
    const data = useDataStore();
    const experiment = data.experiments.find((item) => item.id === data.activeExperimentId);
    const dataset_id = experiment?.project_id === project_id && !data.fileInfoLoading && !data.fileInfoError
      ? data.fileInfo?.dataset_id : undefined;
    return { screen: "dataset", project_id, dataset_id };
  }
  if (route.path === "/workflow") {
    const workflow_id = workflowStore.workflowId ?? undefined;
    return { screen: "workflow", project_id, workflow_id };
  }
  if (route.path === "/runs" && navigationTab(route.query) === "compare") {
    const runs = useRunsStore();
    const displayed = runs.comparison?.runs.map(run => run.id) ?? [];
    const [left, right] = displayed;
    const run_ids: [number, number] | undefined =
      displayed.length === 2 && runs.selectedRunIds.size === 2
        && runs.selectedRunIds.has(left) && runs.selectedRunIds.has(right) ? [left, right] : undefined;
    return { screen: "compare", project_id, run_ids };
  }
  if (route.params.runId && route.path.startsWith("/runs/")) {
    const focus = attentionSnapshot();
    const run_id = focus.run_id === Number(route.params.runId) ? focus.run_id : undefined;
    return { screen: "results", project_id, run_id };
  }
}

const sendLlmFollowUp = async (suggestion: string) => {
  if (llmBusy.value) return;
  userMessage.value = suggestion;
  await sendMessage();
};

const sendSherpaFollowUp = async (suggestion: string) => {
  const message = suggestion.trim();
  if (!message || sherpaBusy.value) {
    return;
  }
  switchToSherpa();
  await sherpaStore.sendMessage(message);
};

const confirmProductProposal = async () => {
  if (!sherpaStore.pendingProductProposal || confirmingProductProposal.value) return;
  confirmingProductProposal.value = true;
  try {
    await sherpaStore.confirmProductProposal();
    toast.add({
      severity: "success",
      summary: "Workflow proposal applied",
      detail: "A new, unexecuted workflow sheet was created from Product Advisor.",
      life: 3500,
    });
  } catch (error: unknown) {
    toast.add({
      severity: "error",
      summary: "Proposal not applied",
      detail: getErrorMessage(error, "The proposal could not be confirmed."),
      life: 5000,
    });
  } finally {
    confirmingProductProposal.value = false;
  }
};

// ── Conversation management (LLM tab) ───────────────────────

const loadConversation = async (conversationId: string) => {
  try {
    await store.loadConversation(conversationId);
    toast.add({
      severity: "success",
      summary: "Conversation Loaded",
      detail: "Previous conversation restored",
      life: 2000,
    });
  } catch (error: unknown) {
    console.error("Failed to load conversation:", error);
    toast.add({
      severity: "error",
      summary: "Load Failed",
      detail: getErrorMessage(error, "Unknown error"),
      life: 3000,
    });
  }
};

// This sidebar calls the LLM store: local records are removed; its hosted
// /llm/conversation route archives. Hybrid Advisor uses a separate transport.
const conversationRemovalLabel = computed(() => appMode.value === "local" ? "Delete conversation" : "Archive conversation");
const deleteConversation = async (conversationId: string) => {
  const archives = appMode.value !== "local";
  try {
    await store.deleteConversation(conversationId);
    toast.add({
      severity: "success",
      summary: archives ? "Conversation Archived" : "Conversation Deleted",
      detail: archives ? "Conversation archived; messages are retained." : "Conversation removed",
      life: 2000,
    });
  } catch (error: unknown) {
    console.error("Failed to delete conversation:", error);
    toast.add({
      severity: "error",
      summary: "Delete Failed",
      detail: getErrorMessage(error, "Unknown error"),
      life: 3000,
    });
  }
};

const onSherpaConversationSelect = async (conversationId: string | null) => {
  if (!conversationId) {
    return;
  }
  try {
    await sherpaStore.loadConversation(conversationId);
    toast.add({
      severity: "success",
      summary: "Sherpa Conversation Loaded",
      detail: "Previous Sherpa conversation restored",
      life: 2000,
    });
  } catch (error: unknown) {
    console.error("Failed to load Sherpa conversation:", error);
    toast.add({
      severity: "error",
      summary: "Sherpa Load Failed",
      detail: getErrorMessage(error, "Unknown error"),
      life: 3000,
    });
  }
};

const onSherpaTopicSelect = async (topicId: number, conversationId: string | null) => {
  try {
    await advisorStore.setActiveTopic(topicId);
    if (conversationId) {
      await sherpaStore.loadConversation(conversationId);
    } else {
      sherpaStore.startNewConversation();
    }
    toast.add({
      severity: "success",
      summary: "Sherpa Topic Loaded",
      detail: "Sherpa topic restored",
      life: 2000,
    });
  } catch (error: unknown) {
    console.error("Failed to load Sherpa topic:", error);
    toast.add({
      severity: "error",
      summary: "Sherpa Load Failed",
      detail: getErrorMessage(error, "Unknown error"),
      life: 3000,
    });
  }
};

const startNewLlmConversation = () => {
  store.startNewConversation();
  userMessage.value = "";
  toast.add({
    severity: "success",
    summary: "New Conversation",
    detail: "Started a new conversation",
    life: 2000,
  });
};

const startNewSherpaConversation = async () => {
  if (isCreatingSherpaTopic.value) return;
  if (appMode.value !== "local" && advisorStore.activeNodeId === null) {
    toast.add({
      severity: "warn",
      summary: "Select a worksheet first",
      detail: "Sherpa topics are saved to the active project area or workflow sheet.",
      life: 3000,
    });
    return;
  }

  if (appMode.value !== "local" && advisorStore.activeNodeId !== null) {
    isCreatingSherpaTopic.value = true;
    try {
      const topic = await advisorStore.createTopic({
        title: `Topic ${advisorStore.topics.length + 1}`,
      });
      if (topic) {
        await advisorStore.setActiveTopic(topic.id);
      }
    } catch (error) {
      console.warn("[chat] Could not create server Sherpa topic; starting local UI thread", error);
    } finally {
      isCreatingSherpaTopic.value = false;
    }
  }
  sherpaStore.startNewConversation();
  userMessage.value = "";
  toast.add({
    severity: "success",
    summary: "New Sherpa Conversation",
    detail: "Started a new Sherpa conversation",
    life: 2000,
  });
};

const openInNewTab = () => {
  // /llm-chat is BYO Chat only. Sherpa Advisor lives inline in the side
  // panel and has no standalone fullscreen route, so we always open the
  // LLM tab when external; the Sherpa tab is suppressed in that view.
  const target = router.resolve({
    path: "/llm-chat",
    query: { tab: "llm" },
  });
  if (typeof window !== "undefined") {
    const opened = window.open(target.href, "_blank", "noopener,noreferrer");
    if (opened) {
      return;
    }
  }
  router.push({
    path: "/llm-chat",
    query: { tab: activeTab.value },
  });
};

const onProviderChange = async () => {
  if (!store.currentConfig) return;
  // Capability gate: /llm-config is server-only. On OSS-only
  // installs, silently no-op — the settings UI should be hidden already
  // but this guards direct invocation paths.
  if (!isFeatureEnabled("sherpaAdvisor")) return;

  const newProvider = selectedProvider.value;
  const providerNames: Record<string, string> = {
    deepseek: "DeepSeek",
    openai: "OpenAI",
    gemini: "Google",
  };

  try {
    const providerDefaults: Record<string, { model: string; base_url: string }> = {
      deepseek: {
        model: "deepseek-chat",
        base_url: "https://api.deepseek.com",
      },
      openai: {
        model: "gpt-5-mini",
        base_url: "https://api.openai.com/v1",
      },
      gemini: {
        model: "gemini-2.5-flash",
        base_url: "https://generativelanguage.googleapis.com/v1beta/openai/",
      },
    };

    const defaults = providerDefaults[newProvider];
    if (!defaults) return;

    await api.post("/llm-config", {
      provider: newProvider,
      base_url: defaults.base_url,
      model: defaults.model,
      verbose: store.currentConfig.verbose,
    });

    await store.checkConfigChange();
    await store.reconnect();

    toast.add({
      severity: "success",
      summary: "LLM Provider Changed",
      detail: `Now using ${providerNames[newProvider]} (${defaults.model})`,
      life: 3000,
    });
  } catch (error: unknown) {
    console.error("Failed to change provider:", error);
    toast.add({
      severity: "error",
      summary: "Provider Change Failed",
      detail: getErrorMessage(error, "Unknown error"),
      life: 3000,
    });
    if (store.currentConfig) {
      selectedProvider.value = store.currentConfig.provider;
    }
  }
};

const compact = computed(() => props.compact);
const collapsed = computed(() => props.collapsed);
</script>

<style scoped>
.diagnostic-context {
  border: 1px solid var(--surface-border, var(--ss-border));
  border-radius: 0.5rem;
  padding: 0.75rem;
  margin-bottom: 0.5rem;
  background: var(--surface-ground, var(--ss-surface-subtle));
  font-size: 0.875rem;
}
.diagnostic-context p { margin: 0 0 0.5rem; }
.diagnostic-context button {
  border: 1px solid var(--surface-border, var(--ss-border));
  border-radius: 0.35rem;
  padding: 0.3rem 0.6rem;
  background: var(--surface-card, var(--ss-surface));
  color: inherit;
  cursor: pointer;
}

.chat-panel {
  height: 100%;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  background: var(--ss-surface);
}

.chat-panel__inner {
  height: 100%;
  padding: 0;
  overflow: hidden;
  display: flex;
  flex-direction: column;
}

.chat-panel.collapsed {
  pointer-events: none;
  opacity: 0;
}

/* Panel Top Bar */
.panel-topbar {
  display: flex;
  align-items: center;
  flex-wrap: nowrap;
  overflow-x: auto;
  gap: 12px;
  padding: 8px 12px;
  background: var(--ss-surface-subtle);
  border-bottom: 1px solid var(--ss-border);
  flex-shrink: 0;
}

.panel-topbar h1,
.panel-topbar h2 {
  margin: 0;
  font-size: 0.95rem;
  font-weight: 600;
  color: var(--ss-text-strong);
}

.panel-topbar .divider {
  color: var(--ss-panel-secondary);
  font-weight: 300;
}

.panel-topbar-actions {
  display: flex;
  align-items: center;
  flex-wrap: nowrap;
  gap: 8px;
  margin-left: auto;
  min-width: 0;
  justify-content: flex-end;
}

.sherpa-scope-breadcrumb {
  font-size: 0.78rem;
  color: var(--text-color-secondary, var(--ss-text-muted));
  background: var(--surface-100, var(--ss-surface-subtle));
  border: 1px solid var(--surface-200, var(--ss-border));
  border-radius: 12px;
  padding: 2px 10px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  max-width: 240px;
}

.sherpa-conversation-picker {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  flex: 0 1 auto;
  justify-content: flex-end;
}

.sherpa-topics-btn {
  color: var(--ss-text-secondary);
}

.sherpa-menu {
  min-width: 260px;
}

.sherpa-menu-copy {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.sherpa-menu-item {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 10px 12px;
  border-radius: 6px;
  cursor: pointer;
}

.sherpa-menu-item--action {
  font-weight: 600;
}

.sherpa-menu-item--disabled {
  color: var(--ss-text-muted);
  cursor: default;
}

.sherpa-menu-item.active {
  background: var(--ss-info-surface);
}

.sherpa-menu-title {
  color: var(--ss-text-strong);
  font-size: 0.85rem;
  line-height: 1.2;
}

.sherpa-menu-meta {
  color: var(--ss-text-muted);
  font-size: 0.72rem;
}

/* Tab Toggle */
.tab-toggle {
  display: flex;
  gap: 2px;
  background: var(--ss-border);
  border-radius: 8px;
  padding: 2px;
}

.tab-btn {
  padding: 5px 12px;
  font-size: 0.82rem;
  font-weight: 500;
  border: none;
  border-radius: 6px;
  background: transparent;
  color: var(--ss-text-muted);
  cursor: pointer;
  transition: all 0.15s ease;
  white-space: nowrap;
}

.tab-btn:hover {
  color: var(--ss-action-text);
  background: color-mix(in srgb, var(--ss-surface) 50%, transparent);
}

.tab-btn.active {
  background: var(--ss-surface);
  color: var(--ss-text-strong);
  box-shadow: 0 1px 3px color-mix(in srgb, var(--ss-shadow-color) 8%, transparent);
}

.llm-settings-btn,
.llm-new-conv-btn {
  color: var(--ss-text-muted);
}

.open-tab-btn {
  color: var(--ss-text-muted);
}

/* LLM Menu Styles */
.llm-menu {
  min-width: 250px;
}

.llm-menu :deep(.p-menu-list) {
  padding: 4px;
}

.llm-menu-item {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 12px;
  cursor: pointer;
  border-radius: 6px;
  transition: background 0.2s;
}

.llm-menu-item:hover {
  background: var(--ss-surface-subtle);
}

.llm-menu-item.active {
  background: var(--ss-info-surface);
  border: 1px solid var(--ss-action);
}

.llm-provider-name {
  font-size: 0.9rem;
  font-weight: 600;
  color: var(--ss-text-strong);
  flex: 1;
}

.llm-model-name {
  font-size: 0.75rem;
  color: var(--ss-text-muted);
  background: var(--ss-surface-subtle);
  padding: 2px 8px;
  border-radius: 4px;
  white-space: nowrap;
}

.chat-view {
  display: grid;
  grid-template-columns: 260px 1fr;
  gap: 12px;
  height: 100%;
  flex: 1;
  padding: 8px;
  overflow: hidden;
}

.chat-view.no-sidebar {
  grid-template-columns: 1fr;
}

.chat-sidebar {
  border-right: 1px solid var(--ss-border);
  padding-right: 8px;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
}

.conversation-list {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.conversation-item {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 2px;
  border-radius: 10px;
  background: var(--ss-surface-subtle);
  border: 1px solid var(--ss-border);
  color: var(--ss-text);
}

.conversation-item.active {
  background: var(--ss-info-surface);
  border-color: var(--ss-action);
}

.conversation-button {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 6px;
  background: transparent;
  border: none;
  text-align: left;
  cursor: pointer;
  color: inherit;
  border-radius: 8px;
  transition: background 0.2s;
}

.conversation-button:hover {
  background: color-mix(in srgb, var(--ss-shadow-color) 5%, transparent);
}

.conversation-item strong {
  font-weight: 500;
  font-size: 0.85rem;
}

.conversation-item span {
  font-size: 0.7rem;
  color: var(--ss-text-muted);
}

.delete-btn {
  opacity: 0;
  transition: opacity 0.2s;
}

.conversation-item:hover .delete-btn {
  opacity: 1;
}

.chat-main {
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-width: 0;
  height: 100%;
  min-height: 0;
}

.chat-layout {
  display: flex;
  flex-direction: column;
  height: 100%;
  background: transparent;
  overflow: hidden;
}

.chat-toolbar {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.ws-status {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  margin-top: 6px;
  padding: 4px 10px;
  border-radius: 999px;
  border: 1px solid var(--ss-warning-border);
  background: var(--ss-warning-surface);
  color: var(--ss-warning);
  font-size: 0.85rem;
}

.ws-status.disconnected {
  border-color: var(--ss-danger-surface);
  background: var(--ss-danger-surface);
  color: var(--ss-danger);
}

.ws-status.connecting {
  border-color: var(--ss-warning-border);
  background: var(--ss-warning-surface);
  color: var(--ss-warning);
}

.byok-facts,
.byok-notice {
  border-block-start: 1px solid var(--surface-border);
  padding-block: 0.5rem;
}

.byok-facts p,
.byok-notice p {
  margin: 0.25rem 0;
}

.chat-messages {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 8px;
  border: 1px solid var(--ss-border);
  border-radius: 12px;
  background: var(--ss-surface-subtle);
}

.chat-input-shell {
  flex-shrink: 0;
  border-top: 1px solid var(--ss-border);
  background: var(--ss-surface);
}

.chat-upgrade-row {
  display: flex;
  justify-content: flex-end;
  padding: 8px 8px 0;
}

.chat-message {
  display: flex;
}

.chat-message.user {
  justify-content: flex-end;
}

.chat-bubble {
  max-width: 70%;
  min-width: 0;
  overflow-wrap: anywhere;
  padding: 8px 12px;
  border-radius: 12px;
  background: var(--ss-border);
  white-space: pre-wrap;
}

.chat-bubble.byok-turn {
  width: 100%;
  max-width: 100%;
  min-width: 0;
}

.chat-message.user .chat-bubble {
  background: var(--ss-action);
  color: var(--ss-on-action);
}

.sherpa-recap-card {
  display: grid;
  grid-template-columns: auto 1fr auto;
  gap: 10px;
  align-items: flex-start;
  width: 100%;
  padding: 10px 12px;
  border: 1px solid var(--ss-accent-border);
  border-radius: 8px;
  background: var(--ss-accent-faint);
  color: var(--ss-accent);
}

.sherpa-recap-card__icon {
  display: grid;
  place-items: center;
  width: 24px;
  height: 24px;
  border-radius: 999px;
  background: var(--ss-accent-faint);
  color: var(--ss-accent);
}

.sherpa-recap-card__body {
  min-width: 0;
}

.sherpa-recap-card__eyebrow {
  margin-bottom: 3px;
  font-size: 0.72rem;
  font-weight: 700;
  letter-spacing: 0;
  text-transform: uppercase;
  color: var(--ss-accent);
}

.sherpa-recap-card__body p {
  margin: 0;
  font-size: 0.86rem;
  line-height: 1.45;
}

.sherpa-recap-card__dismiss {
  display: grid;
  place-items: center;
  width: 24px;
  height: 24px;
  padding: 0;
  border: 0;
  border-radius: 6px;
  background: transparent;
  color: var(--ss-accent);
  cursor: pointer;
}

.sherpa-recap-card__dismiss:hover {
  background: var(--ss-accent-faint);
}

.product-proposal-card {
  margin: 0.5rem 0.75rem;
  padding: 0.875rem;
  border: 1px solid var(--primary-color);
  border-radius: 0.75rem;
  background: color-mix(in srgb, var(--primary-color) 6%, var(--surface-card));
}

.product-proposal-card__eyebrow {
  margin-bottom: 0.35rem;
  color: var(--primary-color);
  font-size: 0.7rem;
  font-weight: 700;
  letter-spacing: 0.06em;
  text-transform: uppercase;
}

.product-proposal-card p {
  margin: 0.45rem 0;
  color: var(--text-color-secondary);
  font-size: 0.82rem;
  line-height: 1.4;
}

.product-proposal-card__facts,
.product-proposal-card__actions {
  display: flex;
  flex-wrap: wrap;
  gap: 0.55rem;
  align-items: center;
}

.product-proposal-card__facts {
  font-size: 0.75rem;
  color: var(--text-color-secondary);
}

.product-proposal-card__operations {
  display: flex;
  flex-wrap: wrap;
  gap: 0.35rem;
  margin-top: 0.55rem;
  color: var(--text-color-secondary);
  font-size: 0.75rem;
}

.product-proposal-card__operations code {
  overflow-wrap: anywhere;
}

.product-proposal-card__details {
  margin-top: 0.6rem;
  font-size: 0.78rem;
}

.product-proposal-card__details summary {
  cursor: pointer;
  font-weight: 600;
}

.product-proposal-card__details pre {
  max-height: 16rem;
  margin: 0.5rem 0 0;
  padding: 0.6rem;
  overflow: auto;
  border-radius: 0.4rem;
  background: var(--surface-ground);
  font-size: 0.7rem;
  white-space: pre-wrap;
}

.product-proposal-card__notice {
  font-weight: 600;
}

.product-proposal-card__actions {
  margin-top: 0.7rem;
}

.chat-bubble--md {
  white-space: normal;
}

.chat-bubble--md :deep(p) {
  margin: 0.4em 0;
}

.chat-bubble--md :deep(p:first-child) {
  margin-top: 0;
}

.chat-bubble--md :deep(p:last-child) {
  margin-bottom: 0;
}

.chat-bubble--md :deep(ul),
.chat-bubble--md :deep(ol) {
  margin: 0.4em 0;
  padding-left: 1.4em;
}

.chat-bubble--md :deep(code) {
  background: color-mix(in srgb, var(--ss-shadow-color) 8%, transparent);
  padding: 1px 4px;
  border-radius: 3px;
  font-size: 0.9em;
}

.chat-bubble--md :deep(pre) {
  background: color-mix(in srgb, var(--ss-shadow-color) 6%, transparent);
  padding: 8px;
  border-radius: 6px;
  overflow-x: auto;
  margin: 0.4em 0;
}

.chat-bubble--md :deep(pre code) {
  background: none;
  padding: 0;
}

.chat-bubble--md :deep(h1),
.chat-bubble--md :deep(h2),
.chat-bubble--md :deep(h3) {
  margin: 0.5em 0 0.3em;
  font-size: 1em;
  font-weight: 600;
}

.chat-bubble--md :deep(.chat-markdown) {
  overflow-x: auto;
}

.chat-bubble--md :deep(img) {
  max-width: 100%;
  height: auto;
}

.chat-bubble--md :deep(table) {
  border-collapse: collapse;
  margin: 0.4em 0;
  font-size: 0.9em;
}

.chat-bubble--md :deep(th),
.chat-bubble--md :deep(td) {
  border: 1px solid color-mix(in srgb, var(--ss-shadow-color) 15%, transparent);
  padding: 3px 8px;
}

.chat-bubble--md :deep(.katex-display) {
  margin: 0.5em 0;
  overflow-x: auto;
  overflow-y: hidden;
}

.chat-bubble--md :deep(.katex-display::-webkit-scrollbar) {
  height: 6px;
}

.chat-bubble--md :deep(.katex) {
  font-size: 1em;
}

.chat-input {
  display: flex;
  gap: 0.5rem;
  align-items: center;
  flex-shrink: 0;
  padding: 0.75rem 1.25rem;
}

.chat-input__field {
  flex: 1;
}

.chat-input :deep(.p-inputtext) {
  border: 1px solid var(--surface-border);
  background: transparent;
  font-size: 0.9375rem;
}

.chat-input :deep(.p-inputtext:focus) {
  border-color: var(--primary-color);
  box-shadow: none;
}

.chat-panel.compact .chat-view {
  grid-template-columns: minmax(0, 1fr);
  min-width: 0;
  min-height: 0;
}

.chat-panel.compact .chat-sidebar {
  border-right: none;
  padding-right: 0;
  max-height: 180px;
}

/* System Messages */
.chat-message.system {
  justify-content: center;
}

.system-notification {
  width: 100%;
  text-align: center;
  padding: 0.25rem 0.75rem;
  margin: 0.25rem 0;
  font-size: 0.75rem;
  color: var(--text-color-secondary);
  background: transparent;
  border: none;
  border-radius: 0;
  font-style: normal;
  letter-spacing: 0.02em;
}

/* Tools toggle active state */
.tools-active-btn {
  color: var(--primary-color) !important;
  background: transparent !important;
}

/* Server-authorized tool progress */
.tool-progress {
  display: flex;
  align-items: center;
  gap: 0.375rem;
  padding: 0.25rem 0.75rem;
  font-size: 0.8125rem;
  color: var(--text-color-secondary);
}

/* No BYOK key notice — Zen leading-stripe */
.no-key-notice {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  padding: 0.75rem 1rem;
  margin: 1rem 1.25rem;
  background: transparent;
  border: none;
  border-left: 2px solid var(--surface-border);
  border-radius: 0;
  font-size: 0.875rem;
  color: var(--text-color-secondary);
}

.no-key-notice i {
  color: var(--text-color-secondary);
  font-size: 0.875rem;
}

.no-key-notice code {
  font-size: 0.8125rem;
  color: var(--text-color);
  background: transparent;
  padding: 0;
}

.setup-link {
  background: none;
  border: 0;
  font: inherit;
  padding: 0;
  color: var(--primary-color);
  cursor: pointer;
  font-weight: 500;
  text-decoration: none;
  margin-left: auto;
}

.setup-link:hover {
  text-decoration: underline;
}

@media (max-width: 900px) {
  .chat-view {
    grid-template-columns: 1fr;
  }

  .chat-sidebar {
    border-right: none;
    padding-right: 0;
  }
}

/* Close button is only meaningful at narrow widths where main (and its
   chat toggle) is hidden. Hide it elsewhere to avoid duplicating the
   Topbar control. */
.chat-close-btn-narrow {
  display: none !important;
}
@media (max-width: 900px) {
  .chat-close-btn-narrow {
    display: inline-flex !important;
  }
}
</style>
