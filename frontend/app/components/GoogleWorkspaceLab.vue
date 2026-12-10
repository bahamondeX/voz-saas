<script setup lang="ts">
type Card = {
  id: string;
  service: string;
  label: string;
  target: string;
  scope: string;
  blocked: string;
  writes: boolean;
};
type Draft = {
  case: string;
  name: string;
  service: string;
  start: string;
  availabilityMinutes: 5 | 15;
  mode: "simulation" | "real";
  tools: string[];
};
type Run = {
  id: string;
  mode: string;
  tool: string;
  target: string;
  change: string;
  result?: string;
  providerFixture?: boolean;
  mailTransport?: string;
  mcpRoutingHeaders?: boolean;
  legacyReconciled?: boolean;
  localPreviewOnly?: boolean;
  googleConfirmation?: string;
  deliveryStatus?: "pending_approval";
  status: string;
  revision: number;
};
type State = {
  workspaceId: string;
  bound: boolean;
  draft: Draft;
  revision: number;
  cards: Card[];
  history: Run[];
};
const props = defineProps<{ step: number }>();
const emit = defineEmits<{ navigate: [step: number] }>();
const state = ref<State>(),
  form = ref<Draft>(),
  proposal = ref<Run>();
const reviewEl = ref<HTMLElement>();
const editing = ref(false),
  busy = ref(false),
  error = ref(""),
  notice = ref("");
function editProposal() {
  editing.value = true;
}
defineExpose({ editProposal });
const base = "studio/google-lab";
function display(s: State) {
  state.value = s;
  form.value = { ...structuredClone(s.draft), availabilityMinutes: s.draft.availabilityMinutes ?? 15 };
}
async function perform(task: () => Promise<void>) {
  if (busy.value) return;
  busy.value = true;
  error.value = "";
  notice.value = "";
  try {
    await task();
  } catch (e) {
    error.value = (e as Error).message;
  } finally {
    busy.value = false;
  }
}
async function refresh() {
  display(await api<State>(base));
}
onMounted(() => perform(refresh));
watch(
  () => props.step,
  () => {
    proposal.value = undefined;
    error.value = "";
    notice.value = "";
  },
);
async function save() {
  if (!form.value || !state.value) return;
  const body = { ...form.value, revision: state.value.revision };
  await perform(async () => {
    display(await api<State>(base, { method: "PUT", body }));
    editing.value = false;
    proposal.value = undefined;
    notice.value = "Configuración del laboratorio guardada.";
  });
}
async function prepare(card: Card) {
  proposal.value = undefined;
  await perform(async () => {
    proposal.value = await api<Run>(base + "/prepare", {
      body: {
        tool: card.id,
        target: card.target,
        revision: state.value!.revision,
      },
    });
    await nextTick();
    reviewEl.value?.focus();
  });
}
async function execute(
  action: "execute" | "reconcile" | "reconcile-gmail" = "execute",
  googleDecision?: "allow_once" | "deny",
) {
  const p = proposal.value;
  if (!p) return;
  await perform(async () => {
    try {
      const result = await api<Run>(
        base + "/" + encodeURIComponent(p.id) + "/" + action,
        { body: { confirm: true, ...(googleDecision ? { googleDecision } : {}) } },
      );
      proposal.value = result;
      await refresh();
    } catch (e) {
      await refresh();
      proposal.value = state.value?.history.find((r) => r.id === p.id);
      throw e;
    }
  });
}
const selected = computed(
  () =>
    state.value?.cards.filter((c) => state.value?.draft.tools.includes(c.id)) ||
    [],
);
const previewTitle = computed(
  () => state.value?.cards.find((c) => c.id === proposal.value?.tool)?.label,
);
const statusText: Record<string, string> = {
  pending: "Pendiente de confirmar",
  provider_confirmation: "Pendiente de confirmación de Gmail",
  denied: "Rechazada",
  done: "Completada",
  review: "Resultado incierto",
  executing: "En curso",
  blocked: "Bloqueado",
};
function labStatus(run: Run) {
  return run.deliveryStatus === "pending_approval" && ["pending", "done"].includes(run.status)
    ? "Pendiente de aprobación"
    : statusText[run.status];
}
</script>

