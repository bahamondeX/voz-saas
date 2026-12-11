<script setup lang="ts">
import { ArrowRight, AudioLines, CalendarDays, ChevronRight, GitBranch, Menu, Mic, Settings2, X } from 'lucide-vue-next';
import '~/assets/conversation-studio.css';

useHead({ link: [{ rel:'canonical', href:'https://voz.oscarbahamonde.com/' }] });
useSeoMeta({ title:'Voz Studio · Crea tu agente de voz', description:'Describe tu agente, revisa su borrador y escucha una primera prueba.' });

const { locale } = useStudioPreferences();
const en = computed(() => locale.value === 'en');
const ui = (es: string, english: string) => en.value ? english : es;
const links = [
  ['#como-funciona','Cómo funciona','How it works'], ['#integraciones','Integraciones','Integrations'],
  ['#creditos','Créditos','Credits'],
] as const;
const cards = [
  { icon: Settings2, title:['Describe el trabajo','Describe the work'], copy:['Las instrucciones, el saludo y las reglas se editan en el mismo borrador.','Edit instructions, greeting and rules in the same draft.'], sample:['«Agenda mantenimiento de autos»','“Schedule vehicle maintenance”'] },
  { icon: CalendarDays, title:['Consulta disponibilidad','Check availability'], copy:['El calendario ayuda a dar horarios. Conectar y autorizar una reserva son decisiones distintas.','Calendar can provide times. Connecting and approving a booking are separate decisions.'], sample:['Calendar · Permisos por revisar','Calendar · Review permissions'] },
  { icon: GitBranch, title:['Define cómo derivar','Set handoff rules'], copy:['Especifica cuándo hace falta una persona y a quién debe acudir el agente.','Choose when a person is needed and who the agent should turn to.'], sample:['Sin hueco → Recepción','No time available → Reception'] },
  { icon: Mic, title:['Escucha una primera prueba','Hear the first test'], copy:['Revisa la grabación y la transcripción antes de pasar a la prueba web de tu espacio.','Review a recording and transcript before trying the web test in your workspace.'], sample:['Demo grabada · Taller','Recorded demo · Workshop'] },
];
const connectors = [
  { id:'GC', name:'Google Calendar', es:'Consultar disponibilidad requiere acceso al calendario que elijas. Una reserva necesita permisos y confirmación adicionales.', en:'Availability needs access to your chosen calendar. Booking requires separate permission and confirmation.' },
  { id:'GD', name:'Google Drive', es:'Consulta únicamente los archivos que autorices. Este recorrido no permite compartir ni editar archivos.', en:'Read only the files you authorize. This walkthrough cannot share or edit files.' },
  { id:'N', name:'Notion', es:'Elige la página que quieres consultar. Dar acceso a una página no da acceso automático a sus hijas.', en:'Choose a page to read. Page access does not grant automatic access to its children.' },
  { id:'S', name:'Slack', es:'El borrador de laboratorio usa un canal seleccionado. No publica mensajes.', en:'The lab draft uses a selected channel. It does not post messages.' },
];
const dialog = ref<HTMLDialogElement>();
const menu = ref<HTMLDialogElement>();
const selected = ref<typeof connectors[number]>();
let opener: HTMLElement | undefined;
function openConnector(connector: typeof connectors[number], event: MouseEvent) {
  selected.value = connector;
  opener = event.currentTarget as HTMLElement;
  dialog.value?.showModal();
}
function tilt(event: PointerEvent) {
  if (event.pointerType !== 'mouse' || matchMedia('(prefers-reduced-motion: reduce)').matches) return;
  const visual = event.currentTarget as HTMLElement;
  const rect = visual.getBoundingClientRect();
  visual.style.setProperty('--tilt-x', ((event.clientY - rect.top) / rect.height - .5) * -7 + 'deg');
  visual.style.setProperty('--tilt-y', ((event.clientX - rect.left) / rect.width - .5) * 7 + 'deg');
}
function resetTilt(event: PointerEvent) {
  const visual = event.currentTarget as HTMLElement;
  visual.style.setProperty('--tilt-x', '0deg');
  visual.style.setProperty('--tilt-y', '0deg');
}
function spot(event: PointerEvent) {
  const card = event.currentTarget as HTMLElement;
  const rect = card.getBoundingClientRect();
  card.style.setProperty('--mx', (event.clientX - rect.left) + 'px');
  card.style.setProperty('--my', (event.clientY - rect.top) + 'px');
}
</script>

