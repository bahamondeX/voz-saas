<script setup lang="ts">
import { AudioLines, Bot, Clock3, Wallet, UserRound, Phone, ExternalLink, RefreshCw, LoaderCircle, ShieldCheck, Users, X, Mic, Volume2, Plug } from 'lucide-vue-next';
import { createAuthClient, type AuthUser } from '@oscarbahamonde/auth/core';
import { languageLabel, languageName, matchingVoiceVariants, preferredVoiceVariant, voiceDescription, voicePreviewUrl, type CatalogVoice, type VoiceLanguage } from '~/utils/voiceText';
import { trapDialogFocus } from '~/utils/dialogFocus';
import { claimHandoff, forWorkspace, handoffKey, type Handoff } from '~/utils/conversationHandoff';
import { calendarFits, suggestDraft } from '~/utils/conversationPreview';

type Profile = {
  ignoreAcknowledgements?:boolean; reviewNumber?:string; model?: string; turnPace?: string; calendarRead?: boolean; allowMeeting?: boolean; allowMail?: boolean;
  business: string; assistant: string; segment: string; greeting: string; services: string;
  instructions: string; voiceId: string; timezone: string; language: string; hours: string; fallback: string;
};
type Connection = { id: string; name: string; description: string; available: boolean; canPreview?: boolean; canBook?:boolean; canNotify?:boolean; tokenExpired?: boolean; connected: boolean };
type PhoneNumber = { number: string; status: string; monthlyCents: number;
  service: { mode: string | null; state: string; retainUntil: number | null; renewAt: number | null } };
type Quote = { quote: string; number: string; monthlyCents: number; minutePen: string; locality?: string;
  expires: number; includedInTrial?: boolean; chargeTodayCents?: number; estimatedRenewAt?: number };
type CatalogView = 'voices' | 'numbers' | 'confirm';
type Estimate = {
  asOf: number; direction: 'inbound'; region: 'US'; calls: [number, number];
  minutesPerCall: number; minutes: [number, number]; amountCents: [number, number];
};
type Rates = { minutePen: string; meteringEnabled: boolean; billingRule: string; estimate?: Estimate | null };
type Billing = {
  available: boolean; live: boolean; reason?: string;
  recordedUsage?: { seconds: number; chargedCents: number };
  orders: { id: string; title: string; priceCents: number; status: string; created: number; checkoutUrl: string | null }[];
  entries: { id: string; kind: string; description: string; amountCents: number; created: number }[];
};
type State = {
  obAuth: boolean; user: { name: string; email: string; googleLinked: boolean; emailVerified: boolean };
  canPublish?:boolean; calendarFixture?:boolean; driveFixture?:boolean; notionFixture?:boolean; zendeskFixture?:boolean; voiceZendeskFixture?:boolean; voiceNotionFixture?:boolean; composerDelivery?:boolean; voiceCalendarMoveFixture?:boolean; woocommerceFixture?:boolean; shopifyFixture?:boolean; hubspotFixture?:boolean; gmailDraftFixture?:boolean; slackDraftFixture?:boolean; deliveryRehearsalFixtures?:('gmail'|'slack')[]; workspaceLab?:boolean; b2bLab?:boolean; retailLab?:boolean; crmLab?:boolean; studioSimulation?:boolean; platformReady?:boolean; studioModels?:string[]; draftVersion?:number; googleLoginReady: boolean; profile: Profile; workspaceId: string; agentReady: boolean; knowledgeReady: boolean;
  telephonyActive: boolean; activated: boolean; balancePenCents: number; rates: Rates;
  previewBudget?: { available: boolean; maxSeconds: number; reason?:string };
  promotion?: { status: string; remainingCents: number; remainingSeconds: number; expires: number } | null;
  connections: Connection[]; numbers: PhoneNumber[];
};
type Call = { id: string; summary: string; duration: number; created: number; status: string };
type Lead = { id: string; name: string; contact: string; reason: string };
type Action = { id: string; revision?: string; action: string; provider: string; title: string; email?: string; name?: string; message?: string; start?: string; end?: string; status: string };
type Tab = 'agente' | 'actividad' | 'costos' | 'cuenta' | 'avanzado';

const { t } = useStudioPreferences();
const menu = [
  { id: 'agente', label: 'Agentes', icon: Bot, step: 2 },
  { id: 'agente', label: 'Pruebas', icon: Mic, step: 5 },
  { id: 'agente', label: 'Conexiones', icon: Plug, step: 4 },
  { id: 'costos', label: 'Uso', icon: Wallet, step: null },
  { id: 'actividad', label: 'Actividad', icon: Clock3, step: null },
  { id: 'cuenta', label: 'Mi cuenta', icon: UserRound, step: null },
] as const;
const journey = [{id:2,title:'Configurar'},{id:5,title:'Probar'},{id:6,title:'Activar'}];
const configurationTabs = [{id:2,title:'Borrador'},{id:3,title:'Archivos'},{id:4,title:'Herramientas'},{id:1,title:'Números'}];
const googleLab=ref<{editProposal:()=>void}>();
const composer=ref<{selectVoice:(voice:CatalogVoice)=>void;begin:()=>Promise<void>}>();
async function beginCreation(){step.value=2;await nextTick();await composer.value?.begin();}
const revision=ref(0), locked=ref(false), conflict=ref(false);
const route = useRoute();
const tab = ref<Tab>('agente');
const step = ref(2);
const journeyTab = computed(() => step.value === 5 || step.value === 6 ? step.value : 2);
function navigateTabs(event: KeyboardEvent, tabs: { id: number }[], active: number, prefix: string) {
  const index = tabs.findIndex(item => item.id === active);
  const keys = ['ArrowLeft', 'ArrowRight', 'Home', 'End'];
  const key = keys.indexOf(event.key);
  if (key === -1 || index === -1) return;
  event.preventDefault();
  const indices = [(index - 1 + tabs.length) % tabs.length, (index + 1) % tabs.length, 0, tabs.length - 1];
  const target = tabs[indices[key] ?? index];
  if (!target) return;
  step.value = target.id;
  nextTick(() => document.getElementById(prefix + target.id)?.focus());
}
const state = ref<State>();
const stagedHandoff = ref<Handoff>();
const handoffCalendar = ref(false);
const profile = ref<Profile>();
const identity = ref<AuthUser | null>(null);
const loading = ref(true);
const busy = ref('');
const notice = ref('');
const error = ref(false);
const draftStatus = ref('');
const calendarInvitation=ref<Record<string,boolean>>({});
const actions = ref<Action[]>([]);
const calls = ref<Call[]>([]);
const leads = ref<Lead[]>([]);
const callFilter=ref('');
const callWindow=computed(()=>calls.value.filter(c=>[c.summary,c.status].join(' ').toLocaleLowerCase('es').includes(callFilter.value.trim().toLocaleLowerCase('es'))));
const billing = ref<Billing>();
const visibleBillingOrders = computed(() => (billing.value?.orders ?? []).filter(order =>
  !(order.title.trim().toLocaleLowerCase('es') === 'voz inicio' && order.priceCents === 4000
    && ['creating', 'ready', 'pending'].includes(order.status)),
));
const accountInitials = computed(() => (state.value?.user.name || '?').trim().split(/\s+/).slice(0, 2)
  .map(part => Array.from(part)[0]?.toUpperCase()).join('') || '?');
const accountAvatarHue = computed(() => Array.from(identity.value?.sub ?? state.value?.user.email ?? 'voz')
  .reduce((hue, character) => (hue * 31 + character.codePointAt(0)!) % 360, 0));
const amount = ref<number>(20);
const paymentConsent = ref(false);
const checkoutRequests = new Map<number, string>();
const area = ref('');
const contains = ref('');
let numberFilters = { area: '', contains: '' };
const quote = ref<Quote>();
const needsQuoteRefresh = ref(false);
watch(quote, (selection, _, onCleanup) => {
  const remaining = selection ? selection.expires * 1000 - Date.now() : 0;
  needsQuoteRefresh.value = Boolean(selection && remaining <= 0);
  if (remaining > 0 && remaining <= 2147483647) {
    const timer = setTimeout(() => { needsQuoteRefresh.value = true; }, remaining);
    onCleanup(() => clearTimeout(timer));
  }
}, { flush: 'sync' });
const consent = ref(false);
const tested = ref(false);
const voiceSearch = ref('');
let voiceFilters = { search: '', language: '' };
let voiceSearchTimer: ReturnType<typeof setTimeout> | undefined;
const voiceLanguage = ref('');
const voiceLanguages = ref<string[]>([]);
const previewVariants = ref<Record<string, VoiceLanguage>>({});
const previewVariant = (voice: CatalogVoice) => preferredVoiceVariant(voice, voiceLanguage.value, previewVariants.value[voice.id]);
function shownVoiceLanguages(voice: CatalogVoice) {
  if (!voiceLanguage.value) return voice.languages;
  const primary = previewVariant(voice);
  return primary ? [primary, ...matchingVoiceVariants(voice, voiceLanguage.value).filter(item => item !== primary)] : [];
}
const sampleSource = (voice: CatalogVoice) => voicePreviewUrl(voice, voiceLanguage.value, previewVariants.value[voice.id]);
const selectedVoice = ref<CatalogVoice>();
const sample = shallowRef<HTMLAudioElement>();
const playing = ref('');
const sampleIsPlaying = ref(false);
const sampleWaveBars = [24, 47, 70, 92, 57, 77, 36, 54, 22];
const sampleError = ref('');
const reviewingVoice = ref(false);
const catalogView = ref<CatalogView>('voices');
const catalogDialog = ref<HTMLDialogElement>();
const catalogTitle = ref<HTMLElement>();
const catalogBody = ref<HTMLElement>();
const purchaseError = ref('');
const unavailableNumbers = ref(new Set<string>());
let catalogTrigger: HTMLElement | null = null;

