<script setup lang="ts">
type Result = {kind:string;summary:string;ms:number|null};
type Session = {id:string;version:number|null;status:string;seconds:number|null;started:number|null;events:Result[]};
const sessions=ref<Session[]>([]),error=ref(''),loading=ref(false);
const states:Record<string,string>={preparing:'Preparando',issued:'Preparada',started:'En curso',uncertain:'Pendiente de conciliación',settled:'Conciliada',expired:'Vencida',failed:'Fallida'};
const roles:Record<string,string>={assistant:'Agente',user:'Tú','tool.started':'Herramienta','tool.done':'Consulta confirmada','tool.failed':'Sin confirmar',interruption:'Interrupción'};
async function refresh(){
  loading.value=true;error.value='';
  try{sessions.value=(await api<{sessions:Session[]}>('studio/history')).sessions;}
  catch(e){error.value=(e as Error).message;}
  finally{loading.value=false;}
}
onMounted(refresh);
const { t } = useStudioPreferences();
</script><template>
<section class="card form-card"><div class="card-heading"><h2>{{ t('Historial de pruebas web') }}</h2><button class="button outline small" :disabled="loading" @click="refresh">{{ t('Actualizar pruebas') }}</button></div>
<p v-if="error" role="alert">{{error}}</p><p v-else-if="!sessions.length">{{loading?'Cargando pruebas…':'Aquí aparecerán tus pruebas de los últimos siete días.'}}</p>
<details v-for="s in sessions" :key="s.id"><summary>{{s.version===null?'Borrador anterior':'Borrador v'+s.version}} · {{states[s.status]||'En revisión'}} <span v-if="s.seconds!==null">· {{s.seconds}} s</span></summary>
<p v-if="s.started">{{new Date(s.started*1000).toLocaleString('es-PE')}}</p>
<ul v-if="s.events.length"><li v-for="(event,i) in s.events" :key="i"><b>{{roles[event.kind]}}</b> · {{event.summary}} <small v-if="event.ms!==null">({{event.ms}} ms)</small></li></ul>
<p v-else>{{ t('Sin fragmentos ni acciones registrados.') }}</p></details></section>
</template>
<style scoped>details{padding:1rem 0;border-top:1px solid #d8dfd3}summary{cursor:pointer;font-weight:600}li{margin-block:.5rem;overflow-wrap:anywhere}</style>
