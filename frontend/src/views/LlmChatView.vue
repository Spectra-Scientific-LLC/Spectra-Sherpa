<template>
  <div class="llm-chat-view">
    <!-- Header with Close Button -->
    <header class="llm-chat-header">
      <div class="llm-chat-header-left">
        <i class="pi pi-comments" style="font-size: 1.5rem; color: var(--ss-action)"></i>
        <h1>{{ pageTitle }}</h1>
      </div>
      <div class="llm-chat-header-actions">
        <ChatProviderMenu />
        <Button
          icon="pi pi-times"
          label="Close"
          class="p-button-outlined"
          @click="goBack"
        />
      </div>
    </header>

    <div class="llm-chat-content">
      <ChatPanel :compact="false" :collapsed="false" />
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from "vue";
import { useRoute, useRouter } from "vue-router";
import Button from "primevue/button";
import ChatProviderMenu from "@/components/ChatProviderMenu.vue";
import ChatPanel from "@/components/ChatPanel.vue";
import { useAppConfig } from "@/composables/useAppConfig";

const router = useRouter();
const route = useRoute();
const { appMode } = useAppConfig();
const pageTitle = computed(() => (appMode.value === "local" ? "BYO Chat" : "Chat"));

const goBack = () => {
  const returnTo = route.query.returnTo;
  if (typeof returnTo === "string" && returnTo.startsWith("/") && !returnTo.startsWith("//")) {
    router.push(returnTo);
    return;
  }
  router.push("/dashboard");
};
</script>

<style scoped>
.llm-chat-view {
  display: flex;
  flex-direction: column;
  height: 100vh;
  background: var(--ss-surface);
}

.llm-chat-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 16px 24px;
  background: var(--ss-surface);
  border-bottom: 1px solid var(--surface-border, var(--ss-border));
  flex-shrink: 0;
}

.llm-chat-header-left {
  display: flex;
  align-items: center;
  gap: 12px;
}

.llm-chat-header h1 {
  margin: 0;
  font-size: 1.75rem;
  font-weight: 500;
  letter-spacing: 0;
  color: var(--ss-text-strong);
}

.llm-chat-header-actions {
  display: flex;
  align-items: center;
  gap: 12px;
}

.llm-chat-content {
  flex: 1;
  overflow: hidden;
  padding: 0;
}

.llm-chat-content :deep(.chat-panel) {
  height: 100%;
}

.llm-chat-content :deep(.panel-topbar) {
  display: none;
}

@media (max-width: 640px) {
  .llm-chat-header {
    align-items: flex-start;
    flex-direction: column;
  }

  .llm-chat-header-actions {
    width: 100%;
    justify-content: flex-end;
  }
}
</style>
