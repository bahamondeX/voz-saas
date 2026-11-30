<script setup lang="ts">
import { ChevronLeft, ChevronRight } from 'lucide-vue-next';

defineProps<{ page: number; previous: boolean; next: boolean; loading: boolean }>();
defineEmits<{ previous: []; next: [] }>();
const { t } = useStudioPreferences();
</script>

<template>
  <nav class="catalog-pager" :aria-label="t('Paginación del catálogo')">
    <button class="button outline small" type="button" :aria-disabled="!previous || loading"
      @click="previous && !loading && $emit('previous')"><ChevronLeft :size="16" aria-hidden="true"/>{{ t('Anterior') }}</button>
    <span role="status" aria-atomic="true">{{ t('Página {page}', { page }) }}</span>
    <button class="button outline small" type="button" :aria-disabled="!next || loading"
      @click="next && !loading && $emit('next')"> {{ t('Siguiente') }}<ChevronRight :size="16" aria-hidden="true"/></button>
  </nav>
</template>

<style scoped>
.catalog-pager{display:flex;align-items:center;justify-content:space-between;gap:.5rem;padding:.7rem 0;border-block:1px solid var(--line);font-size:.9rem}
.catalog-pager button[aria-disabled="true"]{opacity:.48;cursor:default}
.catalog-pager button{white-space:nowrap}
</style>
