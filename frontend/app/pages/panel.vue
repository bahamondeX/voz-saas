<script setup lang="ts">
import { AudioLines, Bot, Clock3, Wallet, UserRound, Phone, ArrowUpRight, ExternalLink, RefreshCw, LoaderCircle, ShieldCheck, Users, X } from 'lucide-vue-next';
import { createAuthClient, type AuthUser } from '@oscarbahamonde/auth/core';
import { spanishVoiceDescription, spanishVoiceName } from '~/utils/voiceText';

type Profile = {
  business: string; assistant: string; segment: string; greeting: string; services: string;
  instructions: string; voiceId: string; timezone: string; language: string; hours: string; fallback: string;
};
type Connection = { id: string; name: string; description: string; available: boolean; connected: boolean };
type PhoneNumber = { number: string; status: string; monthlyCents: number;
  service: { mode: string | null; state: string; retainUntil: number | null; renewAt: number | null } };
type Quote = { quote: string; number: string; monthlyCents: number; minutePen: string; locality?: string; expires: number; includedInTrial?: boolean };
type Voice = { id: string; name: string; languages: { language: string; accent?: string; locale?: string }[]; previewUrl?: string };
type Rates = { minutePen: string; meteringEnabled: boolean; billingRule: string };
type Billing = {
  available: boolean; live: boolean; reason?: string;
  orders: { id: string; title: string; priceCents: number; status: string; created: number; checkoutUrl: string | null }[];
  entries: { id: string; kind: string; description: string; amountCents: number; created: number }[];
};
type State = {
  obAuth: boolean; user: { name: string; email: string; googleLinked: boolean; emailVerified: boolean };
  googleLoginReady: boolean; profile: Profile; workspaceId: string; agentReady: boolean; knowledgeReady: boolean;
  telephonyActive: boolean; activated: boolean; balancePenCents: number; rates: Rates;
  previewBudget?: { available: boolean; maxSeconds: number };
  promotion?: { status: string; remainingCents: number; remainingSeconds: number; expires: number } | null;
  connections: Connection[]; numbers: PhoneNumber[];
};
type Call = { id: string; summary: string; duration: number; created: number; status: string };
type Lead = { id: string; name: string; contact: string; reason: string };
type Action = { id: string; action: string; provider: string; title: string; email?: string; name?: string; message?: string; start?: string; end?: string; status: string };
type Tab = 'agente' | 'actividad' | 'costos' | 'cuenta' | 'avanzado';

const menu = [
  { id: 'agente', label: 'Mi agente', icon: Bot },
  { id: 'actividad', label: 'Actividad', icon: Clock3 },
  { id: 'costos', label: 'Saldo', icon: Wallet },
  { id: 'cuenta', label: 'Mi cuenta', icon: UserRound },
] as const;
const steps = ['Número', 'Configuración y voz', 'Archivos', 'Aplicaciones', 'Prueba web', 'Activación'];
const route = useRoute();
const tab = ref<Tab>('agente');
const step = ref(1);
const state = ref<State>();
const profile = ref<Profile>();
const identity = ref<AuthUser | null>(null);
const loading = ref(true);
const busy = ref('');
const notice = ref('');
const error = ref(false);
const draftStatus = ref('');
const actions = ref<Action[]>([]);
const calls = ref<Call[]>([]);
const leads = ref<Lead[]>([]);
const billing = ref<Billing>();
const amount = ref<number>(20);
const paymentConsent = ref(false);
const checkoutRequests = new Map<number, string>();
const area = ref('');
const contains = ref('');
const inventory = ref<Quote[]>([]);
const numberCursor = ref<string | null>(null);
const searched = ref(false);
const quote = ref<Quote>();
const consent = ref(false);
const tested = ref(false);
const voiceSearch = ref('');
const voiceLanguage = ref('es');
const voices = ref<Voice[]>([]);
const voiceCursor = ref<string | null>(null);
const selectedVoiceName = ref('');
const sample = ref<HTMLAudioElement>();
const playing = ref('');
let saveTimer: ReturnType<typeof setTimeout> | undefined;
let savedDraft = '';
let write = Promise.resolve();
let hydrated = false;