const voiceCatalog = useCursorCatalog<CatalogVoice>(async (cursor, signal) => {
  const params = new URLSearchParams(voiceFilters);
  if (cursor) params.set('cursor', cursor);
  const data = await api<{ voices: CatalogVoice[]; languages?: string[]; nextCursor: string | null }>('voices?' + params, { signal });
  if (!signal.aborted && data.languages) voiceLanguages.value = data.languages;
  return { items: data.voices, nextCursor: data.nextCursor };
});
const numberCatalog = useCursorCatalog<Quote>(async (cursor, signal) => {
  const params = new URLSearchParams({ country: 'US', ...numberFilters });
  if (cursor) params.set('cursor', cursor);
  const data = await api<{ numbers: Quote[]; nextCursor: string | null }>('numbers/search?' + params, { signal });
  return { items: data.numbers, nextCursor: data.nextCursor };
});
const visibleCatalog = computed(() => catalogView.value === 'voices' ? voiceCatalog : numberCatalog);
watch(() => [catalogView.value, visibleCatalog.value.pageNumber.value], () => { if (catalogBody.value) catalogBody.value.scrollTop = 0; });
let saveTimer: ReturnType<typeof setTimeout> | undefined;
function cacheDraft(snapshot?:string) {
  if (!state.value) return;
  const key='voz.studio.edits.'+state.value.workspaceId;
  try {
    if (snapshot) sessionStorage.setItem(key,JSON.stringify({baseVersion:revision.value,profile:JSON.parse(snapshot)}));
    else sessionStorage.removeItem(key);
  } catch { /* Autosave still works if browser storage is unavailable. */ }
}
let savedDraft = '';
let write = Promise.resolve();
let hydrated = false;

const activeMenu = computed(() => menu.find(item => (
  item.id === tab.value && (item.step === null || item.step === step.value)
)) ?? menu.find(item => item.id === tab.value));
const heading = computed(() => t(activeMenu.value?.label || 'Herramientas avanzadas'));
function openSection(item: typeof menu[number]) {
  tab.value = item.id;
  if (item.step !== null) step.value = item.step;
}
const activeNumber = computed(() => {
  const active = state.value?.numbers.filter(item=>item.status==='active') || [];
  return active.find(item=>item.number===profile.value?.reviewNumber) || active[0];
});
const toolDefinitions = [
  {key:'calendarRead', label:'Consultar disponibilidad', flag:'canPreview'},
  {key:'allowMeeting', label:'Preparar citas para aprobación', flag:'canBook'},
  {key:'allowMail', label:'Preparar correos para aprobación', flag:'canNotify'},
] as const;
const capabilities = computed(() => toolDefinitions.map(tool => ({
  ...tool, available:!!state.value?.connections.some(c=>!c.tokenExpired && c[tool.flag])
})));
const service = computed(() => activeNumber.value?.service);
const dateTimeLabel = (stamp: number) => new Intl.DateTimeFormat('es-PE', {
  dateStyle: 'medium', timeStyle: 'short', timeZone: 'America/Lima',
}).format(stamp * 1000);
const dateLabel = (stamp:number) => new Date(stamp*1000).toLocaleDateString('es-PE',{timeZone:'America/Lima'});
const validAmount = computed(() => Number.isInteger(amount.value) && amount.value >= 20 && amount.value <= 5000);
const soles = (cents: number) => new Intl.NumberFormat('es-PE', { style: 'currency', currency: 'PEN' }).format(cents / 100);
const minute = (rate: string) => new Intl.NumberFormat('es-PE', { style: 'currency', currency: 'PEN', maximumFractionDigits: 4 }).format(Number(rate));
const paymentStatus = (status: string) => ({ creating: 'Preparando', ready: 'Esperando pago', pending: 'Pendiente', rejected: 'Rechazado', cancelled: 'Cancelado', paid: 'Acreditado', reversed: 'Reembolso o disputa', review: 'En revisión' }[status] || 'En revisión');
const selectedQuoteKey = computed(() => state.value ? 'voz.selected-number.' + state.value.workspaceId : '');

const chargeToday = computed(() => quote.value?.chargeTodayCents ??
  (quote.value?.includedInTrial ? 0 : quote.value?.monthlyCents || 0));
const shortfall = computed(() => Math.max(0, chargeToday.value - (state.value?.balancePenCents || 0)));
const phoneDisplay = (number: string) => number.replace(/^\+1(\d{3})(\d{3})(\d{4})$/, '+1 ($1) $2-$3');

async function load() {
  state.value = await api<State>('state');
  if (hydrated) return;
  profile.value = { ...state.value.profile };
  revision.value = state.value.draftVersion ?? 0;
  savedDraft = JSON.stringify(profile.value);
  try {
    const local=JSON.parse(sessionStorage.getItem('voz.studio.edits.'+state.value.workspaceId)||'null');
    if(local?.profile && JSON.stringify(local.profile)!==savedDraft){
      profile.value={...state.value.profile,...local.profile};
      conflict.value=local.baseVersion!==revision.value;
      if(conflict.value) revision.value=local.baseVersion;
      draftStatus.value=conflict.value?'Otra pestaña cambió el borrador. Revisa la versión guardada.':'Recuperando cambios…';
      if(!conflict.value) saveTimer=setTimeout(()=>{void saveDraft().catch(()=>{});},100);
    } else cacheDraft();
  } catch { /* Use the server version for a malformed or unavailable cache. */ }
  hydrated = true;
  const voiceId = profile.value?.voiceId;
  if (voiceId) {
    void api<CatalogVoice>('voices/' + encodeURIComponent(voiceId)).then(voice => {
      if (profile.value?.voiceId === voiceId) selectedVoice.value = voice;
    }).catch(() => {});
  }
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
    if(conflict.value) throw new Error('Revisa la versión guardada antes de continuar.');
    if (!profile.value || snapshot === savedDraft) return;
    draftStatus.value = 'Guardando…';
    try {
      const result = await api<{version:number}>('profile', { method: 'PUT', body: {...JSON.parse(snapshot),baseVersion:revision.value} });
      revision.value = result.version;
      savedDraft = snapshot;
      cacheDraft(JSON.stringify(profile.value)===snapshot?undefined:JSON.stringify(profile.value));
      draftStatus.value = 'Borrador guardado';
    } catch (cause) {
      conflict.value = (cause as Error).message.includes('Otra pestaña');
      draftStatus.value = conflict.value ? (cause as Error).message : 'No se pudo guardar el borrador';
      throw cause;
    }
  });
  return write;
}

async function importConversation() {
  const workspace = state.value?.workspaceId;
  if (!workspace || !profile.value || !stagedHandoff.value || conflict.value || locked.value) return;
  const claimed = claimHandoff(sessionStorage, stagedHandoff.value, workspace);
  if (!claimed) throw new Error(t('El borrador ya no está disponible para este espacio.'));
  stagedHandoff.value = claimed;
  await saveDraft();
  if (state.value?.workspaceId !== workspace || !profile.value) return;
  const draft = { ...claimed.draft };
  suggestDraft(draft, draft.language === 'en');
  const changes = { instructions: draft.instructions, greeting: draft.greeting, language: draft.language };
  if (Object.entries(changes).some(([key,value]) => profile.value?.[key as keyof Profile] !== value)) {
    const result = await api<{version:number}>('profile', { method:'PUT', body:{ ...profile.value, ...changes, baseVersion:revision.value } });
    if (state.value?.workspaceId !== workspace) return;
    applied(result.version,changes);
  }
  handoffCalendar.value = draft.calendar !== 'skipped' && calendarFits(draft);
  if (forWorkspace(sessionStorage,workspace)?.expiresAt === claimed.expiresAt) sessionStorage.removeItem(handoffKey);
  stagedHandoff.value = undefined;
  await navigateTo('/panel?vista=asistente', { replace:true });
}

function applied(version:number, changes:Partial<Profile>) {
  if (!profile.value) return;
  Object.assign(profile.value,changes);
  if(selectedVoice.value?.id!==profile.value.voiceId){
    const id=profile.value.voiceId;
    selectedVoice.value=voiceCatalog.items.value.find(v=>v.id===id);
    if(id && !selectedVoice.value) void api<CatalogVoice>('voices/'+encodeURIComponent(id))
      .then(v=>{if(profile.value?.voiceId===id)selectedVoice.value=v;}).catch(()=>{});
  }
  revision.value=version;
  savedDraft=JSON.stringify(profile.value);
  cacheDraft();
  tested.value=false;
  draftStatus.value='Borrador guardado';
}
async function reloadDraft() {
  clearTimeout(saveTimer);
  cacheDraft();
  hydrated=false;
  selectedVoice.value=undefined;
  await load();
  conflict.value=false;
  draftStatus.value='Versión guardada recuperada';
}
watch(profile, () => {
  if (!hydrated || JSON.stringify(profile.value) === savedDraft) return;
  cacheDraft(JSON.stringify(profile.value));
  if(conflict.value) return;
  tested.value = false;
  draftStatus.value = 'Cambios sin guardar';
  clearTimeout(saveTimer);
  saveTimer = setTimeout(() => { void saveDraft().catch(() => {}); }, 650);
}, { deep: true, flush: 'sync' });
watch(amount, () => { paymentConsent.value = false; });

async function openCatalog(view: CatalogView) {
  const dialog = catalogDialog.value;
  if (!dialog) return;
  if (!dialog.open) {
    catalogTrigger = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    dialog.showModal();
  }
  catalogView.value = view;
  purchaseError.value = '';
  if (view === 'voices') {
    if (voiceSearch.value.trim() !== voiceFilters.search) resetVoices();
    else voiceCatalog.open();
  }
  if (view === 'numbers') {
    if (numberCatalog.items.value.some(item => item.expires * 1000 <= Date.now())) void numberCatalog.reset();
    else numberCatalog.open();
  }
  await nextTick();
  catalogTitle.value?.focus();
}

