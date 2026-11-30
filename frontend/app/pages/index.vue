<script setup lang="ts">
import { AudioLines, ArrowUpRight, Bot, CalendarDays, FileText, Mic, Phone, ShieldCheck } from 'lucide-vue-next';
useHead({ link: [{ rel: 'canonical', href: 'https://voz.oscarbahamonde.com/' }] });
useSeoMeta({ title: 'Voz Studio · Agentes de voz para negocios', description: 'Configura un agente de voz para atender llamadas, consultar disponibilidad y preparar seguimientos. Pruébalo en el navegador.' });
const { locale } = useStudioPreferences();
const en = computed(() => locale.value === 'en');
const waveform = [.24, .48, .32, .72, .52, .88, .62, 1, .72, .43, .62, .34, .48, .24];
const steps = [
  { icon: Bot, es: ['Configura', 'Elige la voz y define el saludo, los horarios y las instrucciones.'], en: ['Configure', 'Choose a voice and set the greeting, hours and instructions.'] },
  { icon: Mic, es: ['Prueba', 'Habla con tu borrador en el navegador antes de publicar.'], en: ['Test', 'Talk to your draft in the browser before publishing.'] },
  { icon: Phone, es: ['Activa', 'Revisa los permisos y publica cuando tengas un número activo.'], en: ['Activate', 'Review permissions and publish when you have an active number.'] },
];
</script>