const heading = computed(() => menu.find(item => item.id === tab.value)?.label || 'Herramientas avanzadas');
const activeNumber = computed(() => state.value?.numbers.find(item => item.status === 'active'));
const service = computed(() => activeNumber.value?.service);
const dateLabel = (stamp:number) => new Date(stamp*1000).toLocaleDateString('es-PE',{timeZone:'America/Lima'});
const validAmount = computed(() => Number.isInteger(amount.value) && amount.value >= 20 && amount.value <= 5000);
const names = new Intl.DisplayNames(['es'], { type: 'language', fallback: 'none' });
const locales = new Intl.DisplayNames(['es'], { type: 'region', fallback: 'none' });
const soles = (cents: number) => new Intl.NumberFormat('es-PE', { style: 'currency', currency: 'PEN' }).format(cents / 100);
const minute = (rate: string) => new Intl.NumberFormat('es-PE', { style: 'currency', currency: 'PEN', maximumFractionDigits: 4 }).format(Number(rate));
const paymentStatus = (status: string) => ({ creating: 'Preparando', ready: 'Esperando pago', pending: 'Pendiente', rejected: 'Rechazado', cancelled: 'Cancelado', paid: 'Acreditado', reversed: 'Reembolso o disputa', review: 'En revisión' }[status] || 'En revisión');
const selectedQuoteKey = computed(() => state.value ? 'voz.selected-number.' + state.value.workspaceId : '');

function describeVoice(voice: Voice) {
  return voice.languages.map(({ language, accent, locale }) => {
    let localized = language;
    let region = '';
    try { localized = names.of(language) || language; } catch { /* provider may return a display label */ }
    try { const code = locale && new Intl.Locale(locale).region; region = code ? locales.of(code) || '' : ''; } catch { /* locale is optional */ }
    return [spanishVoiceDescription(localized), region || (accent ? spanishVoiceDescription(accent) : '')].filter(Boolean).join(' · ');
  }).filter((value, index, values) => values.indexOf(value) === index).join(' / ');
}

async function load() {
  state.value = await api<State>('state');
  if (hydrated) return;
  profile.value = { ...state.value.profile };
  savedDraft = JSON.stringify(profile.value);
  hydrated = true;
  if (selectedQuoteKey.value) {
    try {
      const selection: Quote = JSON.parse(sessionStorage.getItem(selectedQuoteKey.value) || 'null');
      if (selection && selection.expires > Date.now() / 1000) quote.value = selection;
    } catch { /* private browsing can disable storage */ }
  }
}

function selectNumber(value?: Quote) {
  quote.value = value;
  consent.value = false;
  try {
    if (value) sessionStorage.setItem(selectedQuoteKey.value, JSON.stringify(value));
    else sessionStorage.removeItem(selectedQuoteKey.value);
  } catch { /* selection still lives in the panel */ }
}

async function run(key: string, action: () => Promise<void>, success = '') {
  if (busy.value) return;
  busy.value = key;
  notice.value = '';
  error.value = false;
  try { await action(); if (success) notice.value = success; }
  catch (cause) { error.value = true; notice.value = (cause as Error).message; }
  finally { busy.value = ''; }
}

function saveDraft() {
  clearTimeout(saveTimer);
  write = write.catch(() => {}).then(async () => {
    const snapshot = JSON.stringify(profile.value);
    if (!profile.value || snapshot === savedDraft) return;
    draftStatus.value = 'Guardando…';
    try {
      await api('profile', { method: 'PUT', body: JSON.parse(snapshot) });
      savedDraft = snapshot;
      draftStatus.value = 'Borrador guardado';
    } catch (cause) {
      draftStatus.value = 'No se pudo guardar el borrador';
      throw cause;
    }
  });
  return write;
}

watch(profile, () => {
  if (!hydrated || JSON.stringify(profile.value) === savedDraft) return;
  tested.value = false;
  draftStatus.value = 'Cambios sin guardar';
  clearTimeout(saveTimer);
  saveTimer = setTimeout(() => { void saveDraft().catch(() => {}); }, 650);
}, { deep: true });
watch(amount, () => { paymentConsent.value = false; });

async function loadVoices(more = false) {
  const params = new URLSearchParams({ search: voiceSearch.value, language: voiceLanguage.value });
  if (more && voiceCursor.value) params.set('cursor', voiceCursor.value);
  const result = await api<{ voices: Voice[]; nextCursor: string | null }>('voices?' + params);
  voices.value = (more ? voices.value : []).concat(result.voices);
  voiceCursor.value = result.nextCursor;
  const selected = voices.value.find(voice => voice.id === profile.value?.voiceId);
  if (selected) selectedVoiceName.value = selected.name;
}

