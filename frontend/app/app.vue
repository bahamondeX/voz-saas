<script setup lang="ts">
const { locale } = useStudioPreferences();
useHead(() => ({ htmlAttrs: { lang: locale.value } }));
</script>

<template><NuxtPage /></template>