<template>
  <div class="voz-home">
    <header class="home-header home-width">
      <NuxtLink class="home-logo" to="/" aria-label="VOZ"><AudioLines :size="26" aria-hidden="true"/>voz<span>.</span></NuxtLink>
      <nav :aria-label="en ? 'Main navigation' : 'Navegación principal'">
        <a href="#como-funciona">{{ en ? 'How it works' : 'Cómo funciona' }}</a>
        <a href="#herramientas">{{ en ? 'Integrations' : 'Integraciones' }}</a>
        <NuxtLink to="/guia">{{ en ? 'Quickstart' : 'Guía de inicio' }}</NuxtLink>
      </nav>
      <div class="home-actions"><StudioPreferences/><NuxtLink no-prefetch class="home-button" to="/acceder">{{ en ? 'My workspace' : 'Mi espacio' }}</NuxtLink></div>
    </header>

    <main class="home-width">
      <section class="home-hero">
        <div class="home-copy">
          <h1>{{ en ? 'A voice agent' : 'Un agente de voz' }} <span>{{ en ? 'for your business.' : 'para tu negocio.' }}</span></h1>
          <p>{{ en ? 'Answer calls, check availability and prepare follow-ups with your business information. Build your agent in Voz Studio and try it in your browser.' : 'Atiende llamadas, consulta disponibilidad y prepara seguimientos con la información de tu negocio. Configura tu agente en Voz Studio y pruébalo desde el navegador.' }}</p>
          <div class="home-ctas">
            <NuxtLink no-prefetch class="home-button home-primary" to="/acceder?probar=1"><Mic :size="18" aria-hidden="true"/>{{ en ? 'Try your agent' : 'Probar mi agente' }}</NuxtLink>
            <a class="home-button" href="#como-funciona">{{ en ? 'How it works' : 'Cómo funciona' }}</a>
          </div>
          <small>{{ en ? 'Browser test · No card needed' : 'Prueba web · Sin tarjeta' }}</small>
        </div>

        <figure class="product-example">
          <div class="product-shell">
            <div class="product-sidebar" aria-hidden="true"><AudioLines :size="23"/><Bot :size="19"/><CalendarDays :size="19"/><FileText :size="19"/></div>
            <div class="product-main">
              <div class="product-top"><strong>Voz Studio</strong><span>{{ en ? 'Example' : 'Ejemplo' }}</span></div>
              <div class="product-body">
                <div class="product-title"><h2>{{ en ? 'Reception' : 'Recepción' }}</h2><span>{{ en ? 'Draft' : 'Borrador' }}</span></div>
                <div class="product-tabs" aria-hidden="true"><span v-for="(step, index) in steps" :key="step.es[0]" :class="{ selected: index === 1 }">{{ (en ? step.en : step.es)[0] }}</span></div>
                <div class="product-test">
                  <div><Mic :size="17" aria-hidden="true"/><strong>{{ en ? 'Web test' : 'Prueba web' }}</strong></div>
                  <div class="product-wave" aria-hidden="true">
                    <span v-for="(height, index) in waveform" :key="index"
                      :style="{ '--height': height, '--delay': `${index * -65}ms` }"/>
                  </div>
                  <p><b>{{ en ? 'Caller' : 'Cliente' }}</b>{{ en ? 'Do you have time on Thursday?' : '¿Tienen un horario libre el jueves?' }}</p>
                  <p><b>{{ en ? 'Agent' : 'Agente' }}</b>{{ en ? 'I found an opening at 10:00 a.m.' : 'Encontré un horario a las 10:00.' }}</p>
                  <div class="product-tool"><BrandLogo id="google-calendar"/>{{ en ? 'Calendar · Simulated availability' : 'Calendar · Disponibilidad simulada' }}</div>
                </div>
              </div>
            </div>
          </div>
        </figure>
      </section>

      <section id="como-funciona" class="home-section">
        <h2>{{ en ? 'From draft to first call' : 'Del borrador a la primera llamada' }}</h2>
        <div class="home-grid">
          <article v-for="step in steps" :key="step.es[0]"><component :is="step.icon" :size="22" aria-hidden="true"/><h3>{{ (en ? step.en : step.es)[0] }}</h3><p>{{ (en ? step.en : step.es)[1] }}</p></article>
        </div>
      </section>

      <section id="herramientas" class="home-section">
        <h2>{{ en ? 'Tools for each conversation' : 'Herramientas para cada conversación' }}</h2>
        <div class="home-grid">
          <article><BrandLogo id="google-calendar"/><h3>Google Calendar</h3><p>{{ en ? 'Check availability on the calendar you authorize.' : 'Consulta disponibilidad en el calendario que autorices.' }}</p></article>
          <article><BrandLogo id="gmail"/><h3>Gmail</h3><p>{{ en ? 'Prepare a follow-up for your review.' : 'Prepara un seguimiento para tu revisión.' }}</p></article>
          <article><BrandLogo id="google-drive"/><h3>Google Drive</h3><p>{{ en ? 'Find records in the folder you authorize.' : 'Busca registros en la carpeta que autorices.' }}</p></article>
        </div>
      </section>
      <section id="empezar" class="home-next">
        <div><h2>{{ en ? 'Try your agent in the browser' : 'Prueba tu agente desde el navegador' }}</h2><p><ShieldCheck :size="18" aria-hidden="true"/>{{ en ? 'You choose which permissions to grant.' : 'Tú eliges qué permisos conceder.' }}</p></div>
        <NuxtLink no-prefetch class="home-button home-primary" to="/acceder?probar=1">{{ en ? 'Open Voz Studio' : 'Abrir Voz Studio' }} <ArrowUpRight :size="16" aria-hidden="true"/></NuxtLink>
      </section>
    </main>
    <footer class="home-footer home-width">
      <NuxtLink class="home-logo" to="/" aria-label="VOZ"><AudioLines :size="22" aria-hidden="true"/>voz<span>.</span></NuxtLink>
      <NuxtLink to="/guia">{{ en ? 'Quickstart' : 'Guía de inicio' }}</NuxtLink>
      <a href="/VOZ-Technical-Datasheet-ES.pdf">Ficha técnica · ES</a>
      <a href="/VOZ-Technical-Datasheet-EN.pdf">Technical datasheet · EN</a>
    </footer>
  </div>
</template>

