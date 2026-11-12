import { defineNuxtConfig } from 'nuxt/config';
export default defineNuxtConfig({
  compatibilityDate: '2026-11-12',
  ssr: false,
  devtools: { enabled: false },
  css: ['~/assets/main.css'],
  app: { head: {
    htmlAttrs: { lang: 'es' },
    title: 'VOZ · Tu negocio, siempre en línea',
    meta: [{ name: 'description', content: 'Tu asistente de voz, tus números y las herramientas de tu negocio en un solo lugar.' }],
    link: [{ rel: 'icon', href: '/favicon.svg' }],
  } },
  nitro: { prerender: { routes: ['/', '/panel', '/acceder'] } },
  routeRules: process.env.NODE_ENV === 'production' ? {} : {
    '/api/**': { proxy: 'http://127.0.0.1:8000/api/**' },
  },
  vite: { server: { watch: { usePolling: true } } },
});
