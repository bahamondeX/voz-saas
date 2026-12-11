<script setup lang="ts">
import { ArrowLeft, ArrowRight, AudioLines, CalendarDays, Check, Command, CornerDownLeft, Headphones, Mic, Plus, Settings2, Square, X } from 'lucide-vue-next';
import '~/assets/conversation-studio.css';
import { beginHandoff, handoffKey, readHandoff } from '~/utils/conversationHandoff';
import { calendarFits, fields, move, proposedInstructions, suggestDraft, type Draft, type Flow, type PreviewCard } from '~/utils/conversationPreview';

useSeoMeta({ title: 'Voz Studio · Borrador conversacional', robots: 'noindex, nofollow' });
const route=useRoute();
const { locale } = useStudioPreferences();
const en = computed(() => locale.value === 'en');
const ui = (es: string, english: string) => en.value ? english : es;
const flow = ref<Flow>({stage:'welcome'});
const draft = reactive<Draft>({goal:'', escalation:'', tools:'', instructions:'', greeting:'', language:'es', calendar:'review'});
const wording = [
  ['¿Qué quieres que haga tu agente cuando alguien llame?', 'What should your agent do when someone calls?'],
  ['¿Cuándo debe pasar la llamada a una persona?', 'When should it hand the call to a person?'],
  ['¿Qué necesita consultar o cambiar durante la llamada?', 'What does it need to look up or change during a call?'],
] as const;
const example = [
  ['Agenda mantenimiento de autos; si no hay hueco, pásalo a recepción.', 'Schedule maintenance. If there is no opening, transfer to reception.'],
  ['Si no hay un horario disponible, deriva a recepción.', 'If no time is available, transfer to reception.'],
  ['Consultar horarios en Calendar antes de proponer una cita.', 'Check Calendar before proposing an appointment.'],
] as const;
const prompt = (index: number) => { const copy = wording[index]; return copy ? ui(copy[0], copy[1]) : ''; };
const sample = (index: number) => { const copy = example[index]; return copy ? ui(copy[0], copy[1]) : ''; };
const questionIndex = computed(() => flow.value.stage === 'discovery' || flow.value.stage === 'drafting' ? flow.value.index : 0);
const panel = ref<'chat'|'agent'|'test'>('chat');
const input = ref('');
const textarea = ref<HTMLTextAreaElement>();
const studioTitle = ref<HTMLElement>();
const draftTitle = ref<HTMLElement>();
const chat = ref<HTMLElement>();
const chatPanel = ref<HTMLElement>();
const draftPanel = ref<HTMLElement>();
const permission = ref<HTMLDialogElement>();
const palette = ref<HTMLDialogElement>();
const query = ref('');
const drawer = ref<HTMLDialogElement>();
const restore = ref<HTMLDialogElement>();
const issue = ref('');
const saveState = ref<'unsaved'|'saving'|'saved'|'error'>('unsaved');
const savedDraft = ref<Draft>();
const retry = ref<string>();
const editReturn = ref<'review'|'studio'>();
const active = computed(() => flow.value.stage === 'studio');
const hasCalendar = computed(() => calendarFits(draft));
const reviewed = computed(() => ['review','connecting','studio'].includes(flow.value.stage));
const reviewCards = computed<PreviewCard[]>(() => hasCalendar.value ? [{type:'connector_recommendation',connector:'calendar'}] : []);
const key = 'voz.studio.conversation-preview.v1';
let timer: ReturnType<typeof setTimeout> | undefined;
let opener: HTMLElement | null = null;

