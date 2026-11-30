<script setup lang="ts">
import { Download, FileText, LoaderCircle, Trash2, Upload, X } from 'lucide-vue-next';

type Doc = { id: string; name: string; characters: number; created?: number };
const emit = defineEmits<{ changed: [] }>();
const { locale } = useStudioPreferences();
const copy = (es: string, en: string) => locale.value === 'en' ? en : es;
const formats = ['pdf', 'docx', 'txt', 'md', 'csv', 'xlsx'];
const textFormats = ['txt', 'md', 'csv'];
const extension = (file: File) => /\.([^.]+)$/.exec(file.name)?.[1]?.toLowerCase() ?? '';
const sizeLabel = (size: number) => new Intl.NumberFormat(locale.value, {
  style: 'unit', unit: size >= 1_000_000 ? 'megabyte' : size >= 1000 ? 'kilobyte' : 'byte',
  maximumFractionDigits: 2,
}).format(size / (size >= 1_000_000 ? 1_000_000 : size >= 1000 ? 1000 : 1));

const documents = ref<Doc[]>([]);
const pending = ref<File[]>([]);
const input = ref<HTMLInputElement>();
const replaceId = ref<string>();
const working = ref(false);
const loading = ref(true);
const dragDepth = ref(0);
const errors = ref<string[]>([]);
const message = ref('');
const preview = ref<{ doc: Doc; text: string }>();
const replacement = computed(() => documents.value.find(doc => doc.id === replaceId.value));

async function refresh() {
  documents.value = (await api<{ documents: Doc[] }>('documents')).documents;
}
onMounted(async () => {
  try { await refresh(); }
  catch (error) { errors.value = [(error as Error).message]; }
  finally { loading.value = false; }
});

function choose(id?: string) {
  if (id !== replaceId.value) pending.value = [];
  replaceId.value = id;
  input.value?.click();
}

function queue(files: File[]) {
  if (working.value || loading.value || !files.length) return;
  errors.value = [];
  message.value = '';
  const accepted = [...pending.value];
  const limit = replaceId.value ? 1 : Math.max(0, 10 - documents.value.length);
  for (const file of files) {
    const reason = !formats.includes(extension(file))
      ? copy('Formato no admitido.', 'Unsupported format.')
      : file.size === 0 ? copy('El archivo está vacío.', 'The file is empty.')
      : file.size > 5_000_000 ? copy('Supera 5 MB.', 'Larger than 5 MB.')
      : accepted.length >= limit ? copy('No queda espacio para este archivo.', 'There is no available slot for this file.')
      : '';
    if (reason) errors.value.push(file.name + ' · ' + reason);
    else accepted.push(file);
  }
  pending.value = accepted;
}

function selected(event: Event) {
  const field = event.target as HTMLInputElement;
  queue(Array.from(field.files ?? []));
  field.value = '';
}

function drop(event: DragEvent) {
  dragDepth.value = 0;
  queue(Array.from(event.dataTransfer?.files ?? []));
}

async function upload() {
  if (working.value || !pending.value.length) return;
  working.value = true;
  errors.value = [];
  try {
    for (const file of [...pending.value]) {
      const body = new FormData();
      body.append('file', file);
      await api(replaceId.value ? 'documents/' + encodeURIComponent(replaceId.value) : 'documents', {
        method: replaceId.value ? 'PUT' : 'POST', body,
      });
      pending.value = pending.value.filter(item => item !== file);
      emit('changed');
    }
    replaceId.value = undefined;
    preview.value = undefined;
    message.value = copy('Archivos guardados en el borrador.', 'Files saved to the draft.');
  } catch (error) { errors.value = [(error as Error).message]; }
  finally {
    try { await refresh(); } catch (error) { errors.value.push((error as Error).message); }
    working.value = false;
  }
}

async function remove(id: string) {
  working.value = true;
  errors.value = [];
  try {
    await api('documents/' + encodeURIComponent(id), { method: 'DELETE' });
    await refresh();
    if (preview.value?.doc.id === id) preview.value = undefined;
    if (replaceId.value === id) { replaceId.value = undefined; pending.value = []; }
    emit('changed');
    message.value = copy('Documento eliminado del borrador.', 'Document removed from the draft.');
  } catch (error) { errors.value = [(error as Error).message]; }
  finally { working.value = false; }
}

