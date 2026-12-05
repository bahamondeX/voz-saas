<script setup lang="ts">
import { brandAccent } from '~/utils/integrationBrands';
const props = defineProps<{ id: string }>();

const color = computed(() => brandAccent(props.id));
</script>

<template>
  <span v-if="color" class="brand-logo" :data-brand="id" :style="{ '--brand': color }" aria-hidden="true">
    <img :src="`/brands/${id}.${id === 'servicedesk' ? 'png' : 'svg'}`" alt="" width="40" height="40" decoding="async">
  </span>
</template>

<style scoped>
.brand-logo {
  display: inline-grid;
  flex: none;
  place-items: center;
  width: 3.25rem;
  height: 3.25rem;
  border: 1px solid var(--studio-line);
  border-radius: .85rem;
  background: var(--studio-card);
  box-shadow: 0 2px 5px #071e1509;
  transition: box-shadow .35s var(--studio-ease), border-color .35s var(--studio-ease);
}
.brand-logo img { display: block; width: 40px; height: 40px; padding: 4px; object-fit: contain; }
:global(.dark) .brand-logo:is([data-brand="notion"],[data-brand="zendesk"],[data-brand="pipedrive"],[data-brand="linear"],[data-brand="docusign"],[data-brand="stripe"]) {
  background: #edf4ef;
  border-color: transparent;
}
</style>