function closeCatalog() {
  if (busy.value !== 'activate') catalogDialog.value?.close();
}

function afterCatalogClose() {
  clearTimeout(voiceSearchTimer);
  reviewingVoice.value=false;
  stopSample();
  catalogTrigger?.focus();
}

async function openPreview() {
  closeCatalog();
  step.value = 5;
  await nextTick();
  document.getElementById('preview-title')?.focus();
}

function resetVoices(language = voiceLanguage.value) {
  clearTimeout(voiceSearchTimer);
  const search = voiceSearch.value.trim();
  if (search === voiceFilters.search && language === voiceFilters.language) return;
  voiceLanguage.value = language;
  previewVariants.value = {};
  voiceFilters = { search, language };
  if (catalogBody.value) catalogBody.value.scrollTop = 0;
  stopSample();
  void voiceCatalog.reset();
}

watch(voiceSearch, (search) => {
  clearTimeout(voiceSearchTimer);
  stopSample();
  if (!search.trim()) resetVoices();
  else voiceSearchTimer = setTimeout(() => resetVoices(), 250);
});

function applyNumberFilters() {
  numberFilters = { area: area.value, contains: contains.value };
  void numberCatalog.reset();
}

function stopSample() {
  const audio = sample.value;
  sample.value = undefined;
  playing.value = '';
  sampleIsPlaying.value = false;
  sampleError.value = '';
  if (!audio) return;
  audio.pause();
  audio.removeAttribute('src');
  audio.load();
}

async function chooseVoice(voice: CatalogVoice) {
  if (!profile.value) return;
  if(reviewingVoice.value){
    composer.value?.selectVoice(voice);
    closeCatalog();
    return;
  }
  profile.value.voiceId = voice.id;
  selectedVoice.value = voice;
  await saveDraft().catch(() => {});
}

async function listen(voice: CatalogVoice) {
  const sameVoice = playing.value === voice.id;
  stopSample();
  const source = sampleSource(voice);
  if (sameVoice || !source) return;
  const audio = new Audio(source);
  sample.value = audio;
  playing.value = voice.id;
  audio.onplaying = () => { if (sample.value === audio) sampleIsPlaying.value = true; };
  audio.onwaiting = audio.onpause = () => { if (sample.value === audio) sampleIsPlaying.value = false; };
  audio.onended = () => { if (sample.value === audio) stopSample(); };
  try { await audio.play(); }
  catch {
    if (sample.value !== audio) return;
    stopSample();
    sampleError.value = 'No pudimos reproducir esta muestra. Intenta con otra voz o vuelve a escuchar.';
  }
}

function selectCatalogNumber(item: Quote) {
  selectNumber(item);
  void openCatalog('confirm');
}

async function refreshSelectedQuote() {
  const previous = quote.value;
  if (!previous) return;
  await run('refresh-quote', async () => {
    purchaseError.value = '';
    try {
      const params = new URLSearchParams({ country: 'US', contains: previous.number.slice(2) });
      const result = await api<{ numbers: Quote[] }>('numbers/search?' + params);
      if (quote.value !== previous) return;
      const updated = result.numbers.find(item => item.number === previous.number && item.expires * 1000 > Date.now());
      if (!updated) {
        unavailableNumbers.value.add(previous.number);
        purchaseError.value = 'El número ya no está disponible. Vuelve a los números para elegir otro.';
        return;
      }
      selectNumber(updated);
      unavailableNumbers.value.delete(updated.number);
    } catch (cause) {
      purchaseError.value = cause instanceof Error ? cause.message : 'No pudimos actualizar la cotización.';
    }
  });
}

async function confirmNumber() {
  purchaseError.value = '';
  consent.value = true;
  await run('activate', async () => {
    try {
      await activate();
      catalogDialog.value?.close();
    } catch (cause) {
      purchaseError.value = cause instanceof Error ? cause.message : 'No pudimos confirmar la adquisición.';
      if (/cotización venció|selección venció|alquiler cambió|oferta de bienvenida .*ya no está disponible/i.test(purchaseError.value)) {
        needsQuoteRefresh.value = true;
      }
      if (quote.value && purchaseError.value.startsWith('El número ya no está disponible')) {
        unavailableNumbers.value.add(quote.value.number);
      }
      await load().catch(() => {});
    }
  });
}

function goToBalance() {
  closeCatalog();
  tab.value = 'costos';
}

async function loadActions() { actions.value = (await api<{ actions: Action[] }>('actions')).actions; }
function disconnectCatalogAccount(id: string) {
  void run('disconnect', async () => {
    await api('connections/' + encodeURIComponent(id), { method: 'DELETE' });
    await load();
  }, 'Acceso de VOZ retirado. Puedes revocarlo también desde el proveedor.');
}

async function approve(id: string) {
  const endpoint = 'actions/' + encodeURIComponent(id);
  const selected = actions.value.find(action => action.id === id);
  if (selected?.action === 'email') {
    const { proof } = await api<{proof: string}>(endpoint + '/mail-approval', {
      body: { confirm: true, revision: selected.revision },
    });
    await api(endpoint + '/execute', { body: { confirm: true, mailApprovalProof: proof } });
  } else if (calendarInvitation.value[id]) {
    const { proof } = await api<{proof: string}>(endpoint + '/calendar-invitation', { body: { invite: true } });
    await api(endpoint + '/execute', { body: { confirm: true, calendarInvitationProof: proof } });
  } else {
    await api(endpoint + '/execute', { body: { confirm: true, calendarInvite: false } });
  }
  delete calendarInvitation.value[id];
  await loadActions();
}
async function reject(id: string) { await api('actions/' + encodeURIComponent(id), { method: 'DELETE' }); await loadActions(); }
async function refreshCalls() { calls.value = (await api<{ calls: Call[] }>('calls')).calls; }
async function refreshLeads() { leads.value = (await api<{ leads: Lead[] }>('leads')).leads; }
async function refreshActivity() { const results = await Promise.allSettled([refreshCalls(), refreshLeads()]); const failed = results.find(result => result.status === 'rejected'); if (failed?.status === 'rejected') throw failed.reason; }
async function refreshPreviewBalance() {
  const workspace=state.value?.workspaceId;
  try {
    const latest=await api<State>('state');
    const current=state.value;
    if (current && current.workspaceId===workspace && latest.workspaceId===workspace) {
      state.value={...current,balancePenCents:latest.balancePenCents,previewBudget:latest.previewBudget};
    }
  } catch { /* Keep the last confirmed balance. */ }
}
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
  if (!activeNumber.value && quote.value && shortfall.value > 0) {
    throw new Error('El saldo disponible no cubre el primer mes. Consulta Saldo para recargar.');
  }
  await saveDraft();
  await api('agent/publish', { body: {baseVersion:revision.value} });
  await api('knowledge/publish', { body: {} });
  if (!activeNumber.value && quote.value) await api('numbers/buy', { body: { quote: quote.value.quote, confirm: true, usePromotion: Boolean(quote.value.includedInTrial) } });
  selectNumber();
  await load();
}

async function logout() {
  await saveDraft().catch(() => {});
  if (state.value?.obAuth) await createAuthClient().logout();
  else await api('auth/logout', { body: {} });
  cacheDraft();
  await navigateTo('/acceder');
}

function applyProductView(value: unknown) {
  const view = productView(value);
  if (!view) return;
  if (['herramientas', 'academia', 'documentos'].includes(view)) { tab.value = 'avanzado'; return; }
  const stepByView: Record<string, number> = { numeros: 1, asistente: 2, conocimiento: 3, conexiones: 4 };
  tab.value = 'agente';
  step.value = stepByView[view] || 2;
}

