<template>
  <Dropdown
    :input-id="inputId"
    :model-value="modelValue"
    :options="options"
    option-label="label"
    option-value="value"
    editable
    class="chat-model-select"
    placeholder="Select or type a model"
    empty-message="No models listed. Type a name or refresh the list."
    @update:model-value="emit('update:modelValue', $event ?? '')"
  >
    <template #option="{ option }">
      <span class="chat-model-select__option"><span>{{ option.label }}</span><small v-if="option.name">{{ option.name }}</small></span>
    </template>
  </Dropdown>
</template>

<script setup lang="ts">
import Dropdown from "primevue/dropdown";

/** The model choice for any provider. A name that is not listed can be typed. */
defineProps<{
  inputId: string;
  modelValue: string;
  options: Array<{ value: string; label: string; name: string }>;
}>();
const emit = defineEmits<{ "update:modelValue": [value: string] }>();
</script>

<style scoped>
.chat-model-select {
  flex: 1;
  min-width: 0;
}

.chat-model-select__option {
  display: flex;
  justify-content: space-between;
  gap: 1rem;
}

.chat-model-select__option small {
  color: var(--text-color-secondary);
}
</style>