<style scoped>
.voz-home{background:radial-gradient(ellipse 50rem 25rem at 78% 9rem,color-mix(in srgb,var(--studio-accent) 9%,transparent),transparent 85%),var(--studio-canvas);color:var(--studio-text);min-height:100vh}
.home-width{width:min(100% - 3rem,76rem);margin-inline:auto}
.home-header,.home-footer{display:flex;align-items:center;justify-content:space-between;gap:1rem;padding-block:1rem}
.home-header{border-bottom:1px solid var(--studio-line)}
.home-header nav,.home-actions,.home-ctas{display:flex;align-items:center;gap:.75rem;flex-wrap:wrap}
.home-header nav{gap:1.5rem}
.home-header nav a,.home-footer a:not(.home-logo){color:var(--studio-muted);font-size:.875rem}
.home-logo{display:inline-flex;align-items:center;gap:.35rem;color:var(--studio-text);font-size:1.65rem;font-weight:800;letter-spacing:-.075em}
.home-logo span,.home-logo svg{color:var(--studio-accent)}
.home-button{display:inline-flex;align-items:center;justify-content:center;gap:.55rem;padding:.7rem .95rem;min-height:42px;border:1px solid var(--studio-line);border-radius:.65rem;background:var(--studio-card);color:var(--studio-text);font-size:.875rem;font-weight:700;transition:background .2s,transform .2s}
.home-button:hover{background:var(--studio-raised);transform:translateY(-1px)}
.home-primary,.home-primary:hover{background:var(--studio-accent);color:var(--studio-on-accent);border-color:transparent}
.voz-home :deep(:is(a,button):focus-visible){outline:2px solid var(--studio-focus);outline-offset:3px}
.home-hero{display:grid;grid-template-columns:minmax(0,.95fr) minmax(0,1.05fr);align-items:center;gap:clamp(2rem,5vw,5rem);padding-block:clamp(3rem,7vw,7rem)}
.home-hero h1{font-size:clamp(2.65rem,5.4vw,5.25rem);line-height:1.01;letter-spacing:-.073em;font-weight:750}
.home-hero h1 span{display:block;color:var(--studio-accent)}
.home-copy > p{color:var(--studio-muted);font-size:clamp(1rem,1.45vw,1.17rem);max-width:35rem;margin-block:1.45rem;line-height:1.65}
.home-copy > small{display:block;color:var(--studio-muted);margin-top:1rem;font-size:.83rem}
.product-example{margin:0;min-width:0;padding:clamp(.65rem,2.2vw,1.7rem);border-radius:1.25rem;border:1px solid color-mix(in srgb,var(--studio-accent) 22%,var(--studio-line));background:radial-gradient(ellipse at 90% 0%,color-mix(in srgb,var(--studio-accent) 26%,var(--studio-raised)),transparent 68%),linear-gradient(145deg,var(--studio-card),var(--studio-soft));box-shadow:0 24px 65px color-mix(in srgb,var(--studio-accent) 14%,transparent),var(--studio-shadow)}
.product-shell{display:grid;grid-template-columns:3.2rem 1fr;overflow:hidden;border-radius:.9rem;border:1px solid var(--studio-line);box-shadow:0 16px 35px #071c1730,var(--studio-shadow);background:var(--studio-canvas)}
.product-sidebar{background:var(--studio-sidebar);color:#c4d7cc;display:flex;flex-direction:column;align-items:center;gap:1.4rem;padding-top:1rem}
.product-main{min-width:0}
.product-top,.product-title,.product-test>div:first-child,.product-tool{display:flex;align-items:center;gap:.5rem}
.product-top,.product-title{justify-content:space-between}
.product-top{padding:.8rem 1rem;background:var(--studio-card);border-bottom:1px solid var(--studio-line)}
.product-top span,.product-title span{color:var(--studio-muted);font-size:.75rem}
.product-body{padding:clamp(.7rem,2.4vw,1.4rem)}
.product-title h2{font-size:1.32rem;letter-spacing:-.04em}
.product-tabs{display:flex;gap:2px;margin-block:.7rem;padding:.2rem;border:1px solid var(--studio-line);border-radius:.55rem;background:var(--studio-raised);width:max-content;max-width:100%}
.product-tabs span{padding:.32rem .48rem;color:var(--studio-muted);font-size:.72rem}
.product-tabs .selected{background:var(--studio-card);color:var(--studio-text);border-bottom:2px solid var(--studio-accent);border-radius:.35rem}
.product-test{background:var(--studio-card);border:1px solid var(--studio-line);border-radius:.65rem;padding:.8rem 1rem;font-size:.83rem}
.product-wave{display:flex;align-items:center;justify-content:center;gap:4px;color:var(--studio-accent);background:radial-gradient(ellipse at center,color-mix(in srgb,var(--studio-accent) 18%,var(--studio-soft)),var(--studio-soft) 70%);border-radius:.45rem;margin-top:.65rem;min-height:3.25rem}
.product-wave span{height:1.8rem;width:3px;border-radius:999px;background:currentColor;transform:scaleY(var(--height));box-shadow:0 0 7px color-mix(in srgb,currentColor 35%,transparent);animation:example-wave 850ms var(--studio-ease) var(--delay) 4}
@keyframes example-wave{0%,100%{transform:scaleY(var(--height))}50%{transform:scaleY(calc(var(--height) * .38))}}
.product-test p{margin-top:.65rem;line-height:1.45;color:var(--studio-muted)}
.product-test b{display:inline-block;font-weight:700;margin-right:.6rem;color:var(--studio-text)}
.product-tool{border-top:1px solid var(--studio-line);margin-top:.65rem;padding-top:.55rem;font-size:.75rem;color:var(--studio-muted)}
.product-tool :deep(.brand-logo){width:1.5rem;height:1.5rem;border-radius:.3rem}
.product-tool :deep(img){width:100%;height:100%;padding:2px}
.home-section{border-top:1px solid var(--studio-line);padding-block:clamp(2rem,5vw,4.5rem)}
.home-section h2,.home-next h2{font-size:clamp(1.6rem,3vw,2.6rem);letter-spacing:-.05em;line-height:1.12}
.home-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:1rem;margin-top:1.3rem}
.home-grid article{padding:1.25rem;background:var(--studio-card);border:1px solid var(--studio-line);border-radius:.9rem}
.home-grid article>svg,.home-next svg{color:var(--studio-accent)}
.home-grid h3{margin:.7rem 0 .3rem;font-size:1.05rem}
.home-grid p,.home-next p{color:var(--studio-muted);line-height:1.55}
.home-next{display:flex;align-items:center;justify-content:space-between;gap:1.25rem;padding:clamp(1.2rem,3vw,2.4rem);margin-bottom:2rem;border-radius:1rem;border:1px solid var(--studio-line);background:var(--studio-soft)}
.home-next p{display:flex;align-items:center;gap:.45rem;margin-top:.6rem}
.home-next .home-primary svg{color:inherit}
.home-footer{border-top:1px solid var(--studio-line);justify-content:start;flex-wrap:wrap;padding-block:1.4rem}
@media(max-width:850px){.home-header nav{display:none}.home-hero{grid-template-columns:minmax(0,1fr);gap:1.7rem}.product-example{max-width:38rem}}
@media(max-width:560px){.home-width{width:calc(100% - 2rem)}.home-grid{grid-template-columns:1fr}.home-next{align-items:start;flex-direction:column}.home-actions{gap:.35rem}.home-actions .home-button{padding-inline:.55rem;font-size:.75rem}.home-header{gap:.45rem}.product-shell{grid-template-columns:2.45rem 1fr}}
@media(prefers-reduced-motion:reduce){.voz-home :deep(*){animation-duration:.01ms!important;transition-duration:.01ms!important}.home-button:hover{transform:none}.product-wave span{animation:none}}
</style>