async function showPreview(doc: Doc) {
  if (preview.value?.doc.id === doc.id) { preview.value = undefined; return; }
  working.value = true;
  errors.value = [];
  try {
    const response = await apiResponse('documents/' + encodeURIComponent(doc.id) + '/markdown');
    preview.value = { doc, text: (await response.text()).slice(0, 1200) };
  } catch (error) { errors.value = [(error as Error).message]; }
  finally { working.value = false; }
}

const snippets = shallowRef(new Map<File, string>());
watch(pending, async (files, _, onCleanup) => {
  let stale = false;
  onCleanup(() => { stale = true; });
  const entries = await Promise.all(files.filter(file => textFormats.includes(extension(file))).map(async file =>
    [file, (await file.slice(0, 1600).text().catch(() => '')).slice(0, 500)] as const,
  ));
  if (!stale) snippets.value = new Map(entries);
});
</script>

<template>
  <section class="knowledge-files" aria-labelledby="knowledge-title">
    <header>
      <h2 id="knowledge-title">{{ copy('Conocimiento del agente', 'Agent knowledge') }}</h2>
      <p>{{ copy('Añade servicios, guías o preguntas frecuentes al borrador. Voz convierte los documentos en Markdown.', 'Add services, guides or FAQs to the draft. Voz converts documents to Markdown.') }}</p>
    </header>
    <input ref="input" type="file" hidden :multiple="!replaceId" :accept="formats.map(ext => '.' + ext).join(',')" @change="selected">
    <div class="dropzone" :class="{ dragging: dragDepth > 0 }" @dragenter.prevent="dragDepth++"
      @dragover.prevent @dragleave.prevent="dragDepth = Math.max(0, dragDepth - 1)" @drop.prevent="drop">
      <span class="upload-mark"><Upload :size="25" aria-hidden="true"/></span>
      <strong>{{ replacement ? copy('Sustituir ', 'Replace ') + replacement.name : copy('Arrastra tus documentos aquí', 'Drop your documents here') }}</strong>
      <button type="button" class="button outline" :disabled="working || loading" aria-describedby="knowledge-limits" @click="choose(replaceId)">
        {{ copy('Elegir archivos', 'Choose files') }}
      </button>
    </div>
    <p id="knowledge-limits">
      {{ copy('PDF con texto, DOCX, TXT, MD, CSV y XLSX · 5 MB por archivo · PDF hasta 100 páginas.', 'Text-based PDF, DOCX, TXT, MD, CSV and XLSX · 5 MB per file · PDFs up to 100 pages.') }}
      {{ copy('Hasta 10 documentos, 60.000 caracteres extraídos por archivo y 180.000 en total.', 'Up to 10 documents, 60,000 extracted characters per file and 180,000 in total.') }}
    </p>
    <ul v-if="errors.length" class="notice error" role="alert"><li v-for="(error, index) in errors" :key="index">{{ error }}</li></ul>
    <p class="knowledge-status" role="status">{{ working ? copy('Procesando…', 'Processing…') : loading ? copy('Cargando documentos…', 'Loading documents…') : message }}</p>
    <div v-if="pending.length || replacement" class="file-list">
      <h3>{{ copy('Vista previa de la selección', 'Selection preview') }}</h3>
      <article v-for="(file, index) in pending" :key="file.name + index" class="file-card">
        <div class="file-line">
          <FileText :size="20" aria-hidden="true"/>
          <div><strong>{{ file.name }}</strong><p>{{ extension(file).toUpperCase() }} · {{ sizeLabel(file.size) }}<template v-if="file.lastModified"> · {{ new Intl.DateTimeFormat(locale, { dateStyle: 'medium' }).format(file.lastModified) }}</template></p></div>
          <button type="button" class="button outline small" :disabled="working" :aria-label="copy('Quitar ', 'Remove ') + file.name" @click="pending = pending.filter((_, item) => item !== index)"><X :size="16" aria-hidden="true"/></button>
        </div>
        <pre v-if="snippets.get(file)">{{ snippets.get(file) }}</pre>
        <p v-else>{{ copy('El contenido extraído se podrá revisar después de subir el archivo.', 'You can review the extracted content after uploading the file.') }}</p>
      </article>
      <div class="file-actions">
        <button type="button" class="button primary" :disabled="working || !pending.length" @click="upload">
          <LoaderCircle v-if="working" class="spin" :size="16" aria-hidden="true"/>
          {{ replacement ? copy('Subir reemplazo', 'Upload replacement') : copy('Subir al borrador', 'Upload to draft') }}
        </button>
        <button type="button" class="button outline" :disabled="working" @click="pending = []; replaceId = undefined">{{ copy('Cancelar selección', 'Cancel selection') }}</button>
      </div>
    </div>
    <div v-if="documents.length" class="file-list">
      <h3>{{ copy('Archivos del borrador', 'Draft files') }} · {{ documents.length }}/10</h3>
      <article v-for="doc in documents" :key="doc.id" class="file-card">
        <div class="file-line">
          <FileText :size="20" aria-hidden="true"/>
          <div><strong>{{ doc.name }}</strong><p>{{ doc.name.split('.').at(-1)?.toUpperCase() }} · {{ doc.characters.toLocaleString(locale) }} {{ copy('caracteres extraídos', 'extracted characters') }}<template v-if="doc.created"> · {{ new Intl.DateTimeFormat(locale, { dateStyle: 'medium' }).format(doc.created * 1000) }}</template></p></div>
        </div>
        <div class="file-actions">
          <button type="button" class="button outline small" :disabled="working" :aria-expanded="preview?.doc.id === doc.id" @click="showPreview(doc)">{{ copy('Ver contenido', 'Preview content') }}</button>
          <a class="button outline small" :href="'/api/v1/documents/'+encodeURIComponent(doc.id)+'/markdown'" :aria-label="copy('Descargar ', 'Download ') + doc.name"><Download :size="15" aria-hidden="true"/> .md</a>
          <button type="button" class="button outline small" :disabled="working" @click="choose(doc.id)">{{ copy('Sustituir', 'Replace') }}</button>
          <button type="button" class="button outline small" :disabled="working" :aria-label="copy('Eliminar ', 'Delete ') + doc.name" @click="remove(doc.id)"><Trash2 :size="16" aria-hidden="true"/></button>
        </div>
        <pre v-if="preview?.doc.id === doc.id">{{ preview.text }}</pre>
      </article>
    </div>
  </section>