<template>
  <div class="conversation-theme">
    <header class="top cs-wrap cs-glass">
      <NuxtLink to="/" class="brand" aria-label="Voz Studio"><AudioLines :size="23" aria-hidden="true"/><span>voz<span class="dot">.</span> <small>studio</small></span></NuxtLink>
      <nav class="desktop-nav" :aria-label="ui('Navegación principal','Main navigation')">
        <a v-for="[hash, es, english] in links" :key="hash" :href="hash">{{ ui(es, english) }}</a>
      </nav>
      <div class="nav-actions">
        <NuxtLink class="desktop-nav" to="/acceder" no-prefetch>{{ ui('Iniciar sesión','Sign in') }}</NuxtLink>
        <NuxtLink class="cs-btn primary" to="/studio-preview" no-prefetch>{{ ui('Crear mi agente','Create my agent') }}<ArrowRight :size="16" aria-hidden="true"/></NuxtLink>
        <button class="cs-btn mobile-menu" type="button" :aria-label="ui('Abrir menú','Open menu')" @click="menu?.showModal()"><Menu :size="20" aria-hidden="true"/></button>
      </div>
    </header>
    <main class="cs-wrap">
      <section class="hero" aria-labelledby="hero-title">
        <div class="hero-copy">
          <div class="cs-kicker">{{ ui('De una idea a la primera prueba','From an idea to your first test') }}</div>
          <h1 id="hero-title">{{ ui('Tu agente de voz empieza con una conversación','Your voice agent starts with a conversation') }}</h1>
          <p>{{ ui('Describe cómo atiendes a tus clientes. Revisa un borrador de tu agente y escucha cómo podría empezar una llamada.', 'Describe how you serve customers. Review a draft and hear how a call could begin.') }}</p>
          <div class="hero-actions">
            <NuxtLink class="cs-btn primary" to="/studio-preview" no-prefetch>{{ ui('Crear mi agente','Create my agent') }}<ArrowRight :size="19" aria-hidden="true"/></NuxtLink>
            <a class="cs-btn" href="#demo"><Mic :size="17" aria-hidden="true"/>{{ ui('Escuchar una demo','Hear a demo') }}</a>
          </div>
        </div>
        <div class="hero-orb" @pointermove="tilt" @pointerleave="resetTilt"><ConversationOrb/></div>
      </section>
      <section id="demo" class="section">
        <h2>{{ ui('Así empieza una llamada','How a call could start') }}</h2>
        <ConversationTest compact/>
      </section>
      <section id="como-funciona" class="section">
        <h2>{{ ui('Del borrador a la prueba','From draft to test') }}</h2>
        <div class="bento">
          <article v-for="card in cards" :key="card.title[0]" class="capability" @pointermove="spot">
            <component :is="card.icon" :size="26" aria-hidden="true"/>
            <h3>{{ ui(card.title[0]!, card.title[1]!) }}</h3>
            <p>{{ ui(card.copy[0]!, card.copy[1]!) }}</p>
            <div class="sample cs-mono">{{ ui(card.sample[0]!, card.sample[1]!) }}</div>
          </article>
        </div>
      </section>
      <section id="integraciones" class="section">
        <h2>{{ ui('Integra solo lo que necesitas','Connect only what you need') }}</h2>
        <div class="connectors">
          <button v-for="item in connectors" :key="item.id" class="connector cs-btn" type="button" @click="openConnector(item,$event)"><span class="monogram">{{ item.id }}</span>{{ item.name }}<ChevronRight :size="16" aria-hidden="true"/></button>
        </div>
      </section>
      <section class="section comparison">
        <h2>{{ ui('Dos formas de empezar','Two ways to start') }}</h2>
        <div class="comparison-grid">
          <article><h3>{{ ui('Campo por campo','Field by field') }}</h3><p>{{ ui('Abre tu espacio y ajusta el saludo, las instrucciones, la voz y las herramientas en el editor.', 'Open your workspace and configure the greeting, instructions, voice and tools in the editor.') }}</p><NuxtLink to="/acceder" no-prefetch>{{ ui('Ir al editor','Open the editor') }} →</NuxtLink></article>
          <article><h3>{{ ui('Con una conversación','With a conversation') }}</h3><p>{{ ui('Describe el trabajo, revisa lo que propone el borrador y escucha una demo.', 'Describe the work, review the suggestions and play a demo.') }}</p><NuxtLink to="/studio-preview" no-prefetch>{{ ui('Empezar el borrador','Start a draft') }} →</NuxtLink></article>
        </div>
      </section>
      <section id="creditos" class="section credits">
        <div><h2>{{ ui('Créditos y uso','Credits and usage') }}</h2><p>{{ ui('La demo grabada no consume créditos. En tu espacio puedes consultar el saldo, las tarifas disponibles y los cargos de telefonía por separado.','The recording uses no credits. In your workspace you can check balance, available rates and separate telephony charges.') }}</p></div>
        <NuxtLink class="cs-btn primary" to="/studio-preview" no-prefetch>{{ ui('Crear mi agente','Create my agent') }}<ArrowRight :size="16" aria-hidden="true"/></NuxtLink>
      </section>
      <footer><NuxtLink to="/guia" no-prefetch>{{ ui('Guía de inicio','Quickstart') }}</NuxtLink><StudioPreferences/></footer>
    </main>
    <dialog ref="dialog" class="cs-dialog cs-glass" aria-labelledby="connector-title" @close="opener?.focus()">
      <h2 id="connector-title">{{ selected?.name }}</h2><p>{{ selected && ui(selected.es, selected.en) }}</p>
      <form method="dialog"><button autofocus class="cs-btn">{{ ui('Cerrar','Close') }}</button></form>
    </dialog>
    <dialog ref="menu" class="cs-dialog cs-glass" :aria-label="ui('Navegación principal','Main navigation')">
      <form method="dialog"><button autofocus class="cs-btn" :aria-label="ui('Cerrar menú','Close menu')"><X :size="20" aria-hidden="true"/></button></form>
      <nav class="sheet-nav">
        <a v-for="[hash,es,english] in links" :key="hash" :href="hash" @click="menu?.close()">{{ ui(es,english) }}</a>
        <NuxtLink to="/acceder" no-prefetch>{{ ui('Iniciar sesión','Sign in') }}</NuxtLink>
      </nav>
    </dialog>
  </div>
