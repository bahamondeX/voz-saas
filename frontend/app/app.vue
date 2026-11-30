<script setup lang="ts">
const { locale, theme } = useStudioPreferences();
onMounted(() => {
  theme.value = document.documentElement.classList.contains('dark') ? 'dark' : 'light';
  try { locale.value = localStorage.getItem('voz:locale') === 'en' ? 'en' : 'es'; } catch { /* Keep the default language. */ }
});
useHead(() => ({ htmlAttrs: { lang: locale.value } }));
</script>

<template><NuxtPage /></template>