onMounted(async () => {
  try {
    await load();
    if (state.value?.obAuth) identity.value = await createAuthClient().getUser();
    const workspace = state.value?.workspaceId;
    try {
      const pending = workspace && forWorkspace(sessionStorage,workspace);
      if (pending && workspace && pending.draft.goal.trim() && (pending.workspace || route.query.borrador === '1')) {
        stagedHandoff.value = claimHandoff(sessionStorage,pending,workspace) ?? undefined;
      }
    } catch { /* The authenticated editor works without browser storage. */ }
    if (activeNumber.value) step.value = 2;
    applyProductView(route.query.oauth && sessionStorage.getItem('voz:integration-oauth')
      ? 'conexiones' : route.query.vista);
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
  if (value === 4) await run('actions', loadActions);
});
onBeforeUnmount(() => { clearTimeout(saveTimer); clearTimeout(voiceSearchTimer); stopSample(); });
</script>
<template>
  <div class="app-shell">
    <aside class="sidebar">
      <NuxtLink to="/" class="wordmark"><AudioLines :size="27"/>voz<i>•</i></NuxtLink>
      <div class="workspace-switch"><span class="workspace-icon">{{ profile?.business[0] || 'V' }}</span><b>{{ profile?.business || t('Mi espacio') }}</b></div>
      <nav :aria-label="t('Navegación principal')">
        <button v-for="item in menu" :key="item.label" :class="{active: activeMenu===item}" :aria-current="activeMenu===item ? 'page' : undefined" @click="openSection(item)">
          <component :is="item.icon" :size="18"/><span>{{ t(item.label) }}</span>
        </button>
      </nav>
    </aside>
    <div class="app-main">
      <header class="app-header">
        <b>{{ heading }}<small v-if="state?.studioSimulation"> · {{ t('Simulación de laboratorio') }}</small></b>
        <div class="header-actions"><span v-if="state" class="pilot-pill"><i/>{{ state.telephonyActive ? t('Telefonía activa') : t('En configuración') }}</span>
        <button v-if="state" class="header-balance button outline small" type="button" @click="tab='costos'">
          {{ t('Saldo · {amount}', {amount: Number.isFinite(state.balancePenCents) ? soles(state.balancePenCents) : t('No disponible')}) }}
        </button>
        <StudioPreferences/>
        <NuxtLink to="/" class="icon-link" :aria-label="t('Ver página principal')"><ExternalLink :size="17"/></NuxtLink></div>
      </header>
      <main class="panel-content">
        <div class="page-heading"><div><h1>{{tab==='agente'?'Voz Studio':heading}}</h1><p v-if="tab==='agente'">{{ t('Configura el asistente de tu negocio y pruébalo antes de activar llamadas.') }}</p></div>
          <button v-if="tab==='agente' && profile" class="button outline" @click="beginCreation">{{ t('Crear') }}</button></div>
        <div v-if="loading" class="working" role="status"><LoaderCircle class="spin" :size="16"/>{{ t('Abriendo tu espacio…') }}</div>
        <div v-if="notice" :role="error?'alert':'status'" :class="['notice',{error}]"><span>{{ t(notice) }}</span><button :aria-label="t('Cerrar aviso')" @click="notice=''"><X :size="16"/></button></div>
        <div v-if="busy" class="working" role="status"><LoaderCircle class="spin" :size="15"/>{{ t('Procesando…') }}</div>

        <template v-if="tab==='agente' && profile && state">
          <div class="studio-progress" :style="{ '--journey-index': journeyTab === 5 ? 1 : journeyTab === 6 ? 2 : 0 }">
            <div class="journey-tabs" role="tablist" :aria-label="t('Progreso del agente')"
              @keydown="navigateTabs($event, journey, journeyTab, 'studio-journey-')">
              <span class="journey-indicator" aria-hidden="true"/>
              <button v-for="item in journey" :id="'studio-journey-' + item.id" :key="item.id" type="button"
                role="tab" :aria-selected="journeyTab === item.id" :tabindex="journeyTab === item.id ? 0 : -1"
                aria-controls="studio-journey-content" @click="step=item.id">{{ t(item.title) }}</button>
            </div>
            <button class="journey-history" type="button" @click="tab='actividad'">{{ t('Historial') }}</button>
          </div>
          <div id="studio-journey-content" role="tabpanel" :aria-labelledby="'studio-journey-' + journeyTab">
          <div v-if="journeyTab===2" class="agent-decisions">
            <section class="card decision">
              <div><Volume2 :size="19" aria-hidden="true"/><h2>{{ t('Voz') }}</h2></div>
              <p>{{ selectedVoice?.name || (profile.voiceId ? t('Voz guardada') : t('Todavía sin voz')) }}</p>
              <button class="button outline small" type="button" @click="openCatalog('voices')">{{profile.voiceId?t('Cambiar voz'):t('Elegir voz')}}</button>
            </section>
            <section class="card decision decision-preview">
              <div><Mic :size="19" aria-hidden="true"/><h2>{{ t('Prueba web') }}</h2></div>
              <p>{{!profile.voiceId?t('Elige una voz para conversar.'):state.previewBudget?.available===false?(state.previewBudget.reason || t('La cuota web está agotada.')):t('Habla con tu borrador, sin número ni saldo.')}}</p>
              <button class="button primary small" type="button" @click="openPreview"><span class="preview-wave" aria-hidden="true"><i/><i/><i/><i/></span>{{ t('Probar mi agente') }}</button>
            </section>
            <section class="card decision">
              <div><Phone :size="19" aria-hidden="true"/><h2>{{ t('Número') }}</h2></div>
              <p>{{activeNumber ? phoneDisplay(activeNumber.number) : quote ? phoneDisplay(quote.number) + ' · ' + t('En borrador') : t('Todavía sin número')}}</p>
              <button class="button outline small" type="button" @click="openCatalog('numbers')">{{activeNumber?t('Ver números'):quote?t('Cambiar número'):t('Elegir número')}}</button>
            </section>
          </div>
          <div v-if="journeyTab===2" class="agent-steps" role="tablist" :aria-label="t('Pasos de configuración')"
            @keydown="navigateTabs($event, configurationTabs, step, 'studio-config-')">
            <button v-for="item in configurationTabs" :id="'studio-config-' + item.id" :key="item.id"
              type="button" class="button outline small" role="tab" :aria-selected="step === item.id"
              :tabindex="step === item.id ? 0 : -1" aria-controls="studio-config-content" @click="step=item.id">{{ t(item.title) }}</button>
          </div>
          <div :id="journeyTab === 2 ? 'studio-config-content' : undefined" :role="journeyTab === 2 ? 'tabpanel' : undefined"
            :aria-labelledby="journeyTab === 2 ? 'studio-config-' + step : undefined">
          <section v-if="step===1" class="card form-card">
            <h2>{{ t('Telefonía') }}</h2>
            <ul v-if="state.numbers.length" class="studio-numbers">
              <li v-for="n in state.numbers" :key="n.number"><b>{{phoneDisplay(n.number)}}</b> · {{ t('{amount} al mes', { amount: soles(n.monthlyCents) }) }}
                <span>{{n.status==='active' && ['active','promotional'].includes(n.service.state)?t('Llamadas entrantes activas'):t('Recepción pendiente o suspendida')}} · {{ t('Salientes sin habilitar en Studio') }}</span>
                <small v-if="n.service.renewAt">{{ t('Renovación · {date}', { date: dateLabel(n.service.renewAt) }) }}</small></li>
            </ul>
            <p v-else-if="quote">{{ t('Selección de borrador: {number}', { number: phoneDisplay(quote.number) }) }}</p>
            <p v-else>{{ t('Explora números de Estados Unidos con llamadas de voz.') }}</p>
            <p v-if="service?.retainUntil">{{ t('Puedes conservarlo con una recarga confirmada hasta el {date}.', { date: dateLabel(service.retainUntil) }) }} <button class="text-link" @click="tab='costos'">{{ t('Ver saldo') }}</button></p>
            <p v-if="service?.state==='releasing'">{{ t('Twilio está confirmando la liberación del número.') }}</p>
            <button class="button outline" type="button" @click="openCatalog(quote && !activeNumber ? 'confirm' : 'numbers')">{{quote && !activeNumber?t('Revisar selección'):activeNumber?t('Ver inventario'):t('Elegir número')}}</button>
          </section>

          <CrmLab v-if="state.crmLab && step===5" :key="state.workspaceId"/>
          <RetailLab v-if="state.retailLab && step===5" :key="state.workspaceId"/>
          <B2BIntegrationLab v-if="state.b2bLab && step===5" :key="state.workspaceId"/>
          <section v-if="step===5" class="card form-card studio-rehearsal">
            <h2>{{ t('Prueba de texto') }}</h2>
            <StudioRehearsal :version="revision" :flush="saveDraft" :disabled="locked"/>
          </section>
          <StudioCalendarFixture v-if="state.calendarFixture && step===5" :key="state.workspaceId"
            :workspace="state.workspaceId" :timezone="profile.timezone" :version="revision" :flush="saveDraft"/>
          <GoogleWorkspaceLab ref="googleLab" v-if="state.workspaceLab && [2,5,6].includes(step)" :key="state.workspaceId" :step="step" @navigate="step=$event"/>
          <div v-if="step===2 || step===5" :class="step===2?'studio-columns':'studio-test'">
          <div v-if="step===2" class="studio-editor">
          <section v-if="stagedHandoff" class="card form-card" aria-labelledby="import-conversation-title">
            <h2 id="import-conversation-title">{{ t('Continúa tu borrador de la conversación') }}</h2>
            <p>{{ t('Espacio') }} · {{ state.profile.business || state.user.name }}</p>
            <p>{{ stagedHandoff.draft.goal }}</p>
            <p v-if="stagedHandoff.draft.escalation">{{ stagedHandoff.draft.escalation }}</p>
            <details><summary>{{ t('Ver borrador de la conversación') }}</summary>
              <p v-if="stagedHandoff.draft.tools">{{ stagedHandoff.draft.tools }}</p>
              <p v-if="stagedHandoff.draft.instructions" style="white-space:pre-wrap">{{ stagedHandoff.draft.instructions }}</p>
              <p v-if="stagedHandoff.draft.greeting">{{ stagedHandoff.draft.greeting }}</p>
            </details>
            <p>{{ t('Solo se actualizarán el saludo, las instrucciones y el idioma. Revisa las conexiones por separado.') }}</p>
            <button type="button" class="button primary" :disabled="!!busy || conflict || locked" @click="run('conversation-import',importConversation)">{{ t('Usar borrador en este espacio') }}</button>
          </section>
          <section v-if="handoffCalendar" class="card form-card">
            <h2>Google Calendar</h2>
            <p>{{ t('Consulta disponibilidad para proponer un horario. Puedes omitir esta conexión y probar desde el borrador.') }}</p>
            <button type="button" class="button outline" @click="step=4">{{ t('Revisar conexiones') }}</button>
            <button type="button" class="button outline" @click="handoffCalendar=false">{{ t('Omitir') }}</button>
          </section>
          <StudioComposer :composer-delivery="state.composerDelivery" @reception="googleLab?.editProposal()" ref="composer" :drive-fixture="state.driveFixture" :notion-fixture="state.notionFixture" :zendesk-fixture="state.zendeskFixture" :woocommerce-fixture="state.woocommerceFixture" :shopify-fixture="state.shopifyFixture" :hubspot-fixture="state.hubspotFixture" :gmail-draft-fixture="state.gmailDraftFixture" :slack-draft-fixture="state.slackDraftFixture" :delivery-rehearsal-fixtures="state.deliveryRehearsalFixtures" :key="state.workspaceId" :workspace="state.workspaceId" :models="state.studioModels || []" :numbers="state.numbers.filter(n=>n.status==='active').map(n=>n.number)" :tools="capabilities" :simulation="state.studioSimulation" :voice="selectedVoice" @catalog="reviewingVoice=true;openCatalog('voices')" :current="profile" :version="revision" :flush="saveDraft" @locking="locked=$event" @applied="applied" @connections="step=4"/>
          <fieldset :disabled="locked" class="card form-card">
            <div class="card-heading"><h2>{{ t('Editor manual') }}</h2><span role="status" class="micro">{{ t(draftStatus) }}</span></div>
            <div class="field-grid">
              <label class="field"><span>{{ t('Nombre del negocio') }}</span><input v-model="profile.business" maxlength="120" required/></label>
              <label class="field"><span>{{ t('Nombre del asistente') }}</span><input v-model="profile.assistant" maxlength="80" required/></label>
              <label class="field"><span>{{ t('A qué se dedica tu negocio') }}</span><input v-model="profile.segment" maxlength="80"/></label>
              <label class="field"><span>{{ t('Idioma del agente') }}</span><select v-model="profile.language"><option value="es">{{ t('Español') }}</option><option value="en">{{ t('Inglés') }}</option><option value="pt">{{ t('Portugués') }}</option></select></label>
              <label class="field"><span>{{ t('Horario') }}</span><input v-model="profile.hours" maxlength="1000" :placeholder="t('Lunes a viernes, 9:00 a 18:00')"/></label>
              <label class="field"><span>{{ t('Zona horaria') }}</span><input v-model.trim="profile.timezone" maxlength="80" placeholder="America/Lima"/></label>
            </div>
            <label class="field"><span>{{ t('Saludo') }}</span><textarea v-model="profile.greeting" maxlength="600" rows="2" required/></label>
            <label class="field"><span>{{ t('Información de tu negocio') }}</span><textarea v-model="profile.services" maxlength="24000" rows="3"/></label>
            <label class="field"><span>{{ t('Instrucciones') }}</span><textarea v-model="profile.instructions" maxlength="8000" rows="3"/></label>
            <label class="field"><span>{{ t('Qué hacer si no sabe responder') }}</span><input v-model="profile.fallback" maxlength="1000"/></label>

            <div class="form-grid">
              <label class="field"><span>{{ t('Modelo de conversación') }}</span><select v-model="profile.model"><option value="default">{{ t('Predeterminado de VOZ') }}</option><option v-for="model in state.studioModels" :key="model" :value="model">{{model}}</option></select></label>
              <label class="field"><span>{{ t('Cuándo responder') }}</span><select v-model="profile.turnPace"><option value="default">{{ t('Predeterminado de VOZ') }}</option><option value="patient">{{ t('Esperar una pausa clara') }}</option><option value="normal">{{ t('Ritmo normal') }}</option><option value="eager">{{ t('Responder antes') }}</option></select></label>
            </div>
            <label class="consent"><input type="checkbox" v-model="profile.ignoreAcknowledgements"/>{{ t('Continuar hablando ante expresiones breves de asentimiento') }}</label>
            <button v-if="conflict" class="button outline small" @click="run('restore',reloadDraft)">{{ t('Descartar mis cambios y cargar versión guardada') }}</button>
            <button v-else-if="draftStatus==='No se pudo guardar el borrador'" class="button outline small" @click="run('save',saveDraft)">{{ t('Reintentar guardado') }}</button>
          </fieldset>
          </div>
          <AgentPreview :key="state.workspaceId" :notion-fixture="state.voiceNotionFixture" :zendesk-fixture="state.voiceZendeskFixture" :calendar-move-fixture="state.voiceCalendarMoveFixture" :simulation="state.studioSimulation" :profile="profile" :version="revision" :flush="saveDraft" @history="tab='actividad'"
            :calendar-available="!!profile.calendarRead && state.connections.some(c=>!c.tokenExpired && c.canPreview)"
            :confirmed-balance="Number.isFinite(state.balancePenCents) ? soles(state.balancePenCents) : undefined"
            @balance-check="refreshPreviewBalance" :budget-reason="state.previewBudget?.reason" :budget-available="state.previewBudget?.available" :max-seconds="state.previewBudget?.maxSeconds"
            @completed="tested=true"/>
          </div>
          <section v-if="step===3" class="card form-card"><KnowledgeFiles @changed="tested=false"/></section>
          <VozAppCatalog @disconnect="disconnectCatalogAccount" v-if="step===4" :connections="state.connections" :simulation="state.studioSimulation" @changed="tested=false"/>
          <template v-if="tab==='agente' && step===4"><section v-if="state?.googleLoginReady" class="card form-card" style="margin-bottom:24px"><div class="text-between"><div><h3>{{ t('Tu acceso a VOZ') }}</h3><p>{{state.user.googleLinked?t('Tu acceso con Google está vinculado.'):t('Vincula tu cuenta de Google para entrar sin escribir tu contraseña.')}}</p></div><a v-if="!state.user.googleLinked" href="/api/v1/oauth/google-link/start" class="button outline">{{ t('Vincular acceso con Google') }}</a><span v-else class="status">{{ t('Google vinculado') }}</span></div></section><section class="card form-card" v-if="actions.length" style="margin-bottom:24px"><div class="card-heading"><h3>{{ t('Solicitudes para tu aprobación') }}</h3><span class="status pending">{{ t('{count} pendientes', { count: actions.length }) }}</span></div><p>{{ t('Revisa los datos antes de enviar el correo, crear la cita o registrar el contacto.') }}</p><article v-for="a in actions" :key="a.id" class="approval-card"><div class="text-between"><b>{{ t({meeting:'Crear cita',email:'Enviar correo',contact:'Crear contacto'}[a.action] || a.action) }} · {{a.provider}}</b><span class="status pending">{{a.status==='executing'?t('Revisión necesaria'):t('Pendiente')}}</span></div><h4>{{a.title||a.name}}</h4><p v-if="a.email">{{ t('Para') }}: {{ a.email }}</p><p v-if="a.start">{{a.start}} → {{a.end}}</p><p style="white-space:pre-wrap">{{a.message}}</p><label v-if="a.action==='meeting' && ['calendar','microsoft'].includes(a.provider) && a.status==='approval'" class="consent"><input type="checkbox" v-model="calendarInvitation[a.id]"/>{{ t(a.provider==='microsoft'?'Enviar invitación desde Outlook':'Enviar invitación desde Google Calendar') }}</label><div class="inline-actions"><button class="button primary small" :disabled="!!busy||a.status!=='approval'" @click="run('approve',async()=>approve(a.id),'Solicitud ejecutada.')">{{ t('Confirmar y ejecutar') }}</button><button class="button outline small" :disabled="!!busy||a.status!=='approval'" @click="run('reject',async()=>reject(a.id),'Solicitud descartada.')">{{ t('Descartar') }}</button></div></article></section><div class="info-strip"><ShieldCheck :size="18"/><p>{{ t('Conecta solo lo que necesitas. El agente puede consultar disponibilidad y preparar solicitudes; tú apruebas las citas, los correos y los contactos antes de ejecutarlos.') }}</p></div></template>

          <section v-if="step===4" class="card form-card">
            <h2>{{ t('Permisos del borrador') }}</h2><p>{{ t('En la prueba web puedes usar las herramientas asignadas. Publica el borrador para cambiar los permisos de las llamadas.') }}</p>
            <label class="consent"><input type="checkbox" v-model="profile.calendarRead" :disabled="!state.connections.some(c=>!c.tokenExpired && c.canPreview)"/> {{ t('Consultar disponibilidad en Google Calendar') }}</label>
            <label class="consent"><input type="checkbox" v-model="profile.allowMeeting" :disabled="!state.connections.some(c=>!c.tokenExpired && c.canBook)"/> {{ t('Preparar una cita para mi aprobación') }}</label>
            <label class="consent"><input type="checkbox" v-model="profile.allowMail" :disabled="!state.connections.some(c=>!c.tokenExpired && c.canNotify)"/> {{ t('Preparar un seguimiento en Gmail para mi aprobación') }}</label>
          </section>
          <section v-if="step===6" class="card form-card">
            <h2>{{activeNumber ? t('Actualizar agente') : t('Activar llamadas')}}</h2>
            <p>{{ t('Borrador v{version}', { version: revision }) }} · {{state.agentReady?t('Existe una versión publicada'):t('Aún sin publicar')}}</p>
            <p v-if="!profile.voiceId">{{ t('Falta elegir una voz en Configurar.') }}</p>
            <p v-if="!activeNumber">{{ t('Falta un número activo asignado al espacio. Puedes completar la prueba web ahora.') }}</p>
            <p v-if="profile.reviewNumber">{{ t('Número revisado en el borrador · {number}', { number: phoneDisplay(profile.reviewNumber) }) }}</p>
            <p>{{tested?t('Prueba del borrador completada en esta visita.'):t('La prueba de voz es opcional. Puedes escuchar el borrador antes de publicar.')}}</p>
            <p v-if="conflict">{{ t('Resuelve el conflicto del borrador en el editor manual.') }}</p>
            <p v-if="state.platformReady===false">{{ t('Falta configurar el proveedor de telefonía.') }}</p>
            <p v-if="state.canPublish===false && state.platformReady!==false">{{ t('El espacio necesita habilitación de telefonía.') }}</p>
            <template v-if="activeNumber">
              <p>{{ t('Publicar actualiza el agente del espacio. Número de referencia · {number}.', { number: phoneDisplay(activeNumber.number) }) }}</p>
              <p v-if="service && !['active','promotional'].includes(service.state)">{{ t('La recepción de este número está pendiente o suspendida. Revisa Telefonía para conocer su estado.') }}</p>
              <label class="consent"><input v-model="consent" type="checkbox"/>{{ t('Confirmo actualizar el agente que atiende mi número.') }}</label>
              <button class="button primary" :disabled="!consent || !profile.voiceId || !!busy || conflict || state.platformReady===false || state.canPublish===false" @click="run('activate',activate,'Tu configuración está publicada.')">{{ t('Publicar cambios') }}</button>
            </template>
            <button v-else class="button outline small" @click="openPreview">{{ t('Volver a la prueba') }}</button>
          </section>
          </div>
          </div>
          <dialog ref="catalogDialog" class="catalog-dialog" aria-modal="true" aria-labelledby="catalog-title"
            @close="afterCatalogClose" @cancel="busy === 'activate' && $event.preventDefault()" @keydown="trapDialogFocus">
            <div class="catalog-header">
              <div class="card-heading">
                <h2 id="catalog-title" ref="catalogTitle" tabindex="-1">{{catalogView==='voices'?t('Elegir voz'):catalogView==='numbers'?t('Elegir número'):t('Cotización del número')}}</h2>
                <button class="icon-link" type="button" :aria-label="t('Cerrar catálogo')" :disabled="busy==='activate'" @click="closeCatalog"><X :size="20"/></button>
              </div>
              <template v-if="catalogView==='voices'">
                <div class="catalog-intro">
                  <p aria-live="polite">{{selectedVoice ? t('Voz elegida: {name}', { name: selectedVoice.name }) : profile.voiceId ? t('Voz guardada') : t('Escucha una muestra y elige la voz de tu borrador.')}}</p>
                  <button class="button outline small" type="button" :aria-pressed="voiceLanguage==='es'"
                    @click="resetVoices(voiceLanguage==='es'?'':'es')">{{ t('Español') }}</button>
                </div>
                <div class="catalog-filters voice-filters">
                  <label class="field"><span>{{ t('Idioma') }}</span><select :aria-label="t('Idioma')" :value="voiceLanguage" @change="resetVoices(($event.target as HTMLSelectElement).value)">
                    <option value="">{{ t('Todos los idiomas') }}</option><option value="es">{{ t('Español') }}</option>
                    <option v-for="code in voiceLanguages.filter(code=>code!=='es')" :key="code" :value="code">{{languageName(code)}}</option>
                  </select></label>
                  <label class="field"><span>{{ t('Nombre de voz (opcional)') }}</span><input v-model.trim="voiceSearch" maxlength="120" type="search"/></label>
                </div>
              </template>
              <template v-else-if="catalogView==='numbers'">
                <p v-if="activeNumber">{{ t('Tu número actual es {number}. Sigue asociado a tu agente al recargar.', { number: phoneDisplay(activeNumber.number) }) }}</p>
                <p v-else-if="quote" aria-live="polite">{{ t('Selección de borrador: {number}', { number: phoneDisplay(quote.number) }) }}</p>
                <form class="catalog-filters number-filters" @submit.prevent="applyNumberFilters">
                  <label class="field"><span>{{ t('País') }}</span><select :aria-label="t('País')"><option value="US">🇺🇸 {{ t('Estados Unidos') }} (+1)</option></select></label>
                  <label class="field"><span>{{ t('Código de área (opcional)') }}</span><input v-model.trim="area" inputmode="numeric" pattern="[2-9][0-9]{2}" maxlength="3"/></label>
                  <label class="field"><span>{{ t('Dígitos (opcional)') }}</span><input v-model.trim="contains" inputmode="numeric" pattern="[0-9]{2,10}" maxlength="10"/></label>
                  <button class="button outline small" type="submit">{{ t('Aplicar filtros') }}</button>
                </form>
              </template>
              <CatalogPager v-if="catalogView!=='confirm'" :page="visibleCatalog.pageNumber.value"
                :previous="visibleCatalog.hasPrevious.value" :next="visibleCatalog.hasNext.value && !visibleCatalog.expired.value"
                :loading="visibleCatalog.loading.value"
                @previous="stopSample(); visibleCatalog.previous()" @next="stopSample(); visibleCatalog.next()"/>
            </div>
            <div ref="catalogBody" class="catalog-body">
              <template v-if="catalogView==='confirm' && quote">
                <p><b>{{phoneDisplay(quote.number)}}</b><span v-if="quote.locality"> · {{quote.locality}}</span></p>
                <p class="micro">{{ t('Consultar la cotización no genera cargos. Vigencia hasta {date} (hora de Lima).', {date: dateTimeLabel(quote.expires)}) }}</p>
                <dl class="quote-terms">
                  <div><dt>{{ t('Cobro de VOZ hoy') }}</dt><dd>{{soles(chargeToday)}}</dd></div>
                  <div><dt>{{ t('Alquiler mensual') }}</dt><dd>{{soles(quote.monthlyCents)}}</dd></div>
                  <div><dt>{{ t('Tarifa por minuto') }}</dt><dd>{{minute(quote.minutePen)}}</dd></div>
                  <div v-if="quote.estimatedRenewAt"><dt>{{ t('Primera renovación estimada') }}</dt><dd>{{dateLabel(quote.estimatedRenewAt)}}</dd></div>
                </dl>
                <p v-if="quote.includedInTrial">{{ t('Tu oferta de bienvenida cubre el primer mes. Puedes conservar este número al recargar dentro del plazo indicado en Saldo.') }}</p>
                <p v-else>{{ t('El alquiler se descuenta de tu saldo al confirmar. Revisaremos el precio y la disponibilidad.') }}</p>
                <p v-if="needsQuoteRefresh" role="status">{{ t('Actualiza la cotización de este número para revisar el precio vigente antes de confirmar.') }}</p>
                <p v-else-if="shortfall" role="status">{{ t('Tu saldo es {balance}. Te faltan {shortfall} para el primer mes.', { balance: soles(state.balancePenCents), shortfall: soles(shortfall) }) }}
                  <button class="text-link" type="button" @click="goToBalance">{{ t('Ver saldo y recargar') }}</button>
                </p>
                <p v-if="!profile.voiceId">{{ t('Elige una voz para confirmar. Tu selección de número se conserva.') }}</p>
                <p v-if="purchaseError" role="alert" class="notice error">{{ t(purchaseError) }}</p>
                <div class="inline-actions">
                  <button class="button outline small" type="button" :disabled="busy==='activate'" @click="openCatalog('numbers')">{{ t('Volver a los números') }}</button>
                  <button v-if="!profile.voiceId" class="button outline small" type="button" @click="openCatalog('voices')">{{ t('Elegir voz') }}</button>
                  <button v-if="needsQuoteRefresh" class="button primary small" type="button" :disabled="!!busy || unavailableNumbers.has(quote.number)" @click="refreshSelectedQuote">{{ t('Actualizar disponibilidad y precio') }}</button>
                  <button v-else class="button primary small" type="button" :disabled="!!busy || !profile.voiceId || shortfall>0 || unavailableNumbers.has(quote.number)" @click="confirmNumber">{{busy==='activate'?t('Confirmando…'):t('Confirmar adquisición')}}</button>
                </div>
              </template>
              <template v-else>
                <p v-if="visibleCatalog.loading.value" class="working" role="status">{{ t('Cargando catálogo…') }}</p>
                <div v-else-if="visibleCatalog.failure.value" class="catalog-status">
                  <p role="alert">{{ t(visibleCatalog.failure.value) }}</p>
                  <button class="button outline small" type="button"
                    @click="visibleCatalog.expired.value ? visibleCatalog.reset() : visibleCatalog.retry()">{{visibleCatalog.expired.value?t('Volver a la primera página'):t('Reintentar')}}</button>
                </div>
                <p v-else-if="!visibleCatalog.items.value.length" role="status">{{catalogView==='voices'?t('No encontramos voces con estos filtros. Prueba Todos los idiomas o cambia el nombre.'):t('No hay números en esta búsqueda. Prueba sin código de área ni dígitos.')}}</p>

                <template v-if="catalogView==='voices'">
                  <p v-if="sampleError" role="alert">{{ t(sampleError) }}</p>
                  <p v-if="draftStatus==='No se pudo guardar el borrador'" role="alert">{{ t(draftStatus) }}.
                    <button class="text-link" type="button" @click="run('save',saveDraft)">{{ t('Reintentar guardado') }}</button></p>
                  <article v-for="voice in voiceCatalog.items.value" :key="voice.id" class="catalog-row" :class="{selected:profile.voiceId===voice.id}">
                    <div>
                      <h3>{{voice.name}}</h3>
                      <p v-if="shownVoiceLanguages(voice)[0]!" class="voice-label"><span aria-hidden="true">{{languageLabel(shownVoiceLanguages(voice)[0]!).flag}}</span> {{languageLabel(shownVoiceLanguages(voice)[0]!).text}}</p>
                      <p v-else class="voice-label">{{ t('Idioma sin etiqueta del proveedor') }}</p>
                      <details v-if="shownVoiceLanguages(voice).length>1"><summary>{{ t('Más idiomas y variantes') }}</summary>
                        <ul><li v-for="(entry, i) in shownVoiceLanguages(voice).slice(1)" :key="i"><span aria-hidden="true">{{languageLabel(entry).flag}}</span> {{languageLabel(entry).text}}</li></ul>
                      </details>
                      <p>{{voiceDescription(voice)}}</p>
                      <p v-if="voiceLanguage && sampleSource(voice) && !previewVariant(voice)?.previewUrl" class="micro">
                        {{ t('Muestra general · idioma sin confirmar') }}
                      </p>
                      <label v-if="matchingVoiceVariants(voice, voiceLanguage).length > 1" class="field">
                        <span>{{ t('Variante de preescucha') }}</span>
                        <select v-model="previewVariants[voice.id]" @change="stopSample">
                          <option :value="undefined">{{ t('Automática') }}</option>
                          <option v-for="(variant, index) in matchingVoiceVariants(voice, voiceLanguage)" :key="index" :value="variant">
                            {{ languageLabel(variant).text }}{{ variant.accent && variant.locale ? ' · ' + variant.accent : '' }}
                          </option>
                        </select>
                      </label>
                    </div>
                    <div class="catalog-actions">
                      <button v-if="sampleSource(voice)" class="button outline small" type="button"
                        :aria-label="t(playing===voice.id?'Detener muestra: {name}':'Escuchar muestra: {name}', { name: voice.name })"
                        @click="listen(voice)">
                        <span class="sample-wave" :class="{ active: playing === voice.id && sampleIsPlaying }" aria-hidden="true">
                          <span v-for="(height, index) in sampleWaveBars" :key="index"
                            :style="{ '--bar-height': height + '%', '--bar-delay': index * -75 + 'ms' }"/>
                        </span>
                        {{ playing===voice.id?t('Detener muestra'):t('Escuchar muestra') }}
                      </button>
                      <span v-else class="micro">{{ t('Muestra no disponible') }}</span>
                      <button class="button outline small" type="button" :aria-pressed="profile.voiceId===voice.id"
                        :aria-label="t(profile.voiceId===voice.id?'Voz elegida: {name}':'Elegir voz: {name}', { name: voice.name })"
                        @click="chooseVoice(voice)">{{profile.voiceId===voice.id?t('Voz elegida'):t('Elegir voz')}}</button>
                    </div>
                  </article>
                </template>
                <template v-else>
                  <article v-for="item in numberCatalog.items.value" :key="item.number" class="catalog-row" :class="{selected:quote?.number===item.number}">
                    <div>
                      <h3>{{phoneDisplay(item.number)}}</h3>
                      <p>{{ item.locality || t('Estados Unidos') }} · {{ t('{amount} al mes', { amount: soles(item.monthlyCents) }) }} · {{ t('{amount} por minuto', { amount: minute(item.minutePen) }) }}</p>
                      <span v-if="item.includedInTrial" class="status">{{ t('Incluido en la bienvenida') }}</span>
                    </div>
                    <span v-if="unavailableNumbers.has(item.number)" class="micro">{{ t('Ya no disponible') }}</span>
                    <button v-else-if="!activeNumber" class="button outline small" type="button" :aria-pressed="quote?.number===item.number"
                      :aria-label="t('Elegir número {number}', { number: phoneDisplay(item.number) })" @click="selectCatalogNumber(item)">{{quote?.number===item.number?t('Revisar selección'):t('Elegir número')}}</button>
                  </article>
                  <p v-if="numberCatalog.items.value.length && !numberCatalog.hasNext.value" class="micro">{{ t('Fin del inventario disponible para estos filtros.') }}</p>
                </template>
              </template>
            </div>
            <div class="catalog-footer">
              <button class="button outline small" type="button" :disabled="busy==='activate'" @click="closeCatalog">{{ t('Volver al borrador') }}</button>
            </div>
          </dialog>
        </template>

        <StudioHistory v-if="tab==='actividad'"/>
          <section v-if="tab==='actividad' && state" class="card form-card call-history">
            <div class="card-heading"><h2>{{ t('Historial de llamadas') }}</h2><button class="button outline small" :disabled="!!busy" @click="run('calls',refreshCalls)"><RefreshCw :size="14" aria-hidden="true"/> {{ t('Actualizar') }}</button></div>
            <label v-if="calls.length" class="field call-search"><span>{{ t('Filtrar llamadas cargadas') }}</span><input v-model="callFilter" type="search" :placeholder="t('Busca por resumen o estado')"/></label>
            <div v-if="!calls.length && !busy && !error" class="empty-state roomy"><span class="square-icon"><Phone :size="25" aria-hidden="true"/></span><h3>{{ t('Aún no hay llamadas registradas') }}</h3><p>{{ state.telephonyActive ? t('Las llamadas atendidas aparecerán aquí.') : t('Activa un número cuando quieras recibir llamadas.') }}</p><button v-if="!state.telephonyActive" class="button outline small" @click="tab='agente';step=1">{{ t('Ver números') }}</button></div>
            <p v-else-if="calls.length && !callWindow.length" role="status">{{ t('Ninguna llamada coincide con el filtro.') }}</p>
            <ul v-if="callWindow.length" class="calls-list">
              <li v-for="c in callWindow" :key="c.id"><span class="call-icon"><Phone :size="17" aria-hidden="true"/></span><div><b>{{c.summary || t('Llamada sin resumen')}}</b><small>{{new Date(c.created*1000).toLocaleString('es-PE',{timeZone:'America/Lima'})}}</small></div><span>{{c.duration}} s</span><span class="status">{{c.status}}</span></li>
            </ul>
          </section>
<section v-if="tab==='actividad'" class="card form-card"><div class="card-heading"><h3>{{ t('Tus próximas oportunidades') }}</h3><span class="status">{{ t('{count} contactos', { count: leads.length }) }}</span></div><div v-if="!leads.length" class="empty-state roomy"><Users :size="30"/><h3>{{ t('Las buenas conversaciones dejan huella.') }}</h3><p>{{ t('Los contactos capturados por tu asistente aparecerán aquí.') }}</p></div><div v-for="l in leads" :key="l.id" class="received-call"><b>{{l.name}}</b><p>{{l.reason}}</p><small>{{l.contact}}</small></div></section>


        <template v-if="tab==='costos' && state">
          <div class="two-columns">
            <section class="card form-card">
              <h2>{{ t('Tu saldo') }}</h2>
              <div class="cost-row"><b>{{ t('Saldo recargado') }}</b><span>{{ Number.isFinite(state.balancePenCents) ? soles(state.balancePenCents) : t('No disponible') }}</span></div>
              <div class="cost-row"><b>{{ t('Crédito promocional') }}</b><span>{{ state.promotion ? soles(state.promotion.remainingCents) : t('Sin crédito promocional') }}</span></div>
              <p v-if="state.promotion?.remainingCents" class="micro">{{ t('Los minutos gratuitos vencen el {date}.', { date: dateLabel(state.promotion.expires) }) }}</p>
              <p v-if="service?.retainUntil">{{ t('Recarga antes del {date} para conservar {number}.', { date: dateLabel(service.retainUntil), number: activeNumber?.number ?? '' }) }}</p>
              <p v-if="service?.renewAt">{{ t('Próxima renovación del mismo número: {date}.', { date: dateLabel(service.renewAt) }) }}</p>
              <p v-if="service?.state==='suspended'">{{ t('Llamadas en pausa. El número se sigue conservando.') }}</p>
              <p v-if="service?.state==='releasing'">{{ t('La liberación del número está en confirmación.') }}</p>
              <p v-if="state.numbers.some(n=>n.status==='trial-released') && !activeNumber">{{ t('Twilio confirmó la liberación de tu número anterior.') }}</p>
              <div class="cost-row"><b>{{ t('Prueba web') }}</b><span>{{ state.previewBudget?.available ? t('Hasta {seconds} s', { seconds: state.previewBudget.maxSeconds }) : t('Cuota no disponible') }}</span></div>
              <div class="cost-row"><b>{{ t('Consumo telefónico registrado') }}</b>
                <span>{{ billing?.recordedUsage ? t('{seconds} s · {amount}', {
                  seconds: billing.recordedUsage.seconds, amount: soles(billing.recordedUsage.chargedCents),
                }) : t('No disponible') }}</span>
              </div>
              <div class="cost-row"><b>{{ t('Tarifa configurada por minuto') }}</b><span>{{ state.rates.estimate ? minute(state.rates.minutePen) : t('No disponible') }}</span></div>
              <template v-if="state.rates.estimate">
                <div class="cost-row"><b>{{ t('Estimado mensual de conversación') }}</b>
                  <span>{{ soles(state.rates.estimate.amountCents[0]) }} – {{ soles(state.rates.estimate.amountCents[1]) }}</span>
                </div>
                <p class="micro">{{ t('{low}–{high} minutos en {minCalls}–{maxCalls} llamadas de {length} min. Entrada a número de EE. UU. · {date}.', {
                  low: state.rates.estimate.minutes[0], high: state.rates.estimate.minutes[1],
                  minCalls: state.rates.estimate.calls[0], maxCalls: state.rates.estimate.calls[1],
                  length: state.rates.estimate.minutesPerCall, date: dateLabel(state.rates.estimate.asOf),
                }) }}</p>
                <p class="micro">{{ t('Estimación con la tarifa configurada y el redondeo por llamada. El alquiler del número se calcula por separado.') }}</p>
              </template>
              <p v-else class="micro">{{ t('Estimación de consumo no disponible para este espacio.') }}</p>
              <div v-if="activeNumber" class="cost-row"><b>{{ t('Alquiler mensual') }}</b><span>{{soles(activeNumber.monthlyCents)}}</span></div>
              <p v-if="state.rates.estimate" class="micro">{{ t(state.rates.billingRule) }}</p>
              <button class="button outline small" :disabled="!!busy" @click="run('billing',loadBilling)">{{ t('Actualizar saldo') }}</button>
            </section>
            <section class="card form-card">
              <h2>{{ t('Recargar saldo') }}</h2>
              <p v-if="state.promotion?.remainingCents">{{ t('Tienes crédito de bienvenida disponible.') }}</p>
              <p v-else-if="!billing">{{ t('Consultando disponibilidad de recargas…') }}</p>
              <p v-else-if="billing.reason==='email_verification'">{{ t('Verifica tu correo con OB Auth para recargar.') }}</p>
              <p v-else-if="!billing.available">{{ t('VOZ debe completar la configuración de recargas.') }}</p>
              <form v-else @submit.prevent="run('checkout',checkout)">
                <p>{{ t('Haz un pago único desde S/ 20 en Mercado Pago.') }}</p>
                <p v-if="!billing.live">{{ t('Entorno de prueba. Usa los datos de prueba de Mercado Pago.') }}</p>
                <label class="field"><span>{{ t('Importe en soles') }}</span><input v-model.number="amount" type="number" min="20" max="5000" step="1" required/></label>
                <label class="consent"><input v-model="paymentConsent" type="checkbox"/><span>{{ validAmount ? t('Confirmo continuar al pago de {amount}.', { amount: soles(amount * 100) }) : t('Confirmo continuar al pago de la recarga.') }}</span></label>
                <button class="button primary" :disabled="!validAmount || !paymentConsent || !!busy">{{ t('Continuar a Mercado Pago') }}</button>
              </form>
            </section>
          </div>
          <section class="card form-card">
            <h2>{{ t('Recargas y movimientos') }}</h2>
            <p v-if="!billing">{{ t('Movimientos no disponibles') }}</p>
            <p v-else-if="!visibleBillingOrders.length && !billing.entries.length">{{ t('Todavía no hay movimientos.') }}</p>
            <article v-for="order in visibleBillingOrders" :key="order.id" class="number-row">
              <b>{{order.title}} · {{soles(order.priceCents)}}</b><span class="status">{{ t(paymentStatus(order.status)) }}</span>
              <a v-if="order.checkoutUrl" class="button outline small" :href="order.checkoutUrl">{{ t('Continuar pago') }}</a>
            </article>
            <article v-for="entry in billing?.entries" :key="entry.id" class="number-row"><b>{{entry.description}}</b><span>{{soles(entry.amountCents)}}</span></article>
          </section>
        </template>

        <section v-if="tab==='cuenta' && state" class="card form-card">
          <div class="account-identity">
            <span class="account-avatar" :style="{ '--avatar-hue': accountAvatarHue }" aria-hidden="true">{{ accountInitials }}</span>
            <div><h2>{{state.user.name}}</h2><p>{{identity?.email || state.user.email}}</p></div>
          </div>
          <p v-if="state.obAuth && state.user.emailVerified">{{ t('Correo confirmado por OB Auth') }}</p>
          <p v-else-if="state.obAuth">{{ t('Verifica tu correo en OB Auth y vuelve a iniciar sesión.') }}</p>
          <div class="inline-actions"><button class="button outline" :disabled="!!busy" @click="run('logout',logout)">{{ t('Cerrar sesión') }}</button><button class="button outline" @click="tab='avanzado'">{{ t('Herramientas avanzadas') }}</button></div>
        </section>
        <VozCommerce v-if="tab==='avanzado' && state"/>
      </main>
    </div>
  </div>
</template>
<style scoped>
.sample-wave{display:inline-flex;align-items:center;gap:2px;height:1.15rem;padding:0 .25rem;border-radius:.3rem;background:var(--studio-soft);color:var(--studio-accent)}
.sample-wave span{width:2px;height:var(--bar-height);border-radius:2px;background:currentColor}
.sample-wave.active span{animation:sample-wave .8s ease-in-out var(--bar-delay) infinite}
@keyframes sample-wave{0%,100%{transform:scaleY(.65)}50%{transform:scaleY(1)}}
@media(prefers-reduced-motion:reduce){.sample-wave.active span{animation:none}}

.account-identity{display:flex;align-items:center;gap:1rem;margin-bottom:1rem}
.account-identity h2,.account-identity p{margin:0;overflow-wrap:anywhere}
.account-identity p{color:var(--studio-muted)}
.account-avatar{display:grid;place-items:center;flex:none;width:3.5rem;height:3.5rem;border-radius:50%;font-weight:750;letter-spacing:.04em;color:#fff;background:linear-gradient(145deg,hsl(var(--avatar-hue) 55% 32%),hsl(calc(var(--avatar-hue) + 40) 55% 25%))}

.studio-numbers li{padding:.5rem 0}.studio-numbers span,.studio-numbers small{display:block}
.studio-rehearsal{margin-bottom:1rem}.header-balance{white-space:nowrap}
@media(max-width:375px){.app-header> b{display:none}}
.studio-columns{display:grid;grid-template-columns:minmax(0,1.3fr) minmax(275px,.85fr);align-items:start;gap:1rem}
.studio-columns>.agent-preview:only-child{grid-column:1/-1}.studio-editor{min-width:0;display:grid;gap:1rem}.studio-editor fieldset{min-width:0;margin:0}
@media(max-width:900px){.studio-columns{grid-template-columns:minmax(0,1fr)}}

.agent-steps{display:flex;gap:.55rem;flex-wrap:wrap;margin-bottom:1.25rem}
.agent-decisions{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:1rem;margin-bottom:1.2rem}
.decision{padding:1rem;display:flex;flex-direction:column;align-items:start;gap:.6rem}
.decision>div{display:flex;align-items:center;gap:.5rem;color:var(--studio-text)}
.decision h2{font-size:1rem;margin:0}.decision p{font-size:.9rem;margin:0;color:var(--studio-muted);overflow-wrap:anywhere}
.decision .button{margin-top:auto}
.catalog-dialog{padding:0;border:1px solid #b5c69f;border-radius:20px;background:#fbfaf6;color:var(--ink);width:min(48rem,calc(100% - 2rem));max-height:calc(100dvh - 3rem);overflow:hidden;box-shadow:0 24px 70px #16291d44}
.catalog-dialog[open]{display:flex;flex-direction:column}.catalog-dialog::backdrop{background:#182b22a8}
.catalog-header,.catalog-footer{padding:.9rem 1.15rem}.catalog-header{padding-bottom:0}.catalog-header h2{margin:0}.catalog-header p{font-size:.92rem;margin:.4rem 0}
.catalog-intro{display:flex;align-items:center;justify-content:space-between;gap:.65rem}.catalog-intro .button{flex:none}
.catalog-filters{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.4fr) auto;align-items:end;gap:.65rem;margin:.65rem 0}
.catalog-filters.voice-filters{grid-template-columns:minmax(0,1fr) minmax(0,1.4fr)}
.catalog-filters.number-filters{grid-template-columns:minmax(0,1.3fr) minmax(0,1fr) minmax(0,1fr) auto}
.catalog-filters .field{margin:0;min-width:0}.catalog-filters .field>span{font-size:.8rem}.catalog-filters :is(input,select){min-width:0;width:100%;font-size:.85rem;padding:.55rem}
.catalog-body{overflow:auto;overscroll-behavior:contain;min-height:0;padding:.3rem 1.15rem .75rem}
.catalog-footer{border-top:1px solid var(--line);display:flex;justify-content:flex-end}
.catalog-row{display:grid;grid-template-columns:minmax(0,1fr) auto;align-items:center;gap:.8rem;border-bottom:1px solid var(--line);padding:.85rem .4rem}
.catalog-row.selected{background:var(--studio-soft)}.catalog-row h3{font-size:.95rem;margin:0;overflow-wrap:anywhere}
.catalog-row p{font-size:.85rem;margin:.3rem 0}.catalog-row details{font-size:.82rem;margin:.3rem 0}.catalog-row summary{cursor:pointer}
.voice-label{font-weight:600;color:#31594b}.catalog-actions{display:flex;gap:.35rem;flex-wrap:wrap;justify-content:end}
.catalog-status{padding:.5rem 0}.quote-terms{display:grid;gap:.55rem}.quote-terms>div{display:flex;justify-content:space-between;gap:1rem;border-bottom:1px solid var(--line);padding:.45rem 0}.quote-terms dd{margin:0;font-weight:700;text-align:right}
.journey-controls{display:flex;justify-content:flex-end;gap:.75rem;margin-top:1.25rem}
.panel-content>.card,.panel-content>.two-columns{margin-bottom:1rem}
.number-row .inline-actions{flex-wrap:wrap}
@media(max-width:750px){
  .app-main{margin-left:0;width:100%;min-width:0}
  .panel-content{padding-bottom:calc(8rem + env(safe-area-inset-bottom))}
  .sidebar{inset:auto 0 0;width:100%;height:auto;padding:.4rem max(.5rem,env(safe-area-inset-right)) calc(.4rem + env(safe-area-inset-bottom));display:block}
  .sidebar>.wordmark,.sidebar>.workspace-switch{display:none}
  .sidebar nav{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:.25rem}
  .sidebar nav button{display:flex;flex-direction:column;justify-content:center;align-items:center;gap:.25rem;font-size:.73rem;line-height:1.2;padding:.5rem .25rem;width:100%;min-height:3rem}
  .sidebar nav button span{display:inline}
  .agent-steps{display:grid;grid-template-columns:repeat(2,minmax(0,1fr))}
  .agent-steps button{white-space:normal;text-align:center;line-height:1.25;min-height:2.65rem;padding:.45rem .3rem}
  .agent-decisions{grid-template-columns:1fr;gap:.5rem}
  .decision{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:.35rem .55rem;padding:.65rem}
  .decision p{grid-row:2}.decision .button{grid-column:2;grid-row:1 / span 2;align-self:center}
  .catalog-dialog{width:calc(100% - 1rem);max-height:calc(100dvh - 1rem)}
  .catalog-header,.catalog-body,.catalog-footer{padding-inline:.65rem}
  .catalog-filters,.catalog-filters.number-filters{grid-template-columns:repeat(2,minmax(0,1fr));gap:.4rem}
  .catalog-filters .button{justify-self:start}
  .catalog-row{grid-template-columns:1fr;gap:.35rem}.catalog-actions{justify-content:start}
  .catalog-row>button{justify-self:start}
  .number-row{flex-wrap:wrap}
  .number-row>div:first-child{min-width:50%}
}

.decision{padding:.75rem 1rem}.decision p{margin:.25rem 0 .6rem}
@media(max-width:600px){
 .decision{padding:.55rem .65rem}.decision p{margin:0}.decision .button{font-size:.8rem}
 .agent-decisions .decision:nth-child(2) p{grid-column:1/-1}
 .page-heading{align-items:flex-start;gap:.5rem}.page-heading .button{flex-shrink:0}
 .studio-columns .agent-preview{position:static}
}
</style>