onMounted(() => {
  draft.language = en.value ? 'en' : 'es';
  if (route.query.retomar === '1') {
    const pending = readHandoff(sessionStorage);
    if (pending && !pending.workspace) {
      Object.assign(draft,pending.draft);
      flow.value = pending.turn.stage==='discovery' ? {stage:'discovery', index:pending.turn.index} : {stage:pending.turn.stage};
      input.value = pending.turn.input;
      if (pending.turn.stage==='review'||pending.turn.stage==='studio') panel.value='agent';
      window.addEventListener('keydown', shortcut);
      return;
    }
  }
  try {
    const raw = sessionStorage.getItem(key);
    const parsed = raw && JSON.parse(raw);
    if (parsed && [...fields,'instructions','greeting'].every(k=>typeof parsed[k]==='string')
      && ['es','en','pt'].includes(parsed.language) && ['review','skipped'].includes(parsed.calendar)) {
      savedDraft.value = parsed;
      restore.value?.showModal();
    }
  } catch { /* Storage is optional. */ }
  window.addEventListener('keydown', shortcut);
});
onBeforeUnmount(() => {
  clearTimeout(timer);
  window.removeEventListener('keydown', shortcut);
});
function shortcut(event: KeyboardEvent) {
  if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase()==='k') {
    if (permission.value?.open || drawer.value?.open || restore.value?.open) return;
    event.preventDefault();
    if (palette.value?.open) palette.value.close();
    else openDialog(palette.value);
  }
}
function openDialog(dialog: HTMLDialogElement | undefined) {
  if (!dialog || dialog.open) return;
  opener = document.activeElement as HTMLElement;
  dialog.showModal();
}
function closeDialog() {
  opener?.focus();
  opener = null;
}
function submit(text = input.value, skip = false) {
  if ((!text.trim() && !skip) || text.length > 520) return;
  const next = move(flow.value, {type:'submit',text:text.trim()});
  if (next.stage !== 'drafting' || next === flow.value) return;
  const scroll = chat.value;
  const following = !scroll || scroll.scrollHeight - scroll.clientHeight - scroll.scrollTop < 100;
  issue.value = '';
  flow.value = next;
  timer = setTimeout(async () => {
    if (toRaw(flow.value) !== next) return;
    const field = fields[next.index];
    if (!field) return;
    const followsSuggestion = draft.instructions === proposedInstructions(draft);
    draft[field] = next.text;
    if (editReturn.value && followsSuggestion) draft.instructions = proposedInstructions(draft);
    input.value = '';
    retry.value = undefined;
    saveState.value = 'unsaved';
    flow.value = editReturn.value ? { stage: editReturn.value } : move(next,{type:'complete'});
    editReturn.value = undefined;
    if (reviewed.value) {
      suggestDraft(draft,en.value);
      panel.value='agent';
    }
    await nextTick();
    if (following && scroll) scroll.scrollTop = scroll.scrollHeight;
    if (reviewed.value) draftTitle.value?.focus();
    else textarea.value?.focus({preventScroll:true});
  }, 420);
}
function cancelTurn() {
  if (flow.value.stage!=='drafting') return;
  clearTimeout(timer);
  retry.value = flow.value.text;
  input.value = flow.value.text;
  flow.value = move(flow.value,{type:'stop'});
  issue.value = ui('Turno cancelado. El texto sigue en la entrada.','Turn canceled. Your text is still in the composer.');
  void nextTick(() => textarea.value?.focus({preventScroll:true}));
}
function edit(index: number) {
  const field = fields[index];
  if (!field || flow.value.stage === 'drafting') return;
  if (flow.value.stage==='review'||flow.value.stage==='studio') editReturn.value=flow.value.stage;
  input.value = draft[field];
  retry.value = undefined;
  flow.value = index === 0 ? {stage:'welcome'} : {stage:'discovery',index};
  panel.value='chat';
  void nextTick(() => textarea.value?.focus());
}
async function openStudio() {
  if (flow.value.stage !== 'review') return;
  const panels = [chatPanel.value, draftPanel.value];
  const before = panels.map(element => element?.getBoundingClientRect());
  flow.value = move(flow.value,{type:'open'});
  panel.value='agent';
  await nextTick();
  if (!matchMedia('(prefers-reduced-motion: reduce)').matches) {
    for (const [index,element] of panels.entries()) {
      const previous = before[index];
      const current = element?.getBoundingClientRect();
      if (!element || !previous?.width || !current?.width) continue;
      element.animate([
        {transformOrigin:'top left', transform:`translate(${previous.x-current.x}px, ${previous.y-current.y}px) scaleX(${previous.width/current.width})`},
        {transformOrigin:'top left', transform:'none'},
      ], {duration:440, easing:'cubic-bezier(.16,1,.3,1)'});
    }
  }
  studioTitle.value?.focus({preventScroll:true});
}
function showPermissions() {
  flow.value = move(flow.value,{type:'connect'});
  openDialog(permission.value);
}
function permissionClosed() {
  flow.value = move(flow.value,{type:'back'});
  closeDialog();
}
function skipCalendar() {
  draft.calendar='skipped';
  saveState.value='unsaved';
  permission.value?.close();
}
async function save() {
  saveState.value='saving';
  await nextTick();
  try {
    sessionStorage.setItem(key, JSON.stringify(draft));
    saveState.value='saved';
  } catch { saveState.value='error'; }
}
async function continueToAccount() {
  if (flow.value.stage==='drafting') return;
  try {
    sessionStorage.setItem(handoffKey, JSON.stringify(beginHandoff(draft,flow.value,input.value)));
  } catch {
    saveState.value='error';
    return;
  }
  await navigateTo('/acceder?borrador=1');
}
function restoreDraft() {
  if (savedDraft.value) {
    Object.assign(draft,savedDraft.value);
    flow.value={stage:'review'};
    panel.value='agent';
    saveState.value='saved';
  }
  restore.value?.close();
}
function keyboard(event: KeyboardEvent) {
  if (event.key==='Enter' && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    submit();
  }
}
const commands = computed(() => [
  {name:ui('Volver al chat','Back to chat'), run:()=>{panel.value='chat'; void nextTick(()=>textarea.value?.focus());}},
  {name:ui('Abrir Studio','Open Studio'), run:openStudio, disabled:!reviewed.value || active.value},
  {name:ui('Ver créditos','View credits'), run:()=>void nextTick(()=>openDialog(drawer.value))},
  {name:ui('Ir a la prueba','Go to the test'), run:()=>{panel.value='test';}, disabled:!active.value},
].filter(item=>item.name.toLowerCase().includes(query.value.toLowerCase())));
function choose(run: () => void) { palette.value?.close(); run(); }
function arrow(event: KeyboardEvent) {
  if (!['ArrowDown','ArrowUp'].includes(event.key)) return;
  const usable = Array.from(palette.value?.querySelectorAll<HTMLButtonElement>('.command-list button:not(:disabled)') ?? []);
  if (!usable.length) return;
  event.preventDefault();
  const position = usable.indexOf(document.activeElement as HTMLButtonElement);
  const next = position < 0 ? (event.key==='ArrowDown' ? 0 : usable.length-1) : (position + (event.key==='ArrowDown'?1:-1) + usable.length)%usable.length;
  usable[next]?.focus();
}
const savingLabel = computed(() => ({ unsaved:ui('Sin guardar','Unsaved'), saving:ui('Guardando…','Saving…'), saved:ui('Guardado en esta pestaña','Saved in this tab'), error:ui('No se pudo guardar','Could not save') })[saveState.value]);
</script>
<template>
  <div class="conversation-theme studio">
    <header class="studio-top cs-glass">
      <NuxtLink to="/" class="studio-brand"><AudioLines :size="22" aria-hidden="true"/>Voz Studio</NuxtLink>
      <span class="preview-tag cs-mono">{{ ui('Preview local','Local preview') }}</span>
      <div class="top-buttons">
        <button type="button" class="cs-btn shortcut" @click="openDialog(palette)"><Command :size="16" aria-hidden="true"/> K</button>
        <button type="button" class="cs-btn" @click="openDialog(drawer)">{{ ui('Créditos','Credits') }}</button>
        <button class="cs-btn real-space" :disabled="flow.stage==='drafting'" type="button" @click="continueToAccount">{{ ui('Mi espacio','My workspace') }}<ArrowRight :size="15" aria-hidden="true"/></button>
      </div>
    </header>
    <div class="studio-shell">
      <div class="studio-heading">
        <div><NuxtLink to="/" class="back"><ArrowLeft :size="15" aria-hidden="true"/>{{ ui('Inicio','Home') }}</NuxtLink>
          <h1 ref="studioTitle" tabindex="-1">{{ active ? ui('Tu espacio de trabajo','Your workspace') : ui('Diseña tu primer agente','Design your first agent') }}</h1>
        </div>
        <span class="cs-mono save-state" role="status">{{ savingLabel }}</span>
      </div>
      <nav class="studio-tabs" :aria-label="ui('Vista del Studio','Studio view')">
        <button type="button" class="cs-btn" :aria-pressed="panel==='chat'" @click="panel='chat'">{{ ui('Chat','Chat') }}</button>
        <button type="button" class="cs-btn" :aria-pressed="panel==='agent'" @click="panel='agent'">{{ ui('Agente','Agent') }}</button>
        <button v-if="active" type="button" class="cs-btn" :aria-pressed="panel==='test'" @click="panel='test'">{{ ui('Prueba','Test') }}</button>
      </nav>
      <div class="workspace" :class="{ active }">
        <section ref="chatPanel" class="chat-panel" :class="{'mobile-hidden': panel!=='chat'}" :aria-label="ui('Conversación de diseño','Design conversation')">
          <div class="panel-top"><AudioLines :size="17" aria-hidden="true"/><strong>{{ ui('Conversación','Conversation') }}</strong></div>
          <div ref="chat" class="conversation-log">
            <div v-for="(field,index) in fields" :key="field" class="turn">
              <template v-if="draft[field]">
                <p class="prompt-previous">{{ prompt(index) }}</p>
                <div class="answer">{{ draft[field] }}<button type="button" class="edit-turn" :disabled="flow.stage==='drafting'" @click="edit(index)">{{ ui('Editar','Edit') }}</button></div>
              </template>
            </div>
            <div v-if="flow.stage==='welcome' || flow.stage==='discovery' || flow.stage==='drafting'" class="current-question">
              <p>{{ prompt(questionIndex) }}</p>
              <button v-if="flow.stage!=='drafting'" class="example" type="button" @click="input=sample(questionIndex); textarea?.focus()"><Plus :size="15" aria-hidden="true"/>{{ sample(questionIndex) }}</button>
            </div>
            <p v-if="reviewed && !active" class="current-question">{{ ui('Revisa el borrador y ajusta lo que necesites antes de abrir Studio.','Review the draft and adjust it before opening Studio.') }}</p>
            <p v-if="active" class="current-question">{{ ui('Puedes revisar el saludo o escuchar una demo grabada. No se ha iniciado una llamada.','You can review the greeting or hear the recording. No call has started.') }}</p>
          </div>
          <div v-if="!reviewed" class="composer">
            <label class="sr-only" for="conversation-input">{{ ui('Tu respuesta','Your answer') }}</label>
            <textarea id="conversation-input" ref="textarea" v-model="input" :readonly="flow.stage==='drafting'" maxlength="520" :placeholder="ui('Describe lo que necesitas…','Describe what you need…')" rows="2" @keydown="keyboard"/>
            <div class="composer-controls">
              <button v-if="flow.stage==='discovery'" type="button" class="cs-btn quiet" @click="submit('',true)">{{ ui('Omitir','Skip') }}</button>
              <button v-if="retry && flow.stage!=='drafting'" type="button" class="cs-btn" @click="submit()">{{ ui('Reintentar','Retry') }}</button>
              <button v-if="flow.stage==='drafting'" type="button" class="cs-btn" @click="cancelTurn"><Square :size="14" aria-hidden="true"/>{{ ui('Cancelar','Cancel') }}</button>
              <button v-else type="button" class="cs-btn primary" :disabled="!input.trim()" @click="submit()">{{ ui('Enviar','Send') }}<CornerDownLeft :size="15" aria-hidden="true"/></button>
            </div>
            <span role="status" class="composer-status">{{ flow.stage==='drafting' ? ui('Preparando el borrador…','Preparing draft…') : issue }}</span>
          </div>
        </section>
        <section ref="draftPanel" class="draft-panel" :class="{'mobile-hidden':panel==='chat'||panel==='test'}" aria-labelledby="draft-heading">
          <div class="panel-top"><Settings2 :size="17" aria-hidden="true"/><h2 id="draft-heading" ref="draftTitle" tabindex="-1">{{ ui('Borrador del agente','Agent draft') }}</h2></div>
          <div class="draft-content">
            <p v-if="!draft.goal && !reviewed" class="subtle">{{ ui('Las propuestas aparecerán aquí a medida que avances.','Suggestions appear here as you go.') }}</p>
            <dl v-if="!reviewed && draft.goal">
              <template v-for="(field,index) in fields" :key="field"><template v-if="draft[field]">
                <dt>{{ [ui('Objetivo','Goal'),ui('Derivación','Handoff'),ui('Herramientas','Tools')][index] }}</dt><dd>{{ draft[field] }}</dd>
              </template></template>
            </dl>
            <template v-if="reviewed">
              <label>{{ ui('Instrucciones propuestas','Suggested instructions') }}<textarea v-model="draft.instructions" maxlength="8000" rows="5" @input="saveState='unsaved'"/></label>
              <label>{{ ui('Primer saludo','First greeting') }}<input v-model="draft.greeting" maxlength="600" @input="saveState='unsaved'"></label>
              <label>{{ ui('Idioma','Language') }}<select v-model="draft.language" @change="saveState='unsaved'"><option value="es">Español</option><option value="en">English</option><option value="pt">Português</option></select></label>
              <article v-for="card in reviewCards" :key="card.type" class="recommend">
                <CalendarDays :size="19" aria-hidden="true"/><div><strong>Google Calendar</strong>
                  <p>{{ ui('Se recomienda para consultar horarios antes de ofrecer una cita.','Recommended for checking availability before offering an appointment.') }}</p>
                  <button v-if="!active && draft.calendar!=='skipped'" type="button" class="cs-btn" @click="showPermissions">{{ ui('Revisar permisos','Review permissions') }}</button>
                  <span v-else class="subtle">{{ draft.calendar==='skipped' ? ui('Omitido para esta prueba','Skipped for this test') : ui('Sin conectar','Disconnected') }}</span>
                </div>
              </article>
              <div class="draft-actions">
                <button type="button" class="cs-btn" :disabled="saveState==='saving'" @click="save">{{ ui('Guardar borrador local','Save local draft') }}</button>
                <button v-if="!active" type="button" class="cs-btn primary" @click="openStudio">{{ ui('Abrir Studio','Open Studio') }}<ArrowRight :size="17" aria-hidden="true"/></button>
                <button v-else type="button" class="cs-btn primary" @click="panel='test'"><Headphones :size="16" aria-hidden="true"/>{{ ui('Ir a la prueba','Go to the test') }}</button>
                <button type="button" class="cs-btn" @click="continueToAccount">{{ ui('Continuar en mi cuenta','Continue in my account') }}</button>
              </div>
            </template>
          </div>
        </section>
        <section v-if="active && panel==='test'" class="test-panel" aria-labelledby="test-heading">
          <div class="panel-top"><Mic :size="17" aria-hidden="true"/><h2 id="test-heading">{{ ui('Primera prueba','First test') }}</h2></div>
          <div class="draft-content"><ConversationTest/></div>
        </section>
      </div>
    </div>
    <dialog ref="permission" class="cs-dialog cs-glass" aria-labelledby="permissions-heading" @close="permissionClosed">
      <h2 id="permissions-heading">Google Calendar</h2><p>{{ ui('Consultar horarios requiere el calendario que autorices. Una reserva exige permisos de escritura independientes y confirmación. Este preview no inicia OAuth.', 'Checking times requires access to your selected calendar. Booking requires separate write permission and confirmation. This preview does not start OAuth.') }}</p>
      <menu><button autofocus type="button" class="cs-btn primary" @click="skipCalendar">{{ ui('Omitir y seguir','Skip and continue') }}</button><button type="button" class="cs-btn" @click="permission?.close()">{{ ui('Volver al borrador','Back to draft') }}</button></menu>
    </dialog>
    <dialog ref="drawer" class="cs-dialog cs-glass" aria-labelledby="credits-heading" @close="closeDialog">
      <h2 id="credits-heading">{{ ui('Créditos','Credits') }}</h2><p>{{ ui('Saldo confirmado: sin datos en el preview. Uso provisional: no disponible. La demo grabada no tiene cargo. Consulta tu saldo y la tarifa vigente en tu espacio.', 'Confirmed balance: unavailable in preview. Provisional use: unavailable. Playback is free. Check your balance and current rate in your workspace.') }}</p>
      <menu><NuxtLink to="/acceder" class="cs-btn primary" no-prefetch>{{ ui('Ver mi espacio','Open my workspace') }}</NuxtLink><button autofocus class="cs-btn" type="button" @click="drawer?.close()">{{ ui('Cerrar','Close') }}</button></menu>
    </dialog>
    <dialog ref="palette" class="cs-dialog cs-glass" :aria-label="ui('Acciones de Studio','Studio actions')" @close="closeDialog" @keydown="arrow">
      <label>{{ ui('Buscar acción','Find an action') }}<input v-model="query" autofocus type="search"></label>
      <ul class="command-list"><li v-for="action in commands" :key="action.name"><button class="cs-btn" type="button" :disabled="action.disabled" @click="choose(action.run)">{{ action.name }}</button></li></ul>
      <p v-if="!commands.length">{{ ui('Sin resultados','No results') }}</p>
      <button class="cs-btn" type="button" @click="palette?.close()"><X :size="16" aria-hidden="true"/>{{ ui('Cerrar','Close') }}</button>
    </dialog>
    <dialog ref="restore" class="cs-dialog cs-glass" aria-labelledby="restore-heading">
      <h2 id="restore-heading">{{ ui('Hay un borrador guardado','You have a saved draft') }}</h2>
      <menu><button class="cs-btn primary" type="button" autofocus @click="restoreDraft">{{ ui('Recuperar','Resume') }}</button><button class="cs-btn" type="button" @click="restore?.close()">{{ ui('Empezar aquí','Start here') }}</button></menu>
    </dialog>
  </div>
