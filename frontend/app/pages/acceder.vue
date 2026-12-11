<script setup lang="ts">
import { AudioLines, ArrowRight, ShieldCheck, ArrowLeft } from 'lucide-vue-next';
import { createAuthClient, type AuthUser } from '@oscarbahamonde/auth/core';

type PublicConfig = { obAuth: boolean; googleLogin: boolean; registration: boolean };
type AccountStatus = { linked: boolean; googleMigration: boolean; canRegister: boolean; emailVerified: boolean; registrationEnabled: boolean; legacyAccountExists: boolean };

const auth = createAuthClient();
const route = useRoute();
const draftReturn = computed(() => route.query.borrador === '1');
const destination = computed(() => draftReturn.value ? '/panel?vista=asistente&borrador=1' : productDestination(route.query.vista));
const loginReturn = computed(() => {
  const params = new URLSearchParams();
  const view = productView(route.query.vista);
  if (view) params.set('vista', view);
  if (route.query.probar) params.set('probar', '1');
  if (draftReturn.value) params.set('borrador','1');
  return params.size ? '/acceder?' + params : '/acceder';
});
const mode = ref<'login'|'register'>('login');
const email = ref(''), password = ref(''), name = ref(''), busy = ref(false), error = ref('');
const config = ref<PublicConfig>();
const account = ref<AccountStatus>();
const identity = ref<AuthUser | null>(null);
const loading = ref(true);

onMounted(async () => {
  try {
    config.value = await api<PublicConfig>('public/config');
    if (!config.value.obAuth) return;
    identity.value = await auth.getUser();
    if (!identity.value) return;
    account.value = await api<AccountStatus>('auth/ob/account');
    if (account.value.linked) {
      await navigateTo(destination.value);
      return;
    }
    email.value = identity.value.email;
    if (account.value.canRegister && !account.value.legacyAccountExists) mode.value = 'register';
    if (route.query.link === 'cancelled') error.value = 'Cancelaste la vinculación con Google.';
    if (route.query.link === 'unmatched') error.value = 'Esa cuenta de Google no está vinculada a una cuenta VOZ.';
  }
  catch (e) { error.value = (e as Error).message; }
  finally { loading.value = false; }
});

async function submit() {
  busy.value = true; error.value = '';
  try {
    const credentials = { email: email.value, password: password.value, name: name.value || 'Mi negocio' };
    if (config.value?.obAuth) {
      if (mode.value === 'register') await api('auth/ob/register', { body: { name: credentials.name } });
      else await api('auth/ob/link', { body: { email: credentials.email, password: credentials.password } });
    } else {
      await api('auth/' + mode.value, { body: credentials });
    }
    await navigateTo(destination.value);
  }
  catch (e) { error.value = (e as Error).message; }
  finally { busy.value = false; }
}

async function migrateGoogle() {
  busy.value = true; error.value = '';
  try {
    const { url } = await api<{ url: string }>('oauth/google-migration/start', { body: {} });
    window.location.assign(url);
  } catch (e) {
    error.value = (e as Error).message;
    busy.value = false;
  }
}

async function logout() {
  busy.value = true; error.value = '';
  try {
    await auth.logout();
    identity.value = null;
    account.value = undefined;
    email.value = password.value = name.value = '';
    mode.value = 'login';
    await navigateTo('/acceder', { replace: true });
  } catch (e) { error.value = (e as Error).message; }
  finally { busy.value = false; }
}
</script>
<template>
  <main class="auth-layout">
    <section class="auth-story"><NuxtLink to="/" class="wordmark"><AudioLines :size="28"/>voz<i>•</i></NuxtLink><div><p class="eyebrow">ESTAMOS PARA ESCUCHAR</p><h1>Tu negocio.<br/>Su mejor <em>voz.</em></h1><p>Una buena conversación puede ser el comienzo de algo grande.</p></div><span class="micro"><ShieldCheck :size="16"/> Tu espacio privado, tus conversaciones.</span></section>
    <section class="auth-form"><NuxtLink :to="draftReturn ? '/studio-preview?retomar=1' : '/'" class="text-link"><ArrowLeft :size="15"/> {{ draftReturn ? 'Volver a mi borrador' : 'Volver al inicio' }}</NuxtLink><div class="auth-form-inner"><p class="eyebrow">BIENVENIDO A VOZ</p><h1>{{ account && mode==='login' ? 'Vincula tu cuenta VOZ' : mode==='login'?'Qué bueno tenerte aquí.':'Crea tu cuenta VOZ' }}</h1>
    <p v-if="error" class="notice error" role="alert">{{error}}</p>
    <p v-if="loading || account?.linked" role="status">Abriendo tu acceso…</p>
    <template v-else-if="config">
    <button v-if="config.obAuth && !identity" class="button primary full" @click="auth.login(loginReturn)">Continuar con OB Auth <ArrowRight :size="16"/></button>
    <template v-if="!config.obAuth || account">
    <p v-if="identity && mode==='login'">Entraste con {{identity.email}}. Confirma cómo accedías a VOZ para recuperar tu espacio.</p>
    <p v-else-if="identity">Tu nuevo espacio se creará con {{identity.email}}.</p>
    <a v-if="config.googleLogin" class="button outline full google-button" href="/api/v1/oauth/google/start"><b style="color:#4285f4">G</b> Continuar con Google</a>
    <button v-if="account?.googleMigration && mode==='login'" class="button outline full" :disabled="busy" @click="migrateGoogle">Vincular mi acceso anterior con Google</button>
    <div v-if="config.googleLogin || (account?.googleMigration && mode==='login')" class="auth-divider">o con tu correo de VOZ</div>
    <form @submit.prevent="submit">
      <label v-if="mode==='register'" class="field"><span>Tu nombre</span><input v-model="name" autocomplete="name" required maxlength="120"/></label>
      <template v-if="!config.obAuth || mode==='login'">
        <label class="field"><span>Correo electrónico</span><input v-model="email" type="email" autocomplete="email" required maxlength="320" placeholder="tu@negocio.com"/></label>
        <label class="field"><span>Contraseña</span><input v-model="password" type="password" :autocomplete="mode==='login'?'current-password':'new-password'" required minlength="12" maxlength="128"/></label>
      </template>
      <button class="button primary full" :disabled="busy">{{busy?'Un momento…':mode==='register'?'Crear mi cuenta':config.obAuth?'Vincular mi cuenta':'Entrar a mi espacio'}} <ArrowRight :size="16"/></button>
    </form>
    <button v-if="config.obAuth ? account?.canRegister : config.registration" class="text-link auth-toggle" :disabled="busy" @click="mode=mode==='login'?'register':'login';error=''">{{mode==='login'?'¿Primera vez? Crea tu cuenta':'Ya tengo una cuenta'}}</button>
    <p v-else-if="config.obAuth && account && !account.emailVerified" class="micro auth-toggle">Verifica tu correo en OB Auth para crear una cuenta VOZ. Después cierra sesión y vuelve a entrar.</p>
    <p v-else-if="!config.registration" class="micro auth-toggle">El registro de nuevas cuentas está cerrado. Si ya tienes una cuenta, puedes vincularla.</p>
    </template>
    <button v-if="identity" class="text-link auth-toggle" :disabled="busy" @click="logout">Cerrar sesión</button>
    </template>
    </div></section>
  </main>
</template>