<template>
  <section
    class="card form-card workspace-lab"
    aria-labelledby="workspace-lab-heading"
  >
    <div class="card-heading">
      <h2 id="workspace-lab-heading">Recepción con Google Workspace</h2>
      <span v-if="state" class="status">{{
        editing && form
          ? form.mode === "real"
            ? "Borrador · laboratorio real"
            : "Borrador · simulación"
          : state.draft.mode === "real"
            ? "Laboratorio real"
            : "Simulación"
      }}</span>
    </div>
    <template v-if="state && form">
      <template v-if="step === 2">
        <p>
          Prepara un caso de recepción y elige qué podrá hacer cada herramienta.
        </p>
        <details class="workspace-identity">
          <summary>Workspace de esta sesión</summary>
          <p>
            <code>{{ state.workspaceId }}</code
            ><br />{{
              state.bound
                ? "Vinculado al laboratorio"
                : "Sin vínculo con los destinos reales"
            }}
          </p>
        </details>
        <button v-if="!editing" class="button outline" @click="editing = true">
          {{
            state.revision
              ? "Editar herramientas"
              : "Proponer herramientas de recepción"
          }}
        </button>
        <form v-else class="lab-form" @submit.prevent="save">
          <div class="field-grid">
            <label class="field"
              >Referencia<input
                v-model.trim="form.case"
                required
                pattern="LAB-[A-Za-z0-9\-]{3,45}"
            /></label>
            <label class="field"
              >Nombre ficticio<input
                v-model.trim="form.name"
                required
                maxlength="80"
            /></label>
            <label class="field"
              >Servicio solicitado<input
                v-model.trim="form.service"
                required
                maxlength="126"
            /></label>
            <label class="field"
              >Inicio con zona horaria<input v-model.trim="form.start" required
            /></label>
            <label v-if="form.tools.includes('availability')" class="field">
              Duración de la consulta
              <select v-model.number="form.availabilityMinutes">
                <option :value="5">5 minutos</option>
                <option :value="15">15 minutos</option>
              </select>
            </label>
            <label class="field"
              >Entorno de ejecución<select v-model="form.mode">
                <option value="simulation">Simulación privada</option>
                <option value="real">Laboratorio real autorizado</option>
              </select></label
            >
          </div>
          <div class="lab-grid">
            <label v-for="c in state.cards" :key="c.id" class="lab-tool">
              <input type="checkbox" :value="c.id" v-model="form.tools" /><span
                ><small>{{ c.service }}</small
                ><b>{{ c.label }}</b
                ><small>Permiso · {{ c.scope }}</small></span
              >
            </label>
          </div>
          <p>
            Al guardar, Studio comprueba los destinos y permisos del entorno
            elegido. Cada escritura se revisa en Probar.
          </p>
          <div class="inline-actions">
            <button
              class="button primary"
              :disabled="busy || !form.tools.length"
            >
              Guardar herramientas
            </button>
            <button
              type="button"
              class="button outline"
              @click="
                perform(async () => {
                  await refresh();
                  editing = false;
                })
              "
            >
              Descartar edición
            </button>
          </div>
        </form>
        <p v-if="state.revision && !editing">
          {{ form.case }} · {{ selected.length }} operaciones elegidas
        </p>
        <p
          v-for="c in !editing ? selected.filter((c) => c.blocked) : []"
          :key="c.id"
        >
          {{ c.label }} · {{ c.blocked }}
        </p>
        <button
          v-if="state.revision && !editing"
          class="button primary small"
          @click="emit('navigate', 5)"
        >
          Probar herramientas
        </button>
      </template>
      <template v-else-if="step === 5 && state.revision">
        <p>
          <b>{{ state.draft.name }}</b> · {{ state.draft.service }} ·
          {{ state.draft.case }}
        </p>
        <div class="lab-grid">
          <button
            v-for="c in selected"
            :key="c.id"
            class="lab-tool"
            :disabled="busy || !!c.blocked"
            @click="prepare(c)"
          >
            <span
              ><small>{{ c.service }}</small
              ><b>{{ c.label }}</b
              ><small>{{
                (c.blocked && "Bloqueado · " + c.blocked) ||
                (c.writes ? "Revisar escritura" : "Revisar consulta")
              }}</small></span
            >
          </button>
        </div>
        <article
          v-if="proposal"
          ref="reviewEl"
          tabindex="-1"
          class="lab-review"
          aria-live="polite"
        >
          <h3>{{ previewTitle }}</h3>
          <div class="review-state">
            <span>{{
              proposal.localPreviewOnly
                ? "Borrador local de Studio"
                : proposal.providerFixture
                ? "Proveedor simulado (fixture)"
                : proposal.mode === "real"
                  ? proposal.tool.startsWith("mail_") && proposal.status !== "done"
                    ? "Sin ejecución verificada"
                    : "Proveedor real"
                  : "Datos simulados"
            }}</span>
            <strong>{{ labStatus(proposal) }}</strong>
          </div>
          <dl class="review-fields">
            <dt>
              {{
                state.cards.find((c) => c.id === proposal?.tool)?.writes
                  ? "Cambio solicitado"
                  : "Consulta"
              }}
            </dt>
            <dd>{{ proposal.change }}</dd>
            <dt>Destino aprobado</dt>
            <dd>
              <code>{{ proposal.target }}</code>
            </dd>
          </dl>
          <button
            v-if="
              ['create', 'slide'].includes(proposal.tool) &&
              proposal.mode === 'real' &&
              ['review', 'executing'].includes(proposal.status)
            "
            class="button outline small"
            :disabled="busy"
            @click="execute('reconcile')"
          >
            {{ proposal.tool === "slide" ? "Buscar diapositiva de esta operación" : "Buscar documento de esta operación" }}
          </button>
          <button
            v-if="proposal.status === 'review' && proposal.mailTransport === 'gmail_mcp_draft'
              && !proposal.mcpRoutingHeaders && !proposal.legacyReconciled"
            class="button outline small" :disabled="busy" @click="execute('reconcile-gmail')"
          >
            Comprobar si existe el borrador
          </button>
          <button
            v-if="proposal.status === 'pending' && !proposal.localPreviewOnly"
            class="button primary small"
            :disabled="busy"
            @click="execute()"
          >
            {{ proposal.tool === "mail_reply" ? "Guardar borrador sin enviar" : "Confirmar operación" }}
          </button>
          <section
            v-if="proposal.status === 'provider_confirmation' && proposal.googleConfirmation"
            aria-label="Confirmación adicional de Gmail"
          >
            <h4>Gmail solicita confirmación</h4>
            <p>Gmail oficial · Guardar borrador privado, sin enviar.</p>
            <p>{{ proposal.googleConfirmation }}</p>
            <button class="button outline small" :disabled="busy" @click="execute('execute', 'deny')">
              No permitir
            </button>
            <button class="button primary small" :disabled="busy" @click="execute('execute', 'allow_once')">
              Permitir una vez
            </button>
          </section>
          <p v-if="proposal.result" class="lab-result">
            Resultado · {{ proposal.result }}
          </p>
        </article>
        <details v-if="state.history.length">
          <summary>Eventos del caso ({{ state.history.length }})</summary>
          <ul>
            <li v-for="r in state.history" :key="r.id">
              {{ state.cards.find((c) => c.id === r.tool)?.label }} ·
              {{
                r.mode === "real" && !r.providerFixture
                  ? r.tool.startsWith("mail_") && r.status !== "done" ? "Sin ejecución verificada" : "Real"
                  : "Simulación"
              }}
              · {{ labStatus(r) }} {{ r.result }}
              <button
                v-if="
                  (r.tool === 'create' && ['review', 'executing'].includes(r.status)) ||
                  r.status === 'provider_confirmation'
                "
                class="text-link"
                @click="
                  proposal = r;
                  nextTick(() => reviewEl?.focus());
                "
              >
                {{ r.status === "provider_confirmation" ? "Revisar confirmación de Gmail" : "Revisar documento" }}
              </button>
            </li>
          </ul>
        </details>
      </template>
      <template v-else>
        <p>
          {{
            !state.revision
              ? "Configura las herramientas para probar el caso."
              : state.draft.mode === "simulation"
                ? "Este borrador está en modo de simulación."
                : "El modo real requiere permisos vigentes. Cada escritura se aprueba en Probar."
          }}
        </p>
        <p v-for="c in selected.filter((c) => c.blocked)" :key="c.id">
          {{ c.service }} · {{ c.blocked }}
        </p>
        <button class="button outline small" @click="emit('navigate', 2)">
          Revisar configuración de Google
        </button>
      </template>
    </template>
    <p v-if="notice" role="status">{{ notice }}</p>
    <p v-if="error" role="alert">
      {{ error }}
      <button class="text-link" @click="perform(refresh)">
        Consultar estado guardado
      </button>
    </p>
  </section>