</template>
<style scoped>
.top{position:sticky;top:16px;z-index:3;display:flex;justify-content:space-between;align-items:center;gap:16px;padding:8px 10px 8px 18px;border-radius:16px}
.brand,.nav-actions,.top nav,.hero-actions{display:flex;gap:16px;align-items:center}
.brand{gap:8px;font-size:1.38rem;letter-spacing:-.06em;font-weight:800;white-space:nowrap}.brand svg,.dot{color:var(--accent)}.brand small{font-size:.8rem;letter-spacing:0;color:var(--muted);font-weight:500}
.top nav,.nav-actions>.desktop-nav{font-size:.875rem;color:var(--muted)}
.mobile-menu{display:none}
.hero{min-height:clamp(540px,70vh,820px);display:grid;grid-template-columns:minmax(0,5fr) minmax(0,7fr);align-items:center;gap:12px;padding-block:48px 24px}
.hero-copy{position:relative;z-index:1}
.hero h1{font-size:clamp(2.75rem,6.2vw,6rem);line-height:.98;letter-spacing:-.045em;margin:16px 0;font-weight:730;text-wrap:balance}
.hero p,.section p{color:var(--muted);max-width:56ch}.hero p{font-size:clamp(1rem,1.4vw,1.2rem);margin:24px 0}
.hero-actions{flex-wrap:wrap}.hero-orb{width:100%;max-width:700px;margin:auto}
.hero-orb :deep(.orb-plate){transform:perspective(980px) rotateX(var(--tilt-x,0deg)) rotateY(var(--tilt-y,0deg));transition:transform var(--card) var(--ease)}
.section{padding-block:36px;scroll-margin-top:90px}
.section h2{margin:0 0 20px;font-size:clamp(1.75rem,4vw,3.25rem);letter-spacing:-.03em;line-height:1.1}
.bento,.connectors{display:grid;gap:12px;grid-template-columns:repeat(4,minmax(0,1fr))}
.capability{position:relative;background:var(--surface-2);border:1px solid var(--edge);border-radius:14px;padding:24px;box-shadow:var(--card-shadow);overflow:hidden}
.capability::before{content:'';position:absolute;inset:0;pointer-events:none;background:radial-gradient(180px at var(--mx,50%) var(--my,50%),var(--ambient),transparent);opacity:0;transition:opacity var(--card) var(--ease)}
.capability:hover::before,.capability:focus-within::before{opacity:1}.capability svg{color:var(--accent)}
.capability h3{margin:12px 0 0}.sample{border-top:1px solid var(--edge);padding-top:12px;color:var(--muted);font-size:.8rem}
.connector{justify-content:flex-start;text-align:left}.connector>svg{margin-left:auto}.monogram{width:32px;height:32px;display:grid;place-items:center;background:var(--surface-3);border-radius:8px;font-size:.75rem}.connector:is(:hover,:focus-visible) .monogram{color:var(--accent)}
.comparison-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,260px),1fr));gap:12px}.comparison-grid article{padding:18px 22px;border:1px solid var(--edge);background:var(--surface-1);border-radius:14px}.comparison-grid h3{margin:0}.comparison-grid a{color:var(--accent);display:inline-flex;align-items:center;min-height:44px}
.credits{display:flex;align-items:center;justify-content:space-between;gap:20px;border-top:1px solid var(--edge);margin-top:20px}
footer{border-top:1px solid var(--edge);display:flex;align-items:center;justify-content:space-between;padding:16px 0 32px;color:var(--muted)}
.sheet-nav{display:grid}.sheet-nav a{padding:12px 0}
@media(max-width:1000px){.bento,.connectors{grid-template-columns:repeat(2,minmax(0,1fr))}.top>.desktop-nav{display:none}}
@media(max-width:800px){.hero{grid-template-columns:1fr;min-height:auto;gap:0}.hero-orb{max-width:360px}.hero h1{max-width:14ch}.nav-actions>.desktop-nav{display:none}.mobile-menu{display:inline-flex}.nav-actions{gap:6px}}
@media(max-width:480px){.top{padding:6px;top:8px;gap:6px}.top .cs-btn{padding:6px 8px;font-size:.78rem}.brand small{display:none}.brand{gap:4px}.brand svg{width:19px}.bento{grid-template-columns:1fr}.connector{font-size:.77rem;padding:8px}.credits{align-items:flex-start;flex-direction:column}}
</style>
