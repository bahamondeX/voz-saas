<script setup lang="ts">
const route = useRoute();
const { locale, theme } = useStudioPreferences();
onMounted(() => {
  theme.value = document.documentElement.classList.contains('dark') ? 'dark' : 'light';
  try { locale.value = localStorage.getItem('voz:locale') === 'en' ? 'en' : 'es'; } catch { /* Keep the default language. */ }
});
useHead(() => ({ htmlAttrs: { lang: /^\/(?:guia|acceder)\/?$/.test(route.path) ? 'es' : locale.value } }));
</script>

<template><NuxtPage /></template>