</template>
<style scoped>
.studio-top,.studio-heading,.studio-tabs,.top-buttons,.panel-top,.composer-controls,.draft-actions,.back{display:flex;align-items:center;gap:12px}
.studio-top{padding:10px 24px;position:sticky;top:0;z-index:2}.studio-brand{display:flex;align-items:center;gap:8px;font-size:1.05rem;font-weight:760;white-space:nowrap}.studio-brand svg,.panel-top svg{color:var(--accent)}.preview-tag,.save-state{color:var(--muted);font-size:.75rem}.top-buttons{margin-left:auto}
.studio-shell{max-width:1440px;padding:24px 32px 40px;margin:auto}.studio-heading{justify-content:space-between;align-items:end;margin-bottom:16px}.studio-heading h1{margin:4px 0;font-size:clamp(1.55rem,3vw,2.5rem);letter-spacing:-.035em}.back{color:var(--muted);gap:4px;font-size:.9rem}
.studio-tabs{display:none;margin:0 0 12px}.studio-tabs [aria-pressed=true]{border-color:var(--accent)}
.workspace{display:grid;grid-template-columns:minmax(0,1.1fr) minmax(0,.9fr);gap:16px;align-items:start;grid-auto-rows:min-content}
.workspace.active{grid-template-columns:minmax(0,.8fr) minmax(0,1.2fr)}
.workspace:has(.test-panel){grid-template-columns:minmax(0,.7fr) minmax(0,1.3fr)}.workspace:has(.test-panel) .draft-panel{display:none}.workspace:has(.test-panel) .studio-tabs{display:flex}
.chat-panel,.draft-panel,.test-panel{border:1px solid var(--edge);background:var(--surface-1);border-radius:22px;min-width:0;box-shadow:var(--card-shadow)}
.chat-panel{border-radius:28px;overflow:hidden}.panel-top{padding:14px 20px;border-bottom:1px solid var(--edge)}.panel-top h2{font-size:1rem;margin:0}
.conversation-log{padding:16px 20px;min-height:240px;max-height:43vh;overflow:auto}.turn:empty{display:none}
.prompt-previous,.current-question{max-width:52ch}.prompt-previous{font-size:.85rem;color:var(--muted)}.current-question{font-size:clamp(1.14rem,2vw,1.6rem);line-height:1.3}
.answer{background:var(--surface-3);border-radius:14px 14px 4px 14px;margin:8px 0 16px auto;padding:12px;max-width:90%;overflow-wrap:anywhere}.edit-turn{display:block;color:var(--listen);background:none;border:0;padding:4px 0;cursor:pointer}
.example{display:flex;align-items:center;gap:8px;text-align:left;background:var(--surface-2);color:var(--muted);border:1px solid var(--highlight);border-radius:14px;min-height:44px;padding:8px;margin-top:12px;cursor:pointer;font-size:.82rem}
.composer{padding:12px 16px;border-top:1px solid var(--edge);background:var(--surface-2)}
.studio textarea,.studio input,.studio select{width:100%;background:var(--bg);border:1px solid var(--highlight);color:var(--text);border-radius:10px;padding:10px 12px}.studio textarea{resize:vertical}.composer-controls{justify-content:flex-end;margin-top:6px;flex-wrap:wrap}.composer-status{font-size:.8rem;color:var(--muted);display:block}
.draft-content{display:grid;gap:12px;padding:20px}.draft-content dl{margin:0}.draft-content dt{color:var(--muted);font-size:.85rem}.draft-content dd{margin:2px 0 12px;overflow-wrap:anywhere}.subtle{color:var(--muted)}.draft-content label,.cs-dialog label{font-size:.85rem;color:var(--muted);display:grid;gap:5px}.draft-actions{flex-wrap:wrap}
.recommend{border:1px solid var(--edge);background:var(--surface-2);border-radius:14px;display:flex;gap:12px;padding:12px}.recommend svg{color:var(--accent);flex-shrink:0}.recommend p{font-size:.875rem;color:var(--muted);margin:6px 0}.command-list{list-style:none;padding:0;display:grid;gap:6px}.command-list button{width:100%;justify-content:flex-start}
.sr-only{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%);white-space:nowrap}
@media(max-width:800px){.studio-shell{padding:16px 12px 28px}.studio-top{padding:10px 12px;gap:6px}.studio-top .cs-btn{padding:6px 9px}.real-space{display:none}.studio-heading{align-items:start}.studio-tabs{display:flex}.workspace,.workspace.active,.workspace:has(.test-panel){grid-template-columns:minmax(0,1fr)}.mobile-hidden{display:none}.conversation-log{min-height:210px}.draft-content{padding:14px}.preview-tag{font-size:.63rem}}
</style>