function chooseVoice(voice: Voice) {
  if (!profile.value) return;
  profile.value.voiceId = voice.id;
  selectedVoiceName.value = voice.name;
}

async function listen(voice: Voice) {
  sample.value?.pause();
  if (playing.value === voice.id) { playing.value = ''; return; }
  if (!voice.previewUrl) return;
  const audio = new Audio(voice.previewUrl);
  audio.onended = () => { if (playing.value === voice.id) playing.value = ''; };
  sample.value = audio;
  playing.value = voice.id;
  try { await audio.play(); }
  catch { playing.value = ''; throw new Error('No pudimos reproducir la muestra de esta voz.'); }
}

async function searchNumbers(more = false) {
  const params = new URLSearchParams({ area: area.value, country: 'US', contains: contains.value });
  if (!more) { inventory.value = []; numberCursor.value = null; searched.value = false; }
  if (more && numberCursor.value) params.set('cursor', numberCursor.value);
  const result = await api<{ numbers: Quote[]; nextCursor: string | null }>('numbers/search?' + params);
  inventory.value = [...new Map([...inventory.value, ...result.numbers].map(item => [item.number, item])).values()];
  numberCursor.value = result.nextCursor;
  searched.value = true;
}

async function loadActions() { actions.value = (await api<{ actions: Action[] }>('actions')).actions; }
async function approve(id: string) { await api('actions/' + encodeURIComponent(id) + '/execute', { body: { confirm: true } }); await loadActions(); }
async function reject(id: string) { await api('actions/' + encodeURIComponent(id), { method: 'DELETE' }); await loadActions(); }
async function refreshCalls() { calls.value = (await api<{ calls: Call[] }>('calls')).calls; }
async function refreshLeads() { leads.value = (await api<{ leads: Lead[] }>('leads')).leads; }
async function refreshActivity() { const results = await Promise.allSettled([refreshCalls(), refreshLeads()]); const failed = results.find(result => result.status === 'rejected'); if (failed?.status === 'rejected') throw failed.reason; }
async function loadBilling() { billing.value = await api<Billing>('billing'); await load(); }

async function checkout() {
  if (!validAmount.value || !paymentConsent.value || !billing.value?.available) return;
  const requestId = checkoutRequests.get(amount.value) || crypto.randomUUID();
  checkoutRequests.set(amount.value, requestId);
  const result = await api<{ url: string }>('billing/checkout', { body: { amountSoles: amount.value, requestId, confirm: true } });
  window.location.assign(result.url);
}

async function activate() {
  if (!consent.value || !profile.value?.voiceId || (!activeNumber.value && !quote.value)) return;
  if (quote.value && quote.value.expires <= Date.now() / 1000) throw new Error('La selección venció. Regresa a Número y actualiza la búsqueda.');
  if (!activeNumber.value && quote.value && !quote.value.includedInTrial && (state.value?.balancePenCents || 0) < quote.value.monthlyCents) {
    throw new Error('El saldo disponible no cubre el primer mes. Consulta Saldo para recargar.');
  }
  await saveDraft();
  await api('agent/publish', { body: {} });
  await api('knowledge/publish', { body: {} });
  if (!activeNumber.value && quote.value) await api('numbers/buy', { body: { quote: quote.value.quote, confirm: true, usePromotion: Boolean(quote.value.includedInTrial) } });
  selectNumber();
  await load();
}

async function logout() {
  await saveDraft().catch(() => {});
  if (state.value?.obAuth) await createAuthClient().logout();
  else await api('auth/logout', { body: {} });
  await navigateTo('/acceder');
}

function applyProductView(value: unknown) {
  const view = productView(value);
  if (!view) return;
  if (['herramientas', 'academia', 'documentos'].includes(view)) { tab.value = 'avanzado'; return; }
  const stepByView: Record<string, number> = { numeros: 1, asistente: 2, conocimiento: 3, conexiones: 4 };
  tab.value = 'agente';
  step.value = stepByView[view] || 1;
}

