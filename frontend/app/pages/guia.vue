<script setup lang="ts">
import { AudioLines, FileText, Presentation, BookOpen, Phone, Plug, ShieldCheck, Check } from 'lucide-vue-next';
useHead({ link: [{ rel: 'canonical', href: 'https://voz.oscarbahamonde.com/guia' }] });
useSeoMeta({ title: 'Empieza con VOZ · Guía de producto', description: 'Prueba documentos Word y PowerPoint, prepara tu asistente y conecta tus herramientas paso a paso.' });
const steps = [
  { icon: FileText, title: 'Prepara tu primera propuesta', tag: 'Disponible con tu cuenta', text: 'Genera una cotización Word o una presentación PowerPoint. Usa datos de ejemplo o tu propia información y descarga un borrador editable.', action: 'Probar documentos', to: '/acceder?vista=documentos', note: 'Sin conectar Microsoft, adquirir un número ni consumir créditos.' },
  { icon: AudioLines, title: 'Define cómo atiende tu asistente', tag: 'Preparación del asistente', text: 'Escribe el saludo, los servicios, las preguntas que debe hacer y lo que necesita confirmar contigo. Guarda la configuración en tu espacio.', action: 'Preparar asistente', to: '/acceder?vista=asistente', note: 'La publicación y la atención de llamadas requieren activación del servicio.' },
  { icon: Phone, title: 'Elige el número de tu negocio', tag: 'Telefonía del piloto', text: 'Busca un número disponible de Estados Unidos. Revisa el alquiler y tu saldo antes de confirmar una adquisición.', action: 'Ver números', to: '/acceder?vista=numeros', note: 'Disponibilidad según inventario. Las llamadas desde Perú pueden tener costo internacional.' },
  { icon: Plug, title: 'Conecta lo que necesita tu operación', tag: 'Con consentimiento', text: 'Autoriza correo, calendario o archivos con tu propia cuenta. Elige los recursos y prueba cada herramienta antes de activarla para el asistente.', action: 'Explorar herramientas', to: '/acceder?vista=herramientas', note: 'Microsoft puede exigir aprobación administrativa. Las escrituras comerciales se revisan antes de ejecutarse por defecto.' },
];
const faqs = [
  ['¿Qué puedo probar antes de pagar?', 'Con una cuenta VOZ puedes preparar y descargar borradores Word y PowerPoint, y descargar el kit de archivos de ejemplo. Esa preparación no consume créditos de voz ni necesita Microsoft.'],
  ['¿La cotización se envía automáticamente?', 'El laboratorio sólo prepara el archivo para descargar. En una receta conectada a Microsoft, los envíos requieren permisos, recursos autorizados y aprobación del propietario por defecto.'],
  ['¿Puedo usar mi propia plantilla?', 'Sí. El laboratorio admite DOCX y PPTX compatibles con los marcadores que muestra el formulario. Puedes descargar las plantillas iniciales para adaptarlas a tu negocio.'],
  ['¿Excel y Outlook ya estarán disponibles para mi empresa?', 'Depende de los permisos, recursos y licencias de tu organización. Vincular la identidad no concede todos los permisos. Si Microsoft pide aprobación administrativa, puedes seguir preparando documentos mientras la gestionas.'],
  ['¿VOZ ofrece números peruanos?', 'El piloto utiliza números de Estados Unidos. Revisa cómo y cuánto cuesta llamarlos desde tu operador antes de usarlos comercialmente.'],
  ['¿Dónde encuentro instrucciones?', 'La Academia está en Herramientas comerciales. Incluye guías para documentos, Excel, conexiones, recetas, aprobaciones y recuperación de accesos.'],
];
</script>
<template>
  <div class="landing product-guide">
    <nav class="landing-nav" aria-label="Navegación principal">
      <NuxtLink to="/" class="wordmark" aria-label="VOZ, inicio"><AudioLines :size="28"/>voz<i>•</i></NuxtLink>
      <div class="nav-links"><a href="#recorrido">Tu recorrido</a><a href="#disponibilidad">Disponibilidad</a><a href="#preguntas">Preguntas</a></div>
      <NuxtLink no-prefetch to="/acceder" class="button outline">Mi espacio</NuxtLink>
    </nav>
    <main>
      <section class="guide-hero">
        <div><p class="eyebrow">TU PRIMER RESULTADO CON VOZ</p><h1>De una conversación<br/>a una propuesta <em>concreta.</em></h1><p class="guide-lead">Empieza por lo que puedes probar hoy. Prepara un documento, revisa el resultado y después conecta la atención telefónica y tus herramientas.</p><NuxtLink no-prefetch to="/acceder?vista=documentos" class="button primary">Probar documentos</NuxtLink><p class="guide-note">Necesitas una cuenta VOZ. La prueba de documentos no consume créditos.</p></div>
        <aside class="guide-example"><span class="guide-kicker">EJEMPLO DE COTIZACIÓN</span><h2>Una propuesta lista<br/>para revisar.</h2><dl><div><dt>2 asesorías de ejemplo</dt><dd>S/ 201,00</dd></div><div><dt>Preparación de propuesta</dt><dd>S/ 50,00</dd></div><div><dt>Subtotal</dt><dd>S/ 251,00</dd></div><div><dt>Impuesto de ejemplo · 18 %</dt><dd>S/ 45,18</dd></div><div class="example-total"><dt>Total</dt><dd>S/ 296,18</dd></div></dl><p>Datos ficticios. Tú defines los precios y la política de impuestos de tu negocio.</p><span class="file-pill"><FileText :size="18"/> Word editable</span><span class="file-pill"><Presentation :size="18"/> PowerPoint editable</span></aside>
      </section>
      <section id="recorrido" class="guide-section">
        <div class="guide-section-head"><p class="eyebrow">UN PASO A LA VEZ</p><h2>Un recorrido que empieza con valor.</h2><p>Los documentos y las llamadas tienen requisitos distintos. Puedes avanzar con uno mientras preparas el otro.</p></div>
        <div class="guide-steps"><article v-for="step in steps" :key="step.title"><component :is="step.icon" :size="28"/><span class="guide-kicker">{{ step.tag }}</span><h3>{{ step.title }}</h3><p>{{ step.text }}</p><NuxtLink no-prefetch :to="step.to" class="button outline">{{ step.action }}</NuxtLink><small>{{ step.note }}</small></article></div>
      </section>
      <section id="disponibilidad" class="guide-section guide-availability">
        <div class="guide-section-head"><p class="eyebrow">SABER QUÉ ESTÁ LISTO</p><h2>Claridad antes de activar.</h2></div>
        <div class="availability-grid"><article><Check :size="24"/><h3>Documentos descargables</h3><p>Word y PowerPoint con plantillas iniciales o propias compatibles. Kit Excel con tablas de ejemplo. Revisión y descarga desde tu cuenta.</p><span class="status">Disponible</span></article><article><Phone :size="24"/><h3>Asistente y telefonía</h3><p>Configuración de negocio, voz y conocimientos. Números estadounidenses sujetos a inventario, activación y saldo.</p><span class="status pending">Servicio del piloto</span></article><article><ShieldCheck :size="24"/><h3>Automatización con Microsoft</h3><p>Excel en vivo, Outlook, OneDrive y PDF requieren consentimiento, recursos compatibles y validación de cada organización.</p><span class="status pending">Con autorización</span></article></div>
      </section>
      <section id="preguntas" class="guide-section guide-faq"><div class="guide-section-head"><p class="eyebrow">ANTES DE EMPEZAR</p><h2>Respuestas claras.</h2></div><details v-for="[question, answer] in faqs" :key="question"><summary>{{ question }}</summary><p>{{ answer }}</p></details></section>
      <section class="guide-section guide-close"><BookOpen :size="30"/><h2>Tu equipo también tiene una guía.</h2><p>Usa la Academia para preparar tus archivos y explicar cada paso a las personas que operarán el servicio.</p><NuxtLink no-prefetch to="/acceder?vista=academia" class="button outline">Abrir Academia</NuxtLink></section>
    </main>
    <footer class="landing-footer"><NuxtLink to="/" class="wordmark"><AudioLines :size="23"/>voz<i>•</i></NuxtLink><a href="https://www.linkedin.com/in/obahamondem/" target="_blank" rel="noopener noreferrer">Developed by Oscar Bahamonde</a></footer>
  </div>
