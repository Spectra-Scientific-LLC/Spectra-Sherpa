<template>
  <a v-if="available" :href="`/reviews/${selectionSha}.html`" target="_blank" rel="noopener"
    >Peak interpretation</a
  >
</template>
<script setup lang="ts">
import { onMounted, ref } from "vue";
const props = defineProps<{ selectionSha: string }>();
const available = ref(false);
onMounted(async () => {
  try {
    const response = await fetch("/reviews/index.json");
    if (response.ok && response.headers.get("content-type")?.includes("json")) {
      const reviews: unknown = await response.json();
      available.value = Array.isArray(reviews) && reviews.includes(props.selectionSha);
    }
  } catch {
    /* Optional retained interpretation is absent. */
  }
});
</script>
