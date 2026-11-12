<script setup lang="ts">
import { AudioLines, ArrowRight, ShieldCheck, ArrowLeft } from 'lucide-vue-next';
const mode = ref<'login'|'register'>('login');
const email = ref(''), password = ref(''), name = ref(''), busy = ref(false), error = ref('');
const googleReady = ref(false), registration = ref(false);
onMounted(async () => {
  try { const d = await api('public/config'); googleReady.value = d.googleLogin; registration.value = d.registration; }
  catch (e) { error.value = (e as Error).message; }
});
async function submit() {
  busy.value = true; error.value = '';
  try { await api('auth/' + mode.value, { body: { email: email.value, password: password.value, name: name.value || 'Mi negocio' } }); await navigateTo('/panel'); }
  catch (e) { error.value = (e as Error).message; }
  finally { busy.value = false; }
}
</script>
<template>
  <main class="auth-layout">
    <section class="auth-story"><NuxtLink to="/" class="wordmark"><AudioLines :size="28"/>voz<i>•</i></NuxtLink><div><p class="eyebrow">ESTAMOS PARA ESCUCHAR</p><h1>Tu negocio.<br/>Su mejor <em>voz.</em></h1><p>Una buena conversación puede ser el comienzo de algo grande.</p></div><span class="micro"><ShieldCheck :size="16"/> Tu espacio privado, tus conversaciones.</span></section>
    <section class="auth-form"><NuxtLink to="/" class="text-link"><ArrowLeft :size="15"/> Volver al inicio</NuxtLink><div class="auth-form-inner"><p class="eyebrow">BIENVENIDO A VOZ</p><h1>{{ mode==='login'?'Qué bueno tenerte aquí.':'Tu próxima etapa empieza aquí.' }}</h1><p>{{ mode==='login'?'Entra y prepara tu próxima buena conversación.':'Crea tu espacio y dale una voz a tu negocio.' }}</p>
    <p v-if="error" class="notice error" role="alert">{{error}}</p>
    <a v-if="googleReady" class="button outline full google-button" href="/api/v1/oauth/google/start"><b style="color:#4285f4">G</b> Continuar con Google</a>
    <div v-if="googleReady" class="auth-divider">o con tu correo</div>
    <form @submit.prevent="submit">
      <label v-if="mode==='register'" class="field"><span>Tu nombre</span><input v-model="name" autocomplete="name" required maxlength="120"/></label>
      <label class="field"><span>Correo electrónico</span><input v-model="email" type="email" autocomplete="email" required maxlength="320" placeholder="tu@negocio.com"/></label>
      <label class="field"><span>Contraseña</span><input v-model="password" type="password" :autocomplete="mode==='login'?'current-password':'new-password'" required minlength="12" maxlength="128"/><small>Mínimo 12 caracteres.</small></label>
      <button class="button primary full" :disabled="busy">{{busy?'Un momento…':mode==='login'?'Entrar a mi espacio':'Crear mi cuenta'}} <ArrowRight :size="16"/></button>
    </form>
    <button v-if="registration" class="text-link auth-toggle" @click="mode=mode==='login'?'register':'login';error=''">{{mode==='login'?'¿Primera vez? Crea tu cuenta':'Ya tengo una cuenta'}}</button>
    <p v-else class="micro auth-toggle">Piloto por invitación. Si necesitas acceso, contacta a VOZ.</p>
    <p class="auth-small">La telefonía y la voz están incluidas en tu servicio. Solo autorizas las herramientas que quieras conectar.</p>
    </div></section>
  </main>
</template>