</template>
<style scoped>
.product-guide { scroll-behavior: smooth; background:var(--studio-canvas); color:var(--studio-text); }
.product-guide :is(a,summary):focus-visible { outline:2px solid var(--studio-focus); outline-offset:3px; }
.product-guide :is(.nav-links a,.landing-footer a:not(.wordmark),.eyebrow) { color:var(--studio-muted); }
.product-guide .button.primary { background:var(--studio-accent); color:var(--studio-on-accent); }
.product-guide .button.outline { background:var(--studio-card); color:var(--studio-text); border-color:var(--studio-line); }
.guide-hero { max-width: 1260px; padding: 68px 6% 78px; margin: auto; display: grid; grid-template-columns: 1.15fr 1fr; gap: 64px; align-items: center; }
h1 { font-size: clamp(38px,4.5vw,64px); line-height: 1.12; letter-spacing: -2px; font-weight: 500; margin: 22px 0; }
h1 em { font-family: Georgia,serif; font-weight: 400; color: var(--green); }
.guide-lead { font-size: 18px; max-width: 610px; margin-bottom: 26px; color: var(--studio-muted); }
.guide-note { margin-top: 14px; font-size: 14px; color: var(--studio-muted); }
.guide-example { background: #183f34; color: #f0f6e8; padding: 34px; border-radius: 18px; box-shadow: 0 25px 65px #173d3214; }
.guide-kicker { text-transform: uppercase; font-size: 12px; letter-spacing: 1px; display: block; font-weight: 700; }
.guide-example .guide-kicker { color: #d1e6ba; }
.guide-example h2 { margin: 16px 0 24px; font-size: 29px; font-weight: 500; line-height: 1.2; }
.guide-example dl { margin: 0; }
.guide-example dl>div { display: flex; justify-content: space-between; gap: 12px; padding: 10px 0; font-size: 15px; }
.guide-example dd { margin: 0; white-space: nowrap; }
.guide-example .example-total { font-size: 23px; border-top: 1px solid #ffffff30; margin-top: 8px; padding-top: 18px; }
.guide-example p { font-size: 14px; margin: 16px 0; color: #c6d6c9; }
.file-pill { display: inline-flex; align-items: center; gap: 6px; border: 1px solid #ffffff30; border-radius: 6px; padding: 8px; font-size: 13px; margin: 4px 5px 0 0; }
.guide-section { padding: 64px 7%; scroll-margin-top: 24px; }
.guide-section-head { max-width: 760px; margin-bottom: 32px; }
.guide-section h2 { font-size: clamp(28px,3vw,38px); letter-spacing: -1px; font-weight: 500; margin: 14px 0; line-height: 1.2; }
.guide-section-head>p:last-child { font-size: 17px; color: var(--studio-muted); }
.guide-steps { display: grid; grid-template-columns: repeat(2,minmax(0,1fr)); gap: 22px; }
.guide-steps article { display: flex; flex-direction: column; align-items: flex-start; background: var(--studio-card); padding: 28px; border: 1px solid var(--line); border-radius: 12px; }
.guide-steps .guide-kicker { color: var(--studio-muted); margin: 18px 0 10px; }
.guide-steps h3 { font-size: 23px; font-weight: 550; line-height: 1.25; margin-bottom: 12px; }
.guide-steps p { font-size: 16px; color: var(--studio-muted); margin-bottom: 22px; flex: 1; }
.guide-steps small { font-size: 14px; color: var(--studio-muted); display: block; margin-top: 15px; line-height: 1.6; }
.guide-availability { background: var(--studio-raised); }
.availability-grid { display: grid; grid-template-columns: repeat(3,minmax(0,1fr)); gap: 26px; }
.availability-grid h3 { margin: 15px 0 12px; font-size: 21px; }
.availability-grid p { font-size: 16px; margin-bottom: 20px; }
.availability-grid .status { font-size: 14px; white-space: normal; color:var(--studio-accent); background:var(--studio-soft); }
.availability-grid .status.pending { color:var(--studio-warning); background:var(--studio-warning-bg); }
.guide-faq { max-width: 1180px; margin: auto; }
.guide-faq details { padding: 22px 0; border-bottom: 1px solid var(--line); }
.guide-faq summary { cursor: pointer; font-size: 18px; font-weight: 600; line-height: 1.5; }
.guide-faq details p { font-size: 16px; margin-top: 16px; max-width: 850px; color: var(--studio-muted); }
.guide-close { text-align: center; background: var(--studio-soft); }
.guide-close p { max-width: 640px; margin: 0 auto 24px; font-size: 17px; }
.product-guide .button { font-size: 15px; }
.product-guide .landing-footer>a:last-child { font-size: 14px; }
@media(max-width:800px) { .guide-hero { grid-template-columns: 1fr; gap: 32px; padding: 40px 7%; } .guide-steps,.availability-grid { grid-template-columns: 1fr; } .guide-example { padding: 25px; } .guide-section { padding: 42px 7%; } }
@media(prefers-reduced-motion:reduce) { .product-guide { scroll-behavior: auto; } }
</style>