onMounted(async () => {
  try {
    await load();
    if (state.value?.obAuth) identity.value = await createAuthClient().getUser();
    if (activeNumber.value) step.value = 2;
    applyProductView(route.query.vista);
    if (route.query.billing) tab.value = 'costos';
    if (route.query.microsoft) tab.value = 'avanzado';
  } catch (cause) { error.value = true; notice.value = (cause as Error).message; }
  finally { loading.value = false; }
});
watch(() => route.query.vista, applyProductView);
watch(tab, async value => {
  if (value === 'actividad') await run('activity', refreshActivity);
  if (value === 'costos') await run('billing', loadBilling);
});
watch(step, async value => {
  if (value !== 2) { sample.value?.pause(); playing.value = ''; }
  if (value === 2 && !voices.value.length) await run('voices', loadVoices);
  if (value === 4) await run('actions', loadActions);
});
onBeforeUnmount(() => { clearTimeout(saveTimer); sample.value?.pause(); });
</script>
<template>
  <div class="app-shell">
    <aside class="sidebar">
      <NuxtLink to="/" class="wordmark"><AudioLines :size="27"/>voz<i>•</i></NuxtLink>
      <div class="workspace-switch"><span class="workspace-icon">{{ profile?.business[0] || 'V' }}</span><b>{{ profile?.business || 'Mi espacio' }}</b></div>
      <nav aria-label="Navegación principal">
        <button v-for="item in menu" :key="item.id" :class="{active: tab===item.id}" :aria-current="tab===item.id ? 'page' : undefined" @click="tab=item.id">
          <component :is="item.icon" :size="18"/><span>{{item.label}}</span>
        </button>
      </nav>
    </aside>
    <div class="app-main">
      <header class="app-header">
        <b>{{ heading }}</b>
        <div><span v-if="state" class="pilot-pill"><i/>{{ state.telephonyActive ? 'Telefonía activa' : 'En configuración' }}</span>
        <NuxtLink to="/" class="icon-link" aria-label="Ver página principal"><ExternalLink :size="17"/></NuxtLink></div>
      </header>
      <main class="panel-content">
        <div class="page-heading"><div><h1>{{ heading }}</h1><p v-if="tab==='agente'">Configura el asistente de tu negocio y pruébalo antes de activar llamadas.</p></div></div>
        <div v-if="loading" class="working" role="status"><LoaderCircle class="spin" :size="16"/> Abriendo tu espacio…</div>
        <div v-if="notice" :role="error?'alert':'status'" :class="['notice',{error}]"><span>{{notice}}</span><button aria-label="Cerrar aviso" @click="notice=''"><X :size="16"/></button></div>
        <div v-if="busy" class="working" role="status"><LoaderCircle class="spin" :size="15"/> Procesando…</div>

        <template v-if="tab==='agente' && profile && state">
          <nav class="agent-steps" aria-label="Pasos de configuración">
            <button v-for="(label, i) in steps" :key="label" class="button outline small" :aria-current="step===i+1?'step':undefined" @click="step=i+1">{{i+1}}. {{label}}</button>
          </nav>
          <section v-if="step===1" class="card form-card">
            <h2>Elige tu número</h2>
            <p v-if="state.promotion?.status==='eligible'">Tu oferta de bienvenida incluye un número elegible y hasta {{state.promotion.remainingSeconds/60}} minutos de conversación.</p>
            <p v-if="state.promotion?.status==='active'">La oferta incluye {{state.promotion.remainingSeconds}} segundos disponibles.</p>
            <template v-if="activeNumber">
              <p>Tu número es <b>{{ activeNumber.number }}</b>.</p>
              <p v-if="service?.retainUntil">Puedes conservarlo con una recarga confirmada hasta el {{dateLabel(service.retainUntil)}}. <button class="text-link" @click="tab='costos'">Ver saldo</button></p>
              <p v-if="service?.state==='releasing'">Twilio está confirmando la liberación del número.</p>
            </template>
            <template v-else>
              <p>Explora números con voz. La selección se guarda en este navegador hasta que venza la búsqueda.</p>
              <form class="field-grid inventory-form" @submit.prevent="run('numbers',searchNumbers)">
                <label class="field"><span>País</span><select aria-label="País"><option value="US">🇺🇸 Estados Unidos (+1)</option></select></label>
                <label class="field"><span>Código de área</span><input v-model.trim="area" inputmode="numeric" pattern="[2-9][0-9]{2}" placeholder="415" maxlength="3"/></label>
                <label class="field"><span>Contiene estos dígitos</span><input v-model.trim="contains" inputmode="numeric" pattern="[0-9]{2,10}" maxlength="10"/></label>
                <button class="button primary" :disabled="!!busy">Buscar números</button>
              </form>
              <p v-if="searched && !inventory.length">No hay números para esta búsqueda. Prueba otro código de área.</p>
              <article v-for="item in inventory" :key="item.number" class="number-row">
                <div><b>{{item.number}}</b><small>{{item.locality || 'Estados Unidos'}} · {{soles(item.monthlyCents)}} al mes · {{minute(item.minutePen)}} por minuto</small></div>
                <span v-if="item.includedInTrial" class="status">Incluido en la prueba</span>
                <button class="button outline small" type="button" :aria-pressed="quote?.number===item.number" @click="selectNumber(item)">{{quote?.number===item.number?'Seleccionado':'Elegir'}}</button>
              </article>
              <button v-if="numberCursor" class="button outline small" :disabled="!!busy" @click="run('numbers',()=>searchNumbers(true))">Cargar más números</button>
              <p v-if="quote" role="status">Seleccionaste {{quote.number}}. Confirmarás la activación después de probar el agente.</p>
            </template>
          </section>

          <section v-if="step===2" class="card form-card">
            <div class="card-heading"><h2>Configura tu agente</h2><span role="status" class="micro">{{draftStatus}}</span></div>
            <div class="field-grid">
              <label class="field"><span>Nombre del negocio</span><input v-model="profile.business" maxlength="120" required/></label>
              <label class="field"><span>Nombre del asistente</span><input v-model="profile.assistant" maxlength="80" required/></label>
              <label class="field"><span>A qué se dedica tu negocio</span><input v-model="profile.segment" maxlength="80"/></label>
              <label class="field"><span>Idioma del agente</span><select v-model="profile.language"><option value="es">Español</option><option value="en">Inglés</option><option value="pt">Portugués</option></select></label>
              <label class="field"><span>Horario</span><input v-model="profile.hours" maxlength="1000" placeholder="Lunes a viernes, 9:00 a 18:00"/></label>
              <label class="field"><span>Zona horaria</span><input v-model.trim="profile.timezone" maxlength="80" placeholder="America/Lima"/></label>
            </div>
            <label class="field"><span>Saludo</span><textarea v-model="profile.greeting" maxlength="600" rows="2" required/></label>
            <label class="field"><span>Información de tu negocio</span><textarea v-model="profile.services" maxlength="24000" rows="3"/></label>
            <label class="field"><span>Instrucciones</span><textarea v-model="profile.instructions" maxlength="8000" rows="3"/></label>
            <label class="field"><span>Qué hacer si no sabe responder</span><input v-model="profile.fallback" maxlength="1000"/></label>

            <h3>Voz del agente</h3>
            <p v-if="profile.voiceId" role="status">Voz elegida<span v-if="selectedVoiceName"> · {{spanishVoiceName(selectedVoiceName)}}</span></p>
            <form class="field-grid inventory-form" @submit.prevent="run('voices',loadVoices)">
              <label class="field"><span>Nombre de voz</span><input v-model="voiceSearch" maxlength="120" type="search"/></label>
              <label class="field"><span>Idioma del catálogo</span><select v-model="voiceLanguage"><option value="es">Español</option><option value="en">Inglés</option><option value="pt">Portugués</option><option value="">Todos</option></select></label>
              <button class="button outline" :disabled="!!busy">Buscar voces</button>
            </form>
            <p v-if="!voices.length && !busy">No hay voces para mostrar con estos filtros.</p>
            <article v-for="voice in voices" :key="voice.id" class="number-row">
              <div><b>{{spanishVoiceName(voice.name)}}</b><small>{{describeVoice(voice) || 'Idioma sin etiqueta'}}</small></div>
              <div class="inline-actions">
                <button v-if="voice.previewUrl" class="button outline small" @click="run('sample',()=>listen(voice))">{{playing===voice.id?'Pausar':'Oír muestra'}}</button>
                <button class="button outline small" :aria-pressed="profile.voiceId===voice.id" @click="chooseVoice(voice)">{{profile.voiceId===voice.id?'Elegida':'Elegir voz'}}</button>
              </div>
            </article>
            <button v-if="voiceCursor" class="button outline small" :disabled="!!busy" @click="run('voices',()=>loadVoices(true))">Cargar más voces</button>
            <button v-if="draftStatus==='No se pudo guardar el borrador'" class="button outline small" @click="run('save',saveDraft)">Reintentar guardado</button>
          </section>
          <section v-if="step===3" class="card form-card"><KnowledgeFiles @changed="tested=false"/></section>
          <template v-if="tab==='agente' && step===4"><section v-if="state?.googleLoginReady" class="card form-card" style="margin-bottom:24px"><div class="text-between"><div><h3>Tu acceso a VOZ</h3><p>{{state.user.googleLinked?'Tu acceso con Google está vinculado.':'Vincula tu cuenta de Google para entrar sin escribir tu contraseña.'}}</p></div><a v-if="!state.user.googleLinked" href="/api/v1/oauth/google-link/start" class="button outline">Vincular acceso con Google</a><span v-else class="status">Google vinculado</span></div></section><section class="card form-card" v-if="actions.length" style="margin-bottom:24px"><div class="card-heading"><h3>Solicitudes para tu aprobación</h3><span class="status pending">{{actions.length}} pendientes</span></div><p>Revisa los datos antes de enviar el correo, crear la cita o registrar el contacto.</p><article v-for="a in actions" :key="a.id" class="approval-card"><div class="text-between"><b>{{{meeting:'Crear cita',email:'Enviar correo',contact:'Crear contacto'}[a.action]||a.action}} · {{a.provider}}</b><span class="status pending">{{a.status==='executing'?'Revisión necesaria':'Pendiente'}}</span></div><h4>{{a.title||a.name}}</h4><p v-if="a.email">Para: {{a.email}}</p><p v-if="a.start">{{a.start}} → {{a.end}}</p><p style="white-space:pre-wrap">{{a.message}}</p><div class="inline-actions"><button class="button primary small" :disabled="!!busy||a.status!=='approval'" @click="run('approve',async()=>approve(a.id),'Solicitud ejecutada.')">Confirmar y ejecutar</button><button class="button outline small" :disabled="!!busy||a.status!=='approval'" @click="run('reject',async()=>reject(a.id),'Solicitud descartada.')">Descartar</button></div></article></section><div class="info-strip"><ShieldCheck :size="18"/><p>Conecta solo lo que necesitas. El agente puede consultar disponibilidad y preparar solicitudes; tú apruebas las citas, los correos y los contactos antes de ejecutarlos.</p></div><div class="integration-grid"><section v-for="(c,i) in state?.connections" :key="c.id" class="card integration-card"><div class="text-between"><span class="integration-logo" :style="{background:['#4285f4','#db4a3b','#0078d4','#ff7a59'][i]}">{{['31','M','O','H'][i]}}</span><span :class="['status',{pending:!c.available}]">{{c.connected?'Conectado':c.available?'Disponible':'Configuración pendiente'}}</span></div><h3>{{c.name}}</h3><p>{{c.description}}</p><a v-if="c.available&&!c.connected" class="button outline full" :href="'/api/v1/oauth/'+c.id+'/start'">Conectar con {{c.name}} <ArrowUpRight :size="15"/></a><button v-else-if="c.connected" class="button outline full" :disabled="!!busy" @click="run('disconnect',async()=>{await api('connections/'+c.id,{method:'DELETE'});await load();},'Acceso de VOZ retirado. Puedes revocarlo también desde el proveedor.')">Desconectar</button></section></div></template>

          <VozAppCatalog v-if="step===4" @changed="tested=false"/>
          <AgentPreview v-if="step===5" :profile="profile"
            :calendar-available="state.connections.some(c=>c.id==='calendar'&&c.connected)"
            :budget-available="state.previewBudget?.available" :max-seconds="state.previewBudget?.maxSeconds"
            @completed="tested=true"/>
          <section v-if="step===6" class="card form-card">
            <h2>{{ activeNumber ? 'Actualizar agente' : 'Activar llamadas' }}</h2>
            <p v-if="!profile.voiceId">Elige una voz para continuar.</p>
            <p v-if="!tested">Puedes escuchar primero al agente en Prueba web.</p>
            <p v-if="activeNumber">{{activeNumber.number}} seguirá conectado al asistente de este espacio.</p>
            <p v-else-if="quote">{{quote.number}} · {{soles(quote.monthlyCents)}} al mes · {{minute(quote.minutePen)}} por minuto.</p>
            <p v-else>Selecciona un número para continuar.</p>
            <p v-if="quote && !quote.includedInTrial && state.balancePenCents < quote.monthlyCents">Tu saldo disponible es {{soles(state.balancePenCents)}}. <button type="button" class="text-link" @click="tab='costos'">Ver saldo</button></p>
            <label class="consent"><input v-model="consent" type="checkbox"/><span>{{activeNumber?'Confirmo actualizar el agente que atiende mi número.':quote?.includedInTrial?'Confirmo activar el número con la oferta de bienvenida. Su vigencia termina en la fecha indicada en Saldo.':'Confirmo activar el número elegido y aplicar el alquiler al saldo de mi espacio.'}}</span></label>
            <button class="button primary" :disabled="!consent || !profile.voiceId || (!activeNumber&&!quote) || !!busy || (!!quote&&!quote.includedInTrial&&state.balancePenCents<quote.monthlyCents)" @click="run('activate',activate,'Tu configuración está publicada.')">{{activeNumber?'Publicar cambios':'Confirmar activación'}}</button>
          </section>
          <nav class="journey-controls" aria-label="Avanzar en la configuración">
            <button v-if="step>1" class="button outline" @click="step--">Anterior</button>
            <button v-if="step<steps.length" class="button primary" @click="step++">Continuar</button>
          </nav>
        </template>

        <section v-if="tab==='actividad'" class="card form-card"><div class="card-heading"><h3>Historial del asistente</h3><button class="button outline small" :disabled="!!busy" @click="run('calls',refreshCalls)"><RefreshCw :size="14"/> Actualizar</button></div><div v-if="!calls.length" class="empty-state roomy"><span class="square-icon"><Clock3 :size="27"/></span><h3>Cada conversación cuenta.</h3><p>Publica tu asistente y realiza una llamada.<br/>Aquí verás el resultado de cada conversación.</p></div><div class="calls-list"><div v-for="c in calls" :key="c.id"><span class="call-icon"><Phone :size="17"/></span><div><b>{{c.summary}}</b><small>{{new Date(c.created*1000).toLocaleString('es-PE',{timeZone:'America/Lima'})}}</small></div><span>{{c.duration}} s</span><span class="status">{{c.status}}</span></div></div></section>
