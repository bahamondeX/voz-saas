import { defineNuxtConfig } from 'nuxt/config';
import process from 'node:process';
import { prepareAudioAssets } from '../scripts/audio-assets.mjs';
export default defineNuxtConfig({
  compatibilityDate: '2026-11-12',
  devtools: { enabled: false },
  css: ['~/assets/main.css', '~/assets/studio-theme.css'],
  runtimeConfig: {
    public: { audioWorklets: prepareAudioAssets() },
    obAuthEnabled: false,
    obAuth: {
      domain: 'https://auth.oscarbahamonde.com',
      clientId: '',
      clientSecret: '',
      appOrigin: 'http://localhost:3000',
      sessionKey: '',
    },
  },
  app: { head: {
    htmlAttrs: { lang: 'es' },
    script: [{
      key: 'voz-preferences',
      innerHTML: `(() => {
        const html = document.documentElement;
        let theme, locale;
        try { theme = localStorage.getItem('voz:theme'); locale = localStorage.getItem('voz:locale'); } catch {}
        const isStudio = location.pathname === '/panel' || location.pathname.startsWith('/panel/');
        html.classList.toggle('dark', theme === 'dark' || (theme !== 'light' && (isStudio || matchMedia('(prefers-color-scheme: dark)').matches)));
        html.lang = locale === 'en' && !['/guia', '/guia/', '/acceder', '/acceder/'].includes(location.pathname) ? 'en' : 'es';
      })();`,
    }],
    title: 'VOZ · Tu negocio, siempre en línea',
    meta: [{ name: 'description', content: 'Tu asistente de voz, tus números y las herramientas de tu negocio en un solo lugar.' }],
    link: [
      { rel: 'icon', type: 'image/svg+xml', sizes: 'any', href: '/favicon-voz.svg' },
      { rel: 'icon', type: 'image/png', sizes: '32x32', href: '/favicon-32x32.png' },
      { rel: 'icon', type: 'image/x-icon', href: '/favicon.ico' },
      { rel: 'apple-touch-icon', sizes: '180x180', href: '/apple-touch-icon.png' },
    ],
  } },
  nitro: { prerender: { routes: ['/', '/panel', '/acceder', '/guia', '/studio-preview'] } },
  routeRules: {
    '/panel': { ssr: false },
    '/acceder': { ssr: false },
    ...(process.env.NODE_ENV === 'production' ? {} : {
      '/api/**': { proxy: 'http://127.0.0.1:8000/api/**' },
    }),
  },
  vite: { server: { watch: { usePolling: true } } },
});
