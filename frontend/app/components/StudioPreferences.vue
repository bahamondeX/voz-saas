<script setup lang="ts">
import { Moon, Sun } from 'lucide-vue-next';
const { locale, theme, setLocale, setTheme, t } = useStudioPreferences();
</script>

<template>
  <div class="studio-preferences">
    <div class="locale-switch" role="group" :aria-label="t('Idioma')">
      <span aria-hidden="true" class="locale-indicator" :class="{ right: locale === 'en' }"/>
      <button type="button" :aria-pressed="locale === 'es'" lang="es" @click="setLocale('es')">ES</button>
      <button type="button" :aria-pressed="locale === 'en'" lang="en" @click="setLocale('en')">EN</button>
    </div>
    <button class="theme-switch" type="button" :aria-label="t(theme === 'dark' ? 'Cambiar a modo claro' : 'Cambiar a modo oscuro')"
      @click="setTheme(theme === 'dark' ? 'light' : 'dark')">
      <Transition name="theme-icon" mode="out-in">
        <Sun v-if="theme === 'dark'" key="light" :size="18" aria-hidden="true"/>
        <Moon v-else key="dark" :size="18" aria-hidden="true"/>
      </Transition>
    </button>
  </div>
</template>

<style scoped>
.studio-preferences,.locale-switch { display: flex; align-items: center; gap: .35rem; }
.locale-switch,.theme-switch { padding: 3px; border: 1px solid var(--studio-line); border-radius: 10px; background: var(--studio-raised); color: var(--studio-text); }
.locale-switch { position: relative; gap: 0; isolation: isolate; }
.locale-switch button,.theme-switch { border: 0; min-width: 2rem; min-height: 2rem; font-size: .71rem; font-weight: 750; }
.locale-switch button { background: transparent; color: var(--studio-muted); }
.locale-switch button[aria-pressed=true] { color: var(--studio-text); }
.locale-indicator { position: absolute; z-index: -1; inset: 3px auto 3px 3px; width: calc(50% - 3px); background: var(--studio-card); border-radius: 7px; box-shadow: 0 1px 4px #0002; transition: transform .35s var(--studio-ease); }
.locale-indicator.right { transform: translateX(100%); }
.theme-switch { display: grid; place-items: center; border: 1px solid var(--studio-line); min-width: 2.35rem; min-height: 2.45rem; }
.theme-icon-enter-active,.theme-icon-leave-active { transition: transform .22s var(--studio-ease), opacity .2s; }
.theme-icon-enter-from,.theme-icon-leave-to { transform: rotate(32deg) scale(.65); opacity: 0; }
</style>