</template>

<style scoped>
.knowledge-files{display:grid;gap:1rem}
.knowledge-files h2{font-size:1.45rem;letter-spacing:-.04em;margin:0 0 .35rem}
.knowledge-files h3{font-size:.95rem;margin:0}
.knowledge-files p{font-size:.875rem;line-height:1.55;color:var(--studio-muted);margin:0}
.knowledge-files input[hidden],.knowledge-status:empty{display:none}
.dropzone{display:grid;justify-items:center;text-align:center;align-content:center;gap:.8rem;padding:1.6rem 1rem;min-height:11rem;border:2px dashed var(--studio-input-line);border-radius:1rem;background:radial-gradient(ellipse at top,var(--studio-soft),var(--studio-card) 76%);overflow-wrap:anywhere}
.dropzone.dragging{border-style:solid;border-color:var(--studio-accent);background:var(--studio-soft)}
.upload-mark{display:grid;place-items:center;width:3rem;height:3rem;border-radius:.8rem;background:var(--studio-soft);color:var(--studio-accent)}
.file-list{display:grid;gap:.7rem}
.file-card{display:grid;gap:.6rem;background:var(--studio-canvas);border:1px solid var(--studio-line);border-radius:.75rem;padding:.9rem;min-width:0}
.file-line{display:grid;grid-template-columns:auto minmax(0,1fr);align-items:center;gap:.65rem}
.file-line:has(>button){grid-template-columns:auto minmax(0,1fr) auto}
.file-line>svg{color:var(--studio-accent)}
.file-line strong{display:block;overflow-wrap:anywhere}
.file-actions{display:flex;align-items:center;flex-wrap:wrap;gap:.5rem}
.file-card pre{white-space:pre-wrap;overflow-wrap:anywhere;margin:0;padding:.7rem;background:var(--studio-raised);border-radius:.45rem;max-height:12rem;overflow:auto;font-size:.82rem;color:var(--studio-text)}
.knowledge-files ul{display:block;margin:0;padding:.6rem 1.75rem;overflow-wrap:anywhere}
</style>