<section v-if="tab==='actividad'" class="card form-card"><div class="card-heading"><h3>Tus próximas oportunidades</h3><span class="status">{{leads.length}} contactos</span></div><div v-if="!leads.length" class="empty-state roomy"><Users :size="30"/><h3>Las buenas conversaciones dejan huella.</h3><p>Los contactos capturados por tu asistente aparecerán aquí.</p></div><div v-for="l in leads" :key="l.id" class="received-call"><b>{{l.name}}</b><p>{{l.reason}}</p><small>{{l.contact}}</small></div></section>


        <template v-if="tab==='costos' && state">
          <div class="two-columns">
            <section class="card form-card">
              <h2>Tu saldo</h2>
              <div class="cost-row"><b>Saldo recargado</b><span>{{soles(state.balancePenCents)}}</span></div>
              <div class="cost-row"><b>Crédito promocional</b><span>{{soles(state.promotion?.remainingCents || 0)}}</span></div>
              <p v-if="state.promotion?.remainingCents" class="micro">Los minutos gratuitos vencen el {{dateLabel(state.promotion.expires)}}.</p>
              <p v-if="service?.retainUntil">Recarga antes del {{dateLabel(service.retainUntil)}} para conservar {{activeNumber?.number}}.</p>
              <p v-if="service?.renewAt">Próxima renovación del mismo número: {{dateLabel(service.renewAt)}}.</p>
              <p v-if="service?.state==='suspended'">Llamadas en pausa. El número se sigue conservando.</p>
              <p v-if="service?.state==='releasing'">La liberación del número está en confirmación.</p>
              <p v-if="state.numbers.some(n=>n.status==='trial-released') && !activeNumber">Twilio confirmó la liberación de tu número anterior.</p>
              <div class="cost-row"><b>Prueba web</b><span>{{state.previewBudget?.available ? 'Hasta '+state.previewBudget.maxSeconds+' s' : 'Cuota no disponible'}}</span></div>
              <div class="cost-row"><b>Tarifa por minuto</b><span>{{minute(state.rates.minutePen)}}</span></div>
              <div v-if="activeNumber" class="cost-row"><b>Alquiler mensual</b><span>{{soles(activeNumber.monthlyCents)}}</span></div>
              <p class="micro">{{state.rates.billingRule}}</p>
              <button class="button outline small" :disabled="!!busy" @click="run('billing',loadBilling)">Actualizar saldo</button>
            </section>
            <section class="card form-card">
              <h2>Recargar saldo</h2>
              <p v-if="state.promotion?.remainingCents">Tienes crédito de bienvenida disponible.</p>
              <p v-else-if="!billing">Consultando disponibilidad de recargas…</p>
              <p v-else-if="billing.reason==='email_verification'">Verifica tu correo con OB Auth para recargar.</p>
              <p v-else-if="!billing.available">VOZ debe completar la configuración de recargas.</p>
              <form v-else @submit.prevent="run('checkout',checkout)">
                <p>Haz un pago único desde S/ 20 en Mercado Pago.</p>
                <p v-if="!billing.live">Entorno de prueba. Usa los datos de prueba de Mercado Pago.</p>
                <label class="field"><span>Importe en soles</span><input v-model.number="amount" type="number" min="20" max="5000" step="1" required/></label>
                <label class="consent"><input v-model="paymentConsent" type="checkbox"/><span>Confirmo continuar al pago de {{validAmount?soles(amount*100):'la recarga'}}.</span></label>
                <button class="button primary" :disabled="!validAmount || !paymentConsent || !!busy">Continuar a Mercado Pago</button>
              </form>
            </section>
          </div>
          <section class="card form-card">
            <h2>Recargas y movimientos</h2>
            <p v-if="!billing?.orders.length && !billing?.entries.length">Todavía no hay movimientos.</p>
            <article v-for="order in billing?.orders" :key="order.id" class="number-row">
              <b>{{order.title}} · {{soles(order.priceCents)}}</b><span class="status">{{paymentStatus(order.status)}}</span>
              <a v-if="order.checkoutUrl" class="button outline small" :href="order.checkoutUrl">Continuar pago</a>
            </article>
            <article v-for="entry in billing?.entries" :key="entry.id" class="number-row"><b>{{entry.description}}</b><span>{{soles(entry.amountCents)}}</span></article>
          </section>
        </template>

        <section v-if="tab==='cuenta' && state" class="card form-card">
          <h2>{{state.user.name}}</h2>
          <p>{{identity?.email || state.user.email}}</p>
          <p v-if="state.obAuth && state.user.emailVerified">Correo confirmado por OB Auth</p>
          <p v-else-if="state.obAuth">Verifica tu correo en OB Auth y vuelve a iniciar sesión.</p>
          <div class="inline-actions"><button class="button outline" :disabled="!!busy" @click="run('logout',logout)">Cerrar sesión</button><button class="button outline" @click="tab='avanzado'">Herramientas avanzadas</button></div>
        </section>
        <VozCommerce v-if="tab==='avanzado' && state"/>
      </main>
    </div>
  </div>