</template>
<style scoped>
.workspace-lab {
  margin-block: 1rem;
  min-width: 0;
}
.lab-form,
.lab-review {
  display: grid;
  gap: 0.8rem;
}
.lab-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 13rem), 1fr));
  gap: 0.55rem;
}
.lab-tool,
.lab-review {
  border: 1px solid #c5d3c6;
  border-radius: 0.8rem;
  background: #fbfcf8;
  padding: 0.85rem;
  text-align: left;
}
.lab-tool {
  display: flex;
  gap: 0.65rem;
  align-items: center;
  color: #193b31;
  font: inherit;
}
.lab-tool:focus-visible {
  outline: 3px solid #276744;
}
.lab-tool b,
.lab-tool small {
  display: block;
}
.lab-tool small {
  color: #496257;
  font-size: 0.8rem;
}
.lab-tool:disabled {
  background: #f0f2ec;
}
.lab-review {
  margin-top: 0.8rem;
  background: #edf4e8;
  overflow-wrap: anywhere;
}
.lab-review {
  scroll-margin-block: 1rem 6rem;
}
.lab-review p {
  margin: 0;
  white-space: pre-line;
}
.lab-result {
  font-weight: 650;
}
.workspace-lab details {
  margin-top: 0.8rem;
}
.review-state {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 0.6rem;
}
.review-state strong {
  background: white;
  border: 1px solid #b9cbb9;
  border-radius: 0.4rem;
  padding: 0.2rem 0.55rem;
}
.review-fields {
  display: grid;
  gap: 0.25rem;
  margin: 0;
}
.review-fields dt {
  font-size: 0.8rem;
  color: #496257;
}
.review-fields dd {
  margin: 0 0 0.5rem;
  white-space: pre-line;
}
.review-fields code,
.workspace-identity code {
  overflow-wrap: anywhere;
}
@media (max-width: 640px) {
  .lab-review button {
    width: 100%;
  }
}
</style>