</template>
<style scoped>
.agent-steps{display:flex;gap:.55rem;flex-wrap:wrap;margin-bottom:1.25rem}
.agent-steps [aria-current], [aria-pressed=true]{background:#e7efde;border-color:#66854e;color:#24472f}
.inventory-form{margin:1rem 0;align-items:center}
.inventory-form button{justify-self:start}
.journey-controls{display:flex;justify-content:flex-end;gap:.75rem;margin-top:1.25rem}
.panel-content>.card,.panel-content>.two-columns{margin-bottom:1rem}
.number-row .inline-actions{flex-wrap:wrap}
@media(max-width:750px){
  .app-main{margin-left:0;width:100%;min-width:0}
  .panel-content{padding-bottom:calc(5rem + env(safe-area-inset-bottom))}
  .sidebar{inset:auto 0 0;width:100%;height:auto;padding:.4rem max(.5rem,env(safe-area-inset-right)) calc(.4rem + env(safe-area-inset-bottom));display:block}
  .sidebar>.wordmark,.sidebar>.workspace-switch{display:none}
  .sidebar nav{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:.25rem}
  .sidebar nav button{display:flex;flex-direction:column;justify-content:center;align-items:center;gap:.25rem;font-size:.73rem;line-height:1.2;padding:.5rem .25rem;width:100%;min-height:3rem}
  .sidebar nav button span{display:inline}
  .agent-steps{display:grid;grid-template-columns:repeat(2,minmax(0,1fr))}
  .agent-steps button{white-space:normal;text-align:center;line-height:1.25;min-height:2.65rem;padding:.45rem .3rem}
  .number-row{flex-wrap:wrap}
  .number-row>div:first-child{min-width:50%}
}
</style>
